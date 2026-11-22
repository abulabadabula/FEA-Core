import test from 'node:test';
import assert from 'node:assert/strict';
import { watchJob } from '../src/lib/backend/events.ts';
import { startStatusPolling } from '../src/lib/backend/statusPolling.ts';

async function flush() { for (let i = 0; i < 6; i++) await Promise.resolve(); }
function setup(t, hidden = false) {
  const previous = Object.getOwnPropertyDescriptor(globalThis, 'document');
  const doc = new EventTarget(); doc.hidden = hidden;
  Object.defineProperty(globalThis, 'document', { configurable: true, value: doc });
  t.after(() => previous ? Object.defineProperty(globalThis, 'document', previous) : delete globalThis.document);
  t.mock.timers.enable({ apis: ['setTimeout', 'Date'], now: 0 });
  return doc;
}
test('cloud status polling is at least five seconds apart and stops at two minutes', async t => {
  setup(t); let reads = 0, pauses = 0;
  startStatusPolling(async () => { reads++; return false; }, assert.fail, () => pauses++, true);
  t.mock.timers.tick(0); await flush(); assert.equal(reads, 1);
  t.mock.timers.tick(4999); await flush(); assert.equal(reads, 1);
  t.mock.timers.tick(1); await flush(); assert.equal(reads, 2);
  for (let i = 0; i < 23; i++) { t.mock.timers.tick(5000); await flush(); }
  assert.equal(pauses, 1); assert.equal(reads, 24);
  t.mock.timers.tick(600000); await flush(); assert.equal(reads, 24);
});
test('hidden cloud tabs do not query, resume respects interval, and cleanup stops reads', async t => {
  const doc = setup(t, true); let reads = 0;
  const stop = startStatusPolling(async () => { reads++; return false; }, assert.fail, assert.fail, true);
  t.mock.timers.tick(10000); await flush(); assert.equal(reads, 0);
  doc.hidden = false; doc.dispatchEvent(new Event('visibilitychange'));
  t.mock.timers.tick(0); await flush(); assert.equal(reads, 1);
  doc.hidden = true; doc.dispatchEvent(new Event('visibilitychange'));
  t.mock.timers.tick(1000); await flush();
  doc.hidden = false; doc.dispatchEvent(new Event('visibilitychange'));
  t.mock.timers.tick(3999); await flush(); assert.equal(reads, 1);
  t.mock.timers.tick(1); await flush(); assert.equal(reads, 2);
  stop(); t.mock.timers.tick(200000); await flush(); assert.equal(reads, 2);
});
test('terminal state stops; a hung request is aborted at the deadline', async t => {
  setup(t); let reads = 0, aborted = false, paused = 0;
  startStatusPolling(async () => { reads++; return true; }, assert.fail, assert.fail, true);
  t.mock.timers.tick(0); await flush(); t.mock.timers.tick(5000); await flush(); assert.equal(reads, 1);
  startStatusPolling(signal => new Promise((resolve, reject) => signal.addEventListener('abort', () => {
    aborted = true; reject(signal.reason);
  })), assert.fail, () => paused++, true);
  t.mock.timers.tick(0); await flush(); t.mock.timers.tick(120000); await flush();
  assert.equal(aborted, true); assert.equal(paused, 1);
});

test('main cloud watcher aborts a hung request at its hard deadline', async t => {
  setup(t); let aborted = false;
  const api = { root: () => '/api/v1/projects/p', job: (project, job, signal) => new Promise((resolve, reject) => {
    signal.addEventListener('abort', () => { aborted = true; reject(signal.reason); });
  }) };
  const waiting = watchJob(api, 'p', 'j', { pollOnly: true, after: 0, signal: new AbortController().signal,
    onEvent() {}, onSequence() {}, onStatus() {} });
  const rejected = assert.rejects(waiting, error => error.code === 'JOB_WATCH_PAUSED');
  t.mock.timers.tick(120000); await flush(); await rejected; assert.equal(aborted, true);
});

test('main watcher starts no event-page reads after a tab becomes hidden', async t => {
  const doc = setup(t); let jobs = 0, pages = 0;
  const api = { root: () => '/api/v1/projects/p', job: async () => {
    jobs++; doc.hidden = true; return { job_id: 'j', project_id: 'p', state: 'queued', event_sequence: 0 };
  }, json: async () => { pages++; return { items: [], has_more: false }; } };
  const waiting = watchJob(api, 'p', 'j', { pollOnly: true, after: 0, signal: new AbortController().signal,
    onEvent() {}, onSequence() {}, onStatus() {} });
  const rejected = assert.rejects(waiting, error => error.code === 'JOB_WATCH_PAUSED');
  await flush(); t.mock.timers.tick(120000); await flush(); await rejected;
  assert.equal(jobs, 1); assert.equal(pages, 0);
});


test('unchanged cloud job state does not download event pages repeatedly', async t => {
  setup(t); let reads = 0, pages = 0;
  const controller = new AbortController();
  const api = { root: () => '/api/v1/projects/p', job: async () => {
    reads++; return { job_id: 'j', project_id: 'p', state: reads === 3 ? 'succeeded' : 'queued', event_sequence: 1 };
  }, json: async () => { pages++; return { items: [{ job_id: 'j', sequence: 1 }], has_more: false }; } };
  const waiting = watchJob(api, 'p', 'j', { pollOnly: true, after: 0, signal: controller.signal,
    onEvent() {}, onSequence() {}, onStatus() {} });
  await flush(); t.mock.timers.tick(5000); await flush(); t.mock.timers.tick(5000); await flush();
  assert.equal((await waiting).state, 'succeeded');
  assert.equal(reads, 3); assert.equal(pages, 1);
});
