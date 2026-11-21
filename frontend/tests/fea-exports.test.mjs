import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { FEAApi } from '../src/lib/backend/api.ts';

const project = '00000000-0000-0000-0000-000000000001';
const result = '00000000-0000-0000-0000-000000000002';
const data = Buffer.from('{"test":"transport checksum only"}');
const ref = { artifact_id: result, checksum: 'sha256:' + createHash('sha256').update(data).digest('hex'), byte_length: data.length, media_type: 'application/json' };
function setup(t, callback, token = () => 'TEST_ONLY') {
  const original = globalThis.fetch; globalThis.fetch = callback;
  t.after(() => { globalThis.fetch = original; });
  return new FEAApi('http://127.0.0.1:8000', token);
}

test('export submission preserves frozen scope and idempotency key', async t => {
  const request = { format: 'json', query: { field: 'shell_surface_stress', case_ids: ['case:1'], entity_ids: ['shell:1'] } };
  const api = setup(t, async (url, init) => {
    assert.ok(url.pathname.endsWith(`/results/${result}/exports`));
    assert.equal(init.headers.get('Idempotency-Key'), 'TEST_ONLY_EXPORT_KEY');
    assert.equal(init.headers.get('Authorization'), 'Bearer TEST_ONLY');
    assert.deepEqual(JSON.parse(init.body), request);
    return new Response('{}', { status: 202 });
  });
  await api.submitExport(project, result, request, 'TEST_ONLY_EXPORT_KEY');
});

test('authenticated download verifies bytes before making a blob', async t => {
  const api = setup(t, async (url, init) => {
    assert.ok(url.pathname.endsWith('/download'));
    assert.equal(init.headers.get('Authorization'), 'Bearer TEST_ONLY');
    assert.equal(init.cache, 'no-store');
    return new Response(data, { headers: { 'Content-Length': String(data.length) } });
  });
  assert.equal(await (await api.downloadExport(project, ref)).text(), data.toString());
});

test('download rejects tamper, wrong length, excessive bytes and revoked access', async t => {
  let mode = 'tamper';
  const api = setup(t, async () => mode === 'revoked' ? new Response('{"code":"AUTH_INVALID"}', { status: 401 }) : new Response(mode === 'tamper' ? Buffer.alloc(data.length) : data));
  await assert.rejects(api.downloadExport(project, ref), { code: 'API_PROTOCOL_INVALID' });
  mode = 'length'; await assert.rejects(api.downloadExport(project, { ...ref, byte_length: 1 }), { code: 'API_PROTOCOL_INVALID' });
  await assert.rejects(api.downloadExport(project, { ...ref, byte_length: 16_777_217 }), { code: 'API_RESPONSE_TOO_LARGE' });
  mode = 'revoked'; await assert.rejects(api.downloadExport(project, ref), { code: 'AUTH_INVALID' });
});

test('download refuses an identity change and already cancelled request', async t => {
  let token = 'TEST_ONLY_FIRST';
  const api = setup(t, async () => { token = 'TEST_ONLY_SECOND'; return new Response(data); }, () => token);
  await assert.rejects(api.downloadExport(project, ref), { code: 'API_IDENTITY_CHANGED' });
  const controller = new AbortController(); controller.abort();
  await assert.rejects(api.downloadExport(project, ref, controller.signal), { name: 'AbortError' });
});


test('spectrum CSV admission preserves source checksum and recovery key', async t => {
  const request = { format: 'csv', expected_receipt_checksum: ref.checksum };
  const api = setup(t, async (url, init) => {
    assert.ok(url.pathname.endsWith(`/spectrum-jobs/${result}/exports`));
    assert.equal(init.headers.get('Idempotency-Key'), 'TEST_ONLY_SPECTRUM_CSV');
    assert.deepEqual(JSON.parse(init.body), request);
    return new Response('{}', { status: 202 });
  });
  await api.submitSpectrumCSV(project, result, request, 'TEST_ONLY_SPECTRUM_CSV');
});
