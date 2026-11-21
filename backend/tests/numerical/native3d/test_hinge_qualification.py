"""Independent series compliance, closed-cycle work and fixed-geometry preload checks."""

import json
import pytest

from fea_backend.domain.inelastic3d import StaticPathSettings
from fea_backend.errors import BackendError
from fea_backend.solvers.native.advanced3d.material_static_api import run_material_static
from fea_backend.solvers.native.advanced3d import nonlinear
from fea_backend.solvers.native.connected3d.verification import POLICY
from fea_backend.solvers.native.frame3d.verification import benchmark_model, compiled
from tests.evidence import completion_evidence


def hinge(axis='RZ', hardening=0.02):
    return dict(id='hinge:'+axis, element_id='member:1', end='I', axis=axis,
        stiffness_nm_rad=1e7, yield_moment_nm=1000.0, hardening_ratio=hardening)


def document(preload=False, ratio=0):
    doc = benchmark_model(); doc['loads'][0]['force'] = [0,1,ratio]
    if preload:
        doc['load_patterns'].append(dict(id='gravity', name='Explicit synthetic gravity nodal case', self_weight_multiplier=0.0))
        doc['loads'].append(dict(id='gravity:load',kind='nodal',pattern_id='gravity',target_id='node:j',force=[0,0,-100],moment=[0,0,0]))
        doc['load_cases'].append(dict(id='case:gravity',kind='linear_static',patterns=[dict(pattern_id='gravity',factor=1.0)]))
    return doc


def settings(**changes):
    value = dict(id='hinge:path',case_id='case:1',control='load',targets=[100.0,400.0],constitutive=dict(hinges=[hinge()]))
    value.update(changes); return StaticPathSettings.model_validate(value)


@pytest.mark.parametrize('axis,component,inertia',[('RZ','UY',8e-6),('RY','UZ',4e-6)])
@pytest.mark.parametrize('control',['load','displacement'])
def test_checked_both_hinge_axes_and_control_modes_match_piecewise_series_compliance(axis,component,inertia,control):
    doc = document(); doc['loads'][0]['force'] = [0,1,0] if component=='UY' else [0,0,1]
    model = compiled(doc,POLICY); before = model.model_dump_json()
    forces = [100.0,400.0]; length,elastic,k,my,b = 3.0,200e9*inertia,1e7,1000.0,0.02
    rotations = [force*length/k if force*length<=my else my/k+(force*length-my)/(k*b) for force in forces]
    expected = [force*length**3/(3*elastic)+length*angle for force,angle in zip(forces,rotations,strict=True)]
    controls = dict(control=control,targets=forces if control=='load' else expected,constitutive=dict(hinges=[hinge(axis)]))
    if control=='displacement': controls.update(control_node='node:j',control_dof=component)
    receipt = run_material_static(model,settings(**controls))
    index = receipt.dof_keys.index(('node:j',component))
    for row,force,displacement,angle in zip(receipt.raw.samples,forces,expected,rotations,strict=True):
        assert row.displacements[index] == pytest.approx(displacement,rel=1e-9,abs=1e-13)
        assert row.load_factor == pytest.approx(force,rel=1e-9,abs=1e-8)
        assert abs(row.constitutive[0].moment) == pytest.approx(force*length,rel=1e-9)
        assert abs(row.constitutive[0].rotation) == pytest.approx(angle,rel=1e-9,abs=1e-13)
        assert row.base_wrench_global_origin[1 if component=='UY' else 2] == pytest.approx(-force,rel=1e-9)
    assert receipt.quality.status == 'passed' and model.model_dump_json() == before


@pytest.mark.parametrize('b',[0.0,0.02])
def test_closed_hysteresis_work_equals_independent_plastic_dissipation(b):
    length,k,my,amplitude = 3.0,1e7,1000.0,0.001
    beam_compliance = length**3/(3*200e9*8e-6)
    yield_force = my/length
    yield_displacement = yield_force*(beam_compliance+length**2/k)
    peak_force = (my+b*k*(amplitude-my/k))/length
    peak_displacement = beam_compliance*peak_force+length*amplitude
    targets = [0.0,yield_displacement,peak_displacement,peak_displacement-2*yield_displacement,
        -peak_displacement,-peak_displacement+2*yield_displacement,peak_displacement]
    request = settings(control='displacement',control_node='node:j',control_dof='UY',targets=targets,
        constitutive=dict(hinges=[hinge(hardening=b)]))
    receipt = run_material_static(compiled(document(),POLICY),request)
    loop = receipt.raw.samples[2:]
    forces = [s.load_factor for s in loop]
    expected_forces = [peak_force,peak_force-2*yield_force,-peak_force,-peak_force+2*yield_force,peak_force]
    assert forces == pytest.approx(expected_forces,rel=1e-8,abs=1e-7)
    work = sum((a.load_factor+c.load_factor)/2*(c.control_displacement-a.control_displacement) for a,c in zip(loop,loop[1:]))
    expected_work = 4*my*(1-b)*(amplitude-my/k)
    assert work == pytest.approx(expected_work,rel=1e-8,abs=1e-9)
    first,last = loop[0].constitutive[0],loop[-1].constitutive[0]
    assert last.plastic_rotation == pytest.approx(first.plastic_rotation,abs=1e-12)
    assert last.backstress == pytest.approx(first.backstress,abs=1e-7)
    assert my*(last.accumulated_rotation-first.accumulated_rotation) == pytest.approx(expected_work,rel=1e-8)
    (completion_evidence('R18')/f'closed-work-{b}.json').write_text(json.dumps(dict(hardening=b,
        independent_expected_work_j=expected_work,actual_work_j=work,targets_m=targets,forces_n=forces,
        quality=receipt.quality.model_dump(mode='json')),indent=2),encoding='utf-8')


def test_checked_nonproportional_preload_keeps_gravity_and_independent_push_response():
    request = settings(preload_case_id='case:gravity',preload_steps=2)
    receipt = run_material_static(compiled(document(preload=True),POLICY),request)
    uy,uz = (receipt.dof_keys.index(('node:j',d)) for d in ('UY','UZ'))
    assert [s.phase for s in receipt.raw.samples] == ['preload','preload','path','path']
    for row in receipt.raw.samples:
        gravity_factor = row.target if row.phase=='preload' else 1.0
        assert row.displacements[uz] == pytest.approx(-100*gravity_factor*27/(3*200e9*4e-6),rel=1e-10)
        assert row.base_wrench_global_origin[2] == pytest.approx(100*gravity_factor,rel=1e-10)
        if row.phase=='path':
            force=row.load_factor; moment=3*force
            angle=moment/1e7 if moment<=1000 else 0.0001+(moment-1000)/(0.02*1e7)
            assert row.displacements[uy] == pytest.approx(force*27/(3*200e9*8e-6)+3*angle,rel=1e-9)


def test_real_line_search_refusal_preserves_committed_trial_state_and_fresh_run(monkeypatch):
    from copy import deepcopy
    original = nonlinear.InelasticAssembly
    observed=[]
    class ObserveAssembly(original):
        def trial(self,q,state):
            before=deepcopy(state)
            value=super().trial(q,state)
            assert state == before
            observed.append(before)
            return value
    monkeypatch.setattr(nonlinear,'InelasticAssembly',ObserveAssembly)
    model=compiled(document(ratio=10.0),POLICY); before=model.model_dump_json()
    good=settings(control='displacement',control_node='node:j',control_dof='UY',targets=[0.01],
        constitutive=dict(hinges=[hinge('RY'),hinge('RZ')]))
    expected=run_material_static(model,good)
    bad=good.model_copy(update={'line_search_reductions':1})
    observed.clear()
    with pytest.raises(BackendError) as error: run_material_static(model,bad)
    assert error.value.code == 'NONLINEAR_LINE_SEARCH'
    assert observed and all(s==observed[0] for s in observed)
    assert run_material_static(model,good) == expected and model.model_dump_json() == before


def test_reversed_combination_starts_fresh_and_matches_signed_piecewise_reference():
    doc=document()
    doc['load_combinations']=[dict(id='combination:reverse',kind='linear_add',cases=[dict(case_id='case:1',factor=-1.0)])]
    model=compiled(doc,POLICY)
    positive=run_material_static(model,settings())
    negative=run_material_static(model,settings(case_id='combination:reverse'))
    for a,b in zip(positive.raw.samples,negative.raw.samples,strict=True):
        assert b.displacements==pytest.approx(tuple(-v for v in a.displacements),abs=1e-12)
        assert b.base_wrench_global_origin==pytest.approx(tuple(-v for v in a.base_wrench_global_origin),abs=1e-7)
        pa,pb=a.constitutive[0],b.constitutive[0]
        assert pb.plastic_rotation==pytest.approx(-pa.plastic_rotation,abs=1e-12)
        assert pb.backstress==pytest.approx(-pa.backstress,abs=1e-7)
        assert pb.accumulated_rotation==pytest.approx(pa.accumulated_rotation,abs=1e-12)
    assert run_material_static(model,settings())==positive
