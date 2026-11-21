import test from 'node:test';
import assert from 'node:assert/strict';
import { pDeltaMemberScene, pDeltaActionComponents } from '../src/features/fea/shared/pdeltaMember.ts';

function data() {
  const member = { source_id: 'frame:1', analysis_id: 'an:1', node_indices: [0, 1], response_start: 198,
    local_axes: [[0, 1, 0], [-1, 0, 0], [0, 0, 1]] };
  const page = { job_id: 'job', revision_id: 'revision', compiled_hash: 'compiled', artifact_checksum: 'checksum', case_id: 'case:1', member,
    rows: Array.from({ length: 12 }, (_, i) => ({ index: 198+i, value: i < 6 ? 10 : -20,
      channel: { entity_id: 'frame:1', analysis_entity_id: 'an:1', field: 'member_generalized_end_action',
        component: `${i < 6 ? 'I' : 'J'}:${pDeltaActionComponents[i % 6]}`, unit: i % 6 < 3 ? 'N' : 'N*m' } })) };
  const status = { job: { kind: 'p_delta', state: 'succeeded', job_id: 'job' },
    source: { revision_id: 'revision', compiled_hash: 'compiled', settings: { case_ids: ['case:1'] } },
    output: { artifact: { checksum: 'checksum' }, members: [structuredClone(member)], geometry: {
      basis: 'frozen_compiled_nodal_chords', nodes: [{ coordinates: [0, 0, 0] }, { coordinates: [0, 3, 0] }], edges: [[0, 1]] } } };
  return { page, status };
}

test('rotated local ordinate preserves exact signed end values without interpolation or mutation', () => {
  const { page, status } = data(), before = structuredClone({ page, status });
  const scene = pDeltaMemberScene(page, status, 'FX', 1, 'y');
  assert.equal(scene.unit, 'N'); assert.equal(scene.lines.length, 3); assert.deepEqual(scene.markers, []);
  assert.deepEqual(scene.lines[1].points, [[0, 0, 0], [-0.375, 0, 0]]);
  assert.deepEqual(scene.lines[2].points, [[0, 3, 0], [0.75, 3, 0]]);
  assert.deepEqual(scene.range, [-20, 10]);
  assert.deepEqual({ page, status }, before);
  const moments = pDeltaMemberScene(page, status, 'MZ', 1, 'z');
  assert.equal(moments.unit, 'N*m'); assert.deepEqual(moments.lines[1].points[1], [0, 0, 0.375]);
  assert.equal(pDeltaMemberScene(page, status, 'FX', 0, 'y').displayFactor, 0);
});

test('foreign result bindings, incorrect end channels, units and offsets are refused', () => {
  for (const change of [p => p.job_id = 'other', p => p.revision_id = 'other', p => p.compiled_hash = 'other',
    p => p.artifact_checksum = 'other', p => p.case_id = 'other', p => p.member.source_id = 'other',
    p => p.rows[0].channel.analysis_entity_id = 'other', p => p.rows[0].channel.component = 'J:FX',
    p => p.rows[0].channel.unit = 'kN', p => p.rows[0].index = 0, p => p.rows.pop()]) {
    const { page, status } = data(); change(page);
    assert.throws(() => pDeltaMemberScene(page, status, 'FX', 1, 'y'), /INVALID/);
  }
});

test('unsafe display scales, values, axes and node mappings are refused', () => {
  for (const scale of [-1, Infinity, NaN, 1e6 + 1]) {
    const { page, status } = data(); assert.throws(() => pDeltaMemberScene(page, status, 'FX', scale, 'y'), /INVALID/);
  }
  for (const change of [p => p.rows[0].value = Infinity, p => p.member.node_indices[1] = 99,
    p => p.member.local_axes[2][2] = -1, p => p.member.local_axes[1][0] = 2]) {
    const { page, status } = data(); change(page); status.output.members = [structuredClone(page.member)];
    assert.throws(() => pDeltaMemberScene(page, status, 'FX', 1, 'y'), /INVALID/);
  }
});
