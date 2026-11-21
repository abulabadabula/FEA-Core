import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { waitingRejectionIsDefinite, beginWaitingAttempt, rejectWaitingAttempt, checkWaitingPlan, checkWaitingStatus, emptyWaitingDraft, finishWaitingPending, prepareWaitingPending, readWaitingDraft, readWaitingPending, resolveWaitingHistory, saveWaitingDraft } from '../src/lib/backend/spectrumWaiting.ts';
import { FEAApi } from '../src/lib/backend/api.ts';

const source = JSON.parse(readFileSync(new URL('../../backend/tests/fixtures/native-spectrum-exchange.json', import.meta.url))).metadata.source;
const key1 = '00000000-0000-4000-8000-000000000001', key2 = '00000000-0000-4000-8000-000000000002';
const scope = 'test-account:project:parent:plan';
const body = () => ({ expected_plan_hash: source.job.plan_hash, settings: structuredClone(source.source.query.settings), wall_time_seconds: 30, memory_mib: 512 });
const store = () => { const data = new Map(); return { getItem: k => data.get(k) ?? null, setItem: (k, v) => data.set(k, v) }; };
function fixture() {
  const parent = { ...structuredClone(source.job), kind: 'analysis', job_id: key2, state: 'queued' };
  const query = structuredClone(source.source.query), ref = query.modal;
  const waiting = { job: { ...structuredClone(source.job), state: 'queued' }, dependency: { version: 'fea-spectrum-dependency/1', source_job_id: parent.job_id, source_plan_hash: parent.plan_hash, query, wall_time_seconds: 30, memory_mib: 512 }, resolved: null, output: null };
  const plan = { plan: { plan_id: parent.plan_id, plan_hash: parent.plan_hash, revision_id: parent.revision_id, revision_hash: 'revision-hash', request: { kind: 'modal' }, execution: { modal: { analysis: structuredClone(ref.input), mass_hash: ref.mass_hash, modal_dependency_hash: ref.dependency_hash, compiled_hash: ref.compiled_hash, runtime_source_hash: ref.implementation_hash } } } };
  const revision = { metadata: { revision_id: parent.revision_id, content_hash: 'revision-hash' }, canonical_model: { dimension: 3 } };
  const api = { spectrumDependencyStatus: async () => waiting, job: async () => parent, frozenPlan: async () => plan, revision: async () => revision };
  return { parent, waiting, plan, revision, api };
}

test('drafts remain scoped, bounded and separate from a submission review', () => {
  const s = store(); assert.deepEqual(readWaitingDraft(s, scope), emptyWaitingDraft());
  const draft = { text: JSON.stringify(body().settings), wall: '30', memory: '512' };
  saveWaitingDraft(s, scope, draft); assert.deepEqual(readWaitingDraft(s, scope), draft);
  assert.deepEqual(readWaitingDraft(s, scope + ':other'), emptyWaitingDraft());
  assert.throws(() => saveWaitingDraft(s, scope, { ...draft, text: 'x'.repeat(1048577) }), /STORAGE/);
  s.setItem(scope + ':draft', JSON.stringify({ version: 1, scope: 'other', draft }));
  assert.throws(() => readWaitingDraft(s, scope), /STORAGE/);
});

test('lost acknowledgement recovers the exact body and key despite changed draft inputs', () => {
  const s = store(), original = body();
  const pending = prepareWaitingPending(s, scope, original, () => key1);
  assert.equal(beginWaitingAttempt(s, scope, key1), true);
  saveWaitingDraft(s, scope, { text: '{}', wall: '20', memory: '256' });
  assert.equal(prepareWaitingPending(s, scope, original, () => key2).key, key1);
  assert.equal(readWaitingPending(s, scope).body, JSON.stringify(original));
  assert.throws(() => prepareWaitingPending(s, scope, { ...original, wall_time_seconds: 20 }, () => key2), /RECOVERY_REQUIRED/);
  assert.equal(beginWaitingAttempt(s, scope, key1), false);
  const done = finishWaitingPending(s, scope, pending.key, source.job.job_id);
  assert.equal(done.key, key1); assert.equal(done.jobId, source.job.job_id);
  assert.throws(() => finishWaitingPending(s, scope, key2, source.job.job_id), /BINDING/);
  assert.throws(() => finishWaitingPending(s, scope, key1, key2), /BINDING/);
});

test('only a definitively rejected first attempt permits replacing an unacknowledged request', () => {
  const s = store(); prepareWaitingPending(s, scope, body(), () => key1);
  assert.equal(beginWaitingAttempt(s, scope, key1), true);
  rejectWaitingAttempt(s, scope, key1);
  assert.equal(readWaitingPending(s, scope).rejected, true);
  assert.equal(prepareWaitingPending(s, scope, { ...body(), wall_time_seconds: 20 }, () => key2).key, key2);
  assert.equal(beginWaitingAttempt(s, scope, key2), true);
  // An ambiguous send is never treated as safely rejected by a later retry.
  assert.equal(beginWaitingAttempt(s, scope, key2), false);
});

test('corrupt journals and invalid resource requests never become recoverable sends', () => {
  for (const change of [v => v.scope = 'other', v => v.key = 'bad', v => v.jobId = 'bad', v => v.body = '{}', v => v.rejected = true]) {
    const s = store(), p = prepareWaitingPending(s, scope, body(), () => key1); change(p);
    s.setItem(scope + ':submission', JSON.stringify(p));
    assert.throws(() => readWaitingPending(s, scope));
  }
  for (const invalid of [0, 121, NaN]) assert.throws(() => prepareWaitingPending(store(), scope, { ...body(), wall_time_seconds: invalid }, () => key1));
});

test('typed waiting status binds the actual parent and its frozen mass/mesh/implementation', () => {
  const f = fixture(); checkWaitingPlan(f.plan, f.parent, f.parent.project_id);
  checkWaitingStatus(f.waiting, f.parent, f.waiting.job.job_id, f.plan);
  for (const change of [f => f.waiting.dependency.source_job_id = key1, f => f.waiting.job.plan_id = 'other', f => f.waiting.job.project_id = 'other', f => f.waiting.dependency.query.modal.input.mass.nodal[0].mass_kg *= 2, f => f.waiting.dependency.query.modal.mass_hash = 'other', f => f.waiting.dependency.query.modal.mesh_hash = 'other', f => f.waiting.dependency.query.modal.implementation_hash = 'other', f => f.waiting.job.state = 'succeeded']) {
    const f = fixture(); change(f); assert.throws(() => checkWaitingStatus(f.waiting, f.parent, f.waiting.job.job_id, f.plan), /INVALID/);
  }
});

test('pending history resolves the actual modal parent and refuses wrong revision or revoked reads', async () => {
  const f = fixture(), signal = new AbortController().signal;
  const result = await resolveWaitingHistory(f.api, f.parent.project_id, f.waiting.job, 3, signal);
  assert.equal(result.parent.job_id, key2);
  f.revision.metadata.content_hash = 'changed';
  await assert.rejects(resolveWaitingHistory(f.api, f.parent.project_id, f.waiting.job, 3, signal), /PARENT_INVALID/);
  const denied = fixture(); denied.api.frozenPlan = async () => { throw Error('AUTH_INVALID'); };
  await assert.rejects(resolveWaitingHistory(denied.api, denied.parent.project_id, denied.waiting.job, 3, signal), /AUTH_INVALID/);
});

test('HTTP waiting admission preserves the frozen body and opaque idempotency key', async t => {
  const original = globalThis.fetch; t.after(() => { globalThis.fetch = original; });
  globalThis.fetch = async (url, init) => {
    assert.ok(url.pathname.endsWith(`/analysis-jobs/${key2}/spectrum-dependencies`));
    assert.equal(init.headers.get('Idempotency-Key'), key1);
    assert.equal(init.headers.get('Authorization'), 'Bearer TEST_ONLY');
    assert.deepEqual(JSON.parse(init.body), body());
    return new Response('{}', { status: 202 });
  };
  await new FEAApi('http://127.0.0.1:8000', () => 'TEST_ONLY').submitWaitingSpectrum(source.job.project_id, key2, body(), key1);
});


test('an explicitly retried failed or cancelled task gets a fresh key while unknown and live tasks stay protected', () => {
  const s = store(); prepareWaitingPending(s, scope, body(), () => key1);
  assert.throws(() => prepareWaitingPending(s, scope, body(), () => key2, { job: { job_id: source.job.job_id, state: 'cancelled' } }), /BINDING/);
  finishWaitingPending(s, scope, key1, source.job.job_id);
  assert.throws(() => prepareWaitingPending(s, scope, body(), () => key2, { job: { job_id: source.job.job_id, state: 'running' } }), /BINDING/);
  const replacement = prepareWaitingPending(s, scope, body(), () => key2, { job: { job_id: source.job.job_id, state: 'cancelled' } });
  assert.equal(replacement.key, key2); assert.equal(replacement.jobId, null);
});


test('only known pre-commit rejections release an uncertain body; post-commit auth/read failures retain it', () => {
  for (const [code, status] of [['AUTH_INVALID', 401], ['ACTION_FORBIDDEN', 403], ['RESOURCE_NOT_FOUND', 404], ['IDEMPOTENCY_CONFLICT', 409], ['DB_CONSTRAINT_VIOLATION', 422], ['NETWORK_FAILURE', 503]]) assert.equal(waitingRejectionIsDefinite(code, status), false);
  assert.equal(waitingRejectionIsDefinite('REQUEST_SCHEMA_INVALID', 422), true);
  assert.equal(waitingRejectionIsDefinite('SPECTRUM_REVIEW_CONFLICT', 409), true);
  assert.equal(waitingRejectionIsDefinite('PLAN_LIMITS_CHANGED', 503), false);
});
