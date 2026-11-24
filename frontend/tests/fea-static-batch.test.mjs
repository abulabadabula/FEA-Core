import test from 'node:test';
import assert from 'node:assert/strict';
import { APIError } from '../src/lib/backend/api.ts';
import { canReplaceBatch, createStaticBatch, parseStaticBatch, runStaticBatch, selectedBatchCases, staticBatchChoice } from '../src/lib/backend/staticBatch.ts';

const revisionId = crypto.randomUUID(), revisionHash = 'sha256:' + 'a'.repeat(64);
function harness(count=3) {
  const ids=Array.from({length:count},(_,i)=>`case:${i+1}`), now=Date.now();
  const plans=ids.map((id,i)=>({expires_at:new Date(now+600000).toISOString(),plan:{plan_id:crypto.randomUUID(),plan_hash:'sha256:'+String(i+1).repeat(64),revision_id:revisionId,revision_hash:revisionHash,request:{kind:'linear_static',case_ids:[id]}}}));
  const batch=createStaticBatch('user:tenant:project:3d','reviewed-choice',ids,plans);
  const jobs=new Map(), sent=[], saved=[], delays=[], reads=[];
  let durable=batch, clock=now, concurrent=0;
  const response=(plan,key,state='queued')=>{
    if(!jobs.has(key)) jobs.set(key,{job_id:crypto.randomUUID(),project_id:'project',revision_id:revisionId,plan_id:plan.plan.plan_id,plan_hash:plan.plan.plan_hash,kind:'analysis',state,event_sequence:0});
    return {...jobs.get(key),state};
  };
  const io={project:'project',signal:new AbortController().signal,interval:20000,now:()=>clock,assertIdentity:()=>{},assertCurrentSource:()=>{},
    save:value=>{durable=parseStaticBatch(JSON.stringify(value),batch.scope);saved.push(durable);},
    plan:async id=>{reads.push(id);return plans.find(p=>p.plan.plan_id===id);},
    submit:async(plan,key)=>{sent.push({plan:structuredClone(plan),key});assert.equal(++concurrent,1,'must not start a second job before the first finishes');return response(plan,key);},
    job:async id=>[...jobs.values()].find(j=>j.job_id===id),
    watch:async(id,_after,_signal,onJob,onSequence)=>{const value=[...jobs.values()].find(j=>j.job_id===id);assert.equal(sent.length,ids.indexOf(plans.find(p=>p.plan.plan_id===value.plan_id).plan.request.case_ids[0])+1);value.state='succeeded';concurrent--;onSequence(1);onJob(value);return value;},
    delay:async ms=>{delays.push(ms);clock+=ms;},
  };
  return {ids,plans,batch,io,sent,saved,jobs,delays,reads,response,durable:()=>durable,advance:ms=>{clock+=ms;}};
}

test('batch selection is bounded, unique and fingerprinted without changing single-case plans',()=>{
  assert.deepEqual(selectedBatchCases(['case:1','case:2']),['case:1','case:2']);
  for(const ids of [[],['case:1','case:1'],Array.from({length:6},(_,i)=>`case:${i}`)]) assert.throws(()=>selectedBatchCases(ids),/BATCH_CASE_SELECTION_INVALID/);
  assert.notEqual(staticBatchChoice(['a','b'],'engine'),staticBatchChoice(['b','a'],'engine'));
  const h=harness();for(const plan of h.plans)assert.equal(plan.plan.request.case_ids.length,1);
});

test('confirmed success immediately starts the next case with durable independent keys',async()=>{
  const h=harness();h.io.interval=0;
  h.io.submit=async(plan,key)=>{
    const entry=h.durable().entries.find(e=>e.planId===plan.plan.plan_id);
    assert.equal(entry.key,key);assert.equal(entry.state,'submitting');assert.equal(entry.attempted,true);
    assert.ok(h.durable().entries.slice(0,h.sent.length).every(e=>e.state==='succeeded'));
    h.sent.push({plan,key});return h.response(plan,key);
  };
  const result=await runStaticBatch(h.batch,h.io);
  assert.equal(result.status,'completed');assert.equal(h.sent.length,3);assert.equal(new Set(h.sent.map(s=>s.key)).size,3);
  assert.deepEqual(h.delays,[]);assert.ok(result.entries.every(e=>e.state==='succeeded'));
  assert.equal(h.sent[0].plan.plan.revision_id,h.sent[2].plan.plan.revision_id);
});

test('failure or cancellation stops before submitting any later case, with completed results retained',async()=>{
  for(const state of ['failed','cancelled']){
    const h=harness();h.io.watch=async(id,_after,_signal,onJob)=>{const j=[...h.jobs.values()].find(j=>j.job_id===id);j.state=state;onJob(j);return j;};
    const result=await runStaticBatch(h.batch,h.io);
    assert.equal(result.status,'paused');assert.equal(result.error,'BATCH_TASK_STOPPED');assert.equal(h.sent.length,1);
    assert.ok(canReplaceBatch(result));assert.equal(result.entries[1].attempted,false);
  }
});

test('ambiguous submission persists its key, prevents replacement and resumes the same request',async()=>{
  const h=harness(1);let first=true;
  h.io.submit=async(plan,key)=>{h.sent.push({plan:structuredClone(plan),key});const job=h.response(plan,key,'succeeded');if(first){first=false;throw new TypeError('response lost');}return job;};
  let result=await runStaticBatch(h.batch,h.io);
  assert.equal(result.entries[0].state,'uncertain');assert.equal(canReplaceBatch(result),false);
  h.advance(700000); // Lost acknowledgement may still be recovered after plan expiry.
  result=await runStaticBatch(parseStaticBatch(JSON.stringify(result),h.batch.scope),h.io);
  assert.equal(result.status,'completed');assert.equal(h.sent.length,2);
  assert.equal(h.sent[0].key,h.sent[1].key);assert.deepEqual(h.sent[0].plan,h.sent[1].plan);assert.equal(h.jobs.size,1);
});

test('known first quota rejection stops the batch; a later rejection cannot erase earlier uncertainty',async()=>{
  const h=harness();h.io.submit=async(plan,key)=>{h.sent.push({plan,key});throw new APIError('CLOUD_QUOTA_EXHAUSTED',429);};
  let result=await runStaticBatch(h.batch,h.io);
  assert.equal(h.sent.length,1);assert.equal(result.entries[0].state,'rejected');assert.equal(canReplaceBatch(result),true);
  const uncertain={...result,entries:result.entries.map((e,i)=>i===0?{...e,state:'uncertain'}:e)};
  result=await runStaticBatch(uncertain,h.io);
  assert.equal(result.entries[0].state,'uncertain');assert.equal(canReplaceBatch(result),false);
  assert.equal(result.entries[1].attempted,false);
});

test('expired unsent plans and mismatched frozen identities never submit',async()=>{
  for(const mutate of [h=>{h.plans[0].expires_at=new Date(0).toISOString();},h=>{h.plans[0].expires_at='invalid';},h=>{h.plans[0].plan.request.case_ids=['other'];},h=>{h.plans[0].plan.plan_hash='sha256:'+'f'.repeat(64);},h=>{h.plans[0].plan.revision_id=crypto.randomUUID();}]){
    const h=harness();mutate(h);const result=await runStaticBatch(h.batch,h.io);
    assert.equal(result.status,'paused');assert.equal(h.sent.length,0);
  }
});

test('job binding failures remain uncertain and never advance the batch',async()=>{
  const h=harness();h.io.submit=async(plan,key)=>{h.sent.push({plan,key});return {...h.response(plan,key),project_id:'foreign'};};
  const result=await runStaticBatch(h.batch,h.io);
  assert.equal(result.error,'BATCH_JOB_BINDING_INVALID');assert.equal(result.entries[0].state,'uncertain');assert.equal(h.sent.length,1);
});

test('storage failure prevents POST; source changes after a completion pause before the next submission',async()=>{
  const h=harness();h.io.save=()=>{throw new Error('BATCH_STORAGE_UNAVAILABLE');};
  await assert.rejects(runStaticBatch(h.batch,h.io),/BATCH_STORAGE_UNAVAILABLE/);assert.equal(h.sent.length,0);
  const next=harness();next.io.assertCurrentSource=()=>{if(next.sent.length)throw new APIError('SAVE_CURRENT_EDITS_FIRST');};
  const result=await runStaticBatch(next.batch,next.io);
  assert.equal(result.entries[0].state,'succeeded');assert.equal(next.sent.length,1);assert.equal(result.error,'SAVE_CURRENT_EDITS_FIRST');
});

test('pause and watch timeouts preserve the active job; resume reads it instead of creating another',async()=>{
  const h=harness(1);h.io.watch=async()=>{throw new APIError('JOB_WATCH_PAUSED');};
  let result=await runStaticBatch(h.batch,h.io);assert.equal(result.status,'paused');assert.ok(result.entries[0].jobId);
  assert.equal(canReplaceBatch(result),false);
  const value=[...h.jobs.values()][0];value.state='succeeded';
  result=await runStaticBatch(result,h.io);assert.equal(result.status,'completed');assert.equal(h.sent.length,1);
});

test('journal parsing rejects corrupt, foreign, duplicate and forged successful records',()=>{
  const h=harness();assert.equal(parseStaticBatch(null,h.batch.scope),null);
  assert.throws(()=>parseStaticBatch(JSON.stringify(h.batch),'other'),/BATCH_RECOVERY_INVALID/);
  for(const mutate of [b=>b.entries.push(b.entries[0]),b=>b.entries[0]=null,b=>b.entries[0].state='succeeded',b=>b.entries[0].key='token',b=>b.entries[0].planHash='changed',b=>b.lastSubmissionAt=-1]){
    const b=structuredClone(h.batch);mutate(b);assert.throws(()=>parseStaticBatch(JSON.stringify(b),h.batch.scope),/BATCH_RECOVERY_INVALID/);
  }
  assert.throws(()=>parseStaticBatch('{',h.batch.scope),/BATCH_RECOVERY_INVALID/);
  assert.throws(()=>parseStaticBatch('x'.repeat(32769),h.batch.scope),/BATCH_RECOVERY_INVALID/);
});

test('identity switches fence late acknowledgements and prevent a following submission',async()=>{
  const h=harness();let authorized=true;
  h.io.assertIdentity=()=>{if(!authorized)throw new APIError('ANALYSIS_IDENTITY_CHANGED');};
  h.io.submit=async(plan,key)=>{h.sent.push({plan,key});const value=h.response(plan,key);authorized=false;return value;};
  await assert.rejects(runStaticBatch(h.batch,h.io),/ANALYSIS_IDENTITY_CHANGED/);
  assert.equal(h.sent.length,1);assert.equal(h.durable().entries[0].state,'submitting');
  assert.equal(h.durable().entries[1].attempted,false);
});

test('5xx errors with quota text and aborted POSTs remain uncertain instead of granting a fresh key',async()=>{
  for(const code of ['server','abort']){
    const h=harness();const controller=new AbortController();h.io.signal=controller.signal;
    h.io.submit=async(plan,key)=>{h.sent.push({plan,key});if(code==='abort'){controller.abort();throw controller.signal.reason;}throw new APIError('CLOUD_QUOTA_EXHAUSTED',503);};
    const result=await runStaticBatch(h.batch,h.io);
    assert.equal(result.entries[0].state,'uncertain');assert.equal(canReplaceBatch(result),false);assert.equal(h.sent.length,1);
  }
});
