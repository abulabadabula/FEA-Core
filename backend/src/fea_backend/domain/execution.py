"""Data-only contracts crossing the numerical process boundary (no credentials)."""

from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import AwareDatetime, Field, model_validator

from fea_backend.domain.compilation import Hash
from fea_backend.domain.contracts import AnalysisPlan, ArtifactRef, ResultManifest
from fea_backend.domain.jobs import ErrorCode, Phase
from fea_backend.domain.mesh import AnalysisMesh
from fea_backend.domain.modal import (
    ModalCoverageAssessment,
    ModalDof,
    ModalMassEvidence,
    ModalProvenance,
)
from fea_backend.domain.modal_geometry import ModalViewGeometry
from fea_backend.domain.models import CanonicalModel, Contract, Issue, Positive
from fea_backend.domain.result_layouts import FieldIndexRef, FieldsEncoding
from fea_backend.domain.results import NormalizationMetadata
from fea_backend.domain.timing import OutputTransfers, QueueTiming, StageTimings


class ProcessLimits(Contract):
    wall_seconds: Positive
    cpu_seconds: Positive
    memory_mib: Annotated[int, Field(strict=True, ge=32, le=1048576)]
    output_bytes: Annotated[int, Field(strict=True, ge=1024, le=1073741824)] = 67108864
    log_bytes: Annotated[int, Field(strict=True, ge=0, le=1048576)] = 65536
    blas_threads: Annotated[int, Field(strict=True, ge=1, le=32)] = 1
    grace_seconds: Annotated[float, Field(ge=0, le=10, allow_inf_nan=False)] = 0.5


class SolveContext(Contract):
    schema_version: Literal["fea-solve-context/1.0"] = "fea-solve-context/1.0"
    model: CanonicalModel
    mesh: AnalysisMesh | None = Field(default=None, exclude_if=lambda v: v is None)
    plan: AnalysisPlan
    attempt_id: UUID
    result_id: UUID
    limits: ProcessLimits

    @model_validator(mode="after")
    def frozen_limits(self) -> Self:
        execution = self.plan.execution
        if (
            execution is None
            or execution.test_only
            or (execution.settings.postprocessing is None and execution.modal is None)
            or self.limits.wall_seconds > execution.budgets.wall_time_seconds
            or self.limits.cpu_seconds > execution.budgets.wall_time_seconds
            or self.limits.memory_mib > execution.budgets.memory_mib
        ):
            raise ValueError("Worker requires frozen production plan and bounded limits")
        if (execution.mesh is None) != (self.mesh is None):
            raise ValueError("Worker mesh payload differs from frozen selection")
        return self


class ProgressEvent(Contract):
    phase: Phase
    percent: None = None


class ResultHeader(Contract):
    fields_encoding: FieldsEncoding = "jsonl/fea-result-field/1"
    fields_index: FieldIndexRef | None = Field(default=None, exclude_if=lambda v: v is None)
    manifest: ResultManifest
    quality: Literal["passed", "warning", "failed"]
    issues: tuple[Issue, ...]
    normalization: NormalizationMetadata
    field_rows: Annotated[int, Field(strict=True, ge=0, le=1000000)]
    fields_checksum: Hash

    @model_validator(mode="after")
    def consistent_quality(self) -> Self:
        if (
            (self.fields_encoding == "fea-indexed-npy/1") != (self.fields_index is not None)
            or self.manifest.artifacts
            or self.quality != self.normalization.quality.status
            or self.field_rows != self.normalization.summary.field_rows
            or self.manifest.raw_checksum != self.normalization.raw_checksum
            or self.manifest.postprocessor_version != self.normalization.version
        ):
            raise ValueError("Inconsistent child result metadata")
        return self


class ChildOutcome(Contract):
    timings_ms: StageTimings = Field(default_factory=dict, exclude_if=lambda value: not value)
    status: Literal["completed", "failed"]
    error_code: ErrorCode | None = None

    @model_validator(mode="after")
    def failure_code(self) -> Self:
        if (self.status == "failed") != (self.error_code is not None):
            raise ValueError("Child failure requires stable error code")
        return self


class ModalResultHeader(Contract):
    mass_evidence: ModalMassEvidence | None = Field(default=None, exclude_if=lambda v: v is None)
    geometry: ModalViewGeometry | None = Field(default=None, exclude_if=lambda v: v is None)
    geometry_checksum: Hash | None = Field(default=None, exclude_if=lambda v: v is None)
    schema_version: Literal["fea-modal-header/1"] = "fea-modal-header/1"
    fields_encoding: Literal["fea-modal-npy/1"] = "fea-modal-npy/1"
    fields_index: None = None
    manifest: ResultManifest
    quality: Literal["passed"] = "passed"
    issues: tuple[Issue, ...] = ()
    normalization: ModalProvenance
    dofs: Annotated[tuple[ModalDof, ...], Field(min_length=1, max_length=6000)]
    field_rows: Annotated[int, Field(strict=True, ge=1, le=1536000)]
    fields_checksum: Hash
    shape_data_offset: Annotated[int, Field(strict=True, ge=1, le=4096)]
    shape_header_checksum: Hash
    mode_checksums: Annotated[tuple[Hash, ...], Field(min_length=1, max_length=256)]

    @model_validator(mode="after")
    def consistent_modal_header(self) -> Self:
        meta = self.normalization
        if self.mass_evidence is not None:
            evidence = self.mass_evidence
            expected = (
                ModalCoverageAssessment.assess(evidence.input.coverage, meta.summary.direction_mass)
                if evidence.input.coverage
                else None
            )
            if (
                evidence.input_hash != meta.quality.input_hash
                or evidence.input.case_id != meta.summary.case_id
                or evidence.input.mass != meta.summary.mass_definition
                or evidence.input.settings != meta.summary.settings
                or evidence.coverage != expected
                or (
                    expected is not None
                    and expected.status == "insufficient"
                    and expected.policy.insufficient == "reject"
                )
            ):
                raise ValueError("MODAL_HEADER_MASS_BINDING")
        if (self.geometry is None) != (self.geometry_checksum is None) or (
            self.geometry is not None and self.geometry.checksum() != self.geometry_checksum
        ):
            raise ValueError("MODAL_HEADER_GEOMETRY_CHECKSUM")
        if self.geometry is not None and (
            self.geometry.compiled_hash != meta.compiled_hash
            or self.geometry.mesh_hash != (meta.mesh.mesh_hash if meta.mesh else None)
            or {(n.node_id, d) for n in self.geometry.nodes for d in n.dofs}
            != {(d.node_id, d.dof) for d in self.dofs}
        ):
            raise ValueError("MODAL_HEADER_GEOMETRY_BINDING")
        if (
            self.manifest.artifacts
            or meta.quality.status != "passed"
            or self.manifest.postprocessor_version != meta.version
            or self.manifest.raw_checksum != meta.raw_checksum
            or self.field_rows != len(self.dofs) * len(meta.summary.modes)
            or len(self.dofs) != meta.summary.physical_dofs
            or len(self.mode_checksums) != len(meta.summary.modes)
            or len({(d.node_id, d.dof) for d in self.dofs}) != len(self.dofs)
            or any(d.unit != ("1" if d.dof.startswith("U") else "1/m") for d in self.dofs)
        ):
            raise ValueError(
                "Inconsistent modal header lineage, units, quality or shape dimensions"
            )
        return self


class ProcessMeasurements(Contract):
    timings_ms: StageTimings = Field(default_factory=dict, exclude_if=lambda value: not value)
    queue_timing: QueueTiming | None = Field(default=None, exclude_if=lambda value: value is None)
    output_transfers: OutputTransfers = Field(default=(), exclude_if=lambda value: not value)
    isolation: Literal["windows-job-object/1", "vercel-sandbox-linux/1"] = "windows-job-object/1"
    pid: Annotated[int, Field(strict=True, ge=1)]
    exit_code: int
    elapsed_ms: Annotated[int, Field(strict=True, ge=0)]
    cpu_ms: Annotated[int, Field(strict=True, ge=0)]
    peak_memory_bytes: Annotated[int, Field(strict=True, ge=0)]
    log_bytes: Annotated[int, Field(strict=True, ge=0)]
    output_bytes: Annotated[int, Field(strict=True, ge=0)]
    error_code: ErrorCode | None


class PublishedResult(Contract):
    schema_version: Literal["fea-result-set/1.0"] = "fea-result-set/1.0"
    result_id: UUID
    tenant_id: UUID
    project_id: UUID
    job_id: UUID
    attempt_id: UUID
    revision_id: UUID
    plan_id: UUID
    fencing_token: Annotated[int, Field(strict=True, ge=1)]
    quality: Literal["passed", "warning"]
    fields_encoding: FieldsEncoding = "jsonl/fea-result-field/1"
    manifest: ResultManifest
    manifest_artifact: ArtifactRef
    fields_artifact: ArtifactRef
    raw_artifact: ArtifactRef
    header: ResultHeader
    measurements: ProcessMeasurements
    created_at: AwareDatetime

    @model_validator(mode="after")
    def consistent_publication(self) -> Self:
        expected = self.header.manifest.model_copy(
            update={"artifacts": (self.fields_artifact, self.raw_artifact)}
        )
        if (
            (self.result_id, self.attempt_id, self.revision_id, self.plan_id)
            != (
                self.manifest.result_id,
                self.manifest.attempt_id,
                self.manifest.revision_id,
                self.manifest.plan_id,
            )
            or self.manifest != expected
            or self.fields_encoding != self.header.fields_encoding
            or self.quality != self.header.quality
            or self.fields_artifact.checksum != self.header.fields_checksum
            or self.raw_artifact.checksum != self.manifest.raw_checksum
            or self.measurements.error_code is not None
            or self.measurements.exit_code != 0
            or len(
                {
                    ref.artifact_id
                    for ref in (self.manifest_artifact, self.fields_artifact, self.raw_artifact)
                }
            )
            != 3
        ):
            raise ValueError("Published result lineage, quality or content differs")
        return self


class PublishedModalResult(Contract):
    schema_version: Literal["fea-modal-result-set/1"] = "fea-modal-result-set/1"
    result_id: UUID
    tenant_id: UUID
    project_id: UUID
    job_id: UUID
    attempt_id: UUID
    revision_id: UUID
    plan_id: UUID
    fencing_token: Annotated[int, Field(strict=True, ge=1)]
    quality: Literal["passed"] = "passed"
    fields_encoding: Literal["fea-modal-npy/1"] = "fea-modal-npy/1"
    manifest: ResultManifest
    manifest_artifact: ArtifactRef
    fields_artifact: ArtifactRef
    raw_artifact: ArtifactRef
    header: ModalResultHeader
    measurements: ProcessMeasurements
    created_at: AwareDatetime

    @model_validator(mode="after")
    def consistent_publication(self) -> Self:
        expected = self.header.manifest.model_copy(
            update={"artifacts": (self.fields_artifact, self.raw_artifact)}
        )
        if (
            (self.result_id, self.attempt_id, self.revision_id, self.plan_id)
            != (
                self.manifest.result_id,
                self.manifest.attempt_id,
                self.manifest.revision_id,
                self.manifest.plan_id,
            )
            or self.manifest != expected
            or self.quality != self.header.quality
            or self.fields_artifact.checksum != self.header.fields_checksum
            or self.fields_artifact.byte_length
            != self.header.shape_data_offset + self.header.field_rows * 8
            or self.raw_artifact.checksum != self.manifest.raw_checksum
            or self.measurements.error_code is not None
            or self.measurements.exit_code != 0
            or len(
                {
                    r.artifact_id
                    for r in (self.manifest_artifact, self.fields_artifact, self.raw_artifact)
                }
            )
            != 3
        ):
            raise ValueError("Published modal lineage, quality or artifacts differ")
        return self


AnyResultHeader = ResultHeader | ModalResultHeader
AnyPublishedResult = PublishedResult | PublishedModalResult


def parse_published_result(payload: object) -> AnyPublishedResult:
    if isinstance(payload, dict) and payload.get("schema_version") == "fea-modal-result-set/1":
        return PublishedModalResult.model_validate(payload)
    return PublishedResult.model_validate(payload)
