import json
from uuid import uuid4
import pytest
from pydantic import ValidationError

from fea_backend.domain.material_static_diagnostics import MaterialStaticFailureReport, MaterialStaticStepDiagnostic
from fea_backend.domain.material_static import HingePathDefinition
from fea_backend.domain.material_static_task import FrozenMaterialStaticTask
from fea_backend.domain.serialization import contract_hash
from fea_backend.errors import MaterialStaticNumericalError
from fea_backend.solvers.native.advanced3d.material_static_api import run_material_static
from fea_backend.solvers.native.connected3d.verification import POLICY
from fea_backend.solvers.native.frame3d.verification import compiled
from tests.numerical.native3d.test_hinge_qualification import document,settings,hinge


def definition(request):
    return HingePathDefinition(material_policy='fixed_geometry_bilinear_hinges',settings=request,
        hinge_sources=[dict(hinge_id=h.id,stiffness_basis='Explicit test k',yield_basis='Explicit test My',hardening_basis='Explicit test b') for h in request.constitutive.hinges])


def sample():
    request=settings(newton=dict(max_iterations=2))
    task=FrozenMaterialStaticTask(source_plan_id=uuid4(),source_plan_hash='sha256:'+'a'*64,
        revision_id=uuid4(),compiled_hash='sha256:'+'b'*64,runtime_source_hash='sha256:'+'c'*64,
        definition=definition(request),wall_time_seconds=30.0,memory_mib=256)
    d=MaterialStaticStepDiagnostic(error_code='NONLINEAR_NONCONVERGENCE',case_id='case:1',phase='path',target=100.0,
        failed_step=0,last_committed_step=-1,failed_iteration=1,recorded_iterations=2,hinge_count=1,hinge_ids=['hinge:RZ'],
        iterations=[dict(step=0,iteration=i,residual=1.0,control_error=0.0,displacement_change=None if i==0 else 1.0,accepted_fraction=1.0) for i in range(2)])
    return task,MaterialStaticFailureReport(context_hash='sha256:'+'d'*64,task_hash=contract_hash(task),
        revision_id=task.revision_id,compiled_hash=task.compiled_hash,runtime_source_hash=task.runtime_source_hash,diagnostic=d)


def test_report_round_trip_and_exact_frozen_schedule_source_and_budget_binding():
    task,report=sample()
    assert report.matches(task,'NONLINEAR_NONCONVERGENCE')
    assert MaterialStaticFailureReport.model_validate_json(report.model_dump_json())==report
    for field,value in [('task_hash','sha256:'+'e'*64),('revision_id',uuid4()),('compiled_hash','sha256:'+'e'*64),('runtime_source_hash','sha256:'+'e'*64)]:
        assert not report.model_copy(update={field:value}).matches(task,'NONLINEAR_NONCONVERGENCE')
    for change in [dict(case_id='other'),dict(phase='preload'),dict(target=400.0),dict(hinge_ids=('other',)),dict(failed_iteration=2)]:
        assert not report.model_copy(update={'diagnostic':report.diagnostic.model_copy(update=change)}).matches(task,'NONLINEAR_NONCONVERGENCE')
    assert not report.matches(task,'CANCELLED')
    for change in [dict(accepted_fraction=0.3),dict(residual=0.0,control_error=0.0,displacement_change=0.0)]:
        rows=(*report.diagnostic.iterations[:-1],report.diagnostic.iterations[-1].model_copy(update=change))
        assert not report.model_copy(update={'diagnostic':report.diagnostic.model_copy(update={'iterations':rows})}).matches(task,'NONLINEAR_NONCONVERGENCE')


@pytest.mark.parametrize('fault',['step','order','count','committed','negative','nonfinite','fraction','missing_fraction','initial_change','ids','vectors','overflow'])
def test_report_refuses_invalid_scalar_rows_counts_and_trial_vectors(fault):
    _,report=sample();d=report.diagnostic.model_dump(mode='json')
    if fault=='step':d['iterations'][0]['step']=1
    if fault=='order':d['iterations'][1]['iteration']=3
    if fault=='count':d['recorded_iterations']=1
    if fault=='committed':d['last_committed_step']=0
    if fault=='negative':d['iterations'][0]['residual']=-1
    if fault=='nonfinite':d['iterations'][0]['control_error']=float('nan')
    if fault=='fraction':d['iterations'][-1]['accepted_fraction']=2.0
    if fault=='missing_fraction':d['iterations'][-1]['accepted_fraction']=None
    if fault=='initial_change':d['iterations'][0]['displacement_change']=0.0
    if fault=='ids':d['hinge_ids']*=2
    if fault=='vectors':d['trial_displacements']=[1.0]
    if fault=='overflow':d['iterations']*=5
    with pytest.raises(ValidationError):MaterialStaticStepDiagnostic.model_validate(d)


def test_real_failure_after_committed_zero_step_and_preload_failure_schedule():
    request=settings(control='displacement',control_node='node:j',control_dof='UY',targets=[0.0,0.01],
        line_search_reductions=1,constitutive=dict(hinges=[hinge('RY'),hinge('RZ')]))
    with pytest.raises(MaterialStaticNumericalError) as error:run_material_static(compiled(document(ratio=10.0),POLICY),request)
    d=error.value.diagnostic
    assert d.error_code=='NONLINEAR_LINE_SEARCH' and d.failed_step==1 and d.last_committed_step==0
    assert d.phase=='path' and d.case_id=='case:1' and d.target==0.01
    assert d.failed_iteration==0 and d.iterations[-1].accepted_fraction is None
    with pytest.raises(MaterialStaticNumericalError) as error:
        run_material_static(compiled(document(preload=True),POLICY),settings(preload_case_id='case:gravity',preload_steps=2,newton=dict(max_iterations=2)))
    d=error.value.diagnostic
    assert d.phase=='preload' and d.case_id=='case:gravity' and d.target==0.5
    assert d.failed_step==0 and d.last_committed_step==-1
    task,report=sample()
    task=task.model_copy(update={'definition':definition(settings(preload_case_id='case:gravity',preload_steps=2,newton=dict(max_iterations=2)))})
    report=report.model_copy(update={'task_hash':contract_hash(task),'diagnostic':d})
    assert report.matches(task,'NONLINEAR_NONCONVERGENCE')


def test_history_tail_and_maximum_hinge_ids_remain_inside_database_budget():
    ids=tuple('h'+str(i)+'x'*120 for i in range(16))
    d=MaterialStaticStepDiagnostic(error_code='NONLINEAR_NONCONVERGENCE',case_id='case:1',phase='path',target=1.0,
        failed_step=2099,last_committed_step=2098,failed_iteration=99,recorded_iterations=100,hinge_count=256,hinge_ids=ids,
        iterations=[dict(step=2099,iteration=i,residual=1.0,control_error=0.0,displacement_change=1.0,accepted_fraction=1.0) for i in range(92,100)])
    assert len(json.dumps(d.model_dump(mode='json'),indent=2).encode())<60000


def test_overloaded_perfect_plastic_load_path_refuses_with_bounded_diagnostic():
    request=settings(targets=[400.0],constitutive=dict(hinges=[hinge(hardening=0.0)]))
    with pytest.raises(MaterialStaticNumericalError) as error:
        run_material_static(compiled(document(),POLICY),request)
    d=error.value.diagnostic
    assert d.error_code in {'NONLINEAR_SINGULAR_TANGENT','NONLINEAR_LINE_SEARCH'}
    assert d.failed_step==0 and d.last_committed_step==-1 and d.target==400.0
    assert d.recorded_iterations==d.failed_iteration+1 and d.iterations[-1].accepted_fraction is None
