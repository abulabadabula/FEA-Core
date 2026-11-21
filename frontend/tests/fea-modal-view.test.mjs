import test from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from 'three';
import { loadModalGeometry, modalBinding, modalGeometry, modalPhase, modalPosition, canonical, TAU } from '../src/features/fea/shared/modalView.ts';
import { addModalObjects } from '../src/features/fea3d/modalObjects.ts';

const dofs = ['UX', 'UY', 'UZ', 'RX', 'RY', 'RZ'];
const source = () => ({ dimension: 3, nodes: [{ id: 'a', coordinates: [0, 0, 0] }, { id: 'b', coordinates: [3, 0, 0] }], elements: [{ id: 'beam', kind: 'frame3d', node_ids: ['a', 'b'] }] });
const rows = () => ['a', 'b'].flatMap((node_id, node) => dofs.map((dof, i) => ({ index: node * 6 + i, node_id, dof, unit: i < 3 ? '1' : '1/m', amplitude: node && i === 2 ? 1 : node && i === 4 ? -.5 : 0 })));
function fixture() {
  const overview = { analysis: 'modal', result_id: 'r', revision_id: 'v', provenance: { revision_hash: 'rh', plan_hash: 'ph', raw_checksum: 'raw', compiled_hash: 'ch', implementation_hash: 'ih', quality: { status: 'passed' }, summary: { physical_dofs: 12, shape_is_physical_displacement: false, normalization: 'max_translation_one; translation=1,rotation=1/m', modes: [{ mode_id: 'mode:1', frequency_hz: 1.5 }] } } };
  const revision = { metadata: { revision_id: 'v', content_hash: 'rh' }, canonical_model: source() };
  return { overview, revision, data: rows() };
}
function reader(f, pageSize = 6, mutate = () => {}) {
  return async query => {
    const end = Math.min(query.offset + pageSize, f.data.length);
    const page = { result_id: 'r', mode_id: query.mode_id, shape_is_physical_displacement: false, provenance: structuredClone(f.overview.provenance), rows: structuredClone(f.data.slice(query.offset, end)), next_offset: end === f.data.length ? null : end };
    mutate(page, query); return page;
  };
}
const signal = () => new AbortController().signal;
test('complete paged modes bind frozen source, provenance, units and immutable float64 data', async () => {
  const f = fixture(), before = JSON.stringify(f);
  const geometry = await loadModalGeometry(reader(f), f.overview, f.revision, 'mode:1', signal());
  assert.deepEqual(geometry.edges, [[0, 1]]); assert.equal(geometry.nodes[1].rows[4].amplitude, -.5);
  assert.deepEqual(modalPosition(geometry.nodes[1], 3, 10, Math.PI / 2), [3, 0, .3]);
  assert.equal(JSON.stringify(f), before);
});
test('mode/page/revision/quality/mass/mesh lineage never mixes', async () => {
  for (const change of [p => p.result_id = 'other', p => p.mode_id = 'mode:2', p => p.provenance.plan_hash = 'other', p => p.provenance.raw_checksum = 'other', p => p.provenance.summary.settings = { modes: 6 }, p => p.shape_is_physical_displacement = true]) {
    const f = fixture(); await assert.rejects(loadModalGeometry(reader(f, 6, change), f.overview, f.revision, 'mode:1', signal()), /BINDING_INVALID/);
  }
  const f = fixture(); f.overview.provenance.mesh = { mesh_hash: 'mesh' };
  await assert.rejects(loadModalGeometry(reader(f), f.overview, f.revision, 'mode:1', signal()), /MESH_UNAVAILABLE/);
  f.overview.provenance.mesh = null; f.revision.metadata.content_hash = 'edited';
  await assert.rejects(loadModalGeometry(reader(f), f.overview, f.revision, 'mode:1', signal()), /BINDING_INVALID/);
});
test('out of order, duplicate, nonfinite, wrong-unit, incomplete and stalled pages fail', async () => {
  for (const [change, code] of [[p => p.rows[0].index++, 'DOF_INVALID'], [p => p.rows[1].dof = 'UX', 'DOF_INVALID'], [p => p.rows[0].amplitude = NaN, 'DOF_INVALID'], [p => p.rows[0].unit = 'm', 'DOF_INVALID'], [p => p.next_offset = 0, 'CURSOR_INVALID'], [p => p.next_offset = null, 'INCOMPLETE']]) {
    const f = fixture(); await assert.rejects(loadModalGeometry(reader(f, 6, change), f.overview, f.revision, 'mode:1', signal()), new RegExp(code));
  }
});
test('missing physical translation channels and unknown FE nodes cannot be invented', () => {
  assert.throws(() => modalGeometry(source(), rows().filter(r => r.dof !== 'UX'), 'r', 'v', 'mode:1', 1), /TRANSLATIONS_UNAVAILABLE/);
  const values = rows(); values[0].node_id = 'generated:1'; assert.throws(() => modalGeometry(source(), values, 'r', 'v', 'mode:1', 1), /COMPILED_GEOMETRY_UNAVAILABLE/);
  const m = source(); m.elements[0] = { kind: 'surface', node_ids: ['a', 'b'], openings: [[1]] };
  assert.throws(() => modalGeometry(m, rows(), 'r', 'v', 'mode:1', 1), /MESH_UNAVAILABLE/);
});
test('mode normalization and complete row budgets remain authoritative', async () => {
  const f = fixture(); f.data.find(r => r.amplitude === 1).amplitude = .8;
  await assert.rejects(loadModalGeometry(reader(f), f.overview, f.revision, 'mode:1', signal()), /NORMALIZATION_INVALID/);
  f.overview.provenance.summary.physical_dofs = 6001;
  await assert.rejects(loadModalGeometry(reader(f), f.overview, f.revision, 'mode:1', signal()), /TOO_LARGE/);
});
test('aborted or denied reads produce no partial geometry', async () => {
  const f = fixture(), controller = new AbortController(); let requests = 0;
  await assert.rejects(loadModalGeometry(async q => { requests++; const p = await reader(f)(q); controller.abort(); return p; }, f.overview, f.revision, 'mode:1', controller.signal), /abort/i);
  assert.equal(requests, 1);
  await assert.rejects(loadModalGeometry(async () => { throw new Error('AUTH_INVALID'); }, f.overview, f.revision, 'mode:1', signal()), /AUTH_INVALID/);
});
test('display phase/rate and float32 GPU copies never change amplitudes or frozen coordinates', () => {
  const values = rows(), before = JSON.stringify(values), geometry = modalGeometry(source(), values, 'r', 'v', 'mode:1', 1);
  const motion = { playing: true, phase: Math.PI / 2, startedAt: 1000, rate: .5, amplitude: 10 };
  assert.ok(Math.abs(modalPhase(motion, 2000) - 3 * Math.PI / 2) < 1e-14);
  assert.equal(modalPhase({ ...motion, playing: false }, 5000), Math.PI / 2);
  const target = new THREE.Group(), update = addModalObjects(target, geometry);
  for (const phase of [0, Math.PI / 2, Math.PI, 3 * Math.PI / 2, TAU]) update(10, phase);
  assert.equal(JSON.stringify(values), before); assert.deepEqual(geometry.nodes[1].origin, [3, 0, 0]);
  assert.ok(target.children.every(o => o.geometry.attributes.position.array instanceof Float32Array));
});
test('provenance comparison is independent of JSON property order', () => {
  assert.equal(canonical({ x: 1, y: { z: [2, 3] } }), canonical({ y: { z: [2, 3] }, x: 1 }));
});
test('viewer cache scope includes identity, attempt, mass, mesh, implementation and revision', () => {
  const f = fixture(); f.overview.job_id = 'job';
  const before = modalBinding('user', 'project', 'job', f.overview, f.revision);
  assert.ok(before);
  for (const change of [v => v.attempt_id = 'new', v => v.provenance.implementation_hash = 'new', v => v.provenance.compiled_hash = 'new', v => v.provenance.mesh = { mesh_hash: 'new' }, v => v.provenance.summary.mass_definition = { element_self_mass: true }]) {
    const next = structuredClone(f.overview); change(next);
    assert.notEqual(modalBinding('user', 'project', 'job', next, f.revision), before);
  }
  assert.notEqual(modalBinding('other', 'project', 'job', f.overview, f.revision), before);
  assert.equal(modalBinding('user', 'project', 'other-job', f.overview, f.revision), '');
});
test('the complete 6000-DOF mode loads in six bounded pages without dropping channels', async () => {
  const f = fixture();
  f.revision.canonical_model = { dimension: 3,
    nodes: Array.from({ length: 1000 }, (_, i) => ({ id: `n${i}`, coordinates: [i, 0, 0] })),
    elements: Array.from({ length: 999 }, (_, i) => ({ id: `e${i}`, kind: 'frame3d', node_ids: [`n${i}`, `n${i + 1}`] })) };
  f.data = f.revision.canonical_model.nodes.flatMap((n, i) => dofs.map((dof, j) => ({ index: i * 6 + j, node_id: n.id, dof, unit: j < 3 ? '1' : '1/m', amplitude: dof === 'UZ' ? i / 999 : 0 })));
  f.overview.provenance.summary.physical_dofs = 6000;
  let calls = 0;
  const geometry = await loadModalGeometry(q => { calls++; assert.equal(q.limit, 1000); return reader(f, 1000)(q); }, f.overview, f.revision, 'mode:1', signal());
  assert.equal(calls, 6); assert.equal(geometry.nodes.length, 1000);
  assert.equal(geometry.nodes.reduce((n, node) => n + node.rows.length, 0), 6000);
  assert.deepEqual(geometry.nodes[999].translation, [0, 0, 1]);
});
test('oversized JSON pages are refused before any geometry is displayed', async () => {
  const f = fixture(); f.overview.provenance.quality.extra = 'x'.repeat(1048576);
  await assert.rejects(loadModalGeometry(reader(f), f.overview, f.revision, 'mode:1', signal()), /TOO_LARGE/);
});
