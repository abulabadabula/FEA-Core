"""Distinct EB initial-force tasks; a static plan supplies frozen model/load scope only."""

from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, model_validator

from fea_backend.domain.advanced3d import PDeltaSettings, PDeltaResult, ResponseChannel, IterationRecord
from fea_backend.domain.compilation import Hash
from fea_backend.domain.contracts import ArtifactRef
from fea_backend.domain.execution import ProcessMeasurements
from fea_backend.domain.jobs import AnalysisJob
from fea_backend.domain.pdelta_diagnostics import PDeltaJobDiagnostic
from fea_backend.domain.pdelta_index import PDeltaArtifactIndex
from fea_backend.domain.direct_history_task import DirectGeometry
from fea_backend.domain.pdelta_members import PDeltaMemberGeometry
from fea_backend.domain.models import Contract, Issue, Identifier, Dof


class PDeltaRequest(Contract):
    settings: PDeltaSettings
    wall_time_seconds: Annotated[float, Field(gt=0, le=120, allow_inf_nan=False)]
    memory_mib: Annotated[int, Field(strict=True, ge=32, le=2048)]


class FrozenPDeltaTask(PDeltaRequest):
    version: Literal["fea-pdelta-task/1"] = "fea-pdelta-task/1"
    source_plan_id: UUID
    source_plan_hash: Hash
    revision_id: UUID
    compiled_hash: Hash
    runtime_source_hash: Hash


class PDeltaReview(Contract):
    task: FrozenPDeltaTask | None
    review_hash: Hash | None
    issues: tuple[Issue, ...] = ()
    analysis: Literal["p_delta"] = "p_delta"
    scope: Literal["small_displacement_initial_force_eb"] = "small_displacement_initial_force_eb"


class PDeltaSubmission(Contract):
    task: FrozenPDeltaTask
    expected_review_hash: Hash


class PDeltaQuality(Contract):
    version: Literal["native-pdelta-quality/1"] = "native-pdelta-quality/1"
    status: Literal["passed"] = "passed"
    case_residuals: tuple[Annotated[float, Field(ge=0, allow_inf_nan=False)], ...]
    # Assembly/recovery consistency is distinct from an independent scientific benchmark.
    basis: Literal["reassembled_final_initial_force_equilibrium"] = "reassembled_final_initial_force_equilibrium"


class PDeltaReceipt(Contract):
    version: Literal["fea-pdelta-receipt/1"] = "fea-pdelta-receipt/1"
    compiled_hash: Hash
    runtime_source_hash: Hash
    settings: PDeltaSettings
    dof_keys: Annotated[tuple[tuple[Identifier, Dof], ...], Field(max_length=6000)]
    results: Annotated[tuple[PDeltaResult, ...], Field(min_length=1, max_length=32)]
    quality: PDeltaQuality

    @model_validator(mode="after")
    def matching_cases(self) -> Self:
        if (tuple(r.case_id for r in self.results) != self.settings.case_ids
                or any(r.settings != self.settings for r in self.results)
                or len(self.quality.case_residuals) != len(self.results)
                or any(r > self.settings.residual_tolerance for r in self.quality.case_residuals)
                or any(len(r.displacements) != len(self.dof_keys)
                       or len(r.support_reactions) != len(self.dof_keys)
                       or len(r.constraint_actions) != len(self.dof_keys)
                       or len(r.channels) != len(r.values) for r in self.results)):
            raise ValueError("PDELTA_RECEIPT_INVALID")
        return self


class PDeltaTaskOutput(Contract):
    version: Literal["fea-pdelta-output/1"] = "fea-pdelta-output/1"
    artifact: ArtifactRef
    task_hash: Hash
    receipt_hash: Hash
    measurements: ProcessMeasurements
    index: PDeltaArtifactIndex | None = Field(default=None, exclude_if=lambda v: v is None)
    geometry: DirectGeometry | None = Field(default=None, exclude_if=lambda v: v is None)
    members: Annotated[tuple[PDeltaMemberGeometry, ...], Field(max_length=2000)] = Field(default=(), exclude_if=lambda v: not v)

    @model_validator(mode="after")
    def completed(self) -> Self:
        if (self.measurements.error_code is not None or self.measurements.exit_code != 0
                or not 0 < self.artifact.byte_length <= 67108864
                or self.receipt_hash != self.artifact.checksum
                or (self.index is not None and (self.index.artifact_bytes != self.artifact.byte_length
                    or self.index.artifact_checksum != self.artifact.checksum))):
            raise ValueError("PDELTA_OUTPUT_INVALID")
        if self.geometry is not None:
            if (self.index is None or any(c.dofs is None for c in self.index.cases)
                    or any(i < 0 or any(i >= c.dofs for c in self.index.cases)
                           for n in self.geometry.nodes for i in n.translation_indices)):
                raise ValueError("PDELTA_GEOMETRY_INDEX_INVALID")
        if self.members and (self.geometry is None or self.index is None
                or len({m.analysis_id for m in self.members}) != len(self.members)
                or any(max(m.node_indices) >= len(self.geometry.nodes)
                       or any(m.response_start + 12 > c.responses for c in self.index.cases) for m in self.members)):
            raise ValueError("PDELTA_MEMBER_MAPPING_INVALID")
        return self


class PDeltaStatus(Contract):
    job: AnalysisJob
    source: FrozenPDeltaTask
    output: PDeltaTaskOutput | None = None
    diagnostic: PDeltaJobDiagnostic | None = Field(default=None, exclude_if=lambda v: v is None)

    @model_validator(mode="after")
    def diagnostic_binding(self) -> Self:
        if (self.output is not None and self.output.index is not None
                and tuple(c.case_id for c in self.output.index.cases) != self.source.settings.case_ids):
            raise ValueError("PDELTA_STATUS_INDEX_INVALID")
        if self.diagnostic is not None and (
            self.job.kind != "p_delta" or self.job.state != "failed" or self.output is not None
            or not self.diagnostic.report.matches(self.source, self.job.error_code)
        ):
            raise ValueError("PDELTA_STATUS_DIAGNOSTIC_INVALID")
        return self


class PDeltaQuery(Contract):
    case_id: Identifier
    offset: Annotated[int, Field(strict=True, ge=0, le=2000000)] = 0
    limit: Annotated[int, Field(strict=True, ge=1, le=200)] = 100


class PDeltaResponseRow(Contract):
    index: int
    channel: ResponseChannel
    value: Annotated[float, Field(allow_inf_nan=False)]


class PDeltaResponsePage(Contract):
    job_id: UUID
    artifact_checksum: Hash
    case_id: Identifier
    settings: PDeltaSettings
    rows: Annotated[tuple[PDeltaResponseRow, ...], Field(max_length=200)]
    next_offset: int | None


class PDeltaIterationPage(Contract):
    job_id: UUID
    artifact_checksum: Hash
    case_id: Identifier
    rows: Annotated[tuple[IterationRecord, ...], Field(max_length=200)]
    next_offset: int | None


class PDeltaDeformation(Contract):
    job_id: UUID
    artifact_checksum: Hash
    revision_id: UUID
    compiled_hash: Hash
    case_id: Identifier
    geometry: DirectGeometry
    translations: Annotated[tuple[tuple[float, float, float], ...], Field(min_length=1, max_length=6000)]

    @model_validator(mode="after")
    def dimensions(self) -> Self:
        import math
        if (len(self.translations) != len(self.geometry.nodes)
                or any(not math.isfinite(v) for xyz in self.translations for v in xyz)):
            raise ValueError("PDELTA_DEFORMATION_INVALID")
        return self


class PDeltaDeformationQuery(Contract):
    case_id: Identifier


class PDeltaMemberQuery(Contract):
    case_id: Identifier
    analysis_id: Identifier


class PDeltaMemberPage(Contract):
    job_id: UUID
    revision_id: UUID
    compiled_hash: Hash
    artifact_checksum: Hash
    case_id: Identifier
    member: PDeltaMemberGeometry
    rows: Annotated[tuple[PDeltaResponseRow, ...], Field(min_length=12, max_length=12)]

    @model_validator(mode="after")
    def end_actions(self) -> Self:
        from fea_backend.domain.pdelta_members import COMPONENTS
        if any(r.index != self.member.response_start + i or r.channel.entity_id != self.member.source_id
               or r.channel.analysis_entity_id != self.member.analysis_id
               or r.channel.field != "member_generalized_end_action" or r.channel.component != COMPONENTS[i]
               or r.channel.unit != ("N" if i % 6 < 3 else "N*m") for i, r in enumerate(self.rows)):
            raise ValueError("PDELTA_MEMBER_ROWS_INVALID")
        return self
