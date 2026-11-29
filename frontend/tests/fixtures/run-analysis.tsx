import { Toaster } from '../../src/components/ui/sonner';
// Local UI test data only. No solver, credentials or external services.
import { StrictMode, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { Provider } from 'react-redux';
import { TooltipProvider } from '../../src/components/ui/tooltip';
import { store } from '../../src/app/store';
import { TwoWorkspace } from '../../src/features/fea2d/TwoWorkspace';
import { ThreeWorkspace } from '../../src/features/fea3d/ThreeWorkspace';
import { emptyModel } from '../../src/features/fea3d/model';
import { serializeModel2D } from '../../src/features/fea2d/model';
import { defaultDefinitions2D } from '../../src/features/fea2d/definitions';
import { APIError } from '../../src/lib/backend/api';
import { buildModalPlan } from '../../src/lib/backend/modalPlan';
import { buildStaticPlan } from '../../src/lib/backend/staticPlan';
import { staticCaseData, caseFixtureId as id } from './static-case-data.mjs';
import spatialModalData from './free-modal-data.json';
import planarModalData from './free-modal-2d-data.json';
import fixtures from '../../../backend/examples/native-completion/R09/native-viewer-fixtures.json';
import '../../src/index.css';
const onlineModal=new URLSearchParams(location.search).has('modal-cloud');
const versioned=new URLSearchParams(location.search).has('versions');
const dimension=new URLSearchParams(location.search).get('dimension')==='3'?3:2;
const modalData=dimension===2?planarModalData:spatialModalData;
const f=await staticCaseData(fixtures.find(v=>v.kind===(dimension===3?'body':'beam2d')),onlineModal?3:2);
if(onlineModal){f.revision.canonical_model.load_cases=f.revision.canonical_model.load_cases.slice(0,2);}
const serverKey=`run-analysis-server:${dimension}`;
const read=()=>JSON.parse(localStorage.getItem(serverKey)??'{"plans":{},"jobs":{},"requests":[],"saves":0,"creates":0,"deleted":[]}');
const write=value=>localStorage.setItem(serverKey,JSON.stringify(value));
const defs=defaultDefinitions2D();defs.patterns.forEach(p=>{p.selfWeight=0;});
defs.loadCases=[1,2].map(n=>({id:n,name:`Case ${n}`,type:'Linear Static',patterns:[{patternId:1,factor:n}]}));
const planar={version:1,nodes:[{id:1,x:0,y:0,restraints:{ux:true,uy:true,rz:true}},{id:2,x:4,y:0,restraints:{ux:false,uy:false,rz:false}}],frames:[{id:1,nodes:[1,2],E:200e6,A:0.01,I:8.33e-6}],areas:[],definitions:defs,loads:versioned?[{id:1,patternId:1,target:'node:2',values:[0,-10,0]}]:[]};
const spatial={...emptyModel(),patterns:defs.patterns,loadCases:defs.loadCases,nodes:[{id:1,x:0,y:0,z:0,restraints:['UX','UY','UZ','RX','RY','RZ']},{id:2,x:4,y:0,z:0,restraints:[]}],frames:[{id:1,nodes:[1,2],sectionId:store.getState().properties.sections[0].id,rotation:0,releasesI:[],releasesJ:[]}]};
if(onlineModal){const input={case_id:'modal:local',mass:{nodal:[{node_id:'node:2',mass_kg:1000}]},settings:{modes:dimension===2?2:3,max_reduced_dofs:600}};if(!new URLSearchParams(location.search).has('legacy-modal')){if(dimension===2)planar.modalAnalysis=input;else spatial.modalAnalysis=input;}f.revision.metadata.content_hash=modalData.normalization.revision_hash;f.records[2].job.plan_hash=modalData.normalization.plan_hash;}
if(onlineModal)for(const record of f.records)record.overview.provenance.revision_hash=f.revision.metadata.content_hash;
const source=dimension===2?serializeModel2D(planar):JSON.stringify({format:'Test-PDF 3D Preprocessor',units:{force:'kN',length:'m'},model:spatial,library:store.getState().properties});
Object.assign(f.revision.metadata,{model_id:id(90),branch_id:id(91)});f.revision.source_document=read().source??source;
const binding={model:{model_id:id(90),project_id:f.project,dimension,name:'Run fixture'},branch:{branch_id:id(91),model_id:id(90),name:'main',head_revision_id:null,version:0},etag:'"branch:fixture:0"'};
const descriptor=f.api.resultDescriptor;
const baseRevision=structuredClone(f.revision);
async function snapshotSave(_p,b,text,_profile,signal){
  if(window.__holdSave)await new Promise(resolve=>{window.__releaseSave=resolve;});
  signal.throwIfAborted();if(window.__denySave)throw new APIError('AUTH_FORBIDDEN',403);
  const s=read();s.snapshotRequests??=[];s.snapshotRequests.push({source:text});
  if(s.concurrentHead)throw new APIError('PRECONDITION_FAILED',412,'local-head-concurrency');
  let value=s.publication;
  if(!value||s.source!==text){
    s.saves++;s.source=text;f.revision=structuredClone(baseRevision);
    if(versioned)f.revision.metadata.revision_id=id(110+s.saves);
    f.revision.metadata.provenance={publication_version:'direct-snapshot/1'};f.revision.metadata.source_profile=_profile;
    f.revision.metadata.source_hash='sha256:'+Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(text))),v=>v.toString(16).padStart(2,'0')).join('');
    f.revision.source_document=text;
    binding.branch={...b.branch,head_revision_id:f.revision.metadata.revision_id,version:s.saves};binding.etag=`"branch:${binding.branch.branch_id}:${s.saves}"`;
    s.revisions??={};s.revisions[f.revision.metadata.revision_id]=structuredClone(f.revision);
    value={binding:structuredClone(binding),revision:structuredClone(f.revision),reused:false};s.publication=value;
  }else{value={...value,reused:true};f.revision=structuredClone(value.revision);}
  for(const r of f.records){r.job.revision_id=f.revision.metadata.revision_id;r.overview.revision_id=f.revision.metadata.revision_id;r.manifest.revision_id=f.revision.metadata.revision_id;r.descriptor.revision_id=f.revision.metadata.revision_id;}
  write(s);
  if(window.__staleReadback)return {...value,revision:Object.values(s.revisions)[0]};
  return structuredClone(value);
}
Object.assign(f.api,{
  createModel:async()=>{const s=read();s.creates++;write(s);return binding;},
  saveRevision:async()=>{throw new Error('OLD_DRAFT_PROTOCOL_FORBIDDEN');},
  saveSnapshot:snapshotSave,
  prepareAnalysis:async(p,b,text,profile,ids,engine,prescribed,signal,modal)=>{
    const s=read();s.preparations=(s.preparations??0)+1;write(s);
    const snapshot=await snapshotSave(p,b,text,profile,signal);
    try{
      const caps=await f.api.capabilities(p,signal),plans=[];
      for(const id of ids)plans.push(await f.api.plan(p,snapshot.revision.metadata.revision_id,buildStaticPlan(snapshot.revision.canonical_model,caps,id,engine,prescribed),signal));
      if(modal)plans.push(await f.api.plan(p,snapshot.revision.metadata.revision_id,buildModalPlan(snapshot.revision.canonical_model,caps,modal,ids.length?'':engine,onlineModal),signal));
      return {snapshot,plans,timings_ms:{snapshot:3,plans:4}};
    }catch(error){if(!(error instanceof APIError))throw error;return {snapshot,plans:[],timings_ms:{snapshot:3},error_code:error.code,issues:error.issues,trace_id:error.traceId};}
  },
  revision:async(_p,revision)=>{const value=read().revisions?.[revision]??f.revision;if(window.__staleReadback&&versioned){const all=Object.values(read().revisions??{});return all[0];}return structuredClone(value);},
  capabilities:async()=>[{engine:dimension===3?'native-3d':'native-2d',engine_version:'0.1.0',adapter_version:'local-ui',verified_rules:[]},...(onlineModal?[{engine:'native-modal-3d',engine_version:'0.1.0',adapter_version:'local-ui',verified_rules:[{analysis:'modal',dimension}]}]:[])],
  models:async()=>read().publication?[read().publication.binding.model]:[],
  branches:async()=>read().publication?[read().publication.binding.branch]:[],
  modelRevisions:async()=>({items:read().saves?[f.revision.metadata]:[],next_cursor:null}),
  modelAnalysisJobs:async()=>({items:Object.values(read().jobs),next_cursor:null}),
  plan:async(_p,revision,request)=>{
    if(window.__denyPlan)throw new APIError('PLAN_MODEL_INVALID',422,'local-trace',[{code:'SECTION_PROPERTY_REQUIRED',pointer:'/sections/0',message:'Local fixture section check',entity_ids:['frame:1']}]);
    const caseId=request.analysis.case_ids[0],record=request.analysis.kind==='modal'?f.records[2]:f.records.find(r=>r.job.revision_id===revision&&r.overview.summary.case_ids[0]===caseId);
    if(!record)throw new Error('UNEXPECTED_FIXTURE_CASE');
    const value={expires_at:new Date(Date.now()+600000).toISOString(),plan:{plan_id:record.job.plan_id,plan_hash:record.job.plan_hash,revision_id:revision,revision_hash:f.revision.metadata.content_hash,solver:{engine:request.analysis.kind==='modal'?'native-modal-3d':dimension===3?'native-3d':'native-2d',engine_version:'0.1.0',adapter_version:'local-ui'},request:request.analysis,execution:{settings:request.settings,budgets:{wall_time_seconds:30,memory_mib:512,max_dofs:dimension===3?6000:300}}}};
    if(window.__stalePlan&&versioned)value.plan.revision_id=Object.keys(read().revisions)[0];
    const s=read();s.plans[value.plan.plan_id]=value;write(s);return value;
  },
  frozenPlan:async(_p,plan)=>{const s=read();s.frozenReads=(s.frozenReads??0)+1;write(s);return s.plans[plan];},
  submit:async(_p,plan,key)=>{
    const s=read();s.requests.push({key,plan:plan.plan.plan_id});const record=f.records.find(r=>r.job.plan_id===plan.plan.plan_id);
    if(!s.jobs[key])s.jobs[key]={...record.job,state:window.__failTask?'failed':'succeeded',error_code:window.__failTask?'NUMERICAL_INSTABILITY':undefined};
    write(s);if(window.__loseReply){window.__loseReply=false;throw new TypeError('Local lost acknowledgement');}return s.jobs[key];
  },
  job:async(_p,job)=>Object.values(read().jobs).find(j=>j.job_id===job),
  resultDescriptor:async(p,job)=>{const value=await descriptor(p,job);if(read().deleted.includes(value.result_id))throw new APIError('RESOURCE_NOT_FOUND',404);return value;},
  resultDescriptors:async(_p,ids)=>f.records.filter(r=>ids.includes(r.job.job_id)&&!read().deleted.includes(r.manifest.result_id)).map(r=>r.descriptor),
  deleteAnalysisResult:async(_p,result)=>{const s=read();s.deleted.push(result);write(s);},
});
if(onlineModal){
  const record=f.records[2];window.__modalReads={shapes:0,geometry:0};
  const staticDescriptors=f.api.resultDescriptors;
  const timings={sandbox_start:50, input_upload:2, process_bootstrap:20, assembly:0.5, solve:1.25, postprocessing:2, artifact_upload_verify:5};
  const timingData={
    timings_ms:timings,
    queue_timing:{created_to_received_ms:1250,received_to_claim_ms:250,delivery_count:2},
    output_transfers:[{name:'fields.bin',bytes_read:256,elapsed_ms:12}],
  };
  f.records.forEach(r=>{Object.assign(r.overview,timingData);r.job.finished_at=new Date(Date.parse(r.job.created_at)+100).toISOString();});
  const overview=()=>({...record.descriptor,revision_id:f.revision.metadata.revision_id,analysis:'modal',quality:'passed',provenance:modalData.normalization,...timingData});
  const runValue=request=>{
    const state=read(), run=state.runs?.[request.run_id];
    if(!run)throw new APIError('RESOURCE_NOT_FOUND',404);
    return {request:run.request,jobs:[...run.jobs,...Array(run.request.entries.length-run.jobs.length).fill(null)],
      state:run.jobs.length===run.request.entries.length&&run.jobs.every(j=>j.state==='succeeded')?'completed':run.paused?'paused':'running',error_code:null};
  };
  const advanceRun=async request=>{
    let state=read(),run=state.runs[request.run_id];
    for(const [index,entry]of run.request.entries.entries()){
      if(run.jobs[index]){if(run.jobs[index].state!=='succeeded')break;continue;}
      const plan=state.plans[entry.plan_id];
      const job=await f.api.submit(f.project,plan,entry.idempotency_key);
      state=read();run=state.runs[request.run_id];run.jobs.push(job);write(state);
      if(job.state!=='succeeded')break;
    }
    return runValue(request);
  };
  Object.assign(f.api,{
    startRun:async(_p,request)=>{
      const state=read();state.runs??={};
      if(!state.runs[request.run_id])state.runs[request.run_id]={request,jobs:[],paused:false};
      write(state);return advanceRun(request);
    },
    cleanupModelRuns:async()=>[],
    runStatus:async(_p,id)=>runValue({run_id:id}),
    resumeRun:async(_p,id)=>{
      const state=read(),run=state.runs?.[id];
      if(!run)throw new APIError('RESOURCE_NOT_FOUND',404);
      run.paused=false;write(state);return advanceRun(run.request);
    },
    pauseRun:async(_p,id)=>{
      const state=read();state.runs[id].paused=true;write(state);return runValue({run_id:id});
    },
    resultDescriptor:async(p,job)=>job===record.job.job_id?({...record.descriptor,revision_id:f.revision.metadata.revision_id,analysis:'modal'}):descriptor(p,job),
    resultDescriptors:async(p,ids)=>(await staticDescriptors(p,ids)).map(value=>value.job_id===record.job.job_id?{...value,revision_id:f.revision.metadata.revision_id,analysis:'modal'}:value),
    modalSummary:async()=>overview(),
    modalShapes:async(_p,_r,q)=>{window.__modalReads.shapes++;const rows=modalData.rows[q.mode_id];return {...overview(),mode_id:q.mode_id,shape_is_physical_displacement:false,rows:rows.slice(q.offset,q.offset+q.limit),next_offset:null};},
    modalGeometry:async()=>{window.__modalReads.geometry++;return {...overview(),...modalData.normalization,geometry:modalData.geometry,geometry_hash:modalData.geometry_checksum,mesh_hash:null,shape_is_physical_displacement:false};},
  });
}
window.__runServer=read;window.__store=store;
if (onlineModal) {
  window.__resultRequests = [];
  for (const name of ['jobs','job','modelRevisions','modelAnalysisJobs','revision','resultDescriptor','resultDescriptors','summary','modalSummary','manifest','modalShapes','modalGeometry','downloadArtifact','startRun','runStatus','resumeRun','pauseRun']) {
    const readResult = f.api[name];
    f.api[name] = (...args) => { window.__resultRequests.push(name); return readResult(...args); };
  }
}
window.__analysisTestAuth={profile:onlineModal?'cloud':'local',user:{id:'run-owner'},tenantId:'run-tenant',api:f.api};
const key=`test-pdf:fea${dimension}d:${location.pathname}`;
if(!localStorage.getItem(key))localStorage.setItem(key,dimension===2?JSON.stringify(planar):JSON.stringify({model:spatial,library:store.getState().properties}));
const Workspace=dimension===3?ThreeWorkspace:TwoWorkspace;
function Fixture(){const [,update]=useState(0);window.__runIdentity=value=>{window.__analysisTestAuth.user={id:value};update(n=>n+1);};return <Workspace/>;}
createRoot(document.getElementById('root')).render(<StrictMode><Provider store={store}><TooltipProvider><div className="flex h-screen flex-col"><Fixture/><Toaster/></div></TooltipProvider></Provider></StrictMode>);
