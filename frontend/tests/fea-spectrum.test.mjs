import test from 'node:test';
import assert from 'node:assert/strict';
import { parseSpectrum, checkSpectrumPage } from '../src/lib/backend/spectrumView.ts';

const settings = () => ({ id: 'spectrum:1', excitations: [{ direction: 'UY', function: { id: 'curve:1', kind: 'response_spectrum', damping: .05, points: [[0, 1], [2, 1]] }, scale_m_s2: 2, extrapolation: 'reject' }], modal_combination: 'CQC', direction_combination: 'SRSS', minimum_mass_ratio: .9, insufficient_mass: 'reject' });
test('spectrum import preserves SI scale once and explicitly normalizes ordinate/interpolation', () => {
  const value = parseSpectrum(JSON.stringify(settings()));
  assert.equal(value.excitations[0].scale_m_s2, 2);
  assert.equal(value.excitations[0].ordinate, 'dimensionless_pseudo_acceleration');
  assert.equal(value.excitations[0].interpolation, 'linear_period');
  assert.deepEqual(parseSpectrum(JSON.stringify(value)), value);
});
test('spectrum editor refuses invalid physics, duplicate directions and unsupported methods', () => {
  for (const change of [s => s.excitations.push(s.excitations[0]), s => s.excitations[0].scale_m_s2 = 0, s => s.excitations[0].function.damping = 1, s => s.excitations[0].function.points[1][0] = 0, s => s.excitations[0].function.points[0][1] = -1, s => s.excitations[0].extrapolation = 'auto', s => s.excitations[0].ordinate = 'g', s => s.direction_combination = '100/30', s => s.minimum_mass_ratio = 0, s => delete s.insufficient_mass, s => s.id = '1bad']) {
    const s = settings(); change(s); assert.throws(() => parseSpectrum(JSON.stringify(s)));
  }
});
test('spectrum editor enforces byte and point budgets while accepting zero damping', () => {
  const s = settings(); s.excitations[0].function.damping = 0;
  assert.equal(parseSpectrum(JSON.stringify(s)).excitations[0].function.damping, 0);
  s.excitations[0].function.points = Array.from({ length: 10001 }, (_, i) => [i, 1]);
  assert.throws(() => parseSpectrum(JSON.stringify(s)), /EXCITATION/);
  assert.throws(() => parseSpectrum(' '.repeat(1048577)), /TOO_LARGE/);
});
function result() {
  const s = parseSpectrum(JSON.stringify(settings()));
  const status = { job: { job_id: 'job', state: 'succeeded' }, source: { source_result_id: 'modal', query: { settings: s } }, output: { artifact: { checksum: 'checksum' } } };
  const page = { job_id: 'job', source_result_id: 'modal', settings: structuredClone(s), direction_mass_ratios: [1], artifact_checksum: 'checksum', simultaneous_signed_vector: false, rows: [{ index: 0, channel: { entity_id: 'base', field: 'support_resultant', component: 'FY', unit: 'N' }, peak: 2000, directional_peaks: [2000] }], next_offset: null };
  return { status, page };
}
test('spectrum pages preserve scalar float64 peaks and reject stale provenance', () => {
  const r = result(); checkSpectrumPage(r.page, r.status, 0);
  assert.equal(r.page.rows[0].peak, 2000);
  for (const change of [p => p.job_id = 'other', p => p.source_result_id = 'other', p => p.artifact_checksum = 'other', p => p.settings.excitations[0].scale_m_s2 = 9.81, p => p.simultaneous_signed_vector = true, p => p.direction_mass_ratios = []]) {
    const p = structuredClone(r.page); change(p); assert.throws(() => checkSpectrumPage(p, r.status, 0), /BINDING/);
  }
});
test('spectrum pages reject cursor gaps, invalid scalar values and response overflows', () => {
  const r = result();
  for (const change of [p => p.rows[0].index = 1, p => p.rows[0].peak = NaN, p => p.rows[0].directional_peaks = [], p => p.next_offset = 0, p => p.rows[0].directional_peaks[0] = -1]) {
    const p = structuredClone(r.page); change(p); assert.throws(() => checkSpectrumPage(p, r.status, 0), /CURSOR/);
  }
  r.page.rows = Array.from({ length: 101 }, (_, i) => ({ ...r.page.rows[0], index: i }));
  assert.throws(() => checkSpectrumPage(r.page, r.status, 0), /BINDING/);
});
