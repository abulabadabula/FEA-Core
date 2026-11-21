from uuid import uuid4
import pytest
from pydantic import ValidationError
from fea_backend.domain.axial_diagnostics import AxialFailureDiagnostic, AxialFailureReport
from fea_backend.domain.unilateral_task import FrozenAxialTask
from fea_backend.domain.serialization import contract_hash
from tests.numerical.native3d.test_unilateral_qualification import canonical, cascade
from fea_backend.solvers.native.advanced3d.unilateral import solve_unilateral, AxialNumericalError


def sample():
    _, settings = canonical()
    task = FrozenAxialTask(source_plan_id=uuid4(), source_plan_hash='sha256:'+'a'*64,
        revision_id=uuid4(), compiled_hash='sha256:'+'b'*64, runtime_source_hash='sha256:'+'c'*64,
        settings=settings, wall_time_seconds=30, memory_mib=256)
    d = AxialFailureDiagnostic(error_code='UNILATERAL_MECHANISM', case_id='case:1',
        failed_iteration=1, completed_iterations=1, member_count=1, active_member_count=0,
        inactive_member_ids=['e0'], history=[dict(iteration=0, residual_n=10.0,
            trial_active_count=1, active_count=0, changed_member_count=1, changed_member_ids=['e0'])])
    return task, AxialFailureReport(context_hash='sha256:'+'d'*64, task_hash=contract_hash(task),
        revision_id=task.revision_id, compiled_hash=task.compiled_hash, runtime_source_hash=task.runtime_source_hash, diagnostic=d)


def test_failure_report_round_trip_source_case_budget_and_member_binding():
    task, report = sample()
    assert report.matches(task, 'UNILATERAL_MECHANISM')
    assert AxialFailureReport.model_validate_json(report.model_dump_json()) == report
    for field,value in [('task_hash','sha256:'+'e'*64), ('revision_id',uuid4()), ('compiled_hash','sha256:'+'e'*64), ('runtime_source_hash','sha256:'+'e'*64)]:
        assert not report.model_copy(update={field:value}).matches(task, 'UNILATERAL_MECHANISM')
    for change in [dict(case_id='unknown'), dict(inactive_member_ids=('unknown',)), dict(failed_iteration=40)]:
        assert not report.model_copy(update={'diagnostic':report.diagnostic.model_copy(update=change)}).matches(task,'UNILATERAL_MECHANISM')
    assert not report.matches(task,'CANCELLED')


@pytest.mark.parametrize('fault', ['order','count','nonfinite','negative','duplicate','vector','overflow','initial_count'])
def test_failure_summary_refuses_inconsistent_counts_rows_and_trial_vectors(fault):
    _, report = sample(); d = report.diagnostic.model_dump(mode='json')
    if fault == 'order': d['history'][0]['iteration'] = 1
    if fault == 'count': d['active_member_count'] = 1
    if fault == 'nonfinite': d['history'][0]['residual_n'] = float('inf')
    if fault == 'negative': d['history'][0]['residual_n'] = -1.0
    if fault == 'duplicate': d['inactive_member_ids'] *= 2
    if fault == 'vector': d['displacements'] = [1.0]
    if fault == 'overflow': d['history'] *= 9
    if fault == 'initial_count': d['history'][0]['trial_active_count'] = 0
    with pytest.raises(ValidationError): AxialFailureDiagnostic.model_validate(d)


def test_actual_iteration_exhaustion_captures_only_completed_bounded_summary():
    with pytest.raises(AxialNumericalError) as error: solve_unilateral(cascade(2))
    d = error.value.diagnostic
    assert d.error_code == 'UNILATERAL_NONCONVERGENCE' and d.failed_iteration == 1
    assert d.completed_iterations == 2 and d.inactive_member_ids == ('tx','td')
    assert [r.changed_member_ids for r in d.history] == [('td',),('tx',)]


def test_maximum_member_ids_and_history_tail_fit_database_byte_budget():
    ids = tuple('m'+str(i)+'x'*120 for i in range(16))
    d = AxialFailureDiagnostic(error_code='UNILATERAL_NONCONVERGENCE', case_id='case:1',
        failed_iteration=99, completed_iterations=100, member_count=1000, active_member_count=500,
        inactive_member_ids=ids, history=[dict(iteration=i, residual_n=1.0, trial_active_count=500,
            active_count=500, changed_member_count=1000, changed_member_ids=ids) for i in range(92,100)])
    # PostgreSQL jsonb::text includes spacing; use expanded JSON as an upper bound.
    import json
    assert len(json.dumps(d.model_dump(mode='json'),indent=2).encode()) < 60000


def test_production_context_refuses_changed_compiled_settings_or_runtime_binding():
    from fea_backend.domain.advanced_tasks import AdvancedTaskContext
    from tests.numerical.native3d.test_advanced3d import model
    document, settings = canonical()
    compiled = model(document)
    source, _ = sample()
    source = source.model_copy(update={'revision_id':compiled.revision_id, 'compiled_hash':compiled.compiled_hash})
    context = AdvancedTaskContext(runtime_source_hash=source.runtime_source_hash,
        task=dict(kind='unilateral_canonical', model=compiled, settings=settings, production_source=source),
        limits=dict(wall_seconds=30.0, cpu_seconds=30.0, memory_mib=256))
    for fault in ['compiled', 'settings', 'runtime']:
        data = context.model_dump(mode='json')
        if fault == 'compiled': data['task']['production_source']['compiled_hash'] = 'sha256:'+'e'*64
        if fault == 'settings': data['task']['settings']['id'] = 'changed'
        if fault == 'runtime': data['runtime_source_hash'] = 'sha256:'+'e'*64
        with pytest.raises(ValidationError): AdvancedTaskContext.model_validate(data)
