import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {FEAApi} from '../src/lib/backend/api.ts';
import {decodeResultPage,decodeResultPageAsync,RESULT_BINARY_MEDIA,MAX_RESULT_BYTES} from '../src/lib/backend/binaryResults.ts';
import {nativeEvidence} from './native-evidence.mjs';

const bytes=Uint8Array.from(readFileSync(nativeEvidence('R08','native-page.bin')));
const expectedText=readFileSync(nativeEvidence('R08','native-page.json'),'utf8');
const expected=JSON.parse(expectedText);
const project='00000000-0000-0000-0000-000000000008',id=expected.result_id;
const hash='sha256:'+createHash('sha256').update(bytes).digest('hex');
const binary=()=>new Response(bytes.slice(),{headers:{'Content-Type':RESULT_BINARY_MEDIA,'X-Content-SHA256':hash,ETag:'"frozen-page"'}});
function fetchFor(t,handler,token=()=> 'TEST_ONLY'){
 const original=globalThis.fetch;globalThis.fetch=handler;t.after(()=>{globalThis.fetch=original;});return new FEAApi('http://127.0.0.1:8000',token);
}

test('actual native float64 page decodes exactly, retaining null masks and source/FE metadata',()=>{
 const decoded=decodeResultPage(bytes.slice().buffer);assert.deepEqual(decoded,expected);
 assert.ok(decoded.rows.some(r=>r.components.includes(null)));
 assert.ok(decoded.rows.every(r=>r.analysis_entity_id));
});
test('truncated, forged NPY headers, nonfinite payloads and oversized pages fail closed',()=>{
 assert.throws(()=>decodeResultPage(bytes.slice(0,-1).buffer),{code:'RESULT_BINARY_INVALID'});
 const altered=bytes.slice(),view=new DataView(altered.buffer),start=4+view.getUint32(0,true);altered[start+6]=1;
 assert.throws(()=>decodeResultPage(altered.buffer),{code:'RESULT_BINARY_INVALID'});
 assert.throws(()=>decodeResultPage(new ArrayBuffer(MAX_RESULT_BYTES+1)),{code:'RESULT_BINARY_INVALID'});
 const nan=bytes.slice();new DataView(nan.buffer).setFloat64(nan.length-8,NaN,true);
 assert.throws(()=>decodeResultPage(nan.buffer),{code:'RESULT_BINARY_INVALID'});
});
test('binary query caches immutable versions only after fresh authorization and isolates credentials',async t=>{
 let token='TEST_ONLY_A',calls=0;const headers=[];
 const api=fetchFor(t,async(_url,init)=>{
   headers.push(new Headers(init.headers));calls++;
   if(calls===2)return new Response(null,{status:304,headers:{ETag:'"frozen-page"'}});
   if(calls===3)return new Response(JSON.stringify({code:'AUTH_INVALID'}),{status:401,headers:{'Content-Type':'application/json'}});
   return binary();
 },()=>token);
 const q={field:'nodal_translation',limit:200};const first=await api.query(project,id,q);first.rows[0].components[0]=123456;
 assert.deepEqual(await api.query(project,id,q),expected);assert.equal(headers[1].get('If-None-Match'),'"frozen-page"');
 token='TEST_ONLY_B';await assert.rejects(api.query(project,id,q),{code:'AUTH_INVALID'});assert.equal(headers[2].get('If-None-Match'),null);
 assert.deepEqual(await api.query(project,id,q),expected);assert.equal(calls,4);
});
test('page digests and identity changes cannot populate the result cache',async t=>{
 let token='TEST_ONLY_A',calls=0;
 const api=fetchFor(t,async()=>{calls++;if(calls===1){const r=binary();r.headers.set('X-Content-SHA256','sha256:'+'0'.repeat(64));return r;}token='TEST_ONLY_B';return binary();},()=>token);
 await assert.rejects(api.query(project,id,{field:'nodal_translation'}),{code:'API_PROTOCOL_INVALID'});
 await assert.rejects(api.query(project,id,{field:'nodal_translation'}),{code:'API_IDENTITY_CHANGED'});
});
test('abort cancels a pending response stream and decoder work',async t=>{
 let cancelled=false;const abort=new AbortController();
 const api=fetchFor(t,async()=>new Response(new ReadableStream({pull(){return new Promise(()=>{});},cancel(){cancelled=true;}}),{headers:{'Content-Type':RESULT_BINARY_MEDIA}}));
 const pending=api.query(project,id,{field:'nodal_translation'},abort.signal);
 await new Promise(resolve=>setTimeout(resolve,5));abort.abort();await assert.rejects(pending,{name:'AbortError'});assert.equal(cancelled,true);
 await assert.rejects(decodeResultPageAsync(bytes.slice().buffer,abort.signal),{name:'AbortError'});
});
test('older JSON query responses remain supported under the same page budget',async t=>{
 const api=fetchFor(t,async()=>new Response(expectedText,{headers:{'Content-Type':'application/json'}}));
 assert.deepEqual(await api.query(project,id,{field:'nodal_translation'}),expected);
});
