import test from 'node:test';
import assert from 'node:assert/strict';
import { emptySpectrumDraft, readSpectrumDraft, saveSpectrumDraft, readSpectrumPending, prepareSpectrumPending, finishSpectrumPending, beginSpectrumAttempt, rejectSpectrumAttempt } from '../src/lib/backend/spectrumSession.ts';

const key = '11111111-1111-4111-8111-111111111111', job = '22222222-2222-4222-8222-222222222222';
const body = () => ({ query: { settings: { id: 'spectrum:1' }, modal: { revision_id: 'revision' } }, expected_review_hash: 'review', wall_time_seconds: 30, memory_mib: 512 });
const store = () => { const values = new Map(); return { getItem: k => values.get(k) ?? null, setItem: (k, v) => values.set(k, v) }; };
test('local drafts preserve partial edits and stay scoped to account/project/parent', () => {
  const s = store(), draft = { text: '{incomplete', wall: '3', memory: '', jobId: '22' };
  saveSpectrumDraft(s, 'user1/project1/modal1', draft);
  assert.deepEqual(readSpectrumDraft(s, 'user1/project1/modal1'), draft);
  for (const scope of ['user2/project1/modal1', 'user1/project2/modal1', 'user1/project1/modal2']) assert.deepEqual(readSpectrumDraft(s, scope), emptySpectrumDraft());
  assert.throws(() => saveSpectrumDraft(s, 'scope', { ...draft, text: 'x'.repeat(1048577) }), /INVALID/);
});
test('submission journal survives reload and retries the exact body/key after response loss', () => {
  const s = store(), original = body();
  const first = prepareSpectrumPending(s, 'scope', original, () => key);
  const reloaded = readSpectrumPending(s, 'scope');
  assert.equal(reloaded.body, JSON.stringify(original)); assert.equal(reloaded.key, key); assert.equal(reloaded.jobId, null);
  assert.deepEqual(prepareSpectrumPending(s, 'scope', original, () => { throw Error('Must reuse key'); }), first);
  finishSpectrumPending(s, 'scope', key, job);
  assert.equal(readSpectrumPending(s, 'scope').jobId, job);
  assert.equal(prepareSpectrumPending(s, 'scope', original, () => { throw Error('Must reuse committed key'); }).key, key);
});
test('unresolved requests cannot be overwritten by changed parameters', () => {
  const s = store(), original = body(); prepareSpectrumPending(s, 'scope', original, () => key);
  const changed = { ...original, memory_mib: 1024 };
  assert.throws(() => prepareSpectrumPending(s, 'scope', changed, () => job), /REQUIRES_RECOVERY/);
  assert.equal(readSpectrumPending(s, 'scope').body, JSON.stringify(original));
  finishSpectrumPending(s, 'scope', key, job);
  assert.equal(prepareSpectrumPending(s, 'scope', changed, () => job).key, job);
});
test('binding mismatches and corrupt journals refuse without discarding pending identity', () => {
  const s = store(); prepareSpectrumPending(s, 'scope', body(), () => key);
  assert.throws(() => finishSpectrumPending(s, 'scope', job, job), /BINDING/);
  finishSpectrumPending(s, 'scope', key, job);
  assert.throws(() => finishSpectrumPending(s, 'scope', key, key), /BINDING/);
  const raw = s.getItem('scope:submission'); s.setItem('other:submission', raw);
  assert.throws(() => readSpectrumPending(s, 'other'), /INVALID/);
  s.setItem('scope:submission', '{bad');
  assert.throws(() => prepareSpectrumPending(s, 'scope', body(), () => job));
  assert.equal(s.getItem('scope:submission'), '{bad');
});
test('failed storage blocks admission before any request can be sent', () => {
  let keys = 0;
  const s = { getItem: () => null, setItem: () => { throw Error('Storage denied'); } };
  assert.throws(() => prepareSpectrumPending(s, 'scope', body(), () => { keys++; return key; }), /Storage denied/);
  assert.equal(keys, 1);
});
test('a definitely rejected first attempt permits corrected parameters', () => {
  const s = store(); prepareSpectrumPending(s, 'scope', body(), () => key);
  assert.equal(beginSpectrumAttempt(s, 'scope', key), true);
  rejectSpectrumAttempt(s, 'scope', key);
  const changed = { ...body(), memory_mib: 1024 };
  assert.equal(prepareSpectrumPending(s, 'scope', changed, () => job).key, job);
});
test('an ambiguous earlier attempt stays protected even if a later retry is denied', () => {
  const s = store(); prepareSpectrumPending(s, 'scope', body(), () => key);
  assert.equal(beginSpectrumAttempt(s, 'scope', key), true);
  // Response lost: no acknowledgement or definitive rejection was recorded.
  assert.equal(beginSpectrumAttempt(s, 'scope', key), false);
  assert.throws(() => prepareSpectrumPending(s, 'scope', { ...body(), memory_mib: 1024 }, () => job), /REQUIRES_RECOVERY/);
  assert.equal(readSpectrumPending(s, 'scope').key, key);
});
