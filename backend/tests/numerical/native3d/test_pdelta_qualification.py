"""Independent beam-column formulas and a bounded axial size increment; no vendor solver."""

import json
import math
from time import perf_counter

import pytest

from fea_backend.domain.advanced3d import PDeltaSettings
from fea_backend.errors import BackendError
from fea_backend.postprocessing.pdelta_quality import verify_pdelta
from fea_backend.solvers.native.advanced3d.pdelta import solve_pdelta
from tests.evidence import completion_evidence
from tests.numerical.native3d.test_advanced3d import column, model, index


@pytest.mark.parametrize('segments', [4, 16])
@pytest.mark.parametrize('critical_ratio', [-0.4, 0.0, 0.2, 0.6])
def test_beam_column_closed_form_matrix(segments, critical_ratio):
    length, force, ei = 3.0, 1000.0, 200e9 * 8e-6
    critical = math.pi**2 * ei / (4 * length**2)
    axial = critical_ratio * critical
    document = column(segments, axial, force)
    # This closed form is for bending in the XY plane. The original section
    # has half the rigidity out of plane; explicitly brace that unused plane.
    document['supports'] += [dict(node_id=f'n{i}', fixed_dofs=['UZ', 'RY']) for i in range(1, segments+1)]
    compiled = model(document)
    settings = PDeltaSettings(case_ids=('case:1',), load_steps=4)
    start = perf_counter()
    results = solve_pdelta(compiled, settings)
    value = results[0].displacements[index(compiled, f'n{segments}', 'UY')]
    if axial > 0:
        k = math.sqrt(axial / ei)
        expected = force / axial * (math.tan(k * length) / k - length)
    elif axial < 0:
        k = math.sqrt(-axial / ei)
        expected = force / (-axial) * (length - math.tanh(k * length) / k)
    else:
        expected = force * length**3 / (3 * ei)
    # Predeclared discretization bounds; do not tune to observed responses.
    tolerance = 3e-4 if segments == 4 else 2e-6
    assert value == pytest.approx(expected, rel=tolerance)
    assert results[0].support_reactions[index(compiled, 'n0', 'UY')] == pytest.approx(-force, rel=1e-10)
    quality = verify_pdelta(compiled, settings, results)
    assert quality.status == 'passed'
    (completion_evidence('R16') / f'beam-column-{segments}-{critical_ratio}.json').write_text(json.dumps(dict(
        segments=segments, critical_ratio=critical_ratio, expected=expected, actual=value,
        relative_error=abs(value-expected)/abs(expected), declared_relative_tolerance=tolerance,
        seconds=perf_counter()-start, quality=quality.model_dump(mode='json')), indent=2), encoding='utf-8')


@pytest.mark.parametrize('segments', [32, 80])
def test_bounded_axial_size_increment(segments):
    length, axial, ea = 3.0, 15000.0, 200e9 * 0.01
    document = column(segments, axial, 0)
    document['supports'] += [dict(node_id=f'n{i}', fixed_dofs=['UY', 'UZ', 'RX', 'RY', 'RZ']) for i in range(1, segments+1)]
    compiled = model(document)
    settings = PDeltaSettings(case_ids=('case:1',), load_steps=3)
    start = perf_counter()
    results = solve_pdelta(compiled, settings)
    value = results[0].displacements[index(compiled, f'n{segments}', 'UX')]
    assert value == pytest.approx(-axial * length / ea, rel=1e-10)
    quality = verify_pdelta(compiled, settings, results)
    assert quality.status == 'passed'
    (completion_evidence('R16') / f'axial-scale-{segments}.json').write_text(json.dumps(dict(
        segments=segments, physical_dofs=len(compiled.dof_map.entries), free_axial_dofs=segments,
        expected=-axial*length/ea, actual=value, seconds=perf_counter()-start,
        quality=quality.model_dump(mode='json'), scope='Axial-only supported chain; not a general full-capacity scale qualification'), indent=2), encoding='utf-8')



@pytest.mark.parametrize('segments', [4, 16])
def test_unbraced_weaker_axis_buckling_is_refused(segments):
    strong_critical = math.pi**2 * (200e9 * 8e-6) / (4 * 3.0**2)
    compiled = model(column(segments, 0.6 * strong_critical, 1000.0))
    # Iy=0.5*Iz: 0.6 of the strong-axis load is 1.2 of the weak-axis load.
    with pytest.raises(BackendError) as error:
        solve_pdelta(compiled, PDeltaSettings(case_ids=('case:1',), load_steps=4))
    assert error.value.code == 'ADVANCED_INSTABILITY'
    trace = error.value.diagnostic
    assert trace.case_id == 'case:1' and trace.failed_step == 4
    assert trace.last_converged_step == 3 and trace.failed_iteration >= 1
    assert trace.failure_phase in {'initial_force_assembly', 'reduced_solve', 'updated_assembly', 'final_stability_check'}
    assert trace.failed_matrix_metrics == 'unavailable'
    (completion_evidence('R16') / f'weak-axis-refusal-{segments}.json').write_text(json.dumps(dict(
        segments=segments, strong_axis_ratio=0.6, weak_axis_ratio=1.2,
        expected_refusal='ADVANCED_INSTABILITY', actual_refusal=error.value.code,
        successful_response_returned=False, diagnostic=trace.model_dump(mode='json')), indent=2), encoding='utf-8')
