"""Durable canonical axial-only analysis and bounded source/state result contracts."""

from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, model_validator

from fea_backend.domain.axial_diagnostics import AxialJobDiagnostic
from fea_backend.domain.compilation import Hash
from fea_backend.domain.contracts import ArtifactRef
from fea_backend.domain.execution import ProcessMeasurements
from fea_backend.domain.jobs import AnalysisJob
from fea_backend.domain.models import Contract, Dof, Identifier, Issue, Scalar
from fea_backend.domain.unilateral import CanonicalAxialSettings
from fea_backend.domain.unilateral_results import AxialMemberState


class AxialRequest(Contract):
    settings: CanonicalAxialSettings
    wall_time_seconds: Annotated[float, Field(gt=0, le=120, allow_inf_nan=False)]
    memory_mib: Annotated[int, Field(strict=True, ge=32, le=2048)]


class FrozenAxialTask(AxialRequest):
    version: Literal["fea-axial-task/1"] = "fea-axial-task/1"
    source_plan_id: UUID
    source_plan_hash: Hash
    revision_id: UUID
    compiled_hash: Hash
    runtime_source_hash: Hash


class AxialReview(Contract):
    task: FrozenAxialTask | None
    review_hash: Hash | None
    issues: tuple[Issue, ...] = ()
    analysis: Literal["unilateral_axial"] = "unilateral_axial"


class AxialSubmission(Contract):
    task: FrozenAxialTask
    expected_review_hash: Hash


class AxialTaskOutput(Contract):
    version: Literal["fea-axial-output/1"] = "fea-axial-output/1"
    artifact: ArtifactRef
    task_hash: Hash
    receipt_hash: Hash
    dependency_hash: Hash
    axial_input_hash: Hash
    measurements: ProcessMeasurements

    @model_validator(mode="after")
    def completed(self) -> Self:
        if (self.measurements.error_code is not None or self.measurements.exit_code != 0
                or not 0 < self.artifact.byte_length <= 67108864
                or self.receipt_hash != self.artifact.checksum):
            raise ValueError("UNILATERAL_OUTPUT_INVALID")
        return self


class AxialStatus(Contract):
    job: AnalysisJob
    source: FrozenAxialTask
    output: AxialTaskOutput | None = None
    diagnostic: AxialJobDiagnostic | None = None


class AxialQuery(Contract):
    case_id: Identifier
    offset: Annotated[int, Field(strict=True, ge=0, le=1200)] = 0
    limit: Annotated[int, Field(strict=True, ge=1, le=100)] = 50


class AxialStatePage(Contract):
    job_id: UUID
    artifact_checksum: Hash
    case_id: Identifier
    rows: Annotated[tuple[AxialMemberState, ...], Field(max_length=100)]
    next_offset: int | None


class AxialDofRow(Contract):
    index: int
    node_id: Identifier
    dof: Dof
    displacement: Scalar
    support_action: Scalar


class AxialDofPage(Contract):
    job_id: UUID
    artifact_checksum: Hash
    case_id: Identifier
    rows: Annotated[tuple[AxialDofRow, ...], Field(max_length=100)]
    next_offset: int | None


class AxialTransitionRow(Contract):
    iteration: Annotated[int, Field(ge=0, le=99)]
    residual_n: Annotated[Scalar, Field(ge=0)]
    trial_active: Annotated[tuple[Identifier, ...], Field(max_length=1000)]
    active: Annotated[tuple[Identifier, ...], Field(max_length=1000)]


class AxialTransitionPage(Contract):
    job_id: UUID
    artifact_checksum: Hash
    case_id: Identifier
    rows: Annotated[tuple[AxialTransitionRow, ...], Field(max_length=100)]
    next_offset: int | None
