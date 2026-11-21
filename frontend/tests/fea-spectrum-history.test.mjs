import test from 'node:test';
import assert from 'node:assert/strict';
import { checkSpectrumStatus, resolveSpectrumHistory } from '../src/lib/backend/spectrumHistory.ts';
import { loadAnalysisResult } from '../src/lib/backend/analysisResult.ts';

function fixture() {
  const selected = { kind: 'response_spectrum', project_id: 'project', job_id: 'spectrum', revision_id: 'revision', plan_id: 'plan', plan_hash: 'plan-hash', state: 'queued' };
  const status = { job: { ...selected, state: 'succeeded' }, source: { source_result_id: 'modal', source_raw_checksum: 'raw', query: { modal: { revision_id: 'revision', input_hash: 'input', compiled_hash: 'compiled', mesh_hash: 'mesh', implementation_hash: 'implementation' } } } };
  const modal = { analysis: 'modal', quality: 'passed', result_id: 'modal', job_id: 'modal-job', revision_id: 'revision', plan_id: 'plan', provenance: { revision_hash: 'revision-hash', plan_hash: 'plan-hash', raw_checksum: 'raw', compiled_hash: 'compiled', mesh: { mesh_hash: 'mesh' }, implementation_hash: 'implementation', quality: { input_hash: 'input' } } };
  const parent = { ...selected, kind: 'analysis', job_id: 'modal-job', state: 'succeeded' };
  const revision = { metadata: { revision_id: 'revision', content_hash: 'revision-hash' }, canonical_model: { dimension: 3 } };
  const calls = [];
  const api = { spectrumStatus: async (...a) => { calls.push(['status', a[1]]); return status; }, modalSummary: async (...a) => { calls.push(['modal', a[1]]); return modal; }, job: async (...a) => { calls.push(['job', a[1]]); return parent; }, revision: async (...a) => { calls.push(['revision', a[1]]); return revision; } };
  return { selected, status, modal, parent, revision, api, calls };
}
test('spectrum history resolves its exact parent and accepts advanced job state', async () => {
  const f = fixture(); const result = await resolveSpectrumHistory(f.api, 'project', f.selected, 3, new AbortController().signal);
  assert.equal(result.parent.job_id, 'modal-job'); assert.equal(result.status.job.job_id, 'spectrum');
  assert.deepEqual(f.calls, [['status', 'spectrum'], ['modal', 'modal'], ['job', 'modal-job'], ['revision', 'revision']]);
});
test('typed spectrum status rejects cross-project/parent/job identities', () => {
  const f = fixture();
  for (const [project, parent, id] of [['other', 'modal', 'spectrum'], ['project', 'other', 'spectrum'], ['project', 'modal', 'other']]) assert.throws(() => checkSpectrumStatus(f.status, project, parent, id), /BINDING/);
});
test('history refuses altered frozen plan, raw, mesh and implementation bindings', async () => {
  for (const change of [f => f.status.job.plan_id = 'other', f => f.modal.result_id = 'other', f => f.modal.provenance.raw_checksum = 'other', f => f.modal.provenance.compiled_hash = 'other', f => f.modal.provenance.mesh.mesh_hash = 'other', f => f.modal.provenance.implementation_hash = 'other', f => f.modal.provenance.quality.input_hash = 'other', f => f.parent.project_id = 'other', f => f.parent.kind = 'response_spectrum', f => f.parent.state = 'failed', f => f.revision.metadata.content_hash = 'other']) {
    const f = fixture(); change(f); await assert.rejects(resolveSpectrumHistory(f.api, 'project', f.selected, 3, new AbortController().signal), /INVALID/);
  }
});
test('history refuses dimension mismatch and propagates missing/revoked parent reads', async () => {
  const f = fixture(); await assert.rejects(resolveSpectrumHistory(f.api, 'project', f.selected, 2, new AbortController().signal), /DIMENSION/);
  f.api.modalSummary = async () => { throw Error('RESOURCE_NOT_FOUND'); };
  await assert.rejects(resolveSpectrumHistory(f.api, 'project', f.selected, 3, new AbortController().signal), /RESOURCE_NOT_FOUND/);
});
test('spectrum/export jobs never enter the ordinary result descriptor path', async () => {
  for (const kind of ['response_spectrum', 'result_export', 'spectrum_export']) {
    let called = false;
    await assert.rejects(loadAnalysisResult({ resultDescriptor: async () => { called = true; } }, 'project', { kind }, {}, new AbortController().signal), /TYPED_WORKFLOW/);
    assert.equal(called, false);
  }
});
