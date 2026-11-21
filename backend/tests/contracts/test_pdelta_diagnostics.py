from uuid import uuid4

import pytest
from pydantic import ValidationError

from fea_backend.domain.pdelta_diagnostics import PDeltaFailureReport, PDeltaStepDiagnostic, PDeltaInstabilityDiagnostic
from fea_backend.domain.pdelta_task import FrozenPDeltaTask
from fea_backend.domain.serialization import contract_hash


def sample():
    task = FrozenPDeltaTask(source_plan_id=uuid4(), source_plan_hash='sha256:' + 'a' * 64,
        revision_id=uuid4(), compiled_hash='sha256:' + 'b' * 64, runtime_source_hash='sha256:' + 'c' * 64,
        wall_time_seconds=30, memory_mib=256, settings=dict(case_ids=['case:1'], load_steps=4, max_iterations=2))
    diagnostic = PDeltaStepDiagnostic(case_id='case:1', failed_step=2, last_converged_step=1,
        iterations=tuple(dict(step=2, iteration=i, load_factor=0.5,
            displacement_change=0.1, residual_relative=0.01, scaled_stiffness_condition=2.0) for i in (1, 2)))
    report = PDeltaFailureReport(context_hash='sha256:' + 'd' * 64, task_hash=contract_hash(task),
        revision_id=task.revision_id, compiled_hash=task.compiled_hash,
        runtime_source_hash=task.runtime_source_hash, diagnostic=diagnostic)
    return task, report


def test_bounded_scalar_report_round_trip_and_frozen_task_binding():
    task, report = sample()
    assert report.matches(task, 'PDELTA_NONCONVERGENCE')
    assert PDeltaFailureReport.model_validate_json(report.model_dump_json()) == report
    assert len(report.model_dump_json().encode()) < 65536
    for field, value in [('task_hash', 'sha256:' + 'e' * 64), ('revision_id', uuid4()),
                         ('compiled_hash', 'sha256:' + 'e' * 64), ('runtime_source_hash', 'sha256:' + 'e' * 64)]:
        assert not report.model_copy(update={field: value}).matches(task, 'PDELTA_NONCONVERGENCE')
    assert not report.matches(task, 'CANCELLED')
    for change in [dict(case_id='case:2'), dict(failed_step=5),
                   dict(iterations=report.diagnostic.iterations[:1])]:
        assert not report.model_copy(update={'diagnostic': report.diagnostic.model_copy(update=change)}).matches(task, 'PDELTA_NONCONVERGENCE')
    changed = task.model_copy(update={'settings': task.settings.model_copy(update={'load_steps': 8})})
    assert not report.model_copy(update={'task_hash': contract_hash(changed)}).matches(changed, 'PDELTA_NONCONVERGENCE')


@pytest.mark.parametrize('change', ['gap', 'mixed_step', 'negative', 'nonfinite', 'vectors', 'overflow', 'last_step'])
def test_failure_trace_rejects_invalid_order_values_and_trial_vectors(change):
    _, report = sample()
    data = report.diagnostic.model_dump(mode='json')
    if change == 'gap': data['iterations'][1]['iteration'] = 3
    if change == 'mixed_step': data['iterations'][1]['step'] = 1
    if change == 'negative': data['iterations'][0]['residual_relative'] = -1.0
    if change == 'nonfinite': data['iterations'][0]['displacement_change'] = float('nan')
    if change == 'vectors': data['displacements'] = [1.0]
    if change == 'overflow': data['iterations'] *= 51
    if change == 'last_step': data['last_converged_step'] = 0
    with pytest.raises(ValidationError): PDeltaStepDiagnostic.model_validate(data)


@pytest.mark.parametrize('phase', ['initial_force_assembly', 'reduced_solve', 'updated_assembly', 'final_stability_check'])
def test_instability_report_binds_completed_rows_and_failure_phase(phase):
    task, original = sample()
    rows = original.diagnostic.iterations[:1] if phase == 'final_stability_check' else ()
    diagnostic = PDeltaInstabilityDiagnostic(case_id='case:1', failed_step=2,
        last_converged_step=1, failed_iteration=1, load_factor=0.5,
        failure_phase=phase, iterations=rows)
    report = original.model_copy(update={'diagnostic': diagnostic})
    assert report.matches(task, 'ADVANCED_INSTABILITY')
    assert PDeltaFailureReport.model_validate_json(report.model_dump_json()) == report
    assert not report.matches(task, 'PDELTA_NONCONVERGENCE')
    for change in [dict(case_id='case:2'), dict(load_factor=0.25), dict(failed_iteration=3)]:
        assert not report.model_copy(update={'diagnostic': diagnostic.model_copy(update=change)}).matches(task, 'ADVANCED_INSTABILITY')


@pytest.mark.parametrize('change', ['phase', 'count', 'factor', 'order', 'last_step', 'negative', 'nonfinite', 'vectors', 'overflow'])
def test_instability_trace_rejects_incomplete_or_invented_metrics(change):
    _, original = sample()
    data = dict(error_code='ADVANCED_INSTABILITY', case_id='case:1', failed_step=2,
        last_converged_step=1, failed_iteration=2, load_factor=0.5,
        failure_phase='reduced_solve', iterations=[original.diagnostic.iterations[0].model_dump()])
    if change == 'phase': data['failure_phase'] = 'invented'
    if change == 'count': data['failed_iteration'] = 1
    if change == 'factor': data['load_factor'] = 0.25
    if change == 'order': data['iterations'][0]['iteration'] = 2
    if change == 'last_step': data['last_converged_step'] = 0
    if change == 'negative': data['iterations'][0]['residual_relative'] = -1
    if change == 'nonfinite': data['iterations'][0]['scaled_stiffness_condition'] = float('inf')
    if change == 'vectors': data['displacements'] = [1.0]
    if change == 'overflow': data['iterations'] *= 101
    with pytest.raises(ValidationError): PDeltaInstabilityDiagnostic.model_validate(data)
