import { defaultDefinitions2D } from '../../src/features/fea2d/definitions';
// Local UI fixtures only: no credentials, solver, network API, or hosted resources.
import { createRoot } from 'react-dom/client';
import { StrictMode, useState } from 'react';
import { useStaticResultData } from '../../src/features/fea/shared/useStaticResultData';
import { useResultViewer } from '../../src/features/fea/shared/useResultViewer';
import { resultJSON } from '../../src/features/fea/shared/resultJSON';
import nativeFixtures from '../../../backend/examples/native-completion/R09/native-viewer-fixtures.json';
import { Provider } from 'react-redux';
import { TooltipProvider } from '../../src/components/ui/tooltip';
import { store } from '../../src/app/store';
import { AnalysisPanel } from '../../src/features/fea/shared/AnalysisPanel';
import { ModelCheckSummary } from '../../src/features/fea/shared/ModelCheckSummary';
import { selfWeightGravityIssue } from '../../src/features/fea/shared/gravity';
import { useAnalysisDialog } from '../../src/features/fea/shared/useAnalysisDialog';
import { useStaticBatch } from '../../src/features/fea/shared/useStaticBatch';
import { emptyModel } from '../../src/features/fea3d/model';
import '../../src/index.css';

const noop = () => {};
const fixtureKind = new URLSearchParams(location.search).get('module');
const calls = window.__calls = { save: 0, review: 0, submit: 0, query: [], display: 0, cancelled: 0, capabilities: 0, downloads: 0, serverExports: 0 };
window.__analysisTestAuth = { profile: fixtureKind === '3d-local' ? 'local' : 'cloud', user: { id: 'local-fixture-user' }, api: {
  capabilities: async () => { calls.capabilities++; return fixtureKind === '3d-cloud-static' ? [{ engine: 'native-connected-3d', engine_version: '0.1.0', adapter_version: 'local-ui-fixture', verified_rules: [] }] : []; },
} };
const native = structuredClone(nativeFixtures.find(value => value.kind === (fixtureKind?.startsWith('3d-result') ? 'body' : 'beam2d')));
// Local display boundary fixture only: rescale recorded values without running a solver.
const amplitude = Number(new URLSearchParams(location.search).get('amplitude') ?? 1);
for (const row of native.rows) if (['nodal_translation','member_displacement'].includes(row.field)) row.components = row.components.map(value => value === null ? null : value * amplitude);
for (const item of native.overview.summary.extrema) if (['nodal_translation','member_displacement'].includes(item.field)) for (const side of ['minimum','maximum']) item[side].value *= amplitude;
const revision = { metadata: { revision_id: '00000000-0000-4000-8000-000000000111', content_hash: native.overview.provenance.revision_hash, source_profile: 'frontend-fea2d-v1' }, canonical_model: native.model };
const overview = { ...native.overview, job_id: '00000000-0000-4000-8000-000000000112', revision_id: '00000000-0000-4000-8000-000000000111', plan_id: '00000000-0000-4000-8000-000000000113', attempt_id: '00000000-0000-4000-8000-000000000114', quality_report: { status: native.overview.quality } };
const file = new TextEncoder().encode(native.rows.map(row => resultJSON(row)).join('\n') + '\n');
const checksum = 'sha256:' + Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', file)), n => n.toString(16).padStart(2, '0')).join('');
const manifest = { result_id: overview.result_id, revision_id: overview.revision_id, plan_id: overview.plan_id, attempt_id: overview.attempt_id, postprocessor_version: overview.provenance.version, raw_checksum: overview.provenance.raw_checksum, artifacts: [{ artifact_id: 'field-local', byte_length: file.length, checksum }, { artifact_id: 'raw-local', checksum: overview.provenance.raw_checksum }] };
const localAPI = {
  downloadArtifact: async (_project, _reference, signal) => {
    calls.downloads++;
    if (window.__denyDownload) throw new Error('AUTH_INVALID');
    await new Promise((resolve, reject) => {
      const id = setTimeout(resolve, 120);
      signal.addEventListener('abort', () => { clearTimeout(id); reject(new DOMException('Aborted', 'AbortError')); }, { once: true });
    });
    signal.throwIfAborted(); return new Blob([file]);
  },
  query: () => { calls.query.push('unexpected server query'); throw new Error('Unexpected remote query'); },
  submitExport: () => { calls.serverExports++; throw new Error('Unexpected server export'); },
};
// Batch fixtures simulate idempotent server records in local browser storage only.
const batchCases = Array.from({length:6},(_,i)=>({id:`case:${i+1}`,kind:'linear_static',patterns:[]}));
const batchDimension = new URLSearchParams(location.search).get('dimension') === '2' ? 2 : 3;
const batchRevision = {...revision,source_document:'local-batch-source',canonical_model:{...revision.canonical_model,dimension:batchDimension,load_cases:batchCases}};
const readBatchServer = () => JSON.parse(localStorage.getItem('local-batch-fixture-server') ?? '{"plans":{},"jobs":{},"submitted":[]}');
const saveBatchServer = value => localStorage.setItem('local-batch-fixture-server',JSON.stringify(value));
const batchAPI = {
  frozenPlan: async (_project,id) => readBatchServer().plans[id],
  job: async (_project,id) => Object.values(readBatchServer().jobs).find(job=>job.job_id===id),
  submit: async (_project,plan,key) => {
    const state=readBatchServer();
    state.submitted.push({key,caseId:plan.plan.request.case_ids[0],planId:plan.plan.plan_id,time:Date.now()});
    if(!state.jobs[key]) state.jobs[key]={job_id:crypto.randomUUID(),project_id:'project-local',revision_id:plan.plan.revision_id,plan_id:plan.plan.plan_id,plan_hash:plan.plan.plan_hash,kind:'analysis',state:'succeeded',event_sequence:0};
    saveBatchServer(state);
    if(window.__loseBatchReply){window.__loseBatchReply=false;throw new TypeError('local fixture lost reply');}
    return state.jobs[key];
  },
};
window.__batchServer = readBatchServer;
function WorkflowFixture() {
  const [saved, setSaved] = useState(fixtureKind === 'batch'), [plan, setPlan] = useState(null), [job, setJob] = useState(null), [ready, setReady] = useState(fixtureKind === 'memory-initial'), [slice, setSlice] = useState(null), [busy, setBusy] = useState(false), [failure, setFailure] = useState('');
  const [gravity, setGravity] = useState(undefined), [gravityDirty, setGravityDirty] = useState(false);
  const selfWeightPatterns = fixtureKind === 'gravity-check' ? [{ name: 'DEAD', selfWeight: 1 }] : [];
  const gravityIssue = selfWeightGravityIssue(selfWeightPatterns, gravity);
  const ui = useAnalysisDialog(!!job);
  const [identity, setIdentity] = useState('local-fixture-user');
  const currentRevision=fixtureKind==='batch'?batchRevision:revision;
  const batch=useStaticBatch({api:batchAPI,project:'project-local',scope:`batch-ui:${identity}:project-local`,cloud:true,revision:currentRevision,source:currentRevision.source_document,assertAvailable:noop,
    reviewPlans:async ids=>{
      calls.batchReviews=(calls.batchReviews??0)+1;
      if(window.__holdBatchReview) await new Promise(resolve=>{window.__releaseBatchReview=resolve;});
      const state=readBatchServer();
      const values=ids.map(id=>({expires_at:new Date(Date.now()+600000).toISOString(),plan:{plan_id:crypto.randomUUID(),plan_hash:'sha256:'+crypto.randomUUID().replaceAll('-','').repeat(2),revision_id:revision.metadata.revision_id,revision_hash:revision.metadata.content_hash,solver:{engine:'native-3d',engine_version:'0.1.0'},request:{kind:'linear_static',case_ids:[id],output_fields:['nodal_translation'],wall_time_seconds:30,memory_mib:512},execution:{settings:{},budgets:{wall_time_seconds:30,memory_mib:512,max_dofs:6000}}}}));
      values.forEach(value=>{state.plans[value.plan.plan_id]=value;});saveBatchServer(state);return values;
    }});
  window.__batchSnapshot=()=>batch;
  window.__changeIdentity = value => setIdentity(value);
  const resultData = useStaticResultData(localAPI, 'project-local', identity, ready ? overview : null, ready ? manifest : null, ready && (ui.dialog?.view === 'results' || fixtureKind === 'memory-initial'));
  const viewer = useResultViewer('project-local', identity, job?.job_id ?? null, ready ? overview : null, ready ? revision : null, noop, resultData, ui.dialog?.view === 'results');
  const complete = () => { setReady(true); setJob({ job_id: '00000000-0000-4000-8000-000000000112', revision_id: '00000000-0000-4000-8000-000000000111', state: 'succeeded', attempt_count: 1 }); };
  window.__complete = complete;
  window.__fail = () => { setJob({ job_id: '00000000-0000-4000-8000-000000000112', revision_id: '00000000-0000-4000-8000-000000000111', state: 'failed', attempt_count: 1, error_code: 'NUMERICAL_INSTABILITY' }); };
  const a = {
    ...ui, modelLock:{locked:!!job,hasResults:ready},
    runAnalysis: async options=>{
      if(options.checks.some(item=>item.severity==='error')){setFailure('Model checks found errors. No task was submitted.');return;}
      await a.save();await a.review();a.submit();
    },
    batch:fixtureKind==='batch'?batch:undefined, resultData, profile: 'cloud', freeBudget: null, refreshFreeBudget: noop, capabilities: [], busy:busy||batch.active, error: failure, issues: [], requestedKind: null, setRequestedKind: noop,
    openAnalysis:step=>ui.openAnalysis(step??(fixtureKind==='batch'&&batch.batch?'submit':undefined)),
    modalMass: { invalidateVerification: noop }, session: { submissionKey: job ? 'same-key' : null, jobId: job?.job_id }, revision: saved ? currentRevision : null, plan, job, signal: null, overview: ready ? overview : null, modalOverview: null, history: null, manifest: ready ? manifest : null, slice, dirty: gravityDirty, oldResult: false, issueTarget: () => null,
    save: async () => { calls.save++; setBusy(true); await new Promise(r => setTimeout(r, 100)); setSaved(true); setGravityDirty(false); setBusy(false); },
    review: async () => { calls.review++; setPlan({ expires_at: new Date(Date.now() + 600000).toISOString(), plan: { plan_id: '00000000-0000-4000-8000-000000000113', revision_id: '00000000-0000-4000-8000-000000000111', revision_hash: 'local-hash', solver: { engine: 'native-2d', engine_version: '0.1.0' }, request: { kind: 'linear_static', case_ids: ['case:1'], output_fields: ['nodal_translation'], wall_time_seconds: 30, memory_mib: 512 }, execution: { settings: {}, budgets: { wall_time_seconds: 30, memory_mib: 512, max_dofs: 300 } } } }); },
    submit: () => { calls.submit++; setJob({ job_id: '00000000-0000-4000-8000-000000000112', revision_id: '00000000-0000-4000-8000-000000000111', state: 'queued', phase: 'waiting', attempt_count: 0 }); },
    query: (filter, more) => { calls.query.push({ filter, more }); setSlice({ rows: [], next_cursor: null }); }, clearSlice: () => setSlice(null),
    loadHistory: noop, reconnect: noop, selectJob: (id,show)=>{window.__selectedBatchResult={id,show};}, redeliver: noop, cancel: () => { calls.cancelled++; },
    viewer,
  };
  return <main className="p-6"><button onClick={() => ui.openAnalysis()}>Open computation</button><button onClick={ui.openResults}>Open results</button><button onClick={() => ui.openAnalysis('check')}>Open checks</button><button onClick={() => setFailure('A local test error')}>Set error</button>
    <AnalysisPanel inputCases={fixtureKind==='batch'?batchCases:[...(currentRevision.canonical_model.load_cases??[]),...(currentRevision.canonical_model.load_combinations??[])]} analysis={a} dimension={fixtureKind==='batch'?batchDimension:2} selfWeightPatterns={selfWeightPatterns} gravity={gravity} applyGravity={value=>{setGravity(value);setGravityDirty(true);}} locateIssue={noop} modelChecks={<ModelCheckSummary issues={gravityIssue?[{message:gravityIssue,severity:'error'}]:[]}/>}/>
  </main>;
}
if (fixtureKind?.endsWith('-result')) {
  const completed = { job_id: overview.job_id, project_id: '', revision_id: overview.revision_id, plan_id: overview.plan_id, plan_hash: overview.provenance.plan_hash, kind: 'analysis', state: 'succeeded', attempt_count: 1, event_sequence: 0 };
  Object.assign(window.__analysisTestAuth.api, localAPI, {
    root: () => '/api/v1/projects/local', revision: async () => revision, job: async () => completed, jobs: async () => ({items:[completed],next_cursor:null}),
    resultDescriptor: async () => ({ ...overview, analysis: 'linear_static' }), summary: async () => overview, manifest: async () => manifest,
  });
  const dimension = fixtureKind.startsWith('3d') ? 3 : 2;
  localStorage.setItem(`fea-analysis/1:local-fixture-user::${dimension}`, JSON.stringify({ version: 1, binding: null, draft: null, revisionId: overview.revision_id, planId: null, jobId: overview.job_id, submissionKey: null, sequence: 0 }));
}
const kind = new URLSearchParams(location.search).get('module');
const Workspace = kind?.startsWith('2d') ? (await import('../../src/features/fea2d/TwoWorkspace')).TwoWorkspace : kind?.startsWith('3d') ? (await import('../../src/features/fea3d/ThreeWorkspace')).ThreeWorkspace : WorkflowFixture;
if (kind?.startsWith('2d')) localStorage.setItem(`test-pdf:fea2d:${location.pathname}`, JSON.stringify({ version: 1, nodes: [{ id: 1, x: 0, y: 0, restraints: { ux: true, uy: true, rz: true } }], frames: [], areas: [] }));
if (kind?.startsWith('3d')) localStorage.setItem(`test-pdf:fea3d:${location.pathname}`, JSON.stringify({ model: { ...emptyModel(), nodes: [{ id: 1, x: 0, y: 0, z: 0, restraints: ['UX', 'UY', 'UZ'] }] } }));
if (kind==='2d-inspection') localStorage.setItem('test-pdf:fea2d:'+location.pathname,JSON.stringify({version:1,nodes:[{id:1,x:0,y:0,restraints:{ux:true,uy:true,rz:true}},{id:2,x:4,y:0,restraints:{ux:false,uy:false,rz:false}}],frames:[{id:1,nodes:[1,2],E:200e6,A:0.01,I:8.33e-6,releasesJ:['RZ']}],areas:[]}));
if (kind==='3d-inspection') localStorage.setItem('test-pdf:fea3d:'+location.pathname,JSON.stringify({model:{...emptyModel(),nodes:[{id:1,x:0,y:0,z:0,restraints:['UX']},{id:2,x:4,y:0,z:0,restraints:[]},{id:3,x:4,y:4,z:0,restraints:[]},{id:4,x:0,y:4,z:0,restraints:[]}],shells:[{id:1,nodes:[1,2,3],sectionId:'1'},{id:2,nodes:[1,3,4],sectionId:'1'}],shellSections:[{id:1,name:'Original',materialId:'mat-1',thickness:0.2,behavior:'Shell-Thin'},{id:2,name:'Other',materialId:'mat-1',thickness:0.3,behavior:'Shell-Thin'},{id:3,name:'Other material',materialId:'mat-2',thickness:0.3,behavior:'Shell-Thin'}]}}));
if (kind==='2d-inspection-area') localStorage.setItem('test-pdf:fea2d:'+location.pathname,JSON.stringify({version:1,nodes:[{id:1,x:0,y:0,restraints:{ux:true,uy:true,rz:true}},{id:2,x:4,y:0,restraints:{ux:false,uy:false,rz:false}},{id:3,x:0,y:4,restraints:{ux:false,uy:false,rz:false}}],frames:[],areas:[{id:1,nodes:[1,2,3],E:30e6,nu:0.2,thickness:0.2,behavior:'plane-stress'}],definitions:{...defaultDefinitions2D(),areaSections:[{id:1,name:'Plane A',E:30e6,nu:0.2,thickness:0.2,behavior:'plane-stress'},{id:2,name:'Plane B',E:25e6,nu:0.25,thickness:0.3,behavior:'plane-stress'}]}}));
if (kind==='2d-inspection'&&new URLSearchParams(location.search).has('missing')) {
  const key='test-pdf:fea2d:'+location.pathname;
  const model=JSON.parse(localStorage.getItem(key));
  model.frames[0].materialSource={id:'removed-material',name:'Removed Material'};
  model.frames[0].sectionSource={id:'removed-section',name:'Removed Section'};
  localStorage.setItem(key,JSON.stringify(model));
}
createRoot(document.getElementById('root')).render(<StrictMode><Provider store={store}><TooltipProvider><div className="flex h-screen flex-col"><Workspace/></div></TooltipProvider></Provider></StrictMode>);
