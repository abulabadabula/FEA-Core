import test from 'node:test';
import assert from 'node:assert/strict';
import { pDeltaDeformationScene } from '../src/features/fea/shared/pdeltaDeformation.ts';

function data() {
  const geometry = { basis: 'frozen_compiled_nodal_chords', nodes: [
    { analysis_id: 'a:1', source_id: 'node:1', coordinates: [10, 0, 0], translation_indices: [0, 1, 2] },
    { analysis_id: 'a:2', source_id: 'node:2', coordinates: [13, 0, 0], translation_indices: [6, 7, 8] },
  ], edges: [[0, 1]] };
  const value = { job_id: 'job', revision_id: 'revision', compiled_hash: 'compiled', artifact_checksum: 'checksum',
    case_id: 'case:1', geometry, translations: [[0, 0, 0], [-0.00002, 0.0001, 0]] };
  const status = { job: { kind: 'p_delta', state: 'succeeded', job_id: 'job' },
    source: { revision_id: 'revision', compiled_hash: 'compiled', settings: { case_ids: ['case:1'] } },
    output: { artifact: { checksum: 'checksum' }, geometry: structuredClone(geometry) } };
  return { value, status };
}

test('display uses frozen geometry and exact translations; scale leaves source data untouched', () => {
  const { value, status } = data(), before = structuredClone(value);
  const scene = pDeltaDeformationScene(value, status, 'case:1', 100);
  assert.equal(scene.geometry.nodes[1].coordinates[0], 13);
  assert.equal(scene.frame.translations[1][0], -0.00002);
  assert.equal(scene.scale, 100);
  assert.equal(scene.caseId, 'case:1');
  assert.deepEqual(value, before);
  assert.equal(pDeltaDeformationScene(value, status, 'case:1', 0).scale, 0);
});

test('foreign jobs, revisions, checksums, compiled geometry and cases are refused', () => {
  for (const key of ['job_id', 'revision_id', 'compiled_hash', 'artifact_checksum', 'case_id']) {
    const { value, status } = data(); value[key] = 'other';
    assert.throws(() => pDeltaDeformationScene(value, status, 'case:1', 1), /BINDING/);
  }
  for (const change of [s => s.job.state = 'failed', s => s.job.kind = 'analysis', s => delete s.output.geometry,
    s => s.source.settings.case_ids = [], s => s.output.geometry.nodes[1].coordinates[0] = 999]) {
    const { value, status } = data(); change(status);
    assert.throws(() => pDeltaDeformationScene(value, status, 'case:1', 1), /BINDING/);
  }
});

test('malformed geometry, missing translations and unsafe display values are refused', () => {
  for (const change of [v => v.translations.pop(), v => v.translations[1][0] = Infinity,
    v => v.geometry.edges[0][1] = 99, v => v.geometry.nodes[1].analysis_id = 'a:1',
    v => v.geometry.nodes[1].translation_indices[0] = -1, v => v.geometry.nodes[1].coordinates[0] = 1e31]) {
    const { value, status } = data(); change(value); status.output.geometry = structuredClone(value.geometry);
    assert.throws(() => pDeltaDeformationScene(value, status, 'case:1', 1), /INVALID/);
  }
  for (const scale of [NaN, Infinity, -1, 1e6 + 1]) {
    const { value, status } = data();
    assert.throws(() => pDeltaDeformationScene(value, status, 'case:1', scale), /SCALE/);
  }
});
