import test from 'node:test';
import assert from 'node:assert/strict';
import { APIError, FEAApi } from '../src/lib/backend/api.ts';
import { ModelLockService } from '../src/lib/backend/modelLock.ts';

function harness() {
  const deleted = new Set(), calls = [], jobs = [{ job_id: 'a', project_id: 'p', revision_id: 'r1', plan_id: 'plan1', kind: 'analysis', state: 'succeeded' }, { job_id: 'b', project_id: 'p', revision_id: 'r2', plan_id: 'plan2', kind: 'analysis', state: 'succeeded' }, { job_id: 'other-model', project_id: 'p', revision_id: 'foreign', kind: 'analysis', state: 'succeeded' }];
  const api = {
    modelRevisions: async () => ({ items: [{ model_id: 'm', revision_id: 'r1' }, { model_id: 'm', revision_id: 'r2' }], next_cursor: null }),
    modelAnalysisJobs: async () => ({ items: jobs, next_cursor: null }),
    resultDescriptors: async (_p, ids) => {
      calls.push(['read', ids, Date.now()]);
      return jobs.filter(job => ids.includes(job.job_id) && !deleted.has(job.job_id)).map(job => ({
        job_id: job.job_id, revision_id: job.revision_id, plan_id: job.plan_id, result_id: job.job_id,
        attempt_id: 'attempt-' + job.job_id, analysis: 'linear_static',
      }));
    },
    deleteAnalysisResult: async (_p, id) => { calls.push(['delete', id, Date.now()]); deleted.add(id); },
  };
  return { api, jobs, deleted, calls, service: new ModelLockService(api, 'p', 'm', false) };
}
test('server inspection scopes every result to the selected model revisions', async () => {
  const h = harness(), state = await h.service.inspect(new AbortController().signal);
  assert.deepEqual(state.results, ['a', 'b']); assert.equal(state.active, 0);
  assert.deepEqual(h.calls.map(c => c[1]), [['a', 'b']]);
});
test('unlock removes all selected model results, verifies deletion and leaves other models untouched', async () => {
  const h = harness(), progress = [];
  await h.service.unlock(new AbortController().signal, (done, total) => progress.push([done, total]));
  assert.deepEqual([...h.deleted], ['a', 'b']); assert.deepEqual(progress, [[0, 2], [1, 2], [2, 2]]);
  assert.equal((await h.service.inspect(new AbortController().signal)).results.length, 0);
  assert.equal(h.jobs.length, 3, 'job audit/idempotency records are retained');
});
test('running and advanced typed tasks prevent deletion', async () => {
  const h = harness(); h.jobs[0].state = 'running';
  await assert.rejects(h.service.unlock(new AbortController().signal, () => {}), /MODEL_ANALYSIS_RUNNING/);
  assert.equal(h.deleted.size, 0); h.jobs[0].state = 'succeeded'; h.jobs[1].kind = 'direct_history';
  await assert.rejects(h.service.unlock(new AbortController().signal, () => {}), /MODEL_HAS_TYPED_RESULTS/);
  assert.equal(h.deleted.size, 0);
});
test('cloud unlock retires scoped P-Delta outputs and preserves the job audit', async () => {
  const h = harness();
  h.jobs[1].kind = 'p_delta';
  h.api.pdeltaResultJobs = async (_project, jobs) => jobs.filter(id => id === 'b' && !h.deleted.has(id));
  h.api.deletePDeltaResult = async (_project, id) => h.deleted.add(id);
  const service = new ModelLockService(h.api, 'p', 'm', true);
  const before = await service.inspect(new AbortController().signal);
  assert.deepEqual(before.pdeltaResults, ['b']);
  assert.equal(before.unsupported, false);
  await service.unlock(new AbortController().signal, () => {});
  assert.deepEqual([...h.deleted], ['a', 'b']);
  assert.equal((await service.inspect(new AbortController().signal)).jobs.length, 2);
});
test('lost deletion acknowledgement is not treated as success; retry reconciles remaining results', async () => {
  const h = harness(), original = h.api.deleteAnalysisResult; let lose = true;
  h.api.deleteAnalysisResult = async (...args) => { await original(...args); if (lose) { lose = false; throw new TypeError('lost acknowledgement'); } };
  await assert.rejects(h.service.unlock(new AbortController().signal, () => {}), /lost acknowledgement/);
  assert.deepEqual([...h.deleted], ['a']); await h.service.unlock(new AbortController().signal, () => {});
  assert.deepEqual([...h.deleted], ['a', 'b']); assert.equal(h.calls.filter(c => c[0] === 'delete' && c[1] === 'a').length, 1);
});
test('new task during deletion prevents an unlocked success result', async () => {
  const h = harness(), original = h.api.deleteAnalysisResult;
  h.api.deleteAnalysisResult = async (...args) => { await original(...args); if (args[1] === 'b') h.jobs.push({ ...h.jobs[0], job_id: 'new', state: 'queued' }); };
  await assert.rejects(h.service.unlock(new AbortController().signal, () => {}), /MODEL_UNLOCK_NOT_CONFIRMED/);
});
test('authorization failures and cross-model metadata fail closed', async () => {
  const h = harness(); h.api.resultDescriptors = async () => { throw new APIError('AUTH_INVALID', 401); };
  await assert.rejects(h.service.unlock(new AbortController().signal, () => {}), /AUTH_INVALID/); assert.equal(h.deleted.size, 0);
  h.api.modelRevisions = async () => ({ items: [{ model_id: 'other', revision_id: 'r1' }], next_cursor: null });
  await assert.rejects(h.service.inspect(new AbortController().signal), /BINDING_INVALID/);
});
test('repeated cursors and cancellation do not start deletion', async () => {
  const h = harness(); h.api.modelRevisions = async () => ({ items: [], next_cursor: 'loop' });
  await assert.rejects(h.service.unlock(new AbortController().signal, () => {}), /CURSOR_STALLED/);
  const controller = new AbortController(); controller.abort(); await assert.rejects(h.service.unlock(controller.signal, () => {}));
  assert.equal(h.deleted.size, 0);
});
test('cloud deletion adds no delay above the shared API request budget', async context => {
  const h = harness(); context.mock.timers.enable({ apis: ['Date'], now: 1000000 });
  const service = new ModelLockService(h.api, 'p', 'm', true); let done = false;
  const flight = service.unlock(new AbortController().signal, () => {}).finally(() => { done = true; });
  for (let i = 0; i < 100 && !done; i++) { await new Promise(resolve => setImmediate(resolve)); }
  await flight; const writes = h.calls.filter(c => c[0] === 'delete'); assert.equal(writes.length, 2); assert.equal(writes[1][2],writes[0][2]);
});
test('existing result delete API uses authenticated DELETE and accepts its empty 204 response', async () => {
  const original = globalThis.fetch, calls = [];
  globalThis.fetch = async (url, options) => { calls.push({url:String(url),options}); return new Response(null,{status:204}); };
  try {
    await new FEAApi('http://127.0.0.1:1', () => 'local-fixture-only').deleteAnalysisResult('project', 'result');
    assert.equal(calls.length,1);assert.equal(calls[0].options.method,'DELETE');assert.equal(calls[0].options.headers.get('Authorization'),'Bearer local-fixture-only');assert.equal(new URL(calls[0].url).pathname,'/api/v1/projects/project/results/result');
  } finally { globalThis.fetch = original; }
});


test('fresh-session discovery retains scoped jobs and prefers the selected revision result', async () => {
  const h = harness();
  const state = await h.service.inspect(new AbortController().signal, true, 'r2');
  assert.deepEqual(state.jobs.map(j => j.job_id), ['b', 'a']);
  assert.deepEqual(state.available.map(v => v.job.job_id), ['b']);
  assert.equal(state.available[0].descriptor.revision_id, 'r2');
  assert.deepEqual(h.calls.map(c => c[1]), [['b', 'a']], 'one descriptor batch, ordered by preferred revision');
});
test('deleted results are skipped without dropping the task audit list', async () => {
  const h = harness(); h.deleted.add('b');
  const state = await h.service.inspect(new AbortController().signal, true, 'r2');
  assert.deepEqual(state.jobs.map(j => j.job_id), ['b', 'a']);
  assert.deepEqual(state.available.map(v => v.job.revision_id), ['r1']);
  assert.ok(!state.available.some(v => v.job.revision_id === 'r2'));
});

test('unlock reads available results in one batch before and one after deletion', async () => {
  const h = harness();
  h.deleted.add('b');
  await h.service.unlock(new AbortController().signal, () => {});
  assert.deepEqual(h.calls.map(([operation, ids]) => [operation, ids]), [
    ['read', ['a', 'b']], ['delete', 'a'], ['read', ['a', 'b']],
  ]);
});
