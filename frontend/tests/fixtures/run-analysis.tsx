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
import { staticCaseData, caseFixtureId as id } from './static-case-data.mjs';
import fixtures from '../../../backend/examples/native-completion/R09/native-viewer-fixtures.json';
import '../../src/index.css';
const dimension=new URLSearchParams(location.search).get('dimension')==='3'?3:2;
const f=await staticCaseData(fixtures.find(v=>v.kind===(dimension===3?'body':'beam2d')),2);
const serverKey=`run-analysis-server:${dimension}`;
const read=()=>JSON.parse(localStorage.getItem(serverKey)??'{"plans":{},"jobs":{},"requests":[],"saves":0,"creates":0,"deleted":[]}');
const write=value=>localStorage.setItem(serverKey,JSON.stringify(value));
const defs=defaultDefinitions2D();defs.patterns.forEach(p=>{p.selfWeight=0;});
defs.loadCases=[1,2].map(n=>({id:n,name:`Case ${n}`,type:'Linear Static',patterns:[{patternId:1,factor:n}]}));
const planar={version:1,nodes:[{id:1,x:0,y:0,restraints:{ux:true,uy:true,rz:true}},{id:2,x:4,y:0,restraints:{ux:false,uy:false,rz:false}}],frames:[{id:1,nodes:[1,2],E:200e6,A:0.01,I:8.33e-6}],areas:[],definitions:defs};
const spatial={...emptyModel(),patterns:defs.patterns,loadCases:defs.loadCases,nodes:[{id:1,x:0,y:0,z:0,restraints:['UX','UY','UZ','RX','RY','RZ']},{id:2,x:4,y:0,z:0,restraints:[]}],frames:[{id:1,nodes:[1,2],sectionId:store.getState().properties.sections[0].id,rotation:0,releasesI:[],releasesJ:[]}]};
const source=dimension===2?serializeModel2D(planar):JSON.stringify({format:'Test-PDF 3D Preprocessor',units:{force:'kN',length:'m'},model:spatial,library:store.getState().properties});
Object.assign(f.revision.metadata,{model_id:id(90),branch_id:id(91)});f.revision.source_document=read().source??source;
const binding={model:{model_id:id(90),project_id:f.project,dimension,name:'Run fixture'},branch:{branch_id:id(91),model_id:id(90),name:'main',head_revision_id:f.revision.metadata.revision_id,version:1},etag:'"branch:fixture:1"'};
const descriptor=f.api.resultDescriptor;
Object.assign(f.api,{
  createModel:async()=>{const s=read();s.creates++;write(s);return binding;},
  saveRevision:async(_p,b,text,_profile,signal,_draft,onDraft)=>{
    if(window.__holdSave)await new Promise(resolve=>{window.__releaseSave=resolve;});
    signal.throwIfAborted();
    if(window.__denySave)throw new APIError('AUTH_FORBIDDEN',403);
    const s=read();s.saves++;s.source=text;write(s);f.revision.source_document=text;onDraft?.({id:id(92),etag:'draft:1'});
    return {revision:f.revision.metadata,branch:binding.branch,etag:binding.etag};
  },
  capabilities:async()=>[{engine:dimension===3?'native-3d':'native-2d',engine_version:'0.1.0',adapter_version:'local-ui',verified_rules:[]}],
  modelRevisions:async()=>({items:read().saves?[f.revision.metadata]:[],next_cursor:null}),
  modelAnalysisJobs:async()=>({items:Object.values(read().jobs),next_cursor:null}),
  plan:async(_p,revision,request)=>{
    if(window.__denyPlan)throw new APIError('PLAN_MODEL_INVALID',422,'local-trace',[{code:'SECTION_PROPERTY_REQUIRED',pointer:'/sections/0',message:'Local fixture section check',entity_ids:['frame:1']}]);
    const caseId=request.analysis.case_ids[0],record=f.records.find(r=>r.job.revision_id===revision&&r.overview.summary.case_ids[0]===caseId);
    if(!record)throw new Error('UNEXPECTED_FIXTURE_CASE');
    const value={expires_at:new Date(Date.now()+600000).toISOString(),plan:{plan_id:record.job.plan_id,plan_hash:record.job.plan_hash,revision_id:revision,revision_hash:f.revision.metadata.content_hash,solver:{engine:dimension===3?'native-3d':'native-2d',engine_version:'0.1.0',adapter_version:'local-ui'},request:request.analysis,execution:{settings:request.settings,budgets:{wall_time_seconds:30,memory_mib:512,max_dofs:dimension===3?6000:300}}}};
    const s=read();s.plans[value.plan.plan_id]=value;write(s);return value;
  },
  frozenPlan:async(_p,plan)=>read().plans[plan],
  submit:async(_p,plan,key)=>{
    const s=read();s.requests.push({key,plan:plan.plan.plan_id});const record=f.records.find(r=>r.job.plan_id===plan.plan.plan_id);
    if(!s.jobs[key])s.jobs[key]={...record.job,state:window.__failTask?'failed':'succeeded',error_code:window.__failTask?'NUMERICAL_INSTABILITY':undefined};
    write(s);if(window.__loseReply){window.__loseReply=false;throw new TypeError('Local lost acknowledgement');}return s.jobs[key];
  },
  job:async(_p,job)=>Object.values(read().jobs).find(j=>j.job_id===job),
  resultDescriptor:async(p,job)=>{const value=await descriptor(p,job);if(read().deleted.includes(value.result_id))throw new APIError('RESOURCE_NOT_FOUND',404);return value;},
  deleteAnalysisResult:async(_p,result)=>{const s=read();s.deleted.push(result);write(s);},
});
window.__runServer=read;window.__store=store;
window.__analysisTestAuth={profile:'local',user:{id:'run-owner'},tenantId:'run-tenant',api:f.api};
const key=`test-pdf:fea${dimension}d:${location.pathname}`;
if(!localStorage.getItem(key))localStorage.setItem(key,dimension===2?JSON.stringify(planar):JSON.stringify({model:spatial,library:store.getState().properties}));
const Workspace=dimension===3?ThreeWorkspace:TwoWorkspace;
function Fixture(){const [,update]=useState(0);window.__runIdentity=value=>{window.__analysisTestAuth.user={id:value};update(n=>n+1);};return <Workspace/>;}
createRoot(document.getElementById('root')).render(<StrictMode><Provider store={store}><TooltipProvider><div className="flex h-screen flex-col"><Fixture/></div></TooltipProvider></Provider></StrictMode>);
