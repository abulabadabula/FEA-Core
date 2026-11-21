import test from 'node:test';
import assert from 'node:assert/strict';
import { FEAApi } from '../src/lib/backend/api.ts';

const checks = { database: 'ok', schema: 'ok', role: 'ok', storage: 'ok', engines: 'ok', worker: 'ok', scheduler: 'ok' };
function api(t, handler) {
  const old = globalThis.fetch; globalThis.fetch = handler;
  t.after(() => { globalThis.fetch = old; });
  return new FEAApi('http://127.0.0.1:8000', () => null);
}
const response = (body, status = 200) => new Response(JSON.stringify(body), { status });
test('runtime check retains actionable 503 service observations', async t => {
  const body = { status: 'not_ready', code: 'DEPENDENCIES_UNAVAILABLE', mode: 'analysis', checks: { ...checks, worker: 'unavailable' } };
  const client = api(t, async (url, options) => {
    assert.equal(url.pathname, '/api/v1/health/ready');
    assert.equal(options.headers.has('Authorization'), false);
    return response(body, 503);
  });
  assert.deepEqual(await client.runtimeStatus(), body);
});
test('modeling-only readiness does not advertise an analysis worker', async t => {
  const body = { status: 'ready', code: 'READY', mode: 'modeling_only', checks: { ...checks, worker: 'not_required', scheduler: 'not_required' } };
  const client = api(t, async () => response(body));
  assert.deepEqual(await client.runtimeStatus(), body);
});
test('runtime check rejects conflicting HTTP status and incomplete or false-ready data', async t => {
  let body = { status: 'ready', code: 'READY', mode: 'analysis', checks }, status = 503;
  const client = api(t, async () => response(body, status));
  await assert.rejects(client.runtimeStatus(), { code: 'API_PROTOCOL_INVALID' });
  status = 200; body = { ...body, checks: { ...checks, worker: 'unavailable' } };
  await assert.rejects(client.runtimeStatus(), { code: 'API_PROTOCOL_INVALID' });
  body = { ...body, checks: {} };
  await assert.rejects(client.runtimeStatus(), { code: 'API_PROTOCOL_INVALID' });
});
test('runtime check honors abort before displaying a stale response', async t => {
  const controller = new AbortController(); controller.abort();
  const client = api(t, async () => response({ status: 'ready', code: 'READY', mode: 'analysis', checks }));
  await assert.rejects(client.runtimeStatus(controller.signal), { name: 'AbortError' });
});
