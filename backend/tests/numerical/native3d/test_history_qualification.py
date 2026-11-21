"""Independent trapezoidal state-space reference, modal reuse and indexed tiles."""
import json
import math
import numpy as np
import pytest

from fea_backend.domain.inelastic3d import ModalHistorySettings
from fea_backend.domain.history_index import HistoryStoredBlock
from fea_backend.domain.serialization import digest
from fea_backend.errors import BackendError
from fea_backend.postprocessing.history_chunks import history_chunks
from fea_backend.postprocessing.history_index import write_history_artifact
from fea_backend.solvers.native.advanced3d.history_api import run_saved_modal_history
from tests.numerical.native3d.test_modal_quality import fixture
from tests.evidence import completion_evidence


def settings(stride=1,**changes):
    value=dict(id='history:qualification',mass=dict(nodal=[dict(node_id='node:j',mass_kg=1000)]),
        modal=dict(modes=3),damping=.05,grid=dict(dt=.005,steps=260,output_stride=stride,
            excitations=[dict(direction='UY',scale_m_s2=2,extrapolation='zero',function=dict(
                id='nonuniform',kind='time_history',damping=0,
                points=[[.03,1],[.071,-.4],[.19,.5],[.333,-.6],[.83,.2]]))]))
    value.update(changes);return ModalHistorySettings.model_validate(value)


def scalar_reference(request,inertia=8e-6):
    """Independent physical UY oscillator solved by a 2x2 trapezoidal state matrix."""
    omega=math.sqrt(3*200e9*inertia/27/1000);dt=request.grid.dt
    record=request.grid.excitations[0]
    def ground(time):
        points=record.function.points
        if time<points[0][0] or time>points[-1][0]:return 0.0
        for (t0,a0),(t1,a1) in zip(points,points[1:]):
            if t0<=time<=t1:return record.scale_m_s2*(a0+(a1-a0)*(time-t0)/(t1-t0))
        raise AssertionError('Uncovered reference time')
    A=np.array([[0,1],[-omega**2,-2*request.damping*omega]])
    left=np.eye(2)-dt*A/2;right=np.eye(2)+dt*A/2
    state=np.zeros(2);rows=[]
    for step in range(request.grid.steps+1):
        ag=ground(step*dt)
        if step:
            state=np.linalg.solve(left,right@state-dt/2*np.array([0,ground((step-1)*dt)+ag]))
        acceleration=-omega**2*state[0]-2*request.damping*omega*state[1]-ag
        rows.append([state[0],state[1],acceleration,acceleration+ag])
    return np.array(rows)


@pytest.mark.parametrize('stride',[1,7])
def test_saved_modal_reuse_nonuniform_record_matches_independent_state_space(stride,monkeypatch):
    model,frozen,raw=fixture();request=settings(stride)
    import fea_backend.solvers.native.advanced3d.modal as modal
    import fea_backend.solvers.native.advanced3d.time_history as history
    def forbidden(*args,**kwargs):raise AssertionError('Saved modal history must not re-solve eigenproblem')
    monkeypatch.setattr(modal,'solve_modal',forbidden)
    monkeypatch.setattr(history,'solve_modal',forbidden)
    receipt=run_saved_modal_history(model,frozen,raw,request)
    result=receipt['result'];expected=scalar_reference(request)
    channel=next(i for i,c in enumerate(result['channels']) if (c['entity_id'],c['field'],c['component'])==('node:j','nodal_displacement','UY'))
    tip=next(e.index for e in model.dof_map.entries if (e.node_id,e.dof)==('node:j','UY'))
    errors=[]
    for row,step in enumerate(result['steps']):
        assert result['times'][row]==step*request.grid.dt
        for actual,column in [(result['signed_responses'][row][channel],0),
            (result['relative_accelerations'][row][tip],2),(result['absolute_accelerations'][row][tip],3)]:
            assert actual==pytest.approx(expected[step,column],rel=1e-9,abs=1e-11)
        errors.append(abs(result['signed_responses'][row][channel]-expected[step,0]))
    assert result['minima'][channel]==pytest.approx(float(expected[:,0].min()),abs=1e-12)
    assert result['minimum_internal_steps'][channel]==int(expected[:,0].argmin())
    assert result['support_basis']=='retained_modal_restoring_force'
    assert receipt['history_quality']['status']=='passed'
    (completion_evidence('R15')/f'nonuniform-{stride}.json').write_text(json.dumps(dict(
        expected=expected.tolist(),max_displacement_error_m=max(errors),quality=receipt['history_quality']),indent=2),encoding='utf-8')


def test_sampling_does_not_change_full_modal_trajectory_or_exact_extrema():
    model,frozen,raw=fixture()
    full=run_saved_modal_history(model,frozen,raw,settings())['result']
    sparse=run_saved_modal_history(model,frozen,raw,settings(7))['result']
    for field in ['modal_coordinates','minima','maxima','minimum_internal_steps','maximum_internal_steps','minimum_internal_times','maximum_internal_times']:
        assert full[field]==sparse[field]
    assert sparse['steps'][-1]==260 and 260%7!=0
    for row,step in enumerate(sparse['steps']):assert sparse['signed_responses'][row]==full['signed_responses'][step]


def test_reject_extrapolation_preserves_record_while_zero_policy_is_explicit():
    model,frozen,raw=fixture();request=settings().model_dump(mode='json')
    request['grid']['excitations'][0]['extrapolation']='reject'
    with pytest.raises(BackendError) as error:run_saved_modal_history(model,frozen,raw,ModalHistorySettings.model_validate(request))
    assert error.value.code=='HISTORY_TIME_RANGE'


def test_indexed_tiles_keep_full_modal_state_and_boundary_float64_values(tmp_path):
    model,frozen,raw=fixture();saved=run_saved_modal_history(model,frozen,raw,settings())
    result=saved['result'];target=tmp_path/'history.json'
    index,compact=write_history_artifact(dict(kind='modal_history',result=saved),target,67108864,lambda:None)
    data=target.read_bytes();assert digest(data)==index.artifact_checksum
    assert index.artifact_bytes==len(data) and len(index.blocks)>4
    for reference in index.blocks:
        payload=data[reference.offset:reference.offset+reference.length]
        assert digest(payload)==reference.checksum
        block=HistoryStoredBlock.model_validate_json(payload)
        for step,row in zip(block.time_indices,block.values,strict=True):
            assert list(row)==result[block.field][step][block.entity_start:block.entity_start+reference.entity_count]
    chunks=list(history_chunks(result,'signed_responses',(0,),first_time_index=127,last_time_index=130,chunk_samples=4))
    assert [s.time_index for s in chunks[0].samples]==[127,128,129,130]
    assert 'modal_coordinates' not in compact['result']['result']
    with pytest.raises(BackendError) as error:write_history_artifact(dict(kind='modal_history',result=saved),tmp_path/'small.json',1024,lambda:None)
    assert error.value.code=='OUTPUT_LIMIT'


@pytest.mark.parametrize('tampered',[False,True])
def test_long_circular_beam_quality_stays_stable_and_refuses_changed_modal_state(tampered):
    from fea_backend.solvers.native.frame3d.verification import benchmark_model
    from fea_backend.solvers.native.advanced3d.modal import solve_modal
    from fea_backend.postprocessing.history_quality import verify_history
    doc=benchmark_model();inertia=math.pi*.1**4/64
    doc['sections'][0].update(A=math.pi*.1**2/4,Iy=inertia,Iz=inertia,J=2*inertia)
    model,frozen,raw=fixture(doc);value=settings(3).model_dump(mode='json');value['grid']['steps']=780
    request=ModalHistorySettings.model_validate(value)
    receipt=run_saved_modal_history(model,frozen,raw,request);result=receipt['result']
    expected=scalar_reference(request,inertia=inertia)
    channel=next(i for i,c in enumerate(result['channels']) if (c['entity_id'],c['field'],c['component'])==('node:j','nodal_displacement','UY'))
    for row,step in enumerate(result['steps']):
        assert result['signed_responses'][row][channel]==pytest.approx(expected[step,0],rel=1e-9,abs=1e-11)
    assert receipt['history_quality']['max_residual']<=1e-8
    if tampered:
        # Alter a full internal step omitted by output_stride; the verifier must
        # reject it even though all published sampled matrices remain unchanged.
        result['modal_coordinates'][400][0]+=1e-5
        state=solve_modal(model,request.mass,request.modal)
        with pytest.raises(BackendError) as error:verify_history(model,request,state,result)
        assert error.value.code=='HISTORY_QUALITY_FAILED'
