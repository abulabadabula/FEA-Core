import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { checkSpectrumExchange } from '../src/lib/backend/spectrumExchange.ts';
import { FEAApi } from '../src/lib/backend/api.ts';

const raw = Buffer.from('{"float64":1.2345678901234567,"note":"transport only"}');
const project = '00000000-0000-4000-8000-000000000001', job = '00000000-0000-4000-8000-000000000002';
const status = () => ({ job: { kind: 'response_spectrum', state: 'succeeded', project_id: project, job_id: job, revision_id: 'revision', plan_id: 'plan', plan_hash: 'plan-hash' }, source: { source_result_id: 'modal', query: { settings: { id: 'curve' } } }, output: { artifact: { byte_length: raw.length, checksum: 'sha256:' + createHash('sha256').update(raw).digest('hex') } } });
function framed(s, change = () => {}, receipt = raw) {
  const metadata = { schema_version: 'fea-spectrum-export-metadata/1', analysis: 'response_spectrum', dtype: 'float64', unsigned_scalar_peaks: true, simultaneous_signed_vector: false, source: structuredClone(s) };
  change(metadata);
  const prefix = `{"schema_version":"fea-spectrum-exchange/1","metadata":${JSON.stringify(metadata)},"receipt":\n`;
  return Buffer.concat([Buffer.from(prefix), receipt, Buffer.from('}\n')]);
}
const buffer = value => value.buffer.slice(value.byteOffset, value.byteOffset + value.byteLength);
test('exchange preserves original binary64 receipt bytes with frozen metadata', async () => {
  const s = status(), bytes = framed(s); await checkSpectrumExchange(buffer(bytes), s);
  assert.ok(bytes.includes(raw)); assert.equal(JSON.parse(bytes).receipt.float64, 1.2345678901234567);
});
test('exchange rejects changed task, artifact and statistical semantics', async () => {
  const s = status();
  for (const change of [m => m.source.job.job_id = 'other', m => m.source.source.source_result_id = 'other', m => m.dtype = 'float32', m => m.simultaneous_signed_vector = true, m => m.source.output.artifact.checksum = 'other']) await assert.rejects(checkSpectrumExchange(buffer(framed(s, change)), s), /BINDING/);
});
test('exchange rejects truncation, changed receipt bytes and invalid frame', async () => {
  const s = status();
  await assert.rejects(checkSpectrumExchange(buffer(framed(s).subarray(0, -1)), s), /FRAMING/);
  await assert.rejects(checkSpectrumExchange(buffer(framed(s, () => {}, raw.subarray(1))), s), /LENGTH/);
  const changed = Buffer.from(raw); changed[10] = 48;
  await assert.rejects(checkSpectrumExchange(buffer(framed(s, () => {}, changed)), s), /CHECKSUM/);
});
test('client reauthorizes after complete checked export before releasing a Blob', async t => {
  const original = globalThis.fetch, s = status(), data = framed(s); let reads = 0;
  t.after(() => { globalThis.fetch = original; });
  globalThis.fetch = async url => {
    if (url.pathname.endsWith('/exchange')) return new Response(data, { headers: { 'Content-Length': String(data.length) } });
    reads++; return new Response(JSON.stringify(s));
  };
  const api = new FEAApi('http://127.0.0.1', () => 'TEST_ONLY');
  assert.equal(await (await api.downloadSpectrum(project, job)).text(), data.toString()); assert.equal(reads, 2);
  globalThis.fetch = async url => url.pathname.endsWith('/exchange') ? new Response(data) : ++reads % 2 ? new Response(JSON.stringify(s)) : new Response('{"code":"RESOURCE_NOT_FOUND"}', { status: 404 });
  reads = 0; await assert.rejects(api.downloadSpectrum(project, job), /RESOURCE_NOT_FOUND/);
});
