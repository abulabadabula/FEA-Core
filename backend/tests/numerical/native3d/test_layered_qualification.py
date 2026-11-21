"""Independent metal-layer paths, laminate integrals and fail-closed replay."""

from dataclasses import replace
import json
import math

import numpy as np
import pytest
from pydantic import ValidationError

from fea_backend.domain.inelastic3d import InelasticModel, J2Layer, StaticPathSettings
from fea_backend.domain.compilation import CompileRequest
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.serialization import content_hash
from fea_backend.preprocessing.compiler import compile_model
from uuid import UUID
from fea_backend.domain.material_static import LayeredPathDefinition
from fea_backend.errors import BackendError
from fea_backend.postprocessing import material_static as quality
from fea_backend.solvers.native.advanced3d.inelastic_model import InelasticAssembly
from fea_backend.solvers.native.advanced3d.materials import J2State, plane_stress_trial
from fea_backend.solvers.native.advanced3d.material_static_api import run_material_static
from fea_backend.solvers.native.connected3d.verification import POLICY
from fea_backend.solvers.native.frame3d.verification import compiled
from fea_backend.solvers.native.shell.verification import surface_benchmark
from tests.evidence import completion_evidence


def document():
    doc = surface_benchmark('Shell-Thick')
    doc['supports'] = [dict(node_id=f'n{i}', fixed_dofs=['UZ', 'RX', 'RY']
        + (['UX', 'UY'] if i == 0 else ['UX'] if i == 3 else [])) for i in range(4)]
    doc['loads'] = [dict(id=f'load{i}', kind='nodal', pattern_id='pattern', target_id=f'n{i}',
        force=[0.5, 0, 0], moment=[0, 0, 0]) for i in (1, 2)]
    return doc


def settings(count=6, **changes):
    layer = dict(thickness=0.1/count, E=1e7, nu=0.0, yield_stress=100.0, hardening_pa=1e5)
    value = dict(id='metal:path', case_id='case', control='displacement', control_node='n1',
        control_dof='UX', targets=[1e-6, 1e-4, 2e-4, 0.0, -2e-4],
        constitutive=dict(shells=[dict(element_id='shell', layers=[layer]*count)]))
    value.update(changes)
    return StaticPathSettings.model_validate(value)


def definition(request):
    return LayeredPathDefinition(material_policy='fixed_geometry_j2_mitc4_layers', settings=request,
        mass_policy='not_used_in_static_material_path', transverse_shear='elastic_layer_integrated_5_over_6',
        layer_sources=[dict(element_id=s.element_id, layer_index=i,
            thickness_basis='Explicit synthetic 0.1m total thickness split evenly',
            elastic_basis='Explicit synthetic E and nu; not inferred from material name',
            yield_basis='Explicit synthetic uniaxial yield', hardening_basis='Explicit isotropic H',
            integration_basis='Three-point Gauss thickness quadrature')
            for s in request.constitutive.shells for i in range(len(s.layers))])


def uniaxial_path(targets, E=1e7, yield_stress=100.0, H=1e5):
    """Independent scalar stress-controlled yield surface, no production helpers."""
    plastic = accumulated = 0.0
    result = []
    for strain in targets:
        stress = E*(strain-plastic)
        excess = abs(stress)-(yield_stress+H*accumulated)
        if excess > 0:
            increment = excess/(E+H)
            plastic += math.copysign(increment, stress)
            accumulated += increment
            stress = E*(strain-plastic)
        result.append((stress, plastic, accumulated))
    return result


@pytest.mark.parametrize('hardening', [0.0, 1e9])
def test_pure_shear_loading_unloading_and_reverse_matches_scalar_return(hardening):
    material = J2Layer(thickness=.1, E=200e9, nu=.3, yield_stress=250e6, hardening_pa=hardening)
    G = material.E/(2*(1+material.nu))
    state = J2State(); plastic = accumulated = 0.0
    for gamma in [0.0, .0001, .01, .008, -.01, 0.0, .012]:
        tau = G*(gamma-plastic)
        excess = math.sqrt(3)*abs(tau)-(material.yield_stress+hardening*accumulated)
        if excess > 0:
            increment = excess/(3*G+hardening)
            plastic += math.copysign(math.sqrt(3)*increment, tau)
            accumulated += increment
            tau = G*(gamma-plastic)
        previous = state
        stress, _, state = plane_stress_trial(np.array([0.0, 0.0, gamma]), material, previous)
        assert stress == pytest.approx([0, 0, tau], abs=1e-5, rel=1e-11)
        assert state.plastic_strain[3] == pytest.approx(plastic, abs=1e-15)
        assert state.equivalent_plastic_strain == pytest.approx(accumulated, abs=1e-15)
        assert state.strain_zz == pytest.approx(0, abs=1e-15)
        assert np.dot([*stress[:2], 0, stress[2], 0, 0], np.subtract(state.plastic_strain, previous.plastic_strain)) >= -1e-8


def test_consistent_tangent_from_committed_plastic_state_and_invalid_trial_rollback():
    material = J2Layer(thickness=.1, E=200e9, nu=.3, yield_stress=250e6, hardening_pa=2e9)
    committed = plane_stress_trial(np.array([.004, -.001, .003]), material, J2State())[2]
    before = committed
    strain = np.array([.006, -.0005, .005])
    _, tangent, trial = plane_stress_trial(strain, material, committed)
    step = 1e-8
    numerical = np.column_stack([(plane_stress_trial(strain+np.eye(3)[i]*step, material, committed)[0]
        - plane_stress_trial(strain-np.eye(3)[i]*step, material, committed)[0])/(2*step) for i in range(3)])
    assert tangent == pytest.approx(numerical, rel=2e-6, abs=1e3)
    assert committed == before and trial.equivalent_plastic_strain > committed.equivalent_plastic_strain
    with pytest.raises(BackendError, match='Finite engineering'):
        plane_stress_trial(np.array([np.nan, 0, 0]), material, committed)
    assert committed == before


@pytest.mark.parametrize('points', [2, 3])
@pytest.mark.parametrize('reverse', [False, True])
def test_asymmetric_abd_full_matrix_matches_closed_thickness_moments(points, reverse):
    doc = surface_benchmark('Shell-Thick')
    doc['supports'] = [dict(node_id='n0', fixed_dofs=['UX','UY','UZ','RX','RY']),
                       dict(node_id='n1', fixed_dofs=['UY'])]
    layers = [dict(thickness=.04, E=1e7, nu=.2, yield_stress=1e20, hardening_pa=0, points=points),
              dict(thickness=.06, E=3e7, nu=.25, yield_stress=1e20, hardening_pa=0, points=points)]
    if reverse: layers.reverse()
    model = compiled(doc, POLICY)
    system = InelasticAssembly(model, InelasticModel.model_validate(dict(shells=[dict(element_id='shell', layers=layers)])))
    modes = np.zeros((system.nphysical, 6))
    nodes = {n.source_id:n.coordinates for n in model.nodes}
    for entry in model.dof_map.entries:
        x,y,_ = nodes[entry.node_id]
        if entry.dof=='UX': modes[entry.index,[0,2]]=[x,y]
        if entry.dof=='UY': modes[entry.index,1]=y
        # u_x(z)=u_x(0)+z*RY; u_y(z)=u_y(0)-z*RX.
        if entry.dof=='RY': modes[entry.index,[3,5]]=[x,y/2]
        if entry.dof=='RX': modes[entry.index,[4,5]]=[-y,-x/2]
    reduced = np.linalg.lstsq(system.T, modes, rcond=None)[0]
    actual = np.zeros((6,6))
    for _,layer,B,weight,_ in system.points:
        _,C,_ = plane_stress_trial(np.zeros(3),layer,J2State())
        gradient = B@reduced
        actual += gradient.T@C@gradient*weight
    # Independent polynomial integrals: A=int Q dz, B=int z Q dz, D=int z² Q dz.
    A=np.zeros((3,3));B=np.zeros((3,3));D=np.zeros((3,3));bottom=-.05
    for layer in layers:
        E,nu=layer['E'],layer['nu'];top=bottom+layer['thickness']
        Q=E/(1-nu**2)*np.array([[1,nu,0],[nu,1,0],[0,0,(1-nu)/2]])
        A+=Q*(top-bottom);B+=Q*(top**2-bottom**2)/2;D+=Q*(top**3-bottom**3)/3
        bottom=top
    assert actual == pytest.approx(np.block([[A,B],[B,D]]), rel=1e-11, abs=1e-9)
    assert np.sign(B[0,0]) == (-1 if reverse else 1)


def test_checked_cyclic_uniaxial_layers_keep_independent_point_states_and_positive_work():
    request=settings();model=compiled(document(),POLICY)
    receipt=run_material_static(model,request)
    expected=uniaxial_path(request.targets)
    errors=[]
    for sample,(stress,plastic,accumulated) in zip(receipt.raw.samples,expected,strict=True):
        assert sample.load_factor == pytest.approx(stress*.1,rel=1e-8,abs=1e-10)
        assert sample.base_wrench_global_origin[0] == pytest.approx(-stress*.1,rel=1e-8,abs=1e-10)
        assert len(sample.constitutive)==72
        assert len({p.id for p in sample.constitutive})==72
        for point in sample.constitutive:
            assert point.stress == pytest.approx([stress,0,0],abs=1e-7)
            assert point.plastic_strain == pytest.approx([plastic,-plastic/2,-plastic/2,0,0,0],abs=1e-11)
            assert point.equivalent_plastic_strain == pytest.approx(accumulated,abs=1e-11)
            errors.append(abs(point.stress[0]-stress))
    (completion_evidence('R19')/'uniaxial.json').write_text(json.dumps(dict(
        expected=[list(row) for row in expected],targets=list(request.targets),max_stress_error_pa=max(errors),
        layers=6,points_per_sample=72,quality=receipt.quality.model_dump(mode='json')),indent=2),encoding='utf-8')


def test_nonuniform_bending_trial_keeps_elastic_and_plastic_points_independent():
    model=compiled(surface_benchmark('Shell-Thick'),POLICY)
    system=InelasticAssembly(model,settings().constitutive)
    nodes={n.source_id:n.coordinates for n in model.nodes}
    physical=np.array([.0003*nodes[e.node_id][0] if e.dof=='RY' else 0.0 for e in model.dof_map.entries])
    q=np.linalg.lstsq(system.T,physical,rcond=None)[0]
    initial=system.initial
    first=system.trial(q,initial)
    accumulation=[p.equivalent_plastic_strain for p in first[2].layers]
    assert min(accumulation)==0 and max(accumulation)>0
    assert all(p==J2State() for p in initial.layers)
    system.trial(-2*q,initial)
    repeated=system.trial(q,initial)
    assert repeated[2]==first[2] and repeated[3]==first[3]
    assert system.initial==initial


@pytest.mark.parametrize('fault',['thickness','thin','modifier'])
def test_layered_kernel_rejects_unsupported_section_profiles(fault):
    doc=document();request=settings()
    if fault=='thickness': doc['sections'][0]['thickness']=.11
    if fault=='thin':
        doc['elements'][0]['formulation']='Shell-Thin';doc['sections'][0]['behavior']='Shell-Thin'
    if fault=='modifier':doc['elements'][0]['stiffness_modifiers']=dict(basis='shell_local',membrane_x=.8)
    model=compiled(doc,POLICY)
    with pytest.raises(BackendError) as error: InelasticAssembly(model,request.constitutive)
    assert error.value.code==('LAYER_THICKNESS_MISMATCH' if fault=='thickness' else 'LAYERED_SHELL_UNSUPPORTED')


@pytest.mark.parametrize('fault',['plastic_work','accumulation'])
def test_quality_refuses_adversarial_replayed_state(monkeypatch,fault):
    model=compiled(document(),POLICY);receipt=run_material_static(model,settings())
    original=InelasticAssembly.trial
    def corrupted(self,q,committed):
        force,K,trial,observations=original(self,q,committed)
        # Adversarial quality-guard probe, never a numerical reference or accepted solve.
        first=trial.layers[0]
        if fault=='accumulation': first=replace(first,equivalent_plastic_strain=-1)
        else:
            sigma=np.array([*observations[0]['stress'][:2],0,observations[0]['stress'][2],0,0])
            first=replace(first,plastic_strain=tuple(np.asarray(committed.layers[0].plastic_strain)-sigma))
        return force,K,replace(trial,layers=(first,*trial.layers[1:])),observations
    monkeypatch.setattr(InelasticAssembly,'trial',corrupted)
    with pytest.raises(BackendError,match='negative plastic work'):
        quality.verify_material_static(model,receipt.raw)


@pytest.mark.parametrize('fault',['mixed_material','missing_source','duplicate_source','point_budget'])
def test_sourced_layer_policy_refuses_material_conflicts_and_integration_budget(fault):
    value=definition(settings()).model_dump(mode='json')
    if fault=='mixed_material':
        value['settings']['constitutive']['hinges']=[dict(id='h',element_id='frame',end='I',axis='RZ',
            stiffness_nm_rad=1e7,yield_moment_nm=100,hardening_ratio=.02)]
    if fault=='missing_source':value['layer_sources'].pop()
    if fault=='duplicate_source':value['layer_sources'].append(value['layer_sources'][0])
    if fault=='point_budget':
        value=definition(settings(32)).model_dump(mode='json')
        assignment=value['settings']['constitutive']['shells'][0]
        sources=value['layer_sources']
        value['settings']['constitutive']['shells']=[{**assignment,'element_id':f'shell:{i}'} for i in range(16)]
        value['layer_sources']=[{**source,'element_id':f'shell:{i}'} for i in range(16) for source in sources]
    with pytest.raises(ValidationError,match='LAYER_SOURCE_COVERAGE_OR_MATERIAL_POLICY'):
        LayeredPathDefinition.model_validate(value)


@pytest.mark.parametrize('fault',['cst_thick','missing_shell_policy'])
def test_unsupported_empty_dof_shell_compilation_returns_structured_refusal(fault):
    doc=document();policy=POLICY
    if fault=='cst_thick':
        doc['nodes']=doc['nodes'][:3];doc['supports']=doc['supports'][:3]
        doc['elements'][0]['node_ids']=['n0','n1','n2']
    else: policy=POLICY.model_copy(update={'shell_policy':'reject'})
    canonical=CanonicalModel.model_validate(doc)
    result=compile_model(canonical,CompileRequest(revision_id=UUID(int=19),revision_hash=content_hash(canonical),settings=policy))
    assert result.model is None and not result.report.compilation_ready
    assert any(i.code=='SPATIAL_DOF_EMPTY' and i.severity=='error' for i in result.report.issues)
