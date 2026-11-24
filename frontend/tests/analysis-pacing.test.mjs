import test from 'node:test';
import assert from 'node:assert/strict';
import {AnalysisPacing} from '../src/lib/backend/analysisPacing.ts';

test('cloud analysis spaces writes by 11 seconds and reads by 3 seconds without adding requests',async t=>{
  t.mock.timers.enable({apis:['Date','setTimeout'],now:100000});
  const limiter=new AnalysisPacing(),signal=new AbortController().signal;
  let writes=0,reads=0;
  const a=limiter.wait(true,true,signal).then(()=>{writes++;});t.mock.timers.tick(0);await a;
  const b=limiter.wait(true,true,signal).then(()=>{writes++;});
  const c=limiter.wait(true,false,signal).then(()=>{reads++;});t.mock.timers.tick(0);await c;
  const d=limiter.wait(true,false,signal).then(()=>{reads++;});
  t.mock.timers.tick(2999);await Promise.resolve();assert.equal(reads,1);assert.equal(writes,1);
  t.mock.timers.tick(1);await d;assert.equal(reads,2);
  t.mock.timers.tick(7999);await Promise.resolve();assert.equal(writes,1);
  t.mock.timers.tick(1);await b;assert.equal(writes,2);
});
test('cancelled pacing never authorizes the next network action',async t=>{
  t.mock.timers.enable({apis:['Date','setTimeout'],now:100000});
  const limiter=new AnalysisPacing(),controller=new AbortController();
  const first=limiter.wait(true,true,controller.signal);t.mock.timers.tick(0);await first;
  let request=false;const pending=limiter.wait(true,true,controller.signal).then(()=>{request=true;});controller.abort();
  await assert.rejects(pending);t.mock.timers.tick(11000);assert.equal(request,false);
});
test('local analysis incurs no artificial pacing delay',async()=>{
  const limiter=new AnalysisPacing(),signal=new AbortController().signal;
  await limiter.wait(false,true,signal);await limiter.wait(false,true,signal);await limiter.wait(false,false,signal);
});
