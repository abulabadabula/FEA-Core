"""Durable direct dynamics and trusted indexed ranges in one private JSON artifact."""

from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, model_validator

from fea_backend.domain.compilation import Hash
from fea_backend.domain.contracts import ArtifactRef
from fea_backend.domain.direct_history import (
    DirectHistoryDefinition, DirectHistoryQuality, DirectHistorySample, DirectExtrema, DirectDerivativeExtrema,
)
from fea_backend.domain.execution import ProcessMeasurements
from fea_backend.domain.direct_diagnostics import DirectJobDiagnostic
from fea_backend.domain.history_index import HistoryRange
from fea_backend.domain.jobs import AnalysisJob
from fea_backend.domain.material_static import HingeObservation
from fea_backend.domain.models import Contract, Dof, Identifier, Issue, Scalar


class DirectRequest(Contract):
    definition: DirectHistoryDefinition
    wall_time_seconds: Annotated[float, Field(gt=0, le=120, allow_inf_nan=False)]
    memory_mib: Annotated[int, Field(strict=True, ge=32, le=2048)]


class FrozenDirectTask(DirectRequest):
    version: Literal["fea-direct-task/1"] = "fea-direct-task/1"
    source_plan_id: UUID
    source_plan_hash: Hash
    revision_id: UUID
    compiled_hash: Hash
    runtime_source_hash: Hash


class DirectReview(Contract):
    task: FrozenDirectTask | None
    review_hash: Hash | None
    issues: tuple[Issue, ...] = ()
    analysis: Literal["direct_history"] = "direct_history"


class DirectSubmission(Contract):
    task: FrozenDirectTask
    expected_review_hash: Hash


class DirectBlockRange(HistoryRange):
    sample_offset: Annotated[int, Field(strict=True, ge=0, le=50000)]
    sample_count: Annotated[int, Field(strict=True, ge=1, le=16)]


class DirectStoredBlock(Contract):
    sample_offset: Annotated[int, Field(strict=True, ge=0, le=50000)]
    samples: Annotated[tuple[DirectHistorySample, ...], Field(min_length=1, max_length=16)]


class DirectIndex(Contract):
    version: Literal["fea-direct-index/1"] = "fea-direct-index/1"
    metadata: HistoryRange
    blocks: Annotated[tuple[DirectBlockRange, ...], Field(min_length=1, max_length=4096)]
    artifact_checksum: Hash
    artifact_bytes: Annotated[int, Field(strict=True, ge=1, le=67108864)]

    @model_validator(mode="after")
    def ranges(self) -> Self:
        end, sample = self.metadata.offset + self.metadata.length, 0
        if end > self.artifact_bytes:
            raise ValueError("DIRECT_INDEX_INVALID")
        for block in self.blocks:
            if block.offset < end or block.sample_offset != sample or block.offset + block.length > self.artifact_bytes:
                raise ValueError("DIRECT_INDEX_INVALID")
            end, sample = block.offset + block.length, sample + block.sample_count
        if sample > 50001:
            raise ValueError("DIRECT_INDEX_INVALID")
        return self


class DirectGeometryNode(Contract):
    analysis_id: Identifier
    source_id: Identifier
    coordinates: tuple[Scalar, Scalar, Scalar]
    translation_indices: tuple[int, int, int]


class DirectGeometry(Contract):
    basis: Literal["frozen_compiled_nodal_chords"] = "frozen_compiled_nodal_chords"
    nodes: Annotated[tuple[DirectGeometryNode, ...], Field(min_length=1, max_length=6000)]
    edges: Annotated[tuple[tuple[int, int], ...], Field(max_length=6000)]

    @model_validator(mode="after")
    def references(self) -> Self:
        if (len({n.analysis_id for n in self.nodes}) != len(self.nodes)
                or any(a == b or min(a, b) < 0 or max(a, b) >= len(self.nodes) for a, b in self.edges)):
            raise ValueError("DIRECT_GEOMETRY_INVALID")
        return self


class DirectMetadata(Contract):
    version: Literal["fea-direct-metadata/1"] = "fea-direct-metadata/1"
    source: FrozenDirectTask
    receipt_hash: Hash
    dependency_hash: Hash
    quality: DirectHistoryQuality
    dof_keys: Annotated[tuple[tuple[Identifier, Dof], ...], Field(min_length=1, max_length=6000)]
    sample_count: Annotated[int, Field(strict=True, ge=2, le=50001)]
    step_iterations: Annotated[tuple[Annotated[int, Field(strict=True, ge=1, le=100)], ...], Field(max_length=50000)]
    displacement_extrema: DirectExtrema
    internal_step_extrema: DirectDerivativeExtrema
    geometry: DirectGeometry | None = Field(default=None, exclude_if=lambda v: v is None)

    @model_validator(mode="after")
    def dimensions(self) -> Self:
        grid, n = self.source.definition.settings.grid, len(self.dof_keys)
        count = len(range(0, grid.steps + 1, grid.output_stride)) + int(grid.steps % grid.output_stride != 0)
        if (len(set(self.dof_keys)) != n or self.sample_count != count
                or len(self.step_iterations) != grid.steps or self.quality.committed_steps != grid.steps + 1
                or self.quality.maximum_dynamic_residual > self.source.definition.settings.newton.force_tolerance
                or any(v > self.source.definition.settings.newton.max_iterations for v in self.step_iterations)):
            raise ValueError("DIRECT_METADATA_INVALID")
        if self.geometry is not None:
            for node in self.geometry.nodes:
                if any(i < 0 or i >= n or self.dof_keys[i][1] != dof
                       for i, dof in zip(node.translation_indices, ("UX", "UY", "UZ"), strict=True)):
                    raise ValueError("DIRECT_GEOMETRY_DOF_INVALID")
        for extrema in (self.displacement_extrema, self.internal_step_extrema.velocities,
                        self.internal_step_extrema.relative_accelerations, self.internal_step_extrema.absolute_accelerations):
            if (any(len(getattr(extrema, key)) != n for key in type(extrema).model_fields)
                    or any(lo > hi for lo, hi in zip(extrema.minima, extrema.maxima, strict=True))):
                raise ValueError("DIRECT_METADATA_EXTREMA_INVALID")
            for steps, times in ((extrema.minimum_internal_steps, extrema.minimum_internal_times),
                                 (extrema.maximum_internal_steps, extrema.maximum_internal_times)):
                if any(step > grid.steps or time != step * grid.dt for step, time in zip(steps, times, strict=True)):
                    raise ValueError("DIRECT_METADATA_EXTREMA_TIME_INVALID")
        return self


class DirectSummary(Contract):
    source: FrozenDirectTask
    receipt_hash: Hash
    dependency_hash: Hash
    quality: DirectHistoryQuality
    index: DirectIndex
    sample_count: Annotated[int, Field(strict=True, ge=2, le=50001)]
    dof_count: Annotated[int, Field(strict=True, ge=1, le=6000)]

    @model_validator(mode="after")
    def bound_quality(self) -> Self:
        grid = self.source.definition.settings.grid
        count = len(range(0, grid.steps + 1, grid.output_stride)) + int(grid.steps % grid.output_stride != 0)
        if (self.sample_count != count or sum(b.sample_count for b in self.index.blocks) != count
                or self.quality.committed_steps != grid.steps + 1
                or self.quality.maximum_dynamic_residual > self.source.definition.settings.newton.force_tolerance):
            raise ValueError("DIRECT_SUMMARY_INVALID")
        return self


class DirectTaskOutput(Contract):
    version: Literal["fea-direct-output/1"] = "fea-direct-output/1"
    artifact: ArtifactRef
    task_hash: Hash
    receipt_hash: Hash
    dependency_hash: Hash
    quality: DirectHistoryQuality
    index: DirectIndex
    measurements: ProcessMeasurements

    @model_validator(mode="after")
    def completed(self) -> Self:
        if (self.measurements.error_code is not None or self.measurements.exit_code != 0
                or self.artifact.checksum != self.index.artifact_checksum
                or self.artifact.byte_length != self.index.artifact_bytes):
            raise ValueError("DIRECT_OUTPUT_INVALID")
        return self


class DirectStatus(Contract):
    job: AnalysisJob
    source: FrozenDirectTask
    output: DirectTaskOutput | None = None
    diagnostic: DirectJobDiagnostic | None = Field(default=None, exclude_if=lambda v: v is None)

    @model_validator(mode="after")
    def diagnostic_binding(self) -> Self:
        if self.diagnostic is not None:
            from fea_backend.domain.serialization import contract_hash
            report = self.diagnostic.report
            grid = self.source.definition.settings.grid
            if (self.job.kind != "direct_history" or self.job.state != "failed" or self.output is not None
                    or report.task_hash != contract_hash(self.source) or report.revision_id != self.source.revision_id
                    or report.compiled_hash != self.source.compiled_hash or report.runtime_source_hash != self.source.runtime_source_hash
                    or report.diagnostic.error_code != self.job.error_code
                    or report.diagnostic.failed_step > grid.steps
                    or report.diagnostic.failed_time != report.diagnostic.failed_step * grid.dt
                    or len(report.diagnostic.iterations) > self.source.definition.settings.newton.max_iterations):
                raise ValueError("DIRECT_STATUS_DIAGNOSTIC_INVALID")
        return self


DirectField = Literal["displacements", "velocities", "relative_accelerations", "absolute_accelerations", "support_actions", "constraint_actions"]
PeakField = Literal["displacements", "velocities", "relative_accelerations", "absolute_accelerations"]


class DirectChannelQuery(Contract):
    node_id: Identifier
    dof: Dof
    field: DirectField
    offset: Annotated[int, Field(strict=True, ge=0, le=50000)] = 0
    limit: Annotated[int, Field(strict=True, ge=1, le=128)] = 64


class DirectChannelRow(Contract):
    step: int
    time: Scalar
    value: Scalar


class DirectChannelPage(Contract):
    job_id: UUID
    artifact_checksum: Hash
    node_id: Identifier
    dof: Dof
    field: DirectField
    rows: Annotated[tuple[DirectChannelRow, ...], Field(max_length=128)]
    next_offset: int | None


class DirectPeakQuery(Contract):
    node_id: Identifier
    dof: Dof
    field: PeakField


class DirectPeak(Contract):
    job_id: UUID
    artifact_checksum: Hash
    query: DirectPeakQuery
    minimum: Scalar
    maximum: Scalar
    minimum_step: int
    maximum_step: int
    minimum_time: Scalar
    maximum_time: Scalar
    basis: Literal["all_committed_internal_steps"] = "all_committed_internal_steps"


class DirectHingeQuery(Contract):
    sample_index: Annotated[int, Field(strict=True, ge=0, le=50000)]
    offset: Annotated[int, Field(strict=True, ge=0, le=256)] = 0
    limit: Annotated[int, Field(strict=True, ge=1, le=100)] = 50


class DirectHingePage(Contract):
    job_id: UUID
    artifact_checksum: Hash
    sample_index: int
    step: int
    time: Scalar
    rows: Annotated[tuple[HingeObservation, ...], Field(max_length=100)]
    next_offset: int | None


class DirectMotionQuery(Contract):
    offset: Annotated[int, Field(strict=True, ge=0, le=50000)] = 0
    limit: Annotated[int, Field(strict=True, ge=1, le=8)] = 4


class DirectMotionFrame(Contract):
    sample_index: int
    step: int
    time: Scalar
    translations: Annotated[tuple[tuple[Scalar, Scalar, Scalar], ...], Field(max_length=6000)]


class DirectMotionPage(Contract):
    job_id: UUID
    artifact_checksum: Hash
    revision_id: UUID
    frames: Annotated[tuple[DirectMotionFrame, ...], Field(max_length=8)]
    next_offset: int | None
