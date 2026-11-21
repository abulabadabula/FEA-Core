"""Independent scalar series-spring dynamics and massless initial compatibility."""
import json
import math
import numpy as np
import pytest

from fea_backend.domain.direct_history import DirectHistoryDefinition
from fea_backend.domain.inelastic3d import DirectHistorySettings
from fea_backend.solvers.native.advanced3d.direct_history_api import run_direct_history
from fea_backend.solvers.native.connected3d.verification import POLICY
from fea_backend.solvers.native.frame3d.verification import benchmark_model,compiled
from tests.evidence import completion_evidence


def settings(stride=1,**changes):
    value=dict(id='direct:qualification',constitutive=dict(hinges=[dict(id='hinge',element_id='member:1',end='I',axis='RZ',
        stiffness_nm_rad=1e7,yield_moment_nm=1000.0,hardening_ratio=.02)]),
        mass=dict(nodal=[dict(node_id='node:j',mass_kg=1000)]),damping_mass_per_s=.4,
        grid=dict(dt=.005,steps=240,output_stride=stride,excitations=[dict(direction='UY',scale_m_s2=1,
            extrapolation='reject',function=dict(id='synthetic:motion',kind='time_history',damping=0,
                points=[[0,0],[.05,2],[.2,2],[.25,-2],[.45,-2],[.5,0],[1.2,0]]))]))
    value.update(changes);return DirectHistorySettings.model_validate(value)


def definition(request):
    return DirectHistoryDefinition(material_policy='fixed_geometry_bilinear_hinge_dynamics',settings=request,
        hinge_sources=[dict(hinge_id='hinge',stiffness_basis='Explicit synthetic series spring k',
            yield_basis='Explicit synthetic yield moment, not section-derived',hardening_basis='Explicit bilinear kinematic ratio')],
        initial_state='zero_displacement_zero_velocity_unstrained',line_search='armijo_20_halvings_fixed_time_step')


def scalar_reference(request):
    """Eliminate the elastic beam analytically, then return-map the single series spring.

    No production assembly, material, nonlinear solver, mass or time-history helper is used.
    """
    length,EI,k,my,b,mass=3.0,200e9*8e-6,1e7,1000.0,.02,1000.0
    compliance=length**3/(3*EI)+length**2/k
    H=k*b/(1-b);effective=length**2/compliance
    record=request.grid.excitations[0];dt=request.grid.dt
    ground=np.interp(np.arange(request.grid.steps+1)*dt,*np.array(record.function.points).T)*record.scale_m_s2
    u=v=plastic=backstress=accumulated=0.0;a=-ground[0]
    rows=[(u,v,a,a+ground[0],0.0,plastic,backstress,accumulated)]
    def constitutive(displacement):
        force=(displacement-length*plastic)/compliance
        relative=length*force-backstress
        increment=max(0.0,abs(relative)-my)/(effective+H)
        p=plastic+math.copysign(increment,relative)
        alpha=backstress+H*math.copysign(increment,relative)
        force=(displacement-length*p)/compliance
        tangent=1/compliance if increment==0 else 1/(length**3/(3*EI)+length**2/(k*b))
        return force,tangent,p,alpha,accumulated+increment
    for ag in ground[1:]:
        predictor=u+dt*v+dt*dt*a/4;velocity=v+dt*a/2
        trial=predictor
        for _ in range(12):
            force,tangent,p,alpha,total=constitutive(trial)
            acceleration=4*(trial-predictor)/(dt*dt)
            speed=velocity+dt*acceleration/2
            residual=mass*(acceleration+ag)+request.damping_mass_per_s*mass*speed+force
            if abs(residual)<1e-8:break
            trial-=residual/(4*mass/(dt*dt)+2*request.damping_mass_per_s*mass/dt+tangent)
        else:raise AssertionError('Independent scalar Newton failed')
        u,v,a=trial,speed,acceleration
        plastic,backstress,accumulated=p,alpha,total
        rows.append((u,v,a,a+ag,force,plastic,backstress,accumulated))
    return np.array(rows)


@pytest.mark.parametrize('stride',[1,7])
def test_nonlinear_direct_history_matches_independent_scalar_series_system(stride):
    request=settings(stride);reference=scalar_reference(request)
    receipt=run_direct_history(compiled(benchmark_model(),POLICY),request)
    index=receipt.dof_keys.index(('node:j','UY'))
    errors=[]
    for sample in receipt.raw.samples:
        expected=reference[sample.step]
        for field,column in [('displacements',0),('velocities',1),('relative_accelerations',2),('absolute_accelerations',3)]:
            actual=getattr(sample,field)[index]
            assert actual==pytest.approx(expected[column],rel=2e-8,abs=2e-10)
        assert sample.base_wrench_global_origin[1]==pytest.approx(-expected[4],rel=2e-8,abs=1e-7)
        assert sample.base_wrench_global_origin[5]==pytest.approx(-3*expected[4],rel=2e-8,abs=1e-7)
        hinge=sample.constitutive[0]
        assert abs(hinge.plastic_rotation)==pytest.approx(abs(expected[5]),rel=2e-8,abs=1e-11)
        assert hinge.accumulated_rotation==pytest.approx(expected[7],rel=2e-8,abs=1e-11)
        errors.append(abs(sample.displacements[index]-expected[0]))
    assert reference[-1,7]>0 and np.min(reference[:,5])<0 and np.max(reference[:,5])>0
    extrema=receipt.raw.displacement_extrema
    assert extrema.minima[index]==pytest.approx(reference[:,0].min(),abs=1e-11)
    assert extrema.minimum_internal_steps[index]==int(reference[:,0].argmin())
    (completion_evidence('R20')/f'nonlinear-stride-{stride}.json').write_text(json.dumps(dict(
        max_displacement_error_m=max(errors),expected=reference.tolist(),stride=stride,
        quality=receipt.quality.model_dump(mode='json')),indent=2),encoding='utf-8')


def test_output_sampling_preserves_exact_internal_trajectory_extrema_and_iteration_counts():
    model=compiled(benchmark_model(),POLICY)
    full=run_direct_history(model,settings()).raw
    sparse=run_direct_history(model,settings(7)).raw
    assert full.displacement_extrema==sparse.displacement_extrema
    assert full.internal_step_extrema==sparse.internal_step_extrema
    assert full.step_iterations==sparse.step_iterations
    for sample in sparse.samples:assert sample==full.samples[sample.step]
    assert sparse.samples[-1].step==240 and 240%7!=0


def test_initial_acceleration_obeys_independent_massless_rotation_compatibility():
    request=settings()
    values=request.model_dump(mode='json')
    values['grid'].update(steps=2,excitations=[dict(direction='UY',scale_m_s2=2,
        extrapolation='reject',function=dict(id='step',kind='time_history',damping=0,points=[[0,1],[1,1]]))])
    receipt=run_direct_history(compiled(benchmark_model(),POLICY),DirectHistorySettings.model_validate(values))
    first=receipt.raw.samples[0];tip=receipt.dof_keys.index(('node:j','UY'));rotation=receipt.dof_keys.index(('node:j','RZ'))
    compliance=27/(3*200e9*8e-6)+9/1e7
    assert first.relative_accelerations[tip]==pytest.approx(-2,abs=1e-12)
    assert first.absolute_accelerations[tip]==pytest.approx(0,abs=1e-12)
    ratio=(9/(2*200e9*8e-6)+3/1e7)/compliance
    assert first.relative_accelerations[rotation]==pytest.approx(-2*ratio,rel=1e-10)
    assert first.displacements==tuple(0 for _ in first.displacements)
    assert first.velocities==tuple(0 for _ in first.velocities)
    assert max(abs(v) for v in first.base_wrench_global_origin)<1e-10
