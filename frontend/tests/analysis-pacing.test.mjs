import test from 'node:test';
import assert from 'node:assert/strict';
import {AnalysisPacing} from '../src/lib/backend/analysisPacing.ts';
import {FEAApi} from '../src/lib/backend/api.ts';
const signal=()=>new AbortController().signal;
test('writes burst within the six-request budget, then wait only for the window',async t=>{
 t.mock.timers.enable({apis:['Date','setTimeout'],now:100000});const budget=new AnalysisPacing();
 for(let i=0;i<6;i++)await budget.wait('write',signal());
 let done=false;const next=budget.wait('write',signal()).then(()=>{done=true;});
 t.mock.timers.tick(60999);await Promise.resolve();assert.equal(done,false);t.mock.timers.tick(1);await next;
});
test('heavy requests share reads and also have their own six-operation limit',async t=>{
 t.mock.timers.enable({apis:['Date','setTimeout'],now:100000});const budget=new AnalysisPacing();
 for(let i=0;i<6;i++)await budget.wait('heavy',signal());
 let done=false;const next=budget.wait('heavy',signal()).then(()=>{done=true;});
 for(let i=0;i<24;i++)await budget.wait('read',signal());
 t.mock.timers.tick(60999);await Promise.resolve();assert.equal(done,false);t.mock.timers.tick(1);await next;
});
test('cancelled window wait never authorizes an extra request',async t=>{
 t.mock.timers.enable({apis:['Date','setTimeout'],now:100000});const budget=new AnalysisPacing(),controller=new AbortController();
 for(let i=0;i<6;i++)await budget.wait('write',signal());
 const next=budget.wait('write',controller.signal);controller.abort();await assert.rejects(next);
});
test('API network timeout starts after window admission and every POST is sent once',async t=>{
 t.mock.timers.enable({apis:['Date','setTimeout'],now:100000});const calls=[];
 t.mock.method(globalThis,'fetch',async(url,options)=>{calls.push([String(url),options.method,Date.now()]);return new Response('{}');});
 const api=new FEAApi('http://127.0.0.1:1',()=> 'local-test',{cloud:true,identity:()=> 'owner'});
 for(let i=0;i<6;i++)await api.post('/api/v1/projects/p/analysis-plans',{});
 const next=api.post('/api/v1/projects/p/analysis-plans',{});
 t.mock.timers.tick(60000);await Promise.resolve();assert.equal(calls.length,6);t.mock.timers.tick(1000);await next;
 assert.equal(calls.length,7);assert.equal(calls[6][2]-calls[0][2],61000);
});
test('identity changes during a wait cannot send an old request',async t=>{
 t.mock.timers.enable({apis:['Date','setTimeout'],now:100000});let owner='a',calls=0;
 t.mock.method(globalThis,'fetch',async()=>{calls++;return new Response('{}');});
 const api=new FEAApi('http://127.0.0.1:1',()=> owner,{cloud:true,identity:()=> owner});
 for(let i=0;i<6;i++)await api.post('/api/v1/projects/p/results',{});
 const next=api.post('/api/v1/projects/p/results',{});const rejected=assert.rejects(next,/API_IDENTITY_CHANGED/);
 owner='b';t.mock.timers.tick(61000);await rejected;assert.equal(calls,6);
});


test('modal shape pages can use the bounded read budget when writes are exhausted', async t => {
  t.mock.timers.enable({ apis: ['Date', 'setTimeout'], now: 100000 });
  const calls = [];
  t.mock.method(globalThis, 'fetch', async url => {
    calls.push(new URL(url).pathname);
    return new Response('{}');
  });
  const api = new FEAApi('http://127.0.0.1:1', () => 'local-test', { cloud: true, identity: () => 'owner' });
  for (let i = 0; i < 6; i++) await api.post('/api/v1/projects/p/analysis-plans', {});
  for (let i = 0; i < 6; i++) await api.modalShapes('p', 'result', { mode_id: 'mode:1' });
  assert.equal(calls.filter(path => path.endsWith('/modal-shapes')).length, 6);
  const next = api.modalShapes('p', 'result', { mode_id: 'mode:2' });
  t.mock.timers.tick(60999);
  await Promise.resolve();
  assert.equal(calls.length, 12);
  t.mock.timers.tick(1);
  await next;
  assert.equal(calls.length, 13);
});
