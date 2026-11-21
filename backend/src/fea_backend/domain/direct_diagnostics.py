"""Bounded scalar failure traces; never committed response or constitutive state."""

from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, model_validator

from fea_backend.domain.compilation import Hash
from fea_backend.domain.models import Contract, Scalar


class DirectIterationTrace(Contract):
    iteration: Annotated[int, Field(strict=True, ge=0, le=99)]
    residual: Annotated[Scalar, Field(ge=0)] | None
    displacement_change: Annotated[Scalar, Field(ge=0)] | None
    accepted_fraction: Annotated[Scalar, Field(gt=0, le=1)] | None = None


class DirectStepDiagnostic(Contract):
    error_code: Annotated[str, Field(pattern=r"^[A-Z][A-Z0-9_]{0,63}$")]
    failed_step: Annotated[int, Field(strict=True, ge=1, le=50000)]
    failed_time: Annotated[Scalar, Field(gt=0)]
    last_committed_step: Annotated[int, Field(strict=True, ge=0, le=49999)]
    iterations: Annotated[tuple[DirectIterationTrace, ...], Field(min_length=1, max_length=100)]
    state_policy: Literal["uncommitted_trial_discarded"] = "uncommitted_trial_discarded"

    @model_validator(mode="after")
    def ordering(self) -> Self:
        if (self.last_committed_step != self.failed_step - 1
                or any(row.iteration != i for i, row in enumerate(self.iterations))
                or any(row.accepted_fraction is not None and row.accepted_fraction not in {
                    0.5 ** k for k in range(20)} for row in self.iterations)):
            raise ValueError("DIRECT_FAILURE_TRACE_INVALID")
        return self


class DirectFailureReport(Contract):
    version: Literal["fea-direct-failure/1"] = "fea-direct-failure/1"
    context_hash: Hash
    task_hash: Hash
    revision_id: UUID
    compiled_hash: Hash
    runtime_source_hash: Hash
    diagnostic: DirectStepDiagnostic


class DirectJobDiagnostic(Contract):
    attempt_id: UUID
    report: DirectFailureReport
