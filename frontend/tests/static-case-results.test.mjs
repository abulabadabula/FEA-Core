import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { nativeEvidence } from './native-evidence.mjs';
import { staticCaseData } from './fixtures/static-case-data.mjs';
import { StaticCaseResults } from '../src/features/fea/shared/staticCaseResults.ts';
import { StaticResultPool, RESULT_SET_LIMITS } from '../src/features/fea/shared/staticResultPool.ts';
import { queryResultData } from '../src/features/fea/shared/resultData.ts';
const native = JSON.parse(await readFile(nativeEvidence('R09', 'native-viewer-fixtures.json'), 'utf8')).find(f => f.kind === 'beam2d');
const signal = () => new AbortController().signal;

test('one collection load downloads all cases once; repeated case/table selection stays in memory', async () => {
  const f = await staticCaseData(native), cache = new StaticCaseResults(f.api, f.project, f.revision, false);
  cache.remember({ ...f.records[0], revision: f.revision });
  assert.equal(await cache.loadAll(signal(), () => {}), 3);
  assert.deepEqual(new Set(f.calls.downloads), new Set(['fields-1', 'fields-2', 'fields-3']));
  const before = structuredClone(f.calls);
  for (let i = 0; i < 12; i++) {
    const record = cache.cached(f.records[i % 3].job.job_id); assert.ok(record);
    const data = await cache.pool.load(record.overview, record.manifest);
    const page = queryResultData(data, record.overview, { case_ids: [`case:${i % 3 + 1}`], field: 'nodal_translation', limit: 100 });
    assert.ok(page.rows.length); assert.ok(page.rows.every(r => r.case_id === `case:${i % 3 + 1}`));
  }
  assert.deepEqual(f.calls, before); assert.equal(cache.options().length, 3);
});
test('pool coalesces concurrent downloads and retains previous cases until explicit disposal', async () => {
  const f = await staticCaseData(native), pool = new StaticResultPool(f.api, f.project, f.revision.metadata.revision_id, false), r = f.records[0];
  const a = pool.load(r.overview, r.manifest), b = pool.load(r.overview, r.manifest); assert.equal(a, b); await a;
  await pool.load(f.records[1].overview, f.records[1].manifest);
  assert.ok(pool.get(r.overview, r.manifest)); assert.equal(f.calls.downloads.length, 2);
  pool.dispose(); assert.equal(pool.get(r.overview, r.manifest), null);
  await assert.rejects(pool.load(r.overview, r.manifest), /BINDING_INVALID/);
});
test('same-revision discovery ignores failed, foreign-revision and export tasks', async () => {
  const f = await staticCaseData(native, 2), original = f.api.jobs;
  f.api.jobs = async () => { const page = await original(); return { ...page, items: [...page.items, { ...f.records[0].job, job_id: 'old', revision_id: 'old-revision' }, { ...f.records[0].job, job_id: 'failed', state: 'failed' }, { ...f.records[0].job, job_id: 'export', kind:'result_export' }] }; };
  const cache = new StaticCaseResults(f.api, f.project, f.revision, false);
  assert.equal(await cache.loadAll(signal(), () => {}), 2); assert.equal(f.calls.downloads.length, 2);
});
test('with a static case open, discover the modal result and preload all its modes using one geometry request', async () => {
  const f = await staticCaseData(native, 3);
  const saved = JSON.parse(await readFile(new URL('./fixtures/free-modal-2d-data.json', import.meta.url)));
  const modal = f.records[2];
  const provenance = { ...saved.normalization, plan_hash: modal.job.plan_hash, revision_hash: f.revision.metadata.content_hash };
  modal.descriptor.analysis = 'modal';
  const overview = { ...modal.descriptor, provenance, quality: 'passed' };
  let geometryReads = 0, shapeReads = 0, activeShapes = 0, maxActiveShapes = 0;
  f.api.modalSummary = async () => overview;
  f.api.modalGeometry = async () => {
    geometryReads++;
    return { ...overview, ...provenance, mesh_hash: null, geometry: saved.geometry, geometry_hash: saved.geometry_checksum, shape_is_physical_displacement: false };
  };
  f.api.modalShapes = async (_project, result, {mode_id}) => {
    shapeReads++;
    maxActiveShapes = Math.max(++activeShapes, maxActiveShapes);
    await Promise.resolve();
    activeShapes--;
    return { result_id: result, mode_id, provenance, rows: saved.rows[mode_id], next_offset: null, shape_is_physical_displacement: false };
  };
  const cache = new StaticCaseResults(f.api, f.project, f.revision, false);
  cache.remember({...f.records[0], revision: f.revision}, true);
  assert.equal(await cache.loadAll(signal(), () => {}), 3);
  assert.equal(cache.options().filter(r => r.kind === 'linear_static').length, 2);
  assert.equal(cache.options().find(r => r.kind === 'modal').caseId, provenance.summary.case_id);
  assert.deepEqual(new Set(f.calls.downloads), new Set(['fields-1', 'fields-2']));
  for (const mode of provenance.summary.modes) {
    const value = await cache.modalPool.load(f.api, f.project, f.revision, cache.cached(modal.job.job_id).overview, mode.mode_id, signal());
    assert.deepEqual(value.nodes.flatMap(node => node.rows).sort((a,b) => a.index-b.index), saved.rows[mode.mode_id]);
  }
  assert.equal(geometryReads, 1);
  assert.equal(shapeReads, provenance.summary.modes.length);
  assert.equal(maxActiveShapes, 2);
  cache.dispose();
  assert.equal(cache.modalPool.get(overview, provenance.summary.modes[0].mode_id), undefined);
});
test('duplicate successful reruns use the latest case, without downloading older copies', async () => {
  const f = await staticCaseData(native, 2), old = { ...f.records[0].job, job_id: 'older', created_at: '2000-01-01T00:00:00Z' };
  f.api.jobs = async () => ({ items: [old, ...f.records.map(r => r.job)], next_cursor: null });
  const descriptors = f.api.resultDescriptors, summary = f.api.summary;
  f.api.resultDescriptors = async (p, ids) => [
    ...(ids.includes('older') ? [{ ...f.records[0].descriptor, job_id: 'older' }] : []),
    ...await descriptors(p, ids),
  ];
  f.api.summary = async (p, id) => id === 'older' ? { ...f.records[0].overview, job_id: id } : summary(p, id);
  const cache = new StaticCaseResults(f.api, f.project, f.revision, false);
  await cache.loadAll(signal(), () => {}); assert.equal(f.calls.downloads.length, 2);
  assert.ok(cache.options().every(o => o.jobId !== 'older'));
});
test('manual refresh discovers newer case results while retaining the explicitly opened task', async () => {
  const f = await staticCaseData(native, 2), cache = new StaticCaseResults(f.api, f.project, f.revision, false);
  cache.remember({ ...f.records[0], revision: f.revision }, true); await cache.loadAll(signal(), () => {});
  const newer = structuredClone(f.records[1]); newer.job.job_id = 'newer-task'; newer.job.created_at = '2099-01-01T00:00:00Z';
  newer.overview.job_id = newer.descriptor.job_id = newer.job.job_id;
  newer.overview.result_id = newer.descriptor.result_id = newer.manifest.result_id = 'newer-result';
  f.records.push(newer); await cache.loadAll(signal(), () => {});
  assert.equal(cache.options().find(o => o.caseId === 'case:2').jobId, 'newer-task');
  assert.equal(cache.options().find(o => o.caseId === 'case:1').jobId, f.records[0].job.job_id);
  assert.equal(f.calls.downloads.length, 3);
});
test('corrupt case data never becomes selectable and cannot replace a valid cached case', async () => {
  const f = await staticCaseData(native, 2), download = f.api.downloadArtifact;
  f.api.downloadArtifact = async (p, ref, s) => ref.artifact_id === 'fields-2' ? new Blob(['corrupt']) : download(p, ref, s);
  const cache = new StaticCaseResults(f.api, f.project, f.revision, false);
  cache.remember({ ...f.records[0], revision: f.revision }); await cache.pool.load(f.records[0].overview, f.records[0].manifest);
  await assert.rejects(cache.loadAll(signal(), () => {}), /RESULT_BINDING_INVALID/);
  assert.ok(cache.cached(f.records[0].job.job_id)); assert.equal(cache.cached(f.records[1].job.job_id), null);
});
test('bounded history, project bindings and aggregate capacity fail closed before unbounded downloads', async () => {
  const f = await staticCaseData(native, 21), pool = new StaticResultPool(f.api, f.project, f.revision.metadata.revision_id, false);
  const settled = await Promise.allSettled(f.records.map(r => pool.load(r.overview, r.manifest)));
  assert.equal(settled.filter(r => r.status === 'fulfilled').length, RESULT_SET_LIMITS.results);
  assert.equal(f.calls.downloads.length, 20);
  const foreign = await staticCaseData(native, 1); foreign.api.jobs = async () => ({ items: [{ ...foreign.records[0].job, project_id: 'other' }], next_cursor: null });
  await assert.rejects(new StaticCaseResults(foreign.api, foreign.project, foreign.revision, false).loadAll(signal(), () => {}), /BINDING_INVALID/);
  assert.equal(foreign.calls.downloads.length, 0);
  foreign.api.jobs = async () => ({ items: [], next_cursor: 'same' });
  await assert.rejects(new StaticCaseResults(foreign.api, foreign.project, foreign.revision, false).loadAll(signal(), () => {}), /CURSOR_STALLED/);
});
test('aborted discovery and invalid individual budgets do not download files', async () => {
  const f = await staticCaseData(native, 1), controller = new AbortController(); controller.abort();
  await assert.rejects(new StaticCaseResults(f.api, f.project, f.revision, false).loadAll(controller.signal, () => {}));
  const pool = new StaticResultPool(f.api, f.project, f.revision.metadata.revision_id, false), r = f.records[0];
  await assert.rejects(pool.load({ ...r.overview, summary: { ...r.overview.summary, field_rows: 100001 } }, r.manifest), /CAPACITY_EXCEEDED/);
  assert.equal(f.calls.downloads.length, 0);
});
test('disposing an in-flight result fences its late reply', async () => {
  const f = await staticCaseData(native, 1), original = f.api.downloadArtifact;
  let release, started; const began = new Promise(resolve => { started = resolve; });
  f.api.downloadArtifact = async (...args) => { started(); await new Promise(resolve => { release = resolve; }); return original(...args); };
  const pool = new StaticResultPool(f.api, f.project, f.revision.metadata.revision_id, false), r = f.records[0];
  const flight = pool.load(r.overview, r.manifest); const rejected = assert.rejects(flight);
  await began; pool.dispose(); release(); await rejected;
  assert.equal(pool.get(r.overview, r.manifest), null); assert.equal(pool.size, 0);
});
test('collection reads and files add no fixed delay above the shared API budget', async context => {
  const f = await staticCaseData(native, 2), stamps = [], files = [], original = f.api.downloadArtifact;
  context.mock.timers.enable({ apis: ['Date'], now: 1000000 });
  f.api.downloadArtifact = async (...args) => { stamps.push(Date.now()); files.push(Date.now()); return original(...args); };
  const pool = new StaticResultPool(f.api, f.project, f.revision.metadata.revision_id, true);
  let done = false;
  const flight = Promise.all([pool.read(async () => { stamps.push(Date.now()); }, signal()), ...f.records.map(r => pool.load(r.overview, r.manifest))]).finally(() => { done = true; });
  // Native WebCrypto completion runs outside the mock clock. Allow real event-loop
  // turns under concurrent local builds, rather than stopping ticks after 100 turns.
  const deadline=performance.now()+10000;
  while(!done && performance.now()<deadline) { await new Promise(resolve => setImmediate(resolve)); }
  if(!done)pool.dispose();
  assert.equal(done,true,'paced downloads must settle within the local test deadline');
  await flight;
  assert.equal(files[1],files[0]);
  assert.ok(stamps.every((value, index) => !index || value === stamps[index - 1]));
});


test('a completed run fetches its own metadata together and only loads the chosen case data', async () => {
  const f = await staticCaseData(native);
  const cache = new StaticCaseResults(f.api, f.project, f.revision, true);
  const requests = [];
  f.api.jobs = async () => assert.fail('No project history scan for this run');
  f.api.resultPresentations = async (project, revision, ids) => {
    assert.equal(project, f.project);
    assert.equal(revision, f.revision.metadata.revision_id);
    requests.push(ids);
    return f.records.filter(record => ids.includes(record.job.job_id))
      .map(({overview, manifest}) => ({ overview, manifest }));
  };
  cache.remember({ ...f.records[0], revision: f.revision }, true);
  await cache.loadRunMetadata(f.records.map(record => record.job), signal());
  assert.deepEqual(requests, [f.records.slice(1).map(record => record.job.job_id)]);
  assert.equal(f.calls.downloads.length, 0);
  const selected = cache.metadata(f.records[2].job.job_id);
  await cache.pool.load(selected.overview, selected.manifest);
  assert.deepEqual(f.calls.downloads, ['fields-3']);

  const corrupt = structuredClone(f.records[0]);
  corrupt.manifest.attempt_id = 'wrong-attempt';
  const other = new StaticCaseResults({ ...f.api, resultPresentations: async () => [corrupt] }, f.project, f.revision, true);
  await assert.rejects(other.loadRunMetadata([f.records[0].job], signal()), /RESULT_BINDING_INVALID/);
  assert.equal(other.metadata(f.records[0].job.job_id), undefined);
});
