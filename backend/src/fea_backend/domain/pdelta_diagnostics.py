"""Bounded failed-step scalars; no trial vectors or partially successful results."""

from typing import TYPE_CHECKING, Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, model_validator

from fea_backend.domain.advanced3d import IterationRecord
from fea_backend.domain.compilation import Hash
from fea_backend.domain.models import Contract, Identifier, Scalar

if TYPE_CHECKING:
    from fea_backend.domain.pdelta_task import FrozenPDeltaTask


class PDeltaStepDiagnostic(Contract):
    error_code: Literal['PDELTA_NONCONVERGENCE'] = 'PDELTA_NONCONVERGENCE'
    case_id: Identifier
    failed_step: Annotated[int, Field(strict=True, ge=1, le=100)]
    last_converged_step: Annotated[int, Field(strict=True, ge=0, le=99)]
    iterations: Annotated[tuple[IterationRecord, ...], Field(min_length=2, max_length=100)]
    state_policy: Literal['uncommitted_trial_discarded'] = 'uncommitted_trial_discarded'

    @model_validator(mode='after')
    def ordered(self) -> Self:
        if (self.last_converged_step != self.failed_step - 1
                or any(r.step != self.failed_step or r.iteration != i + 1
                       or not 0 < r.load_factor <= 1 or r.displacement_change < 0
                       or r.residual_relative < 0 or r.scaled_stiffness_condition < 1
                       for i, r in enumerate(self.iterations))):
            raise ValueError('PDELTA_FAILURE_TRACE_INVALID')
        return self


class PDeltaInstabilityDiagnostic(Contract):
    error_code: Literal['ADVANCED_INSTABILITY'] = 'ADVANCED_INSTABILITY'
    case_id: Identifier
    failed_step: Annotated[int, Field(strict=True, ge=1, le=100)]
    last_converged_step: Annotated[int, Field(strict=True, ge=0, le=99)]
    failed_iteration: Annotated[int, Field(strict=True, ge=1, le=100)]
    load_factor: Annotated[Scalar, Field(gt=0, le=1)]
    failure_phase: Literal['initial_force_assembly', 'reduced_solve', 'updated_assembly', 'final_stability_check']
    iterations: Annotated[tuple[IterationRecord, ...], Field(max_length=100)]
    state_policy: Literal['uncommitted_trial_discarded'] = 'uncommitted_trial_discarded'
    failed_matrix_metrics: Literal['unavailable'] = 'unavailable'

    @model_validator(mode='after')
    def ordered(self) -> Self:
        expected = self.failed_iteration if self.failure_phase == 'final_stability_check' else self.failed_iteration - 1
        if (self.last_converged_step != self.failed_step - 1 or len(self.iterations) != expected
                or any(r.step != self.failed_step or r.iteration != i + 1
                       or r.load_factor != self.load_factor or r.displacement_change < 0
                       or r.residual_relative < 0 or r.scaled_stiffness_condition < 1
                       for i, r in enumerate(self.iterations))):
            raise ValueError('PDELTA_INSTABILITY_TRACE_INVALID')
        return self


class PDeltaFailureReport(Contract):
    version: Literal['fea-pdelta-failure/1'] = 'fea-pdelta-failure/1'
    context_hash: Hash
    task_hash: Hash
    revision_id: UUID
    compiled_hash: Hash
    runtime_source_hash: Hash
    diagnostic: Annotated[PDeltaStepDiagnostic | PDeltaInstabilityDiagnostic, Field(discriminator='error_code')]

    def matches(self, source: 'FrozenPDeltaTask', code: str) -> bool:
        from fea_backend.domain.serialization import contract_hash
        d, s = self.diagnostic, source.settings
        binding = (self.task_hash == contract_hash(source) and self.revision_id == source.revision_id
                and self.compiled_hash == source.compiled_hash
                and self.runtime_source_hash == source.runtime_source_hash and d.error_code == code
                and d.case_id in s.case_ids and d.failed_step <= s.load_steps
                and d.last_converged_step == d.failed_step - 1
                and all(r.load_factor == d.failed_step / s.load_steps for r in d.iterations))
        if isinstance(d, PDeltaInstabilityDiagnostic):
            return (binding and d.failed_iteration <= s.max_iterations
                    and d.load_factor == d.failed_step / s.load_steps
                    and len(d.iterations) == d.failed_iteration - (d.failure_phase != 'final_stability_check'))
        return (binding and len(d.iterations) == s.max_iterations
                and (d.iterations[-1].displacement_change > s.displacement_tolerance
                     or d.iterations[-1].residual_relative > s.residual_tolerance))


class PDeltaJobDiagnostic(Contract):
    attempt_id: UUID
    report: PDeltaFailureReport
