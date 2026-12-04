import test from 'node:test';
import assert from 'node:assert/strict';
import { createStaticBatch, canReplaceBatch } from '../src/lib/backend/staticBatch.ts';
import { acceptRunStatus, followServerRun, runRequest } from '../src/lib/backend/analysisRun.ts';
import { waitForVisiblePoll } from '../src/lib/backend/statusPolling.ts';
import { APIError } from '../src/lib/backend/api.ts';

function fixture() {
  const revision = crypto.randomUUID(), hash = 'sha256:' + '1'.repeat(64);
  const plans = ['case:1', 'case:2', 'modal:1'].map((id, i) => ({
    expires_at: new Date(Date.now()+600000).toISOString(),
    plan: { plan_id: crypto.randomUUID(), plan_hash: hash, revision_id: revision,
      revision_hash: hash, request:{kind: i===2?'modal':'linear_static', case_ids:[id]} },
  }));
  const batch = createStaticBatch('scope', 'choice', ['case:1','case:2','modal:1'], plans);
  const jobs = batch.entries.map(entry => ({ job_id: crypto.randomUUID(), project_id:'project',
    revision_id:revision, plan_id:entry.planId, plan_hash:hash, state:'succeeded', event_sequence:3 }));
  const value = {request:runRequest(batch), jobs, state:'completed', error_code:null};
  return {batch, jobs, value};
}

test('one start POST follows server-managed tasks with read-only polls and journals keys first', async () => {
  const {batch, jobs, value} = fixture(), saved = [], calls = [], completed = [], timings = [];
  const api = {
    startRun:async (_project, request) => {
      calls.push('start'); assert.equal(saved[0].serverPending,true);
      assert.deepEqual(request,runRequest(batch));
      return {...value, jobs:[{...jobs[0],state:'queued'},null,null],state:'running'};
    },
    runStatus:async()=>{calls.push('read');return value;},
  };
  const done=await followServerRun(api,'project',batch,new AbortController().signal,
    next=>saved.push(structuredClone(next)),()=>{},()=>{}, {
      wait: async (notBefore, deadline) => { assert.equal(deadline - notBefore, 115000); return true; },
      onCompleted: jobs => completed.push(jobs),
      onPollTiming: timing => timings.push(timing),
    });
  assert.deepEqual(calls,['start','read']);
  assert.deepEqual(completed, [jobs]);
  assert.equal(timings[0].wasHidden, true);
  assert.equal(done.status,'completed');assert.equal(done.serverPending,false);
  assert.ok(done.entries.every(entry=>entry.observedElapsedMs>=0));
  assert.equal(canReplaceBatch(done),true);
});

test('uncertain start remains locked and manual resume reuses the original run and keys', async () => {
  const {batch, value}=fixture();
  const unknown=await followServerRun({startRun:async()=>{throw new TypeError('lost reply');}},
    'project',batch,new AbortController().signal,()=>{},()=>{},()=>{});
  assert.equal(unknown.serverPending,true);assert.equal(canReplaceBatch(unknown),false);
  let submitted=false;
  const done=await followServerRun({resumeRun:async (_p,id)=>{
    assert.equal(id,batch.id);return value;
  },startRun:async()=>{submitted=true;}},'project',unknown,new AbortController().signal,()=>{},()=>{},()=>{});
  assert.equal(submitted,false);assert.equal(done.status,'completed');
});

test('resume can recover a request that never reached the server using identical intent', async () => {
  const {batch,value}=fixture();let started=0;
  const done=await followServerRun({
    resumeRun:async()=>{throw new APIError('RESOURCE_NOT_FOUND',404);},
    startRun:async(_p,request)=>{started++;assert.deepEqual(request,value.request);return value;},
  },'project',{...batch,serverManaged:true,serverPending:true},new AbortController().signal,()=>{},()=>{},()=>{});
  assert.equal(started,1);assert.equal(done.status,'completed');
});

test('foreign revisions, changed keys, reversed task completion and premature completion are rejected',()=>{
  const {batch,value}=fixture();
  for(const mutate of [
    v=>{v.request.revision_id=crypto.randomUUID();},
    v=>{v.request.entries[1].idempotency_key=crypto.randomUUID();},
    v=>{v.jobs[0]=null;},
    v=>{v.jobs[0].state='queued';},
  ]){
    const changed=structuredClone(value);mutate(changed);
    assert.throws(()=>acceptRunStatus(batch,changed,'project'),/BINDING_INVALID/);
  }
});


test('a background tab resumes as soon as visible and eligible, without a background read', async t => {
  t.mock.timers.enable({ apis: ['setTimeout', 'Date'], now: 10000 });
  const page = Object.assign(new EventTarget(), { hidden: true });
  globalThis.document = page;
  t.after(() => { delete globalThis.document; });
  const signal = new AbortController().signal;
  let resolved = false;
  const waiting = waitForVisiblePoll(15000, 130000, signal, Date.now).then(hidden => {
    resolved = true;
    return hidden;
  });
  t.mock.timers.tick(18000);
  await Promise.resolve();
  assert.equal(resolved, false);
  page.hidden = false;
  page.dispatchEvent(new Event('visibilitychange'));
  assert.equal(await waiting, true);
  assert.equal(Date.now(), 28000);
});

test('visibility changes respect the earliest read and an independent watch deadline', async t => {
  t.mock.timers.enable({ apis: ['setTimeout', 'Date'], now: 0 });
  const page = Object.assign(new EventTarget(), { hidden: true });
  globalThis.document = page;
  t.after(() => { delete globalThis.document; });
  const signal = new AbortController().signal;
  const waiting = waitForVisiblePoll(5000, 120000, signal, Date.now);
  t.mock.timers.tick(1000);
  page.hidden = false;
  page.dispatchEvent(new Event('visibilitychange'));
  let eligible = false;
  void waiting.then(() => { eligible = true; });
  t.mock.timers.tick(3999);
  await Promise.resolve();
  assert.equal(eligible, false);
  t.mock.timers.tick(1);
  assert.equal(await waiting, true);

  page.hidden = true;
  const expired = assert.rejects(waitForVisiblePoll(10000, 120000, signal, Date.now), /JOB_WATCH_PAUSED/);
  t.mock.timers.tick(115000);
  await expired;
});
