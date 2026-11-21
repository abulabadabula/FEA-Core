"""Frozen fixed-geometry hinge paths and private material-static artifact publication contracts."""

from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, model_validator

from fea_backend.domain.material_static_diagnostics import MaterialStaticJobDiagnostic
from fea_backend.domain.compilation import Hash
from fea_backend.domain.contracts import ArtifactRef
from fea_backend.domain.execution import ProcessMeasurements
from fea_backend.domain.jobs import AnalysisJob
from fea_backend.domain.material_static import (
    MaterialPathDefinition, HingeObservation, LayerObservation, MaterialPathIteration, MaterialStaticQuality, MaterialStaticReceipt,
)
from fea_backend.domain.models import Contract, Dof, Identifier, Issue, Scalar


class MaterialStaticRequest(Contract):
    definition: MaterialPathDefinition
    wall_time_seconds: Annotated[float, Field(gt=0, le=120, allow_inf_nan=False)]
    memory_mib: Annotated[int, Field(strict=True, ge=32, le=2048)]


class FrozenMaterialStaticTask(MaterialStaticRequest):
    version: Literal["fea-material-static-task/1"] = "fea-material-static-task/1"
    source_plan_id: UUID
    source_plan_hash: Hash
    revision_id: UUID
    compiled_hash: Hash
    runtime_source_hash: Hash


class MaterialStaticReview(Contract):
    task: FrozenMaterialStaticTask | None
    review_hash: Hash | None
    issues: tuple[Issue, ...] = ()
    analysis: Literal["material_static"] = "material_static"


class MaterialStaticSubmission(Contract):
    task: FrozenMaterialStaticTask
    expected_review_hash: Hash


class MaterialStaticArtifact(Contract):
    version: Literal["fea-material-static-artifact/1"] = "fea-material-static-artifact/1"
    source: FrozenMaterialStaticTask
    receipt: MaterialStaticReceipt

    @model_validator(mode="after")
    def source_binding(self) -> Self:
        if (self.receipt.raw.settings != self.source.definition.settings
                or self.receipt.revision_id != self.source.revision_id
                or self.receipt.compiled_hash != self.source.compiled_hash
                or self.receipt.runtime_source_hash != self.source.runtime_source_hash):
            raise ValueError("MATERIAL_STATIC_ARTIFACT_INVALID")
        return self


class MaterialStaticSummary(Contract):
    version: Literal["fea-material-static-summary/1"] = "fea-material-static-summary/1"
    source: FrozenMaterialStaticTask
    artifact_checksum: Hash
    artifact_bytes: Annotated[int, Field(strict=True, ge=1, le=67108864)]
    receipt_hash: Hash
    dependency_hash: Hash
    quality: MaterialStaticQuality
    sample_count: Annotated[int, Field(strict=True, ge=1, le=2100)]
    iteration_count: Annotated[int, Field(strict=True, ge=1, le=100000)]
    dof_count: Annotated[int, Field(strict=True, ge=1, le=6000)]

    @model_validator(mode="after")
    def quality_binding(self) -> Self:
        if (len(self.quality.sample_residuals) != self.sample_count
                or any(v < 0 or v > self.source.definition.settings.newton.force_tolerance
                       for v in self.quality.sample_residuals)):
            raise ValueError("MATERIAL_STATIC_SUMMARY_INVALID")
        return self


class MaterialStaticTaskOutput(Contract):
    version: Literal["fea-material-static-output/1"] = "fea-material-static-output/1"
    artifact: ArtifactRef
    task_hash: Hash
    receipt_hash: Hash
    dependency_hash: Hash
    measurements: ProcessMeasurements

    @model_validator(mode="after")
    def completed(self) -> Self:
        if (self.measurements.error_code is not None or self.measurements.exit_code != 0
                or not 0 < self.artifact.byte_length <= 67108864):
            raise ValueError("MATERIAL_STATIC_OUTPUT_INVALID")
        return self


class MaterialStaticStatus(Contract):
    job: AnalysisJob
    source: FrozenMaterialStaticTask
    output: MaterialStaticTaskOutput | None = None
    diagnostic: MaterialStaticJobDiagnostic | None = None


class MaterialPathQuery(Contract):
    offset: Annotated[int, Field(strict=True, ge=0, le=2100)] = 0
    limit: Annotated[int, Field(strict=True, ge=1, le=100)] = 50
    monitor_node: Identifier | None = None
    monitor_dof: Literal["UX", "UY", "UZ"] | None = None

    @model_validator(mode="after")
    def monitor_pair(self) -> Self:
        if (self.monitor_node is None) != (self.monitor_dof is None):
            raise ValueError("MATERIAL_PATH_MONITOR_PAIR_REQUIRED")
        return self


class MaterialPathRow(Contract):
    step: int
    phase: Literal["preload", "path"]
    target: Scalar
    load_factor: Scalar
    control_displacement: Scalar | None
    monitor_displacement: Scalar | None
    base_wrench_global_origin: tuple[Scalar, Scalar, Scalar, Scalar, Scalar, Scalar]
    residual: Scalar


class MaterialPathPage(Contract):
    job_id: UUID
    artifact_checksum: Hash
    definition: MaterialPathDefinition
    monitor_node: Identifier | None
    monitor_dof: Literal["UX", "UY", "UZ"] | None
    rows: Annotated[tuple[MaterialPathRow, ...], Field(max_length=100)]
    next_offset: int | None


class MaterialStateQuery(Contract):
    step: Annotated[int, Field(strict=True, ge=0, le=2099)]
    offset: Annotated[int, Field(strict=True, ge=0, le=6000)] = 0
    limit: Annotated[int, Field(strict=True, ge=1, le=100)] = 50


class MaterialLayerQuery(MaterialStateQuery):
    element_id: Identifier


class MaterialLayerPage(Contract):
    job_id: UUID
    artifact_checksum: Hash
    step: int
    element_id: Identifier
    rows: Annotated[tuple[LayerObservation, ...], Field(max_length=100)]
    next_offset: int | None


class MaterialHingePage(Contract):
    job_id: UUID
    artifact_checksum: Hash
    step: int
    rows: Annotated[tuple[HingeObservation, ...], Field(max_length=100)]
    next_offset: int | None


class MaterialDofRow(Contract):
    index: int
    node_id: Identifier
    dof: Dof
    displacement: Scalar
    support_action: Scalar
    constraint_action: Scalar


class MaterialDofPage(Contract):
    job_id: UUID
    artifact_checksum: Hash
    step: int
    rows: Annotated[tuple[MaterialDofRow, ...], Field(max_length=100)]
    next_offset: int | None


class MaterialIterationPage(Contract):
    job_id: UUID
    artifact_checksum: Hash
    step: int
    rows: Annotated[tuple[MaterialPathIteration, ...], Field(max_length=100)]
    next_offset: int | None
