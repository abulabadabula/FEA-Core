// Local-only lock/deletion fixtures. No database, credentials, solver or hosted API.
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { Provider } from 'react-redux';
import { TooltipProvider } from '../../src/components/ui/tooltip';
import { store } from '../../src/app/store';
import { TwoWorkspace } from '../../src/features/fea2d/TwoWorkspace';
import { ThreeWorkspace } from '../../src/features/fea3d/ThreeWorkspace';
import { emptyModel } from '../../src/features/fea3d/model';
import { serializeModel2D } from '../../src/features/fea2d/model';
import { APIError } from '../../src/lib/backend/api';
import { staticCaseData, caseFixtureId } from './static-case-data.mjs';
import fixtures from '../../../backend/examples/native-completion/R09/native-viewer-fixtures.json';
import '../../src/index.css';
const dimension = new URLSearchParams(location.search).get('dimension') === '3' ? 3 : 2;
const f = await staticCaseData(fixtures.find(value => value.kind === (dimension === 3 ? 'body' : 'beam2d')), 2);
const model = caseFixtureId(90), branch = caseFixtureId(91), serverKey = `model-lock-fixture-server:${dimension}`;
const read = () => JSON.parse(localStorage.getItem(serverKey) ?? '{"deleted":[]}');
const planar = { version: 1, nodes: [{id:1,x:0,y:0,restraints:{ux:true,uy:true,rz:true}},{id:2,x:4,y:0,restraints:{ux:false,uy:false,rz:false}}], frames:[{id:1,nodes:[1,2],E:200e6,A:0.01,I:8.33e-6}],areas:[] };
const spatial = { ...emptyModel(), nodes: [{id:1,x:0,y:0,z:0,restraints:['UX','UY','UZ']},{id:2,x:4,y:0,z:0,restraints:[]}] };
const source = dimension === 2 ? serializeModel2D(planar) : JSON.stringify({ format: 'Test-PDF 3D Preprocessor', units:{force:'kN',length:'m'},model:spatial,library:store.getState().properties });
Object.assign(f.revision.metadata, { model_id: model, branch_id: branch }); f.revision.source_document = source;
const descriptor = f.api.resultDescriptor, summary = f.api.summary, json = f.api.json;
let eventReads = 0; window.__eventReads = () => eventReads;
Object.assign(f.api, {
  json: async (...args) => { eventReads++; return json(...args); },
  summary: async (...args) => { if(window.__failResultMetadata)throw new APIError('RESULT_METADATA_UNAVAILABLE',503);return summary(...args); },
  modelRevisions: async () => ({items:[f.revision.metadata],next_cursor:null}),
  modelAnalysisJobs: async () => ({items:f.records.map(r=>({...r.job,state:window.__activeTask?'running':r.job.state})),next_cursor:null}),
  resultDescriptor: async (p,id) => { const value=await descriptor(p,id); if(read().deleted.includes(value.result_id))throw new APIError('RESOURCE_NOT_FOUND',404);return value; },
  resultDescriptors: async (_p, ids) => f.records.filter(r => ids.includes(r.job.job_id) && !read().deleted.includes(r.manifest.result_id)).map(r => r.descriptor),
  deleteAnalysisResult: async (_p,id) => {
    f.calls.writes++; if(window.__denyDelete)throw new APIError('AUTH_FORBIDDEN',403);
    if(!f.records.some(r=>r.manifest.result_id===id))throw new Error('WRONG_MODEL_RESULT');
    const state=read(); if(!state.deleted.includes(id))state.deleted.push(id);localStorage.setItem(serverKey,JSON.stringify(state));
    if(window.__loseDeleteReply){window.__loseDeleteReply=false;throw new TypeError('Lost fixture acknowledgement');}
  },
});
window.__lockFixture=f; window.__lockServer=read; window.__store=store;
window.__analysisTestAuth={profile:'local',user:{id:'lock-owner'},tenantId:'local-lock-tenant',api:f.api};
const modelKey = `test-pdf:fea${dimension}d:${location.pathname}`;
if (!localStorage.getItem(modelKey)) localStorage.setItem(modelKey,dimension===2?JSON.stringify(planar):JSON.stringify({model:spatial,library:store.getState().properties}));
const journalKey=`fea-analysis/1:lock-owner:${f.project}:${dimension}`;
if(!localStorage.getItem(journalKey))localStorage.setItem(journalKey,JSON.stringify({version:1,binding:{model:{model_id:model,project_id:f.project,dimension,name:'Locked test model'},branch:{branch_id:branch,model_id:model,name:'main',head_revision_id:f.revision.metadata.revision_id,version:1},etag:`"branch:${branch}:1"`},draft:null,revisionId:f.revision.metadata.revision_id,planId:null,submissionKey:null,jobId:new URLSearchParams(location.search).has('fresh')?null:f.records[0].job.job_id,sequence:0}));
const Workspace=dimension===3?ThreeWorkspace:TwoWorkspace;
createRoot(document.getElementById('root')).render(<StrictMode><Provider store={store}><TooltipProvider><div className="flex h-screen flex-col"><Workspace/></div></TooltipProvider></Provider></StrictMode>);
