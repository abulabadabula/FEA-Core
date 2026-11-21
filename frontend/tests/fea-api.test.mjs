import test from 'node:test';
import assert from 'node:assert/strict';
import { FEAApi, APIError } from '../src/lib/backend/api.ts';
import { APIProjects } from '../src/lib/backend/projects.ts';
import { watchJob } from '../src/lib/backend/events.ts';

const project = '00000000-0000-0000-0000-000000000001';
const job = '00000000-0000-0000-0000-000000000002';
const json = (value, status = 200) => new Response(JSON.stringify(value), { status, headers: { 'Content-Type': 'application/json', 'X-Request-ID': 'test-trace' } });
const current = sequence => ({ job_id: job, project_id: project, state: 'succeeded', event_sequence: sequence });
const event = sequence => ({ job_id: job, sequence, state: 'succeeded', phase: null, code: 'SUCCEEDED', created_at: '2026-10-23T00:00:00Z', attempt_id: null });
function useFetch(t, handler, getToken = () => 'TEST_ONLY') {
  const original = globalThis.fetch;
  globalThis.fetch = handler;
  t.after(() => { globalThis.fetch = original; });
  return new FEAApi('http://127.0.0.1:8000', getToken);
}
function sse(text) {
  const bytes = new TextEncoder().encode(text);
  let i = 0;
  return new Response(new ReadableStream({ pull(controller) {
    if (i === bytes.length) controller.close(); else controller.enqueue(bytes.slice(i, ++i));
  } }), { headers: { 'Content-Type': 'text/event-stream' } });
}
const options = (extra = {}) => ({ after: 0, signal: new AbortController().signal, onEvent() {}, onSequence() {}, onStatus() {}, ...extra });

test('modal client uses distinct typed routes and preserves bounded shape queries', async t => {
  const seen = [];
  const api = useFetch(t, async (url, init) => { seen.push([url.toString(), init.method, init.body]); return json({ analysis: 'modal', shape_is_physical_displacement: false }); });
  await api.modalResult(project, job);
  await api.modalSummary(project, job);
  await api.modalShapes(project, job, { mode_id: 'mode:2', offset: 200, limit: 100 });
  await api.resultDescriptor(project, job);
  await api.modalGeometry(project, job);
  await api.modalContext(project, job);
  await api.modalContributions(project, job, { offset: 100, limit: 100 });
  await api.verifyModalReference(project, job, { revision_id: project });
  assert.ok(seen[0][0].endsWith(`/analysis-jobs/${job}/modal-result`));
  assert.ok(seen[1][0].endsWith(`/results/${job}/modal-summary`));
  assert.ok(seen[2][0].endsWith(`/results/${job}/modal-shapes`));
  assert.equal(seen[2][1], 'POST');
  assert.deepEqual(JSON.parse(seen[2][2]), { mode_id: 'mode:2', offset: 200, limit: 100 });
  assert.ok(seen[3][0].endsWith(`/analysis-jobs/${job}/result-descriptor`));
  assert.ok(seen[4][0].endsWith(`/results/${job}/modal-geometry`));
  assert.ok(seen[5][0].endsWith(`/results/${job}/modal-context`));
  assert.ok(seen[6][0].endsWith(`/results/${job}/modal-contributions`));
  assert.deepEqual(JSON.parse(seen[6][2]), { offset: 100, limit: 100 });
  assert.ok(seen[7][0].endsWith(`/results/${job}/modal-reference`));
  assert.equal(seen[7][1], 'POST');
});

test('web transport refreshes memory credentials without putting them in the URL', async t => {
  let token = 'TEST_ONLY_FIRST';
  const seen = [];
  const api = useFetch(t, async (url, init) => { seen.push([url.toString(), init.headers.get('Authorization')]); return json({}); }, () => token);
  await api.json('/api/v1/auth/me'); token = 'TEST_ONLY_REFRESHED'; await api.json('/api/v1/auth/me');
  assert.deepEqual(seen.map(value => value[1]), ['Bearer TEST_ONLY_FIRST', 'Bearer TEST_ONLY_REFRESHED']);
  assert.ok(seen.every(value => !value[0].includes('TEST_ONLY')));
});

test('web transport refuses foreign origins and encoded credential query names', async t => {
  const api = useFetch(t, () => assert.fail('fetch must not run'));
  for (const path of ['https://other.invalid/api/v1/projects', '/api/v1/auth/me?%74oken=TEST_ONLY', '/api/v1/auth/me?access_token=TEST_ONLY']) {
    await assert.rejects(api.json(path), { code: 'API_PATH_INVALID' });
  }
  assert.throws(() => new FEAApi('https://user:secret@other.invalid', () => null), APIError);
});

test('web API errors retain only stable code/status/trace', async t => {
  const api = useFetch(t, async () => json({ code: 'AUTH_INVALID', message: 'TEST_ONLY_PRIVATE' }, 401));
  await assert.rejects(api.json('/api/v1/auth/me'), error => {
    assert.equal(error.code, 'AUTH_INVALID'); assert.equal(error.traceId, 'test-trace');
    assert.ok(!String(error).includes('TEST_ONLY_PRIVATE')); return true;
  });
});

test('web project provider maps actual server IDs and never supplies user_id as API identity', async t => {
  let body;
  const api = useFetch(t, async (_url, init) => {
    body = JSON.parse(init.body);
    return json({ project_id: project, tenant_id: project, created_by: job, name: body.name, created_at: '2026-10-23T00:00:00Z' });
  });
  const value = await new APIProjects(api, project).create('real API mapping', 'TEST_ONLY_UNTRUSTED_USER');
  assert.equal(value.id, project); assert.equal(value.user_id, job);
  assert.deepEqual(body, { tenant_id: project, name: 'real API mapping' });
});

test('web submission reuses caller key and exact reviewed plan without planning or solving', async t => {
  const seen = [];
  const api = useFetch(t, async (url, init) => { seen.push([url.pathname, init.headers.get('Idempotency-Key'), init.body]); return json({}); });
  const reviewed = { plan: { plan_id: job, plan_hash: 'sha256:' + '1'.repeat(64) } };
  await api.submit(project, reviewed, 'same-request-key'); await api.submit(project, reviewed, 'same-request-key');
  assert.deepEqual(seen[0], seen[1]); assert.ok(seen[0][0].endsWith('/analysis-jobs'));
});

test('web SSE handles fragmented UTF-8, duplicates and persisted sequence', async t => {
  const ids = [], values = [];
  const api = useFetch(t, async (url, init) => {
    if (!url.pathname.endsWith('/events')) return json(current(2));
    assert.equal(init.headers.get('Last-Event-ID'), '1');
    return sse(`: heartbeat\n\nid: 1\nevent: job\ndata: ${JSON.stringify(event(1))}\n\nid: 2\nevent: job\ndata: ${JSON.stringify({ ...event(2), note: '完成' })}\n\nevent: complete\ndata: {}\n\n`);
  });
  await watchJob(api, project, job, options({ after: 1, onEvent: value => values.push(value), onSequence: id => ids.push(id) }));
  assert.deepEqual(ids, [2]); assert.equal(values.length, 1); assert.equal(values[0].note, '完成');
});

test('web SSE network/proxy failure falls back to durable event history', async t => {
  let calls = 0;
  const ids = [];
  const api = useFetch(t, async url => {
    calls++;
    if (url.pathname.endsWith('/events')) return json({ code: 'PROXY_UNAVAILABLE' }, 503);
    if (url.pathname.endsWith('/event-history')) {
      assert.equal(url.searchParams.get('after'), '2');
      return json({ items: [event(3)], next_after: 3, has_more: false });
    }
    return json(current(3));
  });
  await watchJob(api, project, job, options({ after: 2, onSequence: id => ids.push(id) }));
  assert.deepEqual(ids, [3]); assert.equal(calls, 3);
});

test('web SSE revoked credentials stop without polling retries', async t => {
  let calls = 0;
  const api = useFetch(t, async () => { calls++; return sse('event: error\ndata: {"code":"AUTH_INVALID"}\n\n'); });
  await assert.rejects(watchJob(api, project, job, options()), { code: 'AUTH_INVALID' });
  assert.equal(calls, 1);
});

test('web SSE future cursor reset is persisted before resumed events', async t => {
  const ids = [];
  const api = useFetch(t, async url => url.pathname.endsWith('/events')
    ? sse(`id: 0\nevent: reset\ndata: {"after":0}\n\nid: 1\nevent: job\ndata: ${JSON.stringify(event(1))}\n\nevent: complete\ndata: {}\n\n`)
    : json(current(1)));
  await watchJob(api, project, job, options({ after: 99, onSequence: id => ids.push(id) }));
  assert.deepEqual(ids, [0, 1]);
});

test('web SSE never applies a foreign job event', async t => {
  const api = useFetch(t, async () => sse(`id: 1\nevent: job\ndata: ${JSON.stringify({ ...event(1), job_id: project })}\n\n`));
  await assert.rejects(watchJob(api, project, job, options()), { code: 'API_EVENT_BINDING_INVALID' });
});

test('web wait cancelled before opening a connection makes no request', async t => {
  const controller = new AbortController(); controller.abort();
  const api = useFetch(t, () => assert.fail('cancelled wait must not fetch'));
  await assert.rejects(watchJob(api, project, job, options({ signal: controller.signal })), { name: 'AbortError' });
});

test('web JSON requests cancel body reads when the workspace is unmounted', async t => {
  const controller = new AbortController();
  const api = useFetch(t, async (_url, init) => new Response(new ReadableStream({ start(stream) {
    stream.enqueue(new TextEncoder().encode('{'));
    init.signal.addEventListener('abort', () => stream.error(init.signal.reason), { once: true });
    queueMicrotask(() => controller.abort());
  } })));
  await assert.rejects(api.json('/api/v1/auth/me', { signal: controller.signal }), { name: 'AbortError' });
});

test('local mode may import the cloud boundary without Supabase configuration or network', async () => {
  const module = await import('../src/lib/supabase.ts');
  assert.equal(typeof module.getSupabase, 'function');
});


test('cloud polling reads durable state without starting an SSE function', async t => {
  const paths = [];
  const api = useFetch(t, async url => {
    paths.push(url.pathname);
    if (url.pathname.endsWith('/event-history')) return json({ items: [event(1)], next_after: 1, has_more: false });
    return json(current(1));
  });
  await watchJob(api, project, job, options({ pollOnly: true }));
  assert.equal(paths.length, 2);
  assert.ok(paths.every(path => !path.endsWith('/events')));
});
