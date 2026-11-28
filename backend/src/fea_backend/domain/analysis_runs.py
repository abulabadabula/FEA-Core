"""One immutable revision and at most five independently admitted tasks."""

from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, model_validator

from fea_backend.domain.compilation import Hash
from fea_backend.domain.jobs import AnalysisJob
from fea_backend.domain.models import Contract

LOGIN_CLEANUP_PENDING = "RUN_LOGIN_CLEANUP_PENDING"
LOGIN_CLEANED = "RUN_LOGIN_CLEANED"


class CleanedAnalysisRun(Contract):
    run_id: UUID
    project_id: UUID
    model_id: UUID
    job_ids: tuple[UUID, ...]


class RunEntry(Contract):
    plan_id: UUID
    expected_plan_hash: Hash
    idempotency_key: UUID


class RunRequest(Contract):
    run_id: UUID
    revision_id: UUID
    entries: Annotated[tuple[RunEntry, ...], Field(min_length=1, max_length=5)]

    @model_validator(mode="after")
    def unique_tasks(self) -> Self:
        if len({e.plan_id for e in self.entries}) != len(self.entries) or len(
            {e.idempotency_key for e in self.entries}
        ) != len(self.entries):
            raise ValueError("Run plans and request keys must be unique")
        return self


class RunStatus(Contract):
    request: RunRequest
    jobs: tuple[AnalysisJob | None, ...]
    state: Literal["running", "paused", "completed"]
    error_code: str | None = None
