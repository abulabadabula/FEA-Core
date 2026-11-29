import test from 'node:test';
import assert from 'node:assert/strict';
import { FEAApi } from '../src/lib/backend/api.ts';
import { checkModelRecovery, backupLocalWorkspace, checkServerModels, checkServerBranches, checkServerRevision } from '../src/lib/backend/serverModels.ts';

async function saved(dimension = 3) {
  const project = crypto.randomUUID(), model = { model_id: crypto.randomUUID(), project_id: project, dimension, name: 'Saved model' };
  const branch = { branch_id: crypto.randomUUID(), model_id: model.model_id, name: 'main', head_revision_id: crypto.randomUUID(), version: 4 };
  const source = JSON.stringify({ model: { nodes: [{ id: 1, x: 2 }] }, library: { materials: [{ name: 'Saved material' }] } });
  const source_hash = 'sha256:' + Buffer.from(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(source))).toString('hex');
  const revision = { metadata: { revision_id: branch.head_revision_id, model_id: model.model_id, branch_id: branch.branch_id, source_profile: dimension === 3 ? 'frontend-fea3d-workspace-v1' : 'frontend-fea2d-v1', source_hash }, source_document: source, canonical_model: { dimension } };
  return { project, model, branch, revision };
}
test('server opening retains exact source, full property library and existing branch ETag', async () => {
  for (const dimension of [2, 3]) {
    const f = await saved(dimension), loaded = await checkServerRevision(f.project, dimension, f.model, f.branch, f.revision);
    assert.equal(loaded.revision.source_document, f.revision.source_document);
    assert.equal(loaded.binding.etag, `"branch:${f.branch.branch_id}:4"`);
    assert.equal(loaded.binding.branch.head_revision_id, f.revision.metadata.revision_id);
  }
});
test('model directory and branch responses reject cross-project bindings and malformed pages', async () => {
  const f = await saved();
  assert.throws(() => checkServerModels([f.model], crypto.randomUUID()), /BINDING_INVALID/);
  assert.throws(() => checkServerModels(Array(26).fill(f.model), f.project), /BINDING_INVALID/);
  assert.throws(() => checkServerModels([null], f.project), /BINDING_INVALID/);
  assert.throws(() => checkServerBranches([{ ...f.branch, model_id: crypto.randomUUID() }], f.model), /BINDING_INVALID/);
  assert.throws(() => checkServerBranches([{ ...f.branch, version: NaN }], f.model), /BINDING_INVALID/);
});
test('wrong revision, model, branch, dimension and unsupported source formats fail closed', async () => {
  const f = await saved();
  for (const patch of [{ revision_id: crypto.randomUUID() }, { model_id: crypto.randomUUID() }, { branch_id: crypto.randomUUID() }, { source_profile: 'canonical-si/1' }]) {
    await assert.rejects(checkServerRevision(f.project, 3, f.model, f.branch, { ...f.revision, metadata: { ...f.revision.metadata, ...patch } }), /UNSUPPORTED/);
  }
  await assert.rejects(checkServerRevision(f.project, 2, f.model, f.branch, f.revision), /UNSUPPORTED/);
  await assert.rejects(checkServerRevision(f.project, 3, f.model, { ...f.branch, head_revision_id: null }, f.revision), /UNSUPPORTED/);
});
test('source checksum and UTF-8 byte cap are checked before any model replacement', async () => {
  const f = await saved();
  await assert.rejects(checkServerRevision(f.project, 3, f.model, f.branch, { ...f.revision, source_document: f.revision.source_document + ' ' }), /CHECKSUM_INVALID/);
  await assert.rejects(checkServerRevision(f.project, 3, f.model, f.branch, { ...f.revision, source_document: '中'.repeat(350000) }), /TOO_LARGE/);
});
test('local backup preserves corrupt drafts, prefers current edits and is bounded without touching source', () => {
  const map = new Map([['draft', '{broken']]), storage = { getItem: key => map.get(key) ?? null, setItem: (key, value) => map.set(key, value) };
  backupLocalWorkspace(storage, 'draft'); assert.equal(map.get('draft:before-server-load'), '{broken');
  backupLocalWorkspace(storage, 'draft', '{"current":true}'); assert.equal(map.get('draft:before-server-load'), '{"current":true}');
  assert.equal(map.get('draft'), '{broken');
  assert.throws(() => backupLocalWorkspace(storage, 'draft', 'x'.repeat(4194305)), /TOO_LARGE/);
  assert.throws(() => backupLocalWorkspace({ ...storage, setItem: () => { throw new Error('quota'); } }, 'draft'), /quota/);
});
test('model discovery uses bounded authenticated GET only; subsequent save keeps loaded branch concurrency', async () => {
  const f = await saved(), api = new FEAApi('http://127.0.0.1:1', () => 'local-fixture-token'), calls = [], oldFetch = globalThis.fetch;
  globalThis.fetch = async (url, options) => {
    calls.push({ path: new URL(url).pathname, query: new URL(url).search, method: options.method ?? 'GET', headers: options.headers, body: options.body });
    const body = String(url).includes('/drafts') ? { draft: { draft_id: crypto.randomUUID() }, etag: 'draft-etag' } : String(url).includes('/revisions') ? { branch: f.branch, etag: 'saved' } : String(url).includes('/branches') ? [f.branch] : [f.model];
    return new Response(JSON.stringify(body));
  };
  try {
    await api.models(f.project, 25); await api.branches(f.project, f.model.model_id);
    assert.deepEqual(calls.map(c => c.method), ['GET', 'GET']); assert.equal(calls[0].query, '?limit=25&offset=25');
    assert.ok(calls.every(c => c.headers.get('Authorization') === 'Bearer local-fixture-token'));
    const loaded = await checkServerRevision(f.project, 3, f.model, f.branch, f.revision);
    await api.saveRevision(f.project, loaded.binding, f.revision.source_document, 'frontend-fea3d-workspace-v1');
    assert.equal(calls.length, 4); assert.equal(calls[3].headers.get('If-Match'), loaded.binding.etag);
    assert.equal(JSON.parse(calls[2].body).base_revision_id, f.branch.head_revision_id);
    assert.ok(calls.slice(2).every(c => c.path.includes(`/branches/${f.branch.branch_id}/`)));
    assert.ok(calls.every(c => !c.path.includes('analysis-jobs')));
  } finally { globalThis.fetch = oldFetch; }
});


test('model recovery uses a scoped authenticated POST and rejects foreign receipts', async t => {
  const f = await saved();
  const model = f.model.model_id;
  const receipt = { project_id: f.project, model_id: model, run_id: crypto.randomUUID(),
    job_ids: [crypto.randomUUID()] };
  const calls = [];
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    calls.push({ path: new URL(url).pathname, method: options.method, token: options.headers.get('Authorization') });
    return new Response(JSON.stringify([receipt]));
  });
  const api = new FEAApi('http://127.0.0.1:1', () => 'local-fixture-token');
  const cleaned = await api.cleanupModelRuns(f.project, model, new AbortController().signal);
  assert.deepEqual(calls, [{ path: `/api/v1/projects/${f.project}/models/${model}/analysis-recovery`,
    method: 'POST', token: 'Bearer local-fixture-token' }]);
  assert.deepEqual(checkModelRecovery(cleaned, f.project, model), [receipt]);
  assert.throws(() => checkModelRecovery(cleaned, f.project, crypto.randomUUID()), /MODEL_BINDING_INVALID/);
});
