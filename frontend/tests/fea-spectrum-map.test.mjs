import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { loadSpectrumMap, buildSpectrumMap, spectrumPeakColor } from '../src/lib/backend/spectrumMap.ts';
import { modalGeometryChecksum } from '../src/features/fea/shared/modalView.ts';

const exchange = JSON.parse(readFileSync(new URL('../../backend/tests/fixtures/native-spectrum-exchange.json', import.meta.url)));
async function fixture() {
  const status = structuredClone(exchange.metadata.source), ref = status.source.query.modal;
  const geometry = { schema_version: 'fea-modal-geometry/1', coordinate_system: 'global', length_unit: 'm', compiled_hash: ref.compiled_hash, mesh_hash: null,
    nodes: [1, 2].map(i => ({ node_id: `node:${i}`, analysis_id: `compiled:${i}`, source_id: `node:${i}`, coordinates: [i === 1 ? 0 : 3, 0, 0], dofs: ['UX', 'UY', 'UZ', 'RX', 'RY', 'RZ'] })),
    elements: [{ analysis_id: 'compiled:beam', source_id: 'frame:1', input_id: 'frame:1', kind: 'frame3d', node_ids: ['node:1', 'node:2'] }], rigid_links: [] };
  const modal = { analysis: 'modal', quality: 'passed', result_id: status.source.source_result_id, revision_id: status.job.revision_id, plan_id: status.job.plan_id, job_id: 'modal-job', attempt_id: 'modal-attempt', provenance: { compiled_hash: ref.compiled_hash, implementation_hash: ref.implementation_hash, plan_hash: status.job.plan_hash, revision_hash: 'revision-hash', raw_checksum: status.source.source_raw_checksum, mesh: null, quality: { input_hash: ref.input_hash } } };
  const p = modal.provenance;
  const packet = { result_id: modal.result_id, revision_id: modal.revision_id, plan_id: modal.plan_id, job_id: modal.job_id, attempt_id: modal.attempt_id, compiled_hash: p.compiled_hash, implementation_hash: p.implementation_hash, plan_hash: p.plan_hash, revision_hash: p.revision_hash, raw_checksum: p.raw_checksum, mesh_hash: null, shape_is_physical_displacement: false, geometry, geometry_hash: await modalGeometryChecksum(geometry) };
  const result = structuredClone(exchange.receipt.raw.result);
  const rows = result.channels.map((channel, index) => ({ index, channel, peak: result.peaks[index], directional_peaks: result.directions.map(d => d.peaks[index]) }));
  let calls = 0;
  const api = { spectrumStatus: async () => status, modalGeometry: async () => packet,
    spectrumPeaks: async (_project, _job, q) => {
      calls++;
      const selected = rows.slice(q.offset, q.offset + 7);
      return { job_id: status.job.job_id, source_result_id: modal.result_id, settings: status.source.query.settings, artifact_checksum: status.output.artifact.checksum, simultaneous_signed_vector: false, rows: selected, next_offset: q.offset + selected.length < rows.length ? q.offset + selected.length : null, direction_mass_ratios: result.directions.map(d => d.mass_ratio), warnings: ['Retained test coverage warning'] };
    } };
  return { status, modal, packet, rows, api, calls: () => calls };
}
const signal = () => new AbortController().signal;
const load = (f, s = signal()) => loadSpectrumMap(f.api, f.status.job.project_id, f.status, f.modal, 'UY', s);

test('map preserves exact scalar peaks on frozen undeformed coordinates across all pages', async () => {
  const f = await fixture(), before = JSON.stringify(f.packet.geometry), map = await load(f);
  assert.equal(f.calls(), 8);
  assert.deepEqual(map.nodes.map(n => n.position), [[0, 0, 0], [3, 0, 0]]);
  const expected = 2000 / (3 * 200e9 * 8e-6 / 3 ** 3);
  assert.ok(Math.abs(map.nodes[1].row.peak - expected) / expected < 1e-10);
  assert.equal(map.nodes[1].row, f.rows[7]);
  assert.equal(map.maximum, map.nodes[1].row.peak);
  assert.deepEqual(map.edges, [[0, 1]]);
  assert.deepEqual(map.warnings, ['Retained test coverage warning']);
  assert.equal(JSON.stringify(f.packet.geometry), before);
});

test('cross-project, altered parent/raw/geometry and unavailable historical geometry refuse', async () => {
  for (const change of [f => f.status.job.project_id = 'other', f => f.modal.provenance.raw_checksum = 'other', f => f.packet.attempt_id = 'other', f => f.packet.geometry.nodes[1].coordinates[0] = 99, f => f.packet.geometry = null]) {
    const f = await fixture(); const project = f.status.job.project_id; change(f);
    await assert.rejects(loadSpectrumMap(f.api, project, f.status, f.modal, 'UY', signal()), /BINDING|PARENT|CHECKSUM|GEOMETRY_REQUIRED/);
  }
});

test('invalid cursor, changing coverage and bad statistical data refuse without a partial map', async () => {
  for (const change of [p => p.next_offset = 0, p => p.rows[0].peak = -1, p => p.rows[0].directional_peaks = [], p => p.simultaneous_signed_vector = true]) {
    const f = await fixture(), read = f.api.spectrumPeaks;
    f.api.spectrumPeaks = async (...args) => { const p = await read(...args); change(p); return p; };
    await assert.rejects(load(f), /CURSOR|BINDING/);
  }
  const f = await fixture(), read = f.api.spectrumPeaks;
  f.api.spectrumPeaks = async (...args) => { const p = await read(...args); if (args[2].offset) p.warnings = ['changed']; return p; };
  await assert.rejects(load(f), /COVERAGE/);
});

test('duplicate, unmapped, mislabeled or nonfinite nodal channels refuse; missing values remain unavailable', async () => {
  for (const change of [r => r.push(structuredClone(r[7])), r => r[7].channel.entity_id = 'unmapped', r => r[7].channel.analysis_entity_id = 'wrong', r => r[7].channel.unit = 'rad', r => r[7].peak = NaN]) {
    const f = await fixture(); change(f.rows);
    assert.throws(() => buildSpectrumMap(f.packet.geometry, f.rows, f.status, 'UY', f.packet.geometry_hash), /CHANNEL/);
  }
  const f = await fixture();
  const map = buildSpectrumMap(f.packet.geometry, f.rows.filter(r => r.index !== 1), f.status, 'UY', f.packet.geometry_hash);
  assert.equal(map.nodes[0].row, null);
  assert.equal(spectrumPeakColor(null, map.maximum), '#94a3b8');
  assert.notEqual(spectrumPeakColor(0, 0), spectrumPeakColor(null, 0));
});

test('oversized topology and missing endpoints refuse before rendering', async () => {
  const f = await fixture();
  f.packet.geometry.elements[0].node_ids[1] = 'missing';
  assert.throws(() => buildSpectrumMap(f.packet.geometry, f.rows, f.status, 'UY', 'hash'), /TOPOLOGY/);
  f.packet.geometry.nodes = Array(1001).fill(f.packet.geometry.nodes[0]);
  assert.throws(() => buildSpectrumMap(f.packet.geometry, f.rows, f.status, 'UY', 'hash'), /TOO_LARGE/);
});

test('revocation, source changes after reading and cancellation never return display data', async () => {
  const f = await fixture(); let calls = 0;
  f.api.spectrumStatus = async () => { if (++calls > 1) throw Error('AUTH_INVALID'); return f.status; };
  await assert.rejects(load(f), /AUTH_INVALID/);
  const changed = await fixture(); let reads = 0;
  changed.api.spectrumStatus = async () => { const s = structuredClone(changed.status); if (++reads > 1) s.job.revision_id = 'changed'; return s; };
  await assert.rejects(load(changed), /BINDING/);
  const cancel = await fixture(), controller = new AbortController(), read = cancel.api.spectrumPeaks;
  cancel.api.spectrumPeaks = async (...args) => { const p = await read(...args); controller.abort(); return p; };
  await assert.rejects(load(cancel, controller.signal), { name: 'AbortError' });
});
