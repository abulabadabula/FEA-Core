"""Portable durable-queue contracts; no scheduler clock or database dependencies."""

from typing import Annotated, Any, Literal, Self
from uuid import UUID

from pydantic import AwareDatetime, Field, model_validator

from fea_backend.domain.compilation import Hash
from fea_backend.domain.contracts import AnalysisPlan
from fea_backend.domain.models import Contract
from fea_backend.domain.security import AuthenticatedIdentity

JobState = Literal[
    "queued", "running", "retry_wait", "cancel_requested", "cancelled", "failed", "succeeded"
]
Phase = Literal[
    "loading", "validating", "meshing", "assembling", "solving", "postprocessing", "publishing"
]
ErrorCode = Annotated[str, Field(pattern=r"^[A-Z][A-Z0-9_]{0,63}$")]
TERMINAL = frozenset({"cancelled", "failed", "succeeded"})
RETRYABLE = frozenset({"WORKER_LOST", "NETWORK_FAILURE", "STORAGE_UNAVAILABLE"})


class JobOptions(Contract):
    resource_class: Literal["interactive", "batch"] = "interactive"
    max_attempts: Annotated[int, Field(strict=True, ge=1, le=3)] = 3


class QueuePolicy(Contract):
    """Server/operator policy, never accepted from a submission payload."""

    lease_seconds: Annotated[int, Field(strict=True, ge=1, le=300)] = 60
    tenant_concurrency: Annotated[int, Field(strict=True, ge=1, le=128)] = 2
    project_concurrency: Annotated[int, Field(strict=True, ge=1, le=128)] = 1
    tenant_memory_mib: Annotated[int, Field(strict=True, ge=1, le=1048576)] = 4096
    project_memory_mib: Annotated[int, Field(strict=True, ge=1, le=1048576)] = 2048
    tenant_budget_ms: Annotated[int, Field(strict=True, ge=1, le=31536000000)] = 86400000
    project_budget_ms: Annotated[int, Field(strict=True, ge=1, le=31536000000)] = 43200000
    tenant_open_limit: Annotated[int, Field(strict=True, ge=1, le=100000)] = 1000
    project_open_limit: Annotated[int, Field(strict=True, ge=1, le=100000)] = 200
    aging_seconds: Annotated[int, Field(strict=True, ge=1, le=3600)] = 60


class AnalysisJob(Contract):
    kind: Literal["analysis", "result_export", "response_spectrum", "spectrum_export", "modal_history", "p_delta", "unilateral_axial", "material_static", "direct_history"] = "analysis"
    job_id: UUID
    tenant_id: UUID
    project_id: UUID
    created_by: UUID
    revision_id: UUID
    plan_id: UUID
    plan_hash: Hash
    state: JobState
    phase: Phase | None
    progress: None = None
    resource_class: Literal["interactive", "batch"]
    max_attempts: int
    attempt_count: int
    fencing_token: int
    active_attempt_id: UUID | None
    event_sequence: int
    reserved_ms: int
    spent_ms: int
    created_at: AwareDatetime
    available_at: AwareDatetime
    finished_at: AwareDatetime | None
    error_code: ErrorCode | None

    @model_validator(mode="after")
    def consistent_lifecycle(self) -> Self:
        if (
            not 1 <= self.max_attempts <= 3
            or not 0 <= self.attempt_count <= self.max_attempts
            or self.fencing_token != self.attempt_count
            or self.event_sequence < 1
            or self.reserved_ms < 0
            or self.spent_ms < 0
            or (self.state in {"running", "cancel_requested"})
            != (self.active_attempt_id is not None)
            or (self.state in TERMINAL) != (self.finished_at is not None)
            or self.state in TERMINAL
            and self.reserved_ms != 0
        ):
            raise ValueError("Inconsistent durable job lifecycle or counters")
        return self


class JobEvent(Contract):
    job_id: UUID
    sequence: int
    attempt_id: UUID | None
    state: JobState
    phase: Phase | None
    code: ErrorCode
    created_at: AwareDatetime


class LeaseToken(Contract):
    tenant_id: UUID
    project_id: UUID
    job_id: UUID
    attempt_id: UUID
    worker_id: UUID
    fencing_token: Annotated[int, Field(strict=True, ge=1)]


class JobLease(Contract):
    token: LeaseToken
    job: AnalysisJob
    plan: AnalysisPlan
    lease_expires_at: AwareDatetime
    deadline_at: AwareDatetime
    task_payload: dict[str, Any] | None = None
    dependency_payload: dict[str, Any] | None = None

    @model_validator(mode="after")
    def consistent_ownership(self) -> Self:
        job, token = self.job, self.token
        if (
            (job.job_id, job.tenant_id, job.project_id, job.active_attempt_id, job.fencing_token)
            != (
                token.job_id,
                token.tenant_id,
                token.project_id,
                token.attempt_id,
                token.fencing_token,
            )
            or job.state not in {"running", "cancel_requested"}
            or (job.plan_id, job.plan_hash, job.revision_id)
            != (self.plan.plan_id, self.plan.plan_hash, self.plan.revision_id)
            or self.lease_expires_at > self.deadline_at
        ):
            raise ValueError("Lease ownership differs from its frozen job/plan")
        return self


class ExecutionAuthorization(Contract):
    """Internal captured identity, not returned by job queries or serialized into events."""

    identity: AuthenticatedIdentity
    project_id: UUID
    revision_id: UUID
    revision_hash: Hash
    source_result_id: UUID | None = None


class BudgetSnapshot(Contract):
    tenant_id: UUID
    project_id: UUID | None
    budget_ms: int
    reserved_ms: int
    spent_ms: int
    active_count: int
    open_count: int
    active_memory_mib: int
    concurrency_limit: int
    memory_limit_mib: int
    open_limit: int
