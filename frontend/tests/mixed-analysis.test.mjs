import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {buildModalPlan} from '../src/lib/backend/modalPlan.ts';
import {createStaticBatch,parseStaticBatch,runStaticBatch,staticBatchChoice} from '../src/lib/backend/staticBatch.ts';
import {parseModel2D,serializeModel2D} from '../src/features/fea2d/model.ts';
import {modalGeometry} from '../src/features/fea/shared/modalView.ts';

const modal={case_id:'modal:1',mass:{nodal:[{node_id:'node:2',mass_kg:1000}]},settings:{modes:2,max_reduced_dofs:600}};
const model={dimension:2,nodes:[{id:'node:1',coordinates:[0,0,0]},{id:'node:2',coordinates:[4,0,0]}],elements:[{id:'frame:1',kind:'frame2d',node_ids:['node:1','node:2']}],load_cases:[{id:'case:1',kind:'linear_static'}],load_patterns:[]};

test('planar modal selects an explicitly qualified planar rule and retains planar compiler settings',()=>{
  const cap=dimension=>[{engine:'native-modal-3d',engine_version:'0.1.0',adapter_version:'1',verified_rules:[{analysis:'modal',dimension}]}];
  assert.throws(()=>buildModalPlan(model,cap(3),modal,'',true),/NO_DEPLOYED_MODAL_ENGINE/);
  const p=buildModalPlan(model,cap(2),modal,'',true);
  assert.equal(p.analysis.kind,'modal');assert.equal(p.settings.compiler.constraint_policy,'reject');
  assert.equal(p.settings.compiler.shell_policy,'reject');assert.equal(p.settings.modal.settings.modes,2);
  assert.equal(p.analysis.wall_time_seconds,30);assert.deepEqual(p.analysis.output_fields,['modal_summary','modal_shape']);
});

test('planar source roundtrips modal mass and rejects deleted mass nodes',()=>{
  const m={version:1,nodes:[{id:1,x:0,y:0,restraints:{ux:true,uy:true,rz:true}},{id:2,x:4,y:0,restraints:{ux:false,uy:false,rz:false}}],frames:[{id:1,nodes:[1,2],E:200e6,A:.01,I:8.33e-6}],areas:[],modalAnalysis:modal};
  assert.deepEqual(parseModel2D(serializeModel2D(m)).modalAnalysis,modal);
  const orphan=structuredClone(m);orphan.modalAnalysis.mass.nodal[0].node_id='node:999';
  assert.throws(()=>parseModel2D(JSON.stringify(orphan)),/existing node/);
});

test('planar modal wireframe uses verified XY translations and never invents a missing active DOF',()=>{
  const f=JSON.parse(readFileSync(new URL('./fixtures/free-modal-2d-data.json',import.meta.url)));
  const g=modalGeometry(model,f.rows['mode:1'],'r','v','mode:1',1,f.geometry,f.geometry_checksum);
  assert.ok(g.nodes.every(n=>n.translation[2]===0));assert.equal(g.nodes.length,2);
  assert.throws(()=>modalGeometry(model,f.rows['mode:1'].filter(r=>r.dof!=='UY'),'r','v','mode:1',1,f.geometry,f.geometry_checksum),/DOF_INVALID/);
});

function harness(){
  const revision=crypto.randomUUID(),rh='sha256:'+'a'.repeat(64),ids=['case:1','modal:1'];
  const plans=ids.map((id,i)=>({expires_at:new Date(Date.now()+600000).toISOString(),plan:{plan_id:crypto.randomUUID(),plan_hash:'sha256:'+String(i+1).repeat(64),revision_id:revision,revision_hash:rh,request:{kind:i?'modal':'linear_static',case_ids:[id]}}}));
  let saved=createStaticBatch('scope',staticBatchChoice(ids,'',[],modal),ids,plans);
  const sent=[],jobs=new Map();let lose=true;
  const io={project:'project',signal:new AbortController().signal,interval:0,now:Date.now,assertIdentity(){},assertCurrentSource(){},save(b){saved=parseStaticBatch(JSON.stringify(b),'scope');},plan:async id=>plans.find(p=>p.plan.plan_id===id),
    submit:async(p,key)=>{assert.equal(saved.entries.find(e=>e.key===key).state,'submitting');sent.push(key);if(!jobs.has(key))jobs.set(key,{job_id:crypto.randomUUID(),project_id:'project',revision_id:revision,plan_id:p.plan.plan_id,plan_hash:p.plan.plan_hash,kind:'analysis',state:'succeeded'});if(p.plan.request.kind==='modal'&&lose){lose=false;throw new Error('lost acknowledgement');}return jobs.get(key);},
    job:async id=>[...jobs.values()].find(j=>j.job_id===id),watch:async()=>{throw new Error('Unexpected watch');},delay:async()=>{throw new Error('Unexpected fixed wait');}};
  return {plans,io,sent,jobs,saved:()=>saved};
}
test('mixed batch pauses uncertain modal and resumes with its original key on the same revision',async()=>{
  const h=harness();let b=await runStaticBatch(h.saved(),h.io);assert.equal(b.status,'paused');
  assert.deepEqual(b.entries.map(e=>e.kind),['linear_static','modal']);assert.equal(b.entries[1].state,'uncertain');
  b=await runStaticBatch(b,h.io);assert.equal(b.status,'completed');assert.equal(h.jobs.size,2);
  assert.equal(h.sent.length,3);assert.equal(h.sent[1],h.sent[2]);assert.equal(new Set(h.sent).size,2);
});
test('mixed recovery refuses a modal plan changed to static before submission',async()=>{
  const h=harness();h.plans[1].plan.request.kind='linear_static';
  const b=await runStaticBatch(h.saved(),h.io);assert.equal(b.error,'BATCH_PLAN_BINDING_INVALID');assert.equal(h.sent.length,1);
});

test('mixed recovery stores modal identity only; large physical mass lists stay in the source revision',()=>{
  const heavy={...modal,mass:{nodal:Array.from({length:1000},(_,i)=>({node_id:`node:${i}`,mass_kg:123.456789}))}};
  const choice=staticBatchChoice(['case:1','modal:1'],'',[],heavy);
  assert.ok(choice.length<512);assert.equal(choice.includes('mass_kg'),false);assert.equal(choice.includes('123.456789'),false);
});
