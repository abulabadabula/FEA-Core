import test from 'node:test';
import assert from 'node:assert/strict';
import { FEAApi } from '../src/lib/backend/api.ts';
import { checkSavedSnapshot } from '../src/lib/backend/snapshot.ts';

const project=crypto.randomUUID(),model=crypto.randomUUID(),branch=crypto.randomUUID(),revision=crypto.randomUUID();
const source='{"loads":[{"value":7}]}',profile='frontend-fea2d-v1';
const binding={model:{project_id:project,model_id:model,dimension:2},branch:{model_id:model,branch_id:branch,head_revision_id:null,version:0},etag:`"branch:${branch}:0"`};
async function snapshot(){return {binding:{...binding,branch:{...binding.branch,head_revision_id:revision,version:1},etag:`"branch:${branch}:1"`},revision:{metadata:{revision_id:revision,model_id:model,branch_id:branch,source_profile:profile,source_hash:'sha256:'+Buffer.from(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(source))).toString('hex')},source_document:source,canonical_model:{dimension:2}}};}
test('Save Model uses one snapshot POST with the current branch ETag, without draft or read-back calls',async t=>{
 const calls=[],old=globalThis.fetch;t.after(()=>{globalThis.fetch=old;});
 globalThis.fetch=async(url,init)=>{calls.push({path:url.pathname,init});return new Response(JSON.stringify(await snapshot()));};
 const api=new FEAApi('http://127.0.0.1:1',()=>null);
 const result=await api.saveSnapshot(project,binding,source,profile);
 await checkSavedSnapshot(result,binding,project,2,source,profile);
 assert.equal(calls.length,1);assert.ok(calls[0].path.endsWith(`/branches/${branch}/snapshots`));assert.equal(calls[0].init.headers.get('If-Match'),binding.etag);
 assert.equal(JSON.parse(calls[0].init.body).source_document,source);
});
test('all selected cases and current source are sent together in one preparation request',async t=>{
 const calls=[],old=globalThis.fetch;t.after(()=>{globalThis.fetch=old;});
 globalThis.fetch=async(url,init)=>{calls.push({path:url.pathname,init});return new Response(JSON.stringify({snapshot:await snapshot(),plans:[],timings_ms:{snapshot:2}}));};
 const api=new FEAApi('http://127.0.0.1:1',()=>null),prescribed=[{node_id:'node:1',dof:'UX',value:0.001}];
 await api.prepareAnalysis(project,binding,source,profile,['case:1','case:2'],'',prescribed);
 assert.equal(calls.length,1);assert.ok(calls[0].path.endsWith('/analysis-preparation'));
 const input=JSON.parse(calls[0].init.body);assert.deepEqual(input.case_ids,['case:1','case:2']);assert.deepEqual(input.prescribed,prescribed);assert.equal(input.source_document,source);
 assert.ok(!calls[0].path.includes('analysis-jobs'),'preparation cannot submit a computation');
});
test('snapshot acknowledgements verify source hash, exact input and project/model/branch/head bindings',async()=>{
 const value=await snapshot();await checkSavedSnapshot(value,binding,project,2,source,profile);
 for(const patch of [{source_hash:'sha256:'+'0'.repeat(64)},{model_id:crypto.randomUUID()},{branch_id:crypto.randomUUID()},{revision_id:crypto.randomUUID()},{source_profile:'canonical-si/1'}]){
  const changed=structuredClone(value);Object.assign(changed.revision.metadata,patch);await assert.rejects(checkSavedSnapshot(changed,binding,project,2,source,profile));
 }
 const changed=structuredClone(value);changed.revision.source_document+=' ';await assert.rejects(checkSavedSnapshot(changed,binding,project,2,source,profile));
 const foreign=structuredClone(value);foreign.binding.model.project_id=crypto.randomUUID();await assert.rejects(checkSavedSnapshot(foreign,binding,project,2,source,profile));
});
test('a malformed branch version or ETag never replaces the saved workspace binding',async()=>{
 for(const patch of [{version:-1},{version:0.5}]){const value=await snapshot();Object.assign(value.binding.branch,patch);await assert.rejects(checkSavedSnapshot(value,binding,project,2,source,profile));}
 const value=await snapshot();value.binding.etag='wrong';await assert.rejects(checkSavedSnapshot(value,binding,project,2,source,profile));
});
