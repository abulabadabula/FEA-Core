/** Example protocol checks only. Real HTTP/TCP acceptance is in the PostgreSQL suite. */
import assert from 'node:assert/strict';
import test from 'node:test';
import { createApi, watchJob } from '../examples/api/fetch_events.mjs';

const url = '/api/v1/projects/example/analysis-jobs/example';
const json = value => new Response(JSON.stringify(value), {
  headers: { 'Content-Type': 'application/json' },
});
function stream(text) {
  const bytes = new TextEncoder().encode(text);
  let position = 0;
  return new Response(new ReadableStream({
    pull(controller) {
      if (position === bytes.length) controller.close();
      else controller.enqueue(bytes.slice(position, ++position));
    },
  }), { headers: { 'Content-Type': 'text/event-stream; charset=utf-8' } });
}
function install(t, handler) {
  const original = globalThis.fetch;
  globalThis.fetch = handler;
  t.after(() => { globalThis.fetch = original; });
  return createApi({ baseUrl: 'http://127.0.0.1:8000', getToken: async () => 'TEST_ONLY' });
}

test('fragmented UTF-8 SSE, duplicate suppression and durable last ID', async t => {
  const events = [], sequences = [];
  let requests = 0;
  const api = install(t, async (target, options) => {
    requests++;
    assert.equal(target.origin, 'http://127.0.0.1:8000');
    assert.equal(options.headers.get('Authorization'), 'Bearer TEST_ONLY');
    if (target.pathname.endsWith('/events')) {
      assert.equal(options.headers.get('Last-Event-ID'), '1');
      return stream(': heartbeat\r\n\r\nid: 1\nevent: job\ndata: {}\n\n' +
        'id: 2\nevent: job\ndata: {"label":"完成"}\n\n' +
        'event: complete\ndata: {"state":"succeeded"}\n\n');
    }
    return json({ state: 'succeeded', event_sequence: 2 });
  });
  const result = await watchJob(api, url, {
    after: 1, onEvent: (type, data) => events.push([type, data]),
    onSequence: id => sequences.push(id),
  });
  assert.equal(result.state, 'succeeded');
  assert.deepEqual(sequences, [2]);
  assert.equal(events[0][1].label, '完成');
  assert.equal(events.length, 2);
  assert.equal(requests, 2);
});

test('network failure falls back to event polling from saved sequence', async t => {
  let requests = 0;
  const api = install(t, async target => {
    requests++;
    if (target.pathname.endsWith('/events')) throw new TypeError('Synthetic proxy failure');
    if (target.pathname.endsWith('/event-history')) {
      assert.equal(target.searchParams.get('after'), '6');
      return json({ items: [{ sequence: 7 }], next_after: 7, has_more: false });
    }
    return json({ state: 'succeeded', event_sequence: 7 });
  });
  let last;
  await watchJob(api, url, { after: 6, onSequence: id => { last = id; } });
  assert.equal(last, 7);
  assert.equal(requests, 3);
});

test('authentication failures stop without fallback or retry', async t => {
  let requests = 0;
  const api = install(t, async () => {
    requests++;
    return new Response('{"code":"AUTH_INVALID"}', { status: 401 });
  });
  await assert.rejects(watchJob(api, url), { message: 'AUTH_INVALID', status: 401 });
  assert.equal(requests, 1);
});

test('reset is persisted and midstream revocation stops watching', async t => {
  let requests = 0;
  const ids = [];
  const api = install(t, async () => {
    requests++;
    return stream('id: 0\nevent: reset\ndata: {"after":0}\n\n' +
      'event: error\ndata: {"code":"AUTH_INVALID"}\n\n');
  });
  await assert.rejects(watchJob(api, url, {
    after: 99, onSequence: value => ids.push(value),
  }), { message: 'AUTH_INVALID' });
  assert.deepEqual(ids, [0]);
  assert.equal(requests, 1);
});

test('credentials are never sent outside the configured API origin', async t => {
  const api = install(t, () => { throw new Error('fetch must not run'); });
  await assert.rejects(api.json('https://other.invalid/api/v1/projects'), {
    message: 'API URL outside configured origin',
  });
});
