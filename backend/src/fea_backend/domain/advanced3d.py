"""Opt-in native numerical API. These results are not static ResultBundle objects."""

from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, model_validator

from fea_backend.domain.compilation import CompileSettings, Hash
from fea_backend.domain.models import (
    CanonicalModel,
    Contract,
    DynamicFunction,
    Identifier,
    PatternFactor,
    Positive,
    Scalar,
    Vector,
)
from fea_backend.domain.spectrum_quality import SpectrumQualityReport

Count = Annotated[int, Field(strict=True, ge=1, le=256)]
Tolerance = Annotated[float, Field(strict=True, ge=1e-12, le=1e-5, allow_inf_nan=False)]
Direction = Literal["UX", "UY", "UZ"]
ModalMethod = Literal["reciprocal_symmetric_dense/1", "reciprocal_sparse_coordinate/1"]
ModalVerification = Literal["dense_spectral/1", "sparse_inertia/1"]


class NodalMass(Contract):
    node_id: Identifier
    mass_kg: Positive


class MassDefinition(Contract):
    model: Literal["lumped_translation_with_rigid_line_inertia/1"] = (
        "lumped_translation_with_rigid_line_inertia/1"
    )
    element_self_mass: bool = False
    nodal: Annotated[tuple[NodalMass, ...], Field(max_length=6000)] = ()
    load_patterns: Annotated[tuple[PatternFactor, ...], Field(max_length=32)] = ()
    projection: Vector | None = None
    gravity_m_s2: Positive | None = None

    @model_validator(mode="after")
    def explicit_sources(self) -> Self:
        if not self.element_self_mass and not self.nodal and not self.load_patterns:
            raise ValueError("MASS_SOURCE_EMPTY")
        if len({n.node_id for n in self.nodal}) != len(self.nodal):
            raise ValueError("MASS_DUPLICATE_NODE")
        if len({p.pattern_id for p in self.load_patterns}) != len(self.load_patterns):
            raise ValueError("MASS_DUPLICATE_PATTERN")
        if any(p.factor <= 0 for p in self.load_patterns):
            raise ValueError("MASS_FACTOR_POSITIVE_REQUIRED")
        if bool(self.load_patterns) != (
            self.projection is not None and self.gravity_m_s2 is not None
        ):
            raise ValueError("MASS_LOAD_PROJECTION_AND_GRAVITY_REQUIRED")
        if not self.load_patterns and (
            self.projection is not None or self.gravity_m_s2 is not None
        ):
            raise ValueError("MASS_UNUSED_PROJECTION")
        if self.projection is not None and abs(sum(x * x for x in self.projection) - 1) > 1e-12:
            raise ValueError("MASS_PROJECTION_UNIT_VECTOR_REQUIRED")
        return self


class ModalSettings(Contract):
    method: ModalMethod | None = Field(default=None, exclude_if=lambda v: v is None)
    verification: ModalVerification | None = Field(default=None, exclude_if=lambda v: v is None)
    modes: Count
    max_reduced_dofs: Annotated[int, Field(strict=True, ge=1, le=1200)] = 600
    residual_tolerance: Tolerance = 1e-8
    orthogonality_tolerance: Tolerance = 1e-8

    @model_validator(mode="after")
    def verification_compatibility(self) -> Self:
        if self.verification == "sparse_inertia/1" and (
            self.method != "reciprocal_sparse_coordinate/1" or self.modes > 32
        ):
            raise ValueError(
                "SPARSE_VERIFICATION_REQUIRES_EXPLICIT_SPARSE_METHOD_AND_AT_MOST_32_MODES"
            )
        return self


class SpectrumExcitation(Contract):
    direction: Direction
    function: DynamicFunction
    scale_m_s2: Positive
    ordinate: Literal["dimensionless_pseudo_acceleration"] = "dimensionless_pseudo_acceleration"
    interpolation: Literal["linear_period"] = "linear_period"
    extrapolation: Literal["reject", "constant"]

    @model_validator(mode="after")
    def spectrum_only(self) -> Self:
        if self.function.kind != "response_spectrum":
            raise ValueError("SPECTRUM_FUNCTION_REQUIRED")
        if len(self.function.points) > 10_000:
            raise ValueError("SPECTRUM_FUNCTION_POINT_BUDGET")
        return self


class SpectrumSettings(Contract):
    id: Identifier
    excitations: Annotated[tuple[SpectrumExcitation, ...], Field(min_length=1, max_length=3)]
    modal_combination: Literal["SRSS", "CQC"]
    direction_combination: Literal["SRSS", "ABS"]
    minimum_mass_ratio: Annotated[float, Field(gt=0, le=1, allow_inf_nan=False)] = 0.9
    insufficient_mass: Literal["reject", "warn"] = "reject"

    @model_validator(mode="after")
    def unique_directions(self) -> Self:
        if len({e.direction for e in self.excitations}) != len(self.excitations):
            raise ValueError("SPECTRUM_DUPLICATE_DIRECTION")
        return self


class PDeltaSettings(Contract):
    case_ids: Annotated[tuple[Identifier, ...], Field(min_length=1, max_length=32)]
    formulation: Literal["iterated_initial_force_eb/1"] = "iterated_initial_force_eb/1"
    load_steps: Annotated[int, Field(strict=True, ge=1, le=100)] = 4
    max_iterations: Annotated[int, Field(strict=True, ge=2, le=100)] = 30
    displacement_tolerance: Tolerance = 1e-8
    residual_tolerance: Tolerance = 1e-8
    max_reduced_dofs: Annotated[int, Field(strict=True, ge=1, le=1200)] = 600

    @model_validator(mode="after")
    def distinct_cases(self) -> Self:
        if len(set(self.case_ids)) != len(self.case_ids):
            raise ValueError("PDELTA_DUPLICATE_CASE")
        return self


class AdvancedRequest(Contract):
    mass: MassDefinition | None = None
    modal: ModalSettings | None = None
    spectra: Annotated[tuple[SpectrumSettings, ...], Field(max_length=32)] = ()
    p_delta: PDeltaSettings | None = None

    @model_validator(mode="after")
    def dependencies(self) -> Self:
        if (self.mass is None) != (self.modal is None):
            raise ValueError("MODAL_MASS_AND_SETTINGS_REQUIRED")
        if self.spectra and self.modal is None:
            raise ValueError("SPECTRUM_MODAL_DEPENDENCY_REQUIRED")
        if self.modal is None and self.p_delta is None:
            raise ValueError("ADVANCED_ANALYSIS_EMPTY")
        if len({s.id for s in self.spectra}) != len(self.spectra):
            raise ValueError("SPECTRUM_DUPLICATE_ID")
        return self


class AdvancedDocument(Contract):
    model: CanonicalModel
    revision_id: UUID
    compiler: CompileSettings
    analysis: AdvancedRequest


class MassContribution(Contract):
    source_id: str
    target_id: str
    origin: Literal["density", "nodal", "load"]
    mass_kg: Scalar
    distribution: Literal[
        "nodal_translation", "elastic_end_lumps", "surface_shape_lumps", "rigid_line"
    ]


class DirectionMass(Contract):
    direction: Direction
    represented_mass_kg: Scalar
    accessible_mass_kg: Scalar
    captured_mass_kg: Scalar
    accessible_ratio: Scalar | None


class Mode(Contract):
    index: int
    frequency_hz: Positive
    period_s: Positive
    eigenvalue_rad2_s2: Positive
    shape: tuple[Scalar, ...]
    modal_mass_kg: Positive
    participation_xyz: Vector
    effective_mass_xyz_kg: Vector
    residual_relative: Scalar


class ModalAdmissionBound(Contract):
    lower: Positive
    upper: Positive
    reconstruction_error: Annotated[Scalar, Field(ge=0)]
    factor_nnz: Annotated[int, Field(strict=True, ge=1, le=200_000)]

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if self.lower > self.upper:
            raise ValueError("MODAL_DIAGNOSTICS_BOUND_ORDER")
        return self


class ModalSparseDiagnostics(Contract):
    version: Literal["native-modal-sparse-diagnostics/1"] = "native-modal-sparse-diagnostics/1"
    reduced_dofs: Annotated[int, Field(strict=True, ge=1, le=1200)]
    finite_modes: Annotated[int, Field(strict=True, ge=1, le=1200)]
    massless_dofs: Annotated[int, Field(strict=True, ge=0, le=1200)]
    requested_modes: Count
    matrix_nnz: Annotated[int, Field(strict=True, ge=1, le=200_000)]
    pair_factor_nnz: Annotated[int, Field(strict=True, ge=1, le=1_000_000)]
    mass_factor_columns: Annotated[int, Field(strict=True, ge=1, le=2400)]
    mass_factor_nnz: Annotated[int, Field(strict=True, ge=1, le=200_000)]
    arpack_inverse_applications: Annotated[int, Field(strict=True, ge=1, le=2_000_000)]
    refinement_inverse_applications: Annotated[int, Field(strict=True, ge=0, le=256)]
    inverse_applications: Annotated[int, Field(strict=True, ge=1, le=2_000_000)]
    refinement_steps: Annotated[int, Field(strict=True, ge=0, le=1)]
    projected_modes: Annotated[int, Field(strict=True, ge=0, le=256)]
    arpack_iteration_limit: Literal[1000] = 1000
    eigenpair_tolerance: Tolerance
    eigenpair_elapsed_seconds: Annotated[Scalar, Field(ge=0)]
    stiffness: ModalAdmissionBound
    active_mass: ModalAdmissionBound
    reciprocal_lower: Positive
    reciprocal_upper: Positive
    range_iteration_limit: Literal[1000] = 1000
    range_iterations_xyz: tuple[
        Annotated[int, Field(strict=True, ge=0, le=1000)],
        Annotated[int, Field(strict=True, ge=0, le=1000)],
        Annotated[int, Field(strict=True, ge=0, le=1000)],
    ]
    range_residuals_xyz: Vector
    range_condition_estimates_xyz: Vector

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if (
            self.finite_modes + self.massless_dofs != self.reduced_dofs
            or self.requested_modes > self.finite_modes
            or self.inverse_applications
            != self.arpack_inverse_applications + self.refinement_inverse_applications
            or self.refinement_inverse_applications != self.refinement_steps * self.requested_modes
            or self.projected_modes != self.refinement_steps * self.requested_modes
            or self.reciprocal_lower > self.reciprocal_upper
            or any(v < 0 for v in (*self.range_residuals_xyz, *self.range_condition_estimates_xyz))
        ):
            raise ValueError("MODAL_DIAGNOSTICS_INCONSISTENT")
        return self

    def matches(self, method: str | None, reduced: int, finite: int, modes: int) -> bool:
        return (
            method == "reciprocal_sparse_coordinate/1"
            and self.reduced_dofs == reduced
            and self.finite_modes == finite
            and self.requested_modes == modes
        )


class ModalResult(Contract):
    solver_diagnostics: ModalSparseDiagnostics | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    analysis: Literal["modal"] = "modal"
    dependency_hash: Hash
    runtime_source_hash: Hash
    mass_hash: Hash
    mass_definition: MassDefinition
    settings: ModalSettings
    method: ModalMethod = "reciprocal_symmetric_dense/1"
    normalization: Literal["max_translation_one; translation=1,rotation=1/m"] = (
        "max_translation_one; translation=1,rotation=1/m"
    )
    shape_is_physical_displacement: Literal[False] = False
    modes: tuple[Mode, ...]
    direction_mass: tuple[DirectionMass, ...]
    mass_contributions: tuple[MassContribution, ...]
    reduced_dofs: int
    resolved_finite_modes: int
    orthogonality_error: Scalar

    @model_validator(mode="after")
    def diagnostics_binding(self) -> Self:
        if self.solver_diagnostics is not None and not self.solver_diagnostics.matches(
            self.method, self.reduced_dofs, self.resolved_finite_modes, len(self.modes)
        ):
            raise ValueError("MODAL_RESULT_DIAGNOSTICS_BINDING")
        return self


class ResponseChannel(Contract):
    analysis_entity_id: str | None = Field(default=None, exclude_if=lambda v: v is None)
    entity_id: str
    field: str
    component: str
    unit: str


class SpectrumDirectionResult(Contract):
    direction: Direction
    spectral_accelerations_m_s2: Annotated[
        tuple[Annotated[Scalar, Field(ge=0)], ...], Field(min_length=1, max_length=256)
    ]
    peaks: Annotated[tuple[Annotated[Scalar, Field(ge=0)], ...], Field(min_length=1)]
    mass_ratio: Annotated[Scalar, Field(ge=0, le=1.00000001)]


class SpectrumResult(Contract):
    analysis: Literal["response_spectrum"] = "response_spectrum"
    id: Identifier
    dependency_hash: Hash
    modal_dependency_hash: Hash
    formula: Literal["srss_or_equal_damping_cqc/1"] = "srss_or_equal_damping_cqc/1"
    settings: SpectrumSettings
    simultaneous_signed_vector: Literal[False] = False
    channels: Annotated[tuple[ResponseChannel, ...], Field(min_length=1)]
    peaks: Annotated[tuple[Annotated[Scalar, Field(ge=0)], ...], Field(min_length=1)]
    directions: Annotated[tuple[SpectrumDirectionResult, ...], Field(min_length=1, max_length=3)]
    warnings: tuple[str, ...] = ()

    @model_validator(mode="after")
    def statistical_dimensions(self) -> Self:
        if (
            self.id != self.settings.id
            or len(self.peaks) != len(self.channels)
            or tuple(d.direction for d in self.directions)
            != tuple(e.direction for e in self.settings.excitations)
            or any(len(d.peaks) != len(self.channels) for d in self.directions)
            or len({len(d.spectral_accelerations_m_s2) for d in self.directions}) != 1
            or len(
                {(c.entity_id, c.analysis_entity_id, c.field, c.component) for c in self.channels}
            )
            != len(self.channels)
        ):
            raise ValueError("SPECTRUM_RESULT_DIMENSIONS")
        return self


class IterationRecord(Contract):
    step: int
    iteration: int
    load_factor: Scalar
    displacement_change: Scalar
    residual_relative: Scalar
    scaled_stiffness_condition: Scalar


class PDeltaResult(Contract):
    analysis: Literal["p_delta"] = "p_delta"
    case_id: Identifier
    dependency_hash: Hash
    settings: PDeltaSettings
    converged: Literal[True] = True
    history: tuple[IterationRecord, ...]
    displacements: tuple[Scalar, ...]
    support_reactions: tuple[Scalar, ...]
    constraint_actions: tuple[Scalar, ...]
    channels: tuple[ResponseChannel, ...]
    values: tuple[Scalar, ...]


class AdvancedResult(Contract):
    spectrum_quality: tuple[SpectrumQualityReport, ...] = Field(
        default=(), exclude_if=lambda v: not v
    )
    schema_version: Literal["fea-native-advanced3d/1"] = "fea-native-advanced3d/1"
    execution: Literal["local_numerical_api"] = "local_numerical_api"
    input_hash: Hash
    runtime_source_hash: Hash
    compiled_hash: Hash
    dof_keys: tuple[tuple[str, str], ...]
    modal: ModalResult | None = None
    spectra: tuple[SpectrumResult, ...] = ()
    p_delta: tuple[PDeltaResult, ...] = ()
