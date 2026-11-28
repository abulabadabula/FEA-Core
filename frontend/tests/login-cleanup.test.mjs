import test from 'node:test';
import assert from 'node:assert/strict';
import { discardCleanedRun } from '../src/lib/backend/loginCleanup.ts';

test('sign-in cleanup clears only references to the server-confirmed run and preserves drafts', async () => {
  const storage = new Map();
  const browser = { getItem: key => storage.get(key), setItem: (key, value) => storage.set(key, value), removeItem: key => storage.delete(key) };
  const locks = { request: async (name, _options, callback) => callback({ name }) };
  const analysis = 'fea-analysis/1:user:project:3', scope = analysis + ':cloud:tenant:origin';
  const batch = 'fea-static-batch/1:' + scope, lock = 'fea-model-lock/1:' + scope + ':model';
  const geometry = 'test-pdf:fea3d:/editor/project';
  const binding = { model: { model_id: 'model' } };
  storage.set(analysis, JSON.stringify({ version: 1, binding, jobId: 'job', revisionId: 'revision', sequence: 3 }));
  storage.set(batch, JSON.stringify({ scope, id: 'run' }));
  storage.set(lock, JSON.stringify({ version: 1, locked: true, manual: true }));
  storage.set(geometry, 'original source');
  storage.set('fea-static-batch/1:another-scope', 'different run');
  await discardCleanedRun(browser, locks, 'user', 'tenant', 'origin',
    { run_id: 'run', project_id: 'project', model_id: 'model', job_ids: ['job'] },
    new AbortController().signal);
  assert.equal(storage.has(batch), false);
  assert.equal(JSON.parse(storage.get(analysis)).jobId, null);
  assert.equal(JSON.parse(storage.get(analysis)).revisionId, 'revision');
  assert.deepEqual(JSON.parse(storage.get(analysis)).binding, binding);
  assert.equal(storage.has(lock), true);
  assert.equal(storage.get(geometry), 'original source');
  assert.equal(storage.get('fea-static-batch/1:another-scope'), 'different run');
});
