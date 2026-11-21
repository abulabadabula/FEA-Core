"""Independent piecewise spring equilibria for the bounded R17 axial model."""

from copy import deepcopy
import json
from pathlib import Path

import numpy as np
import pytest

from fea_backend.domain.unilateral import UnilateralInput, CanonicalAxialSettings
from fea_backend.errors import BackendError
from fea_backend.postprocessing.unilateral_quality import verify_unilateral
from fea_backend.solvers.native.advanced3d.unilateral import solve_unilateral
from fea_backend.solvers.native.advanced3d.unilateral_canonical import freeze_canonical_axial, run_canonical_unilateral
from tests.evidence import completion_evidence
from tests.numerical.native3d.test_advanced3d import column, model


def pair(behaviors=('tension_only', 'compression_only'), forces=(10.0, -10.0, 0.0)):
    return UnilateralInput(nodes=[dict(id='fixed', coordinates_m=[0, 0, 0], restrained=[True]*3),
        dict(id='tip', coordinates_m=[2, 0, 0], restrained=[False, True, True])],
        members=[dict(id=f'm{i}', node_i='fixed', node_j='tip', axial_rigidity_n=2000.0,
            behavior=behavior) for i, behavior in enumerate(behaviors)],
        cases=[dict(id=f'case:{i}', loads=[dict(node_id='tip', force_n=[force, 0, 0])])
            for i, force in enumerate(forces)])


@pytest.mark.parametrize('behavior,force', [('tension_only', 10.0), ('compression_only', -10.0), ('bilateral', -10.0)])
def test_single_member_signed_closed_form_and_support_balance(behavior, force):
    definition = pair((behavior,), (force,))
    raw = solve_unilateral(definition)
    result = raw['results'][0]
    assert result['displacements_m'][1] == pytest.approx([force/1000, 0, 0], abs=1e-15)
    assert result['member_forces_n'] == pytest.approx([force], abs=1e-12)
    assert result['support_reactions_n'][0] == pytest.approx([-force, 0, 0], abs=1e-12)
    assert result['member_active'] == [True]
    assert verify_unilateral(definition, raw).status == 'passed'


def test_opposed_pair_reverses_active_member_and_each_case_starts_independently():
    definition = pair()
    raw = solve_unilateral(definition)
    for result, expected, active in zip(raw['results'], [0.01, -0.01, 0], [[True, False], [False, True], [True, True]], strict=True):
        assert result['displacements_m'][1][0] == pytest.approx(expected, abs=1e-15)
        assert result['member_active'] == active
        assert result['history'][0]['trial_active'] == [True, True]
        isolated = definition.model_copy(update={'cases': tuple(c for c in definition.cases if c.id == result['case_id'])})
        assert solve_unilateral(isolated)['results'][0] == result
    assert verify_unilateral(definition, raw).status == 'passed'
    # Opposite loads sum to zero, but separate unilateral member forces cannot
    # be superposed: (10,0)+(0,-10) differs from the zero-load result.
    summed = np.asarray(raw['results'][0]['member_forces_n']) + raw['results'][1]['member_forces_n']
    assert summed == pytest.approx([10, -10], abs=1e-12)
    assert raw['results'][2]['member_forces_n'] == [0, 0]
    (completion_evidence('R17')/'opposed-pair.json').write_text(json.dumps(dict(
        expected_displacements_m=[0.01, -0.01, 0], result=raw), indent=2), encoding='utf-8')


def cascade(max_iterations=40):
    # Two bilateral unit-direction springs and two tension-only springs.
    # All-active solve: u=(1,-7)/1e6 => diagonal switches off.
    # Next tangent diag(2,1)*1e6: u=(-0.5,-10)/1e6 => horizontal switches off.
    # Final bilateral tangent I*1e6: u=(-1,-10)/1e6, both cables slack.
    anchors = [('x', [-1, 0, 0]), ('y', [0, -1, 0]), ('diagonal', [-1, -1, 0])]
    return UnilateralInput(nodes=[dict(id=name, coordinates_m=point, restrained=[True]*3) for name, point in anchors]
        + [dict(id='tip', coordinates_m=[0, 0, 0], restrained=[False, False, True])],
        members=[dict(id=name, node_i=anchor, node_j='tip', axial_rigidity_n=ea, behavior=behavior)
            for name, anchor, ea, behavior in [('bx', 'x', 1e6, 'bilateral'), ('by', 'y', 1e6, 'bilateral'),
                ('tx', 'x', 1e6, 'tension_only'), ('td', 'diagonal', np.sqrt(2)*1e6, 'tension_only')]],
        cases=[dict(id='case:1', loads=[dict(node_id='tip', force_n=[-1, -10, 0])])], max_iterations=max_iterations)


def test_two_successive_state_changes_match_independent_piecewise_solution():
    definition = cascade()
    raw = solve_unilateral(definition)
    result = raw['results'][0]
    assert result['displacements_m'][-1] == pytest.approx([-1e-6, -1e-5, 0], abs=1e-16)
    assert result['member_forces_n'] == pytest.approx([-1, -10, 0, 0], abs=1e-12)
    assert [r['active'] for r in result['history']] == [[True, True, True, False], [True, True, False, False], [True, True, False, False]]
    assert verify_unilateral(definition, raw).status == 'passed'
    (completion_evidence('R17')/'piecewise-cascade.json').write_text(json.dumps(dict(
        expected_displacements_m=[-1e-6, -1e-5, 0], expected_forces_n=[-1, -10, 0, 0], result=raw), indent=2), encoding='utf-8')


@pytest.mark.parametrize('kind,code', [('all_inactive', 'UNILATERAL_MECHANISM'),
    ('iterations', 'UNILATERAL_NONCONVERGENCE'), ('cycle', 'UNILATERAL_STATE_CYCLE'),
    ('cancel', 'ANALYSIS_CANCELLED'), ('dof', 'UNILATERAL_DOF_LIMIT')])
def test_failure_never_returns_committed_equilibrium(kind, code):
    definition = pair(('tension_only',), (-10.0,))
    if kind == 'iterations': definition = cascade(max_iterations=2)
    if kind == 'cycle':
        # Extension stays inside its band, but the compressive force is inadmissible.
        # The unchanged trial signature must refuse rather than publish this branch.
        definition = definition.model_copy(update={'extension_tolerance_m': 1.0})
    if kind == 'dof':
        data = definition.model_dump(mode='json')
        data['nodes'] += [dict(id=f'unused{i}', coordinates_m=[i+3, 0, 0], restrained=[False]*3) for i in range(100)]
        definition = UnilateralInput.model_validate(data)
    with pytest.raises(BackendError) as error:
        solve_unilateral(definition, cancelled=(lambda: True) if kind == 'cancel' else None)
    assert error.value.code == code


@pytest.mark.parametrize('fault', ['force', 'reaction', 'state', 'transition', 'source'])
def test_independent_quality_refuses_tampered_response(fault):
    definition = cascade()
    raw = deepcopy(solve_unilateral(definition))
    result = raw['results'][0]
    if fault == 'force': result['member_forces_n'][0] += 1
    if fault == 'reaction': result['support_reactions_n'][0][0] += 1
    if fault == 'state': result['member_active'][2] = True
    if fault == 'transition': result['history'][1]['trial_active'][3] = True
    if fault == 'source': raw['runtime_source_hash'] = 'sha256:'+'0'*64
    with pytest.raises(BackendError) as error: verify_unilateral(definition, raw)
    assert error.value.code == 'UNILATERAL_QUALITY_FAILED'


def canonical():
    document = column(1, axial=10, lateral=0)
    document['supports'] += [dict(node_id='n1', fixed_dofs=['UY', 'UZ', 'RX', 'RY', 'RZ'])]
    settings = CanonicalAxialSettings(id='axial', idealization='axial_only_from_eb_geometry/1',
        assignments=[dict(element_id='e0', behavior='compression_only')], case_ids=['case:1'],
        member_load_policy='reject_member_loads_and_active_self_weight',
        mass_policy='not_used_in_static_axial_analysis', geometric_policy='fixed_geometry_no_pdelta')
    return document, settings


def test_canonical_bridge_preserves_original_dofs_mass_and_source_section():
    document, settings = canonical()
    compiled = model(document)
    before = compiled.model_dump_json()
    receipt = run_canonical_unilateral(compiled, settings)
    assert compiled.model_dump_json() == before
    assert len(receipt.dof_keys) == 12 and receipt.member_ids == ('e0',)
    for i, (node, dof) in enumerate(receipt.dof_keys):
        expected = -10*3/(200e9*0.01) if (node, dof) == ('n1', 'UX') else 0
        assert receipt.results[0].displacements[i] == pytest.approx(expected, abs=1e-18)
    assert receipt.results[0].members[0].axial_force_n == pytest.approx(-10, abs=1e-12)
    assert receipt.quality.status == 'passed'


@pytest.mark.parametrize('fault,code', [('rotation', 'UNILATERAL_FREE_ROTATION'),
    ('assignment', 'UNILATERAL_ASSIGNMENT_COVERAGE'), ('weight', 'UNILATERAL_SELF_WEIGHT_UNSUPPORTED'),
    ('member_load', 'UNILATERAL_MEMBER_LOAD_UNSUPPORTED'), ('moment', 'UNILATERAL_MOMENT_UNSUPPORTED')])
def test_canonical_profile_refuses_unsupported_input_without_deleting_it(fault, code):
    document, settings = canonical()
    if fault == 'rotation': document['supports'][-1]['fixed_dofs'].remove('RX')
    if fault == 'assignment': settings = CanonicalAxialSettings.model_validate({
        **settings.model_dump(mode='json'), 'assignments': [dict(element_id='unknown', behavior='compression_only')]})
    if fault == 'weight':
        document['load_patterns'][0]['self_weight_multiplier'] = 1.0
        document['gravity'] = [0, 0, -9.81]
    if fault == 'member_load':
        document['loads'][0] = dict(id='load:1', kind='uniform_frame', pattern_id='pattern:1', target_id='e0', coordinate_system='global', value=[0, 1, 0])
    if fault == 'moment': document['loads'][0]['moment'] = [1, 0, 0]
    compiled = model(document)
    before = compiled.model_dump_json()
    with pytest.raises(BackendError) as error: freeze_canonical_axial(compiled, settings)
    assert error.value.code == code
    assert compiled.model_dump_json() == before


def test_genuine_four_state_cycle_matches_independent_three_dof_reference():
    from fea_backend.solvers.native.advanced3d.unilateral import AxialNumericalError
    data = json.loads((Path(__file__).resolve().parents[2]/'fixtures/unilateral-cycle.json').read_text())
    normals = [*np.eye(3), *np.asarray(data['normals'])]
    nodes = [dict(id=f'anchor:{i}',coordinates_m=(-n).tolist(),restrained=[True]*3) for i,n in enumerate(normals)]
    nodes.append(dict(id='tip',coordinates_m=[0,0,0],restrained=[False]*3))
    rigidities = [data['base']]*3 + data['stiffness']
    definition = UnilateralInput(nodes=nodes,members=[dict(id=f'member:{i}',node_i=f'anchor:{i}',node_j='tip',
        axial_rigidity_n=k*data['stiffness_scale'],behavior='bilateral' if i<3 else 'tension_only') for i,k in enumerate(rigidities)],
        cases=[dict(id='case:cycle',loads=[dict(node_id='tip',force_n=data['force'])])])
    # Every trial tangent has three explicit bilateral supports. The independent
    # 3x3 reference has a four-state cycle, not a singular or stationary branch.
    assert len(data['history'])-data['cycle_start'] == 4
    assert data['repeated'] == data['history'][data['cycle_start']]['trial']
    with pytest.raises(AxialNumericalError) as error: solve_unilateral(definition)
    d = error.value.diagnostic
    assert d.error_code == 'UNILATERAL_STATE_CYCLE'
    assert d.failed_iteration == d.completed_iterations == len(data['history']) == 7
    for row,expected in zip(d.history,data['history'],strict=True):
        assert row.trial_active_count == 3+sum(expected['trial'])
        assert row.active_count == 3+sum(expected['next'])
        changed = tuple(f'member:{i+3}' for i,(a,b) in enumerate(zip(expected['trial'],expected['next'],strict=True)) if a!=b)
        assert row.changed_member_ids == changed and row.changed_member_count == len(changed)>0
        n=np.asarray(data['normals']);active=np.asarray(expected['next']);u=np.asarray(expected['u'])
        residual=data['base']*u+n.T@(np.asarray(data['stiffness'])*active*(n@u))-data['force']
        assert row.residual_n == pytest.approx(float(np.max(np.abs(residual))),rel=1e-8,abs=1e-7)
    (completion_evidence('R17')/'four-state-cycle.json').write_text(json.dumps(dict(
        reference='Independent three-by-three tangent solves, deterministic physical axial network',
        cycle_length=4,reference_cycle_start=3,diagnostic=d.model_dump(mode='json'),successful_result=False),indent=2),encoding='utf-8')
