"""Bounded uncommitted static-step residuals, with no trial response vectors."""

from typing import TYPE_CHECKING, Annotated, Literal, Self
from uuid import UUID
from pydantic import Field, model_validator
from fea_backend.domain.compilation import Hash
from fea_backend.domain.models import Contract, Identifier, Scalar
from fea_backend.domain.material_static import MaterialPathIteration

if TYPE_CHECKING:
    from fea_backend.domain.material_static_task import FrozenMaterialStaticTask


class MaterialStaticStepDiagnostic(Contract):
    error_code: Literal['NONLINEAR_LINE_SEARCH', 'NONLINEAR_SINGULAR_TANGENT', 'NONLINEAR_NONCONVERGENCE']
    case_id: Identifier
    phase: Literal['preload', 'path']
    target: Scalar
    failed_step: Annotated[int, Field(strict=True, ge=0, le=2099)]
    last_committed_step: Annotated[int, Field(strict=True, ge=-1, le=2098)]
    failed_iteration: Annotated[int, Field(strict=True, ge=0, le=99)]
    recorded_iterations: Annotated[int, Field(strict=True, ge=1, le=100)]
    iterations: Annotated[tuple[MaterialPathIteration, ...], Field(min_length=1, max_length=8)]
    hinge_count: Annotated[int, Field(strict=True, ge=0, le=256)]
    hinge_ids: Annotated[tuple[Identifier, ...], Field(max_length=16)]
    state_policy: Literal['uncommitted_trial_discarded'] = 'uncommitted_trial_discarded'

    @model_validator(mode='after')
    def ordered(self) -> Self:
        if (self.last_committed_step != self.failed_step-1
                or self.recorded_iterations != self.failed_iteration+1
                or len(self.iterations) != min(8, self.recorded_iterations)
                or len(self.hinge_ids) != min(16, self.hinge_count)
                or len(set(self.hinge_ids)) != len(self.hinge_ids)
                or any(r.step != self.failed_step or r.iteration != self.recorded_iterations-len(self.iterations)+i
                    or (r.iteration == 0) != (r.displacement_change is None)
                    or (i < len(self.iterations)-1 and r.accepted_fraction is None)
                    for i,r in enumerate(self.iterations))
                or (self.error_code == 'NONLINEAR_NONCONVERGENCE') != (self.iterations[-1].accepted_fraction is not None)):
            raise ValueError('MATERIAL_STATIC_FAILURE_TRACE_INVALID')
        return self


class MaterialStaticFailureReport(Contract):
    version: Literal['fea-material-static-failure/1'] = 'fea-material-static-failure/1'
    context_hash: Hash
    task_hash: Hash
    revision_id: UUID
    compiled_hash: Hash
    runtime_source_hash: Hash
    diagnostic: MaterialStaticStepDiagnostic

    def matches(self, source: 'FrozenMaterialStaticTask', code: str) -> bool:
        from fea_backend.domain.serialization import contract_hash
        d,s = self.diagnostic,source.definition.settings
        preload = s.preload_steps if s.preload_case_id else 0
        if not 0 <= d.failed_step < preload+len(s.targets): return False
        phase = 'preload' if d.failed_step < preload else 'path'
        target = (d.failed_step+1)/preload if phase == 'preload' else s.targets[d.failed_step-preload]
        case = s.preload_case_id if phase == 'preload' else s.case_id
        last = d.iterations[-1]
        return (self.task_hash == contract_hash(source) and self.revision_id == source.revision_id
            and self.compiled_hash == source.compiled_hash and self.runtime_source_hash == source.runtime_source_hash
            and d.error_code == code and d.case_id == case and d.phase == phase and d.target == target
            and d.failed_iteration < s.newton.max_iterations
            and d.hinge_count == len(s.constitutive.hinges)
            and d.hinge_ids == tuple(h.id for h in s.constitutive.hinges[:16])
            and all(r.accepted_fraction is None or r.accepted_fraction in {0.5**i for i in range(s.line_search_reductions)} for r in d.iterations)
            and (code != 'NONLINEAR_NONCONVERGENCE' or (d.recorded_iterations == s.newton.max_iterations
                and (last.residual > s.newton.force_tolerance or last.displacement_change is None
                    or last.displacement_change > s.newton.displacement_tolerance
                    or abs(last.control_error) > s.newton.displacement_tolerance*max(abs(d.target),1.0)))))


class MaterialStaticJobDiagnostic(Contract):
    attempt_id: UUID
    report: MaterialStaticFailureReport
