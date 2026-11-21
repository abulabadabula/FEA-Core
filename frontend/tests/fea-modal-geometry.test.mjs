import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { nativeEvidence } from './native-evidence.mjs';
import { modalGeometryChecksum, loadModalGeometry } from '../src/features/fea/shared/modalView.ts';

const fixture = JSON.parse(readFileSync(nativeEvidence('R12', 'geometry-fixtures.json'), 'utf8'));
function data() {
  const geometry = structuredClone(fixture.geometry);
  const rows = geometry.nodes.flatMap((n, i) => n.dofs.map(dof => ({ node_id: n.node_id, dof, amplitude: i === geometry.nodes.length - 1 && dof === 'UZ' ? 1 : 0, unit: dof.startsWith('U') ? '1' : '1/m' }))).map((r, index) => ({ ...r, index }));
  const overview = { result_id: 'r', job_id: 'j', revision_id: 'v', plan_id: 'p', attempt_id: 'a', analysis: 'modal', provenance: { revision_hash: 'rh', plan_hash: 'ph', compiled_hash: geometry.compiled_hash, implementation_hash: 'ih', raw_checksum: 'raw', mesh: null, quality: { status: 'passed' }, summary: { normalization: 'max_translation_one; translation=1,rotation=1/m', shape_is_physical_displacement: false, physical_dofs: rows.length, modes: [{ mode_id: 'mode:1', frequency_hz: 1 }] } } };
  const revision = { metadata: { revision_id: 'v', content_hash: 'rh' }, canonical_model: { dimension: 3, nodes: [{ id: 'current:other', coordinates: [999, 0, 0] }], elements: [] } };
  const packet = { result_id: 'r', job_id: 'j', revision_id: 'v', plan_id: 'p', attempt_id: 'a', revision_hash: 'rh', plan_hash: 'ph', compiled_hash: geometry.compiled_hash, implementation_hash: 'ih', raw_checksum: 'raw', mesh_hash: null, shape_is_physical_displacement: false, geometry, geometry_hash: fixture.checksum };
  const read = async q => ({ result_id: 'r', mode_id: q.mode_id, provenance: overview.provenance, shape_is_physical_displacement: false, rows, next_offset: null });
  return { geometry, rows, overview, revision, packet, read };
}
const signal = () => new AbortController().signal;
test('Python and JavaScript hash the same frozen float64 geometry bytes', async () => {
  const before = JSON.stringify(fixture.geometry);
  assert.equal(await modalGeometryChecksum(fixture.geometry), fixture.checksum);
  assert.equal(JSON.stringify(fixture.geometry), before);
});
test('compiled nodes, elastic endpoints and rigid links use frozen coordinates, not source ordering', async () => {
  const d = data(); const view = await loadModalGeometry(d.read, d.overview, d.revision, 'mode:1', signal(), async () => d.packet);
  assert.equal(view.mappingSource, 'compiled'); assert.equal(view.mappingHash, fixture.checksum);
  const faces = view.nodes.filter(n => n.generatedForMember);
  assert.deepEqual(faces.map(n => n.origin), [[2, 0, 3], [4, 0, 3]]);
  assert.equal(view.edges.length, 7); assert.ok(view.elements.some(e => e.sourceId === 'frame:1'));
  assert.ok(!view.nodes.some(n => n.id === 'current:other'));
});
test('mismatched identity, mesh, implementation or changed coordinates cannot fall back to guessed geometry', async () => {
  for (const change of [d => d.packet.attempt_id = 'other', d => d.packet.mesh_hash = 'other', d => d.packet.implementation_hash = 'other', d => d.geometry.nodes[0].coordinates[0] += 1]) {
    const d = data(); change(d);
    await assert.rejects(loadModalGeometry(d.read, d.overview, d.revision, 'mode:1', signal(), async () => d.packet), /BINDING_INVALID|CHECKSUM_INVALID/);
  }
});
test('geometry authorization failure clears the read instead of selecting legacy source geometry', async () => {
  const d = data(); await assert.rejects(loadModalGeometry(d.read, d.overview, d.revision, 'mode:1', signal(), async () => { throw new Error('AUTH_INVALID'); }), /AUTH_INVALID/);
});
test('legacy results without stored geometry retain only the strict source-node path', async () => {
  const d = data(); d.packet.geometry = null; d.packet.geometry_hash = null;
  await assert.rejects(loadModalGeometry(d.read, d.overview, d.revision, 'mode:1', signal(), async () => d.packet), /COMPILED_GEOMETRY_UNAVAILABLE/);
});
