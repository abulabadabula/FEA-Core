import test from 'node:test';
import assert from 'node:assert/strict';
import { ProjectListCache, PROJECT_LIST_TTL_MS } from '../src/lib/backend/projectListCache.ts';

const project = (id, name = id) => ({ id, name, user_id: 'alice', created_at: '2026-11-23T00:00:00Z' });
function deferred() { let resolve, reject; const promise = new Promise((yes, no) => { resolve = yes; reject = no; }); return { promise, resolve, reject }; }
function setup() {
  let time = 0;
  const calls = [];
  const source = { list: (user, signal) => { const request = { user, signal, ...deferred() }; calls.push(request); return request.promise; } };
  const cache = new ProjectListCache(() => time);
  cache.setIdentity('alice');
  const read = () => cache.getSnapshot(source, 'alice');
  const start = async (force = false) => { const done = cache.load(source, 'alice', force); await Promise.resolve(); return { done }; };
  const fill = async () => { const { done } = await start(); calls.at(-1).resolve([project('one')]); await done; };
  return { cache, source, calls, read, start, fill, tick: (ms = PROJECT_LIST_TTL_MS) => { time += ms; } };
}

test('one download is shared across navigation and StrictMode-style remount; fresh/empty lists need no request', async () => {
  const x = setup();
  const { done } = await x.start();
  assert.equal(x.cache.load(x.source, 'alice'), done);
  assert.equal(x.calls.length, 1);
  const unsubscribe = x.cache.subscribe(() => {}); unsubscribe();
  assert.equal(x.calls[0].signal.aborted, false);
  x.calls[0].resolve([]); await done;
  assert.deepEqual(x.read().projects, []);
  x.tick(PROJECT_LIST_TTL_MS - 1);
  await x.cache.load(x.source, 'alice');
  assert.equal(x.calls.length, 1);
});

test('stale list stays immediately readable while one background refresh runs; no timer or polling', async () => {
  const x = setup(); await x.fill(); x.tick();
  const { done } = await x.start();
  assert.equal(x.read().projects[0].id, 'one');
  assert.equal(x.read().refreshing, true);
  assert.equal(x.cache.load(x.source, 'alice', true), done);
  x.calls[1].resolve([project('two')]); await done;
  assert.deepEqual(x.read().projects.map(p => p.id), ['two']);
  assert.equal(x.read().refreshing, false);
  x.tick(10 * PROJECT_LIST_TTL_MS);
  assert.equal(x.calls.length, 2);
});

test('refresh failure retains the list, suppresses automatic retries, and permits explicit retry', async () => {
  const x = setup(); await x.fill(); x.tick();
  const { done } = await x.start(); x.calls[1].reject(new Error('Offline')); await done;
  assert.equal(x.read().projects[0].id, 'one'); assert.equal(x.read().error, 'Offline');
  await x.cache.load(x.source, 'alice'); assert.equal(x.calls.length, 2);
  const retry = await x.start(true); x.calls[2].resolve([project('two')]); await retry.done;
  assert.equal(x.read().error, null); assert.equal(x.read().projects[0].id, 'two');
});

test('an authorization failure removes cached data instead of continuing to display it', async () => {
  const x = setup(); await x.fill();
  const { done } = await x.start(true);
  x.calls[1].reject(Object.assign(new Error('AUTH_INVALID'), { status: 401 })); await done;
  assert.equal(x.read().projects, null); assert.equal(x.read().error, 'AUTH_INVALID');
});

test('logout and account/provider changes hide old data and ignore late responses, including same-user re-login', async () => {
  const x = setup(); await x.fill();
  const { done } = await x.start(true);
  x.cache.setIdentity(null);
  assert.equal(x.read().projects, null); assert.equal(x.calls[1].signal.aborted, true);
  x.cache.setIdentity('alice');
  const next = await x.start(); x.calls[2].resolve([project('new-session')]); await next.done;
  x.calls[1].resolve([project('old-session')]); await done;
  assert.equal(x.read().projects[0].id, 'new-session');
  x.cache.setIdentity('bob');
  assert.equal(x.read().projects, null);
  await x.cache.load(x.source, 'alice'); assert.equal(x.calls.length, 3);
  const bob = x.cache.load(x.source, 'bob'); await Promise.resolve();
  x.calls[3].resolve([project('b')]); await bob;
  const other = { list: async () => [project('other-tenant')] };
  assert.equal(x.cache.getSnapshot(other, 'bob').projects, null);
  await x.cache.load(other, 'bob');
  assert.equal(x.cache.getSnapshot(x.source, 'bob').projects, null);
  assert.equal(x.cache.getSnapshot(other, 'bob').projects[0].id, 'other-tenant');
});

test('successful create, rename and delete update cached lists without extra GETs; failed writes do not change them', async () => {
  const x = setup(); await x.fill();
  await x.cache.mutate(x.source, 'alice', async () => project('two'), (rows, added) => [added, ...rows]);
  await x.cache.mutate(x.source, 'alice', async () => {}, rows => rows.map(p => p.id === 'two' ? { ...p, name: 'Renamed' } : p));
  assert.equal(x.read().projects[0].name, 'Renamed');
  await assert.rejects(x.cache.mutate(x.source, 'alice', async () => { throw new Error('Denied'); }, () => []), /Denied/);
  assert.equal(x.read().projects.length, 2);
  await x.cache.mutate(x.source, 'alice', async () => {}, rows => rows.filter(p => p.id !== 'one'));
  assert.deepEqual(x.read().projects.map(p => p.id), ['two']); assert.equal(x.calls.length, 1);
});

test('a confirmed mutation supersedes an older in-flight list and does not extend list freshness', async () => {
  const x = setup(); await x.fill(); x.tick();
  const { done } = await x.start();
  await x.cache.mutate(x.source, 'alice', async () => {}, rows => rows.map(p => ({ ...p, name: 'Renamed' })));
  x.calls[1].resolve([project('one', 'Old')]); await done;
  assert.equal(x.read().projects[0].name, 'Renamed'); assert.equal(x.read().refreshing, false);
  const next = await x.start(); assert.equal(x.calls.length, 3); x.calls[2].resolve([project('one', 'Renamed')]); await next.done;
});

test('mutation before the initial list finishes reloads the full list instead of caching a partial list', async () => {
  const x = setup(); const { done } = await x.start();
  await x.cache.mutate(x.source, 'alice', async () => project('two'), (rows, added) => [added, ...rows]);
  assert.equal(x.read().projects, null); assert.equal(x.calls.length, 2);
  x.calls[0].resolve([project('one')]); await done;
  x.calls[1].resolve([project('one'), project('two')]);
  await x.cache.load(x.source, 'alice');
  assert.equal(x.read().projects.length, 2);
});

test('a late mutation from an earlier session cannot update the new session cache', async () => {
  const x = setup(); await x.fill(); const pending = deferred();
  const mutation = x.cache.mutate(x.source, 'alice', () => pending.promise, () => []);
  x.cache.setIdentity(null); x.cache.setIdentity('alice'); await x.fill();
  pending.resolve(); await mutation;
  assert.equal(x.read().projects.length, 1);
});
