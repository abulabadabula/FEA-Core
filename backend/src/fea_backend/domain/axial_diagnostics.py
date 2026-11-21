"""Bounded failed active-set summaries; no trial response vectors or success output."""

from typing import Annotated, Literal, Self, TYPE_CHECKING
from uuid import UUID
from pydantic import Field, model_validator
from fea_backend.domain.models import Contract, Identifier, Scalar
from fea_backend.domain.compilation import Hash

if TYPE_CHECKING:
    from fea_backend.domain.unilateral_task import FrozenAxialTask

Count = Annotated[int, Field(strict=True, ge=0, le=1000)]
Excerpt = Annotated[tuple[Identifier, ...], Field(max_length=16)]


class AxialFailureIteration(Contract):
    iteration: Annotated[int, Field(strict=True, ge=0, le=99)]
    residual_n: Annotated[Scalar, Field(ge=0)]
    trial_active_count: Count
    active_count: Count
    changed_member_count: Count
    changed_member_ids: Excerpt


class AxialFailureDiagnostic(Contract):
    error_code: Literal['UNILATERAL_MECHANISM', 'UNILATERAL_STATE_CYCLE', 'UNILATERAL_NONCONVERGENCE']
    case_id: Identifier
    failed_iteration: Annotated[int, Field(strict=True, ge=0, le=99)]
    completed_iterations: Annotated[int, Field(strict=True, ge=0, le=100)]
    member_count: Annotated[int, Field(strict=True, ge=1, le=1000)]
    active_member_count: Count
    inactive_member_ids: Excerpt
    history: Annotated[tuple[AxialFailureIteration, ...], Field(max_length=8)]
    state_policy: Literal['uncommitted_trial_discarded'] = 'uncommitted_trial_discarded'

    @model_validator(mode='after')
    def ordered(self) -> Self:
        completed = self.failed_iteration + (self.error_code == 'UNILATERAL_NONCONVERGENCE')
        if (self.completed_iterations != completed or self.active_member_count > self.member_count
                or (completed == 0 and self.active_member_count != self.member_count)
                or (self.error_code == 'UNILATERAL_STATE_CYCLE' and completed == 0)
                or len(self.inactive_member_ids) != min(16, self.member_count - self.active_member_count)
                or len(set(self.inactive_member_ids)) != len(self.inactive_member_ids)
                or len(self.history) != min(8, completed)
                or any(r.iteration != completed-len(self.history)+i
                    or max(r.trial_active_count, r.active_count, r.changed_member_count) > self.member_count
                    or abs(r.active_count-r.trial_active_count) > r.changed_member_count
                    or (r.changed_member_count-abs(r.active_count-r.trial_active_count)) % 2 != 0
                    or (r.iteration == 0 and r.trial_active_count != self.member_count)
                    or (i > 0 and r.trial_active_count != self.history[i-1].active_count)
                    or len(r.changed_member_ids) != min(16, r.changed_member_count)
                    or len(set(r.changed_member_ids)) != len(r.changed_member_ids)
                    for i,r in enumerate(self.history))
                or (self.history and self.history[-1].active_count != self.active_member_count)):
            raise ValueError('UNILATERAL_FAILURE_TRACE_INVALID')
        return self


class AxialFailureReport(Contract):
    version: Literal['fea-axial-failure/1'] = 'fea-axial-failure/1'
    context_hash: Hash
    task_hash: Hash
    revision_id: UUID
    compiled_hash: Hash
    runtime_source_hash: Hash
    diagnostic: AxialFailureDiagnostic

    def matches(self, source: 'FrozenAxialTask', code: str) -> bool:
        from fea_backend.domain.serialization import contract_hash
        d,s = self.diagnostic,source.settings
        members = {a.element_id for a in s.assignments}
        unilateral = {a.element_id for a in s.assignments if a.behavior != 'bilateral'}
        return (self.task_hash == contract_hash(source) and self.revision_id == source.revision_id
            and self.compiled_hash == source.compiled_hash and self.runtime_source_hash == source.runtime_source_hash
            and d.error_code == code and d.case_id in s.case_ids and d.member_count == len(members)
            and d.failed_iteration < s.max_iterations and d.completed_iterations <= s.max_iterations
            and (code != 'UNILATERAL_NONCONVERGENCE' or d.completed_iterations == s.max_iterations)
            and set(d.inactive_member_ids) <= unilateral
            and all(set(r.changed_member_ids) <= unilateral for r in d.history))


class AxialJobDiagnostic(Contract):
    attempt_id: UUID
    report: AxialFailureReport
