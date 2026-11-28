"""Frozen modal inputs, quality and bounded queries, separate from static results."""

from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import AwareDatetime, Field, model_validator

from fea_backend.domain.advanced3d import (
    DirectionMass,
    MassContribution,
    MassDefinition,
    ModalResult,
    ModalSettings,
    ModalSparseDiagnostics,
    ModalVerification,
    Mode,
)
from fea_backend.domain.compilation import Hash
from fea_backend.domain.mesh_binding import FrozenMeshBinding
from fea_backend.domain.modal_geometry import ModalViewGeometry
from fea_backend.domain.models import Contract, Dof, Identifier, Scalar
from fea_backend.domain.timing import OutputTransfers, QueueTiming, StageTimings


class ModalCoveragePolicy(Contract):
    directions: Annotated[tuple[Literal["UX", "UY", "UZ"], ...], Field(min_length=1, max_length=3)]
    minimum_ratio: Annotated[Scalar, Field(gt=0, le=1)]
    insufficient: Literal["warn", "reject"]

    @model_validator(mode="after")
    def unique_directions(self) -> Self:
        if len(set(self.directions)) != len(self.directions):
            raise ValueError("MODAL_COVERAGE_DUPLICATE_DIRECTION")
        return self


class ModalCoverageDirection(Contract):
    direction: Literal["UX", "UY", "UZ"]
    accessible_ratio: Scalar | None
    status: Literal["met", "insufficient", "unavailable"]


class ModalCoverageAssessment(Contract):
    policy: ModalCoveragePolicy
    status: Literal["met", "insufficient"]
    directions: tuple[ModalCoverageDirection, ...]

    @classmethod
    def assess(
        cls, policy: ModalCoveragePolicy, mass: tuple[DirectionMass, ...]
    ) -> "ModalCoverageAssessment":
        ratios = {m.direction: m.accessible_ratio for m in mass}
        rows = []
        for d in policy.directions:
            ratio = ratios[d]
            rows.append(
                ModalCoverageDirection(
                    direction=d,
                    accessible_ratio=ratio,
                    status="unavailable"
                    if ratio is None
                    else "met"
                    if ratio >= policy.minimum_ratio
                    else "insufficient",
                )
            )
        return cls(
            policy=policy,
            status="met" if all(r.status == "met" for r in rows) else "insufficient",
            directions=tuple(rows),
        )


class ModalInput(Contract):
    """Explicit plan-side mapping; never infer mass from a static case."""

    case_id: Identifier
    mass: MassDefinition
    settings: ModalSettings
    coverage: ModalCoveragePolicy | None = Field(default=None, exclude_if=lambda v: v is None)


class FrozenModalInput(Contract):
    solver_diagnostics_version: Literal["native-modal-sparse-diagnostics/1"] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    reference_version: ModalVerification | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    modal_dependency_hash: Hash | None = Field(default=None, exclude_if=lambda v: v is None)
    geometry: ModalViewGeometry | None = Field(default=None, exclude_if=lambda v: v is None)
    schema_version: Literal["fea-modal-input/1"] = "fea-modal-input/1"
    revision_id: UUID
    source_revision_hash: Hash
    compiled_revision_hash: Hash
    compiled_hash: Hash
    compiled_dependency_hash: Hash
    constraint_hash: Hash
    runtime_source_hash: Hash
    compiler_version: str
    kernel_version: Literal["native-advanced3d/1"] = "native-advanced3d/1"
    quality_version: Literal["native-modal-quality/1"] = "native-modal-quality/1"
    mesh: FrozenMeshBinding | None = None
    analysis: ModalInput
    mass_hash: Hash
    mass_contributions: Annotated[tuple[MassContribution, ...], Field(max_length=100_000)]
    physical_dofs: Annotated[int, Field(strict=True, ge=1, le=6000)]
    reduced_dofs: Annotated[int, Field(strict=True, ge=1, le=1200)]
    dof_keys: Annotated[tuple[tuple[Identifier, Dof], ...], Field(max_length=6000)] = Field(
        default=(), exclude_if=lambda v: not v
    )

    @model_validator(mode="after")
    def lineage_and_budget(self) -> Self:
        if (
            self.solver_diagnostics_version is not None
            and self.analysis.settings.method != "reciprocal_sparse_coordinate/1"
        ):
            raise ValueError("MODAL_INPUT_DIAGNOSTICS_BINDING")
        if self.reference_version != self.analysis.settings.verification:
            raise ValueError("MODAL_INPUT_REFERENCE_BINDING")
        if self.geometry is not None and (
            self.geometry.compiled_hash != self.compiled_hash
            or self.geometry.mesh_hash != (self.mesh.mesh_hash if self.mesh else None)
            or {(n.node_id, d) for n in self.geometry.nodes for d in n.dofs} != set(self.dof_keys)
        ):
            raise ValueError("MODAL_INPUT_GEOMETRY_BINDING")
        if self.dof_keys and (
            len(self.dof_keys) != self.physical_dofs
            or len(set(self.dof_keys)) != len(self.dof_keys)
        ):
            raise ValueError("MODAL_INPUT_DOF_BINDING")
        if self.reduced_dofs > min(self.analysis.settings.max_reduced_dofs, self.physical_dofs):
            raise ValueError("MODAL_INPUT_DOF_BUDGET")
        if self.mesh is None:
            if self.source_revision_hash != self.compiled_revision_hash:
                raise ValueError("MODAL_INPUT_REVISION_BINDING")
        elif (
            self.source_revision_hash != self.mesh.source_revision_hash
            or self.compiled_revision_hash != self.mesh.analysis_model_hash
        ):
            raise ValueError("MODAL_INPUT_MESH_BINDING")
        return self


class ModalRawResult(Contract):
    schema_version: Literal["fea-modal-raw/1"] = "fea-modal-raw/1"
    input_hash: Hash
    result: ModalResult

    @model_validator(mode="after")
    def bounded_shapes(self) -> Self:
        if not 1 <= len(self.result.modes) <= 256 or any(
            not 1 <= len(m.shape) <= 6000 for m in self.result.modes
        ):
            raise ValueError("MODAL_RAW_SHAPE_BUDGET")
        if len(self.result.mass_contributions) > 100_000:
            raise ValueError("MODAL_RAW_MASS_BUDGET")
        return self


class ModalQualityMetric(Contract):
    name: str
    error: Annotated[Scalar, Field(ge=0)]
    limit: Annotated[Scalar, Field(gt=0)]
    mode_index: Annotated[int, Field(strict=True, ge=1, le=256)] | None = None


class ModalSparseReferenceEvidence(Contract):
    reduced_dofs: Annotated[int, Field(strict=True, ge=1, le=1200)]
    finite_modes: Annotated[int, Field(strict=True, ge=1, le=1200)]
    matrix_nnz: Annotated[int, Field(strict=True, ge=1, le=200000)]
    max_factor_nnz: Annotated[int, Field(strict=True, ge=1, le=200000)]
    factorizations: Annotated[int, Field(strict=True, ge=1, le=67)]
    brackets: Annotated[
        tuple[tuple[Scalar, Scalar, int, int], ...], Field(min_length=1, max_length=32)
    ]
    accessible_error_bound_kg: tuple[Scalar, Scalar, Scalar]

    @model_validator(mode="after")
    def bounds(self) -> Self:
        if self.finite_modes > self.reduced_dofs or len(self.brackets) > self.finite_modes:
            raise ValueError("MODAL_REFERENCE_DIMENSIONS")
        for i, (low, high, below, above) in enumerate(self.brackets):
            if not 0 < low < high or not 0 <= below <= i < i + 1 <= above <= self.finite_modes:
                raise ValueError("MODAL_REFERENCE_BRACKET")
        if any(v < 0 for v in self.accessible_error_bound_kg):
            raise ValueError("MODAL_REFERENCE_MASS_ERROR")
        return self


class ModalQualityReport(Contract):
    reference_version: ModalVerification | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    sparse_reference: ModalSparseReferenceEvidence | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    schema_version: Literal["fea-modal-quality/1"] = "fea-modal-quality/1"
    quality_version: Literal["native-modal-quality/1"] = "native-modal-quality/1"
    status: Literal["passed", "failed"]
    input_hash: Hash
    raw_hash: Hash
    runtime_source_hash: Hash
    metrics: Annotated[tuple[ModalQualityMetric, ...], Field(min_length=1, max_length=4096)]
    shape_is_physical_displacement: Literal[False] = False

    @model_validator(mode="after")
    def status_matches_metrics(self) -> Self:
        if (self.reference_version == "sparse_inertia/1") != (self.sparse_reference is not None):
            raise ValueError("MODAL_QUALITY_REFERENCE_BINDING")
        expected = "failed" if any(m.error > m.limit for m in self.metrics) else "passed"
        if self.status != expected:
            raise ValueError("MODAL_QUALITY_STATUS_MISMATCH")
        return self


class ModalModeSummary(Contract):
    mode_id: Identifier
    index: Annotated[int, Field(strict=True, ge=1, le=256)]
    frequency_hz: Annotated[Scalar, Field(gt=0)]
    period_s: Annotated[Scalar, Field(gt=0)]
    eigenvalue_rad2_s2: Annotated[Scalar, Field(gt=0)]
    modal_mass_kg: Annotated[Scalar, Field(gt=0)]
    participation_xyz: tuple[Scalar, Scalar, Scalar]
    effective_mass_xyz_kg: tuple[Scalar, Scalar, Scalar]
    residual_relative: Scalar

    @classmethod
    def from_mode(cls, mode: Mode) -> "ModalModeSummary":
        return cls.model_validate(
            {"mode_id": f"mode:{mode.index}", **mode.model_dump(exclude={"shape"})}
        )


class ModalDof(Contract):
    node_id: Identifier
    dof: Dof
    unit: Literal["1", "1/m"]


class ModalSummary(Contract):
    solver_diagnostics: ModalSparseDiagnostics | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    analysis: Literal["modal"] = "modal"
    case_id: Identifier
    mass_definition: MassDefinition
    settings: ModalSettings
    modes: Annotated[tuple[ModalModeSummary, ...], Field(min_length=1, max_length=256)]
    direction_mass: tuple[DirectionMass, DirectionMass, DirectionMass]
    physical_dofs: Annotated[int, Field(strict=True, ge=1, le=6000)]
    reduced_dofs: Annotated[int, Field(strict=True, ge=1, le=1200)]
    resolved_finite_modes: Annotated[int, Field(strict=True, ge=1, le=1200)]
    normalization: Literal["max_translation_one; translation=1,rotation=1/m"] = (
        "max_translation_one; translation=1,rotation=1/m"
    )
    shape_is_physical_displacement: Literal[False] = False

    @model_validator(mode="after")
    def diagnostics_binding(self) -> Self:
        if self.solver_diagnostics is not None and not self.solver_diagnostics.matches(
            self.settings.method, self.reduced_dofs, self.resolved_finite_modes, len(self.modes)
        ):
            raise ValueError("MODAL_SUMMARY_DIAGNOSTICS_BINDING")
        return self


class ModalProvenance(Contract):
    version: Literal["native-modal-quality/1"] = "native-modal-quality/1"
    revision_hash: Hash
    plan_hash: Hash
    compiled_hash: Hash
    implementation_hash: Hash
    raw_checksum: Hash
    mesh: FrozenMeshBinding | None = None
    summary: ModalSummary
    quality: ModalQualityReport

    @model_validator(mode="after")
    def reference_binding(self) -> Self:
        if self.quality.reference_version != self.summary.settings.verification:
            raise ValueError("MODAL_PROVENANCE_REFERENCE_BINDING")
        evidence = self.quality.sparse_reference
        if evidence is not None and (
            evidence.reduced_dofs != self.summary.reduced_dofs
            or evidence.finite_modes != self.summary.resolved_finite_modes
            or len(evidence.brackets) != len(self.summary.modes)
        ):
            raise ValueError("MODAL_PROVENANCE_REFERENCE_DIMENSIONS")
        if evidence is not None and any(
            not low < mode.eigenvalue_rad2_s2 < high
            or (high - low) / mode.eigenvalue_rad2_s2 > 1e-8
            for mode, (low, high, _, _) in zip(self.summary.modes, evidence.brackets, strict=True)
        ):
            raise ValueError("MODAL_PROVENANCE_REFERENCE_BRACKETS")
        return self


class ModalShapeQuery(Contract):
    mode_id: Identifier
    offset: Annotated[int, Field(strict=True, ge=0, le=6000)] = 0
    limit: Annotated[int, Field(strict=True, ge=1, le=1000)] = 200


class ModalShapeRow(ModalDof):
    index: Annotated[int, Field(strict=True, ge=0, le=5999)]
    amplitude: Scalar


class ModalShapePage(Contract):
    result_id: UUID
    mode_id: Identifier
    shape_is_physical_displacement: Literal[False] = False
    provenance: ModalProvenance
    rows: Annotated[tuple[ModalShapeRow, ...], Field(max_length=1000)]
    next_offset: Annotated[int, Field(strict=True, ge=0, le=6000)] | None


class ModalOverview(Contract):
    timings_ms: StageTimings = Field(default_factory=dict, exclude_if=lambda value: not value)
    queue_timing: QueueTiming | None = Field(default=None, exclude_if=lambda value: value is None)
    output_transfers: OutputTransfers = Field(default=(), exclude_if=lambda value: not value)
    result_id: UUID
    job_id: UUID
    revision_id: UUID
    plan_id: UUID
    attempt_id: UUID
    created_at: AwareDatetime
    quality: Literal["passed"] = "passed"
    analysis: Literal["modal"] = "modal"
    provenance: ModalProvenance


class ModalMassEvidence(Contract):
    input: ModalInput
    input_hash: Hash
    mass_hash: Hash
    dependency_hash: Hash
    contributions: Annotated[tuple[MassContribution, ...], Field(max_length=100_000)]
    coverage: ModalCoverageAssessment | None = None


class ModalMassContext(Contract):
    input_hash: Hash
    mass_hash: Hash
    dependency_hash: Hash
    coverage: ModalCoverageAssessment | None
    contribution_count: Annotated[int, Field(strict=True, ge=0, le=100_000)]


class ModalContext(ModalOverview):
    """Fresh authorized frozen reference; downstream consumers must reauthorize its IDs."""

    mass: ModalMassContext | None


class ModalReferenceQuery(Contract):
    revision_id: UUID
    input: ModalInput
    input_hash: Hash
    mass_hash: Hash
    dependency_hash: Hash
    compiled_hash: Hash
    mesh_hash: Hash | None
    implementation_hash: Hash


class ModalContributionQuery(Contract):
    offset: Annotated[int, Field(strict=True, ge=0, le=100_000)] = 0
    limit: Annotated[int, Field(strict=True, ge=1, le=200)] = 100


class ModalContributionRow(MassContribution):
    index: Annotated[int, Field(strict=True, ge=0, le=99999)]
    original_source_id: str | None


class ModalContributionPage(Contract):
    context: ModalContext
    rows: Annotated[tuple[ModalContributionRow, ...], Field(max_length=200)]
    next_offset: Annotated[int, Field(strict=True, ge=0, le=100_000)] | None
