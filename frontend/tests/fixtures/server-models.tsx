// Local-only simulated server data. No production env, credentials, DB or solver.
import { StrictMode, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { Provider } from 'react-redux';
import { Route, Switch, useLocation } from 'wouter';
import { store } from '../../src/app/store';
import { setModelingMode } from '../../src/app/store/slices/uiSlice';
import { EditorShell } from '../../src/components/editor/EditorShell';
import { emptyModel } from '../../src/features/fea3d/model';
import { serializeModel2D } from '../../src/features/fea2d/model';
import { runRequest } from '../../src/lib/backend/analysisRun';
import { createStaticBatch } from '../../src/lib/backend/staticBatch';
import '../../src/index.css';

const id = n => `00000000-0000-4000-8000-${String(n).padStart(12, '0')}`;
const projects = [id(1), id(2)];
const calls = window.__calls = { reads: [], recoveries: [], saves: [], creates: 0, submitted: 0 };
window.__store = store;
const library = structuredClone(store.getState().properties);
library.materials[0].name = 'Server-only material';
const sources = {
  2: serializeModel2D({ version: 1, nodes: [{ id: 17, x: 4, y: 3, restraints: { ux: true, uy: true, rz: true } }], frames: [], areas: [] }),
  3: JSON.stringify({ format: 'Test-PDF 3D Preprocessor', units: { force: 'kN', length: 'm' }, model: { ...emptyModel(), nodes: [{ id: 29, x: 8, y: 6, z: 5, restraints: ['UX', 'UY', 'UZ'] }] }, library }),
};
const models = [2, 3].map(d => ({ model_id: id(10 + d), project_id: projects[0], dimension: d, name: `Saved ${d}D model` }));
const branches = new Map(models.map(m => [m.model_id, { branch_id: id(20 + m.dimension), model_id: m.model_id, name: 'main', head_revision_id: id(30 + m.dimension), version: 3 }]));
const revisions = new Map();
for (const model of models) {
  const branch = branches.get(model.model_id), source = sources[model.dimension];
  const digest = 'sha256:' + Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(source))), b => b.toString(16).padStart(2, '0')).join('');
  revisions.set(branch.head_revision_id, { metadata: { revision_id: branch.head_revision_id, model_id: model.model_id, branch_id: branch.branch_id, content_hash: 'sha256:' + 'a'.repeat(64), source_hash: digest, source_profile: model.dimension === 2 ? 'frontend-fea2d-v1' : 'frontend-fea3d-workspace-v1' }, source_document: source, canonical_model: { dimension: model.dimension, nodes: [], elements: [], load_patterns: [] }, library_snapshot: {} });
}
const wait = async ms => new Promise(resolve => setTimeout(resolve, ms));
const api = {
  modelRevisions: async (_project, model) => ({items:[...revisions.values()].filter(r=>r.metadata.model_id===model).map(r=>r.metadata),next_cursor:null}),
  modelAnalysisJobs: async () => ({items:[],next_cursor:null}),
  root: project => `/api/v1/projects/${project}`,
  capabilities: async () => [],
  models: async (project, offset) => {
    calls.reads.push(['models', project, offset]);
    const owner = window.__analysisTestAuth.user.id;
    await wait(window.__listDelay ?? 0);
    if (window.__deny) throw new Error('AUTH_INVALID');
    return project === projects[0] && owner === 'alice' ? structuredClone(models) : [];
  },
  branches: async (project, model) => { calls.reads.push(['branches', project, model]); return [structuredClone(branches.get(model))]; },
  revision: async (project, revision) => {
    calls.reads.push(['revision', project, revision]); await wait(window.__revisionDelay ?? 0);
    const value = structuredClone(revisions.get(revision));
    if (window.__badHash) value.source_document += ' ';
    return value;
  },
  createModel: async () => { calls.creates++; throw new Error('MUST_REUSE_LOADED_MODEL'); },
  saveSnapshot: async (project, binding, source, profile) => {
    calls.saves.push({ project, binding: structuredClone(binding), source, profile });
    const revision=structuredClone(revisions.get(binding.branch.head_revision_id));
    revision.source_document=source;revision.metadata.source_hash='sha256:'+Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(source))),b=>b.toString(16).padStart(2,'0')).join('');
    return {binding,revision,reused:true};
  },
  submit: async () => { calls.submitted++; throw new Error('NO_SOLVING_IN_FIXTURE'); },
  runStatus: async (project, runId) => {
    calls.reads.push(['runStatus', project, runId]);
    await wait(window.__runStatusDelay ?? 0);
    if (project !== projects[0] || runId !== window.__savedRun?.request.run_id) throw new Error('UNEXPECTED_RUN_LOOKUP');
    return structuredClone(window.__savedRun);
  },
  cleanupModelRuns: async (project, model) => {
    calls.recoveries.push([project, model]);
    const run = window.__savedRun;
    if (!window.__recoverRun || !run || project !== projects[0] || model !== id(13)) return [];
    const receipt = { run_id: run.request.run_id, project_id: project,
      model_id: window.__foreignRecovery ? id(12) : model, job_ids: run.jobs.filter(Boolean).map(job => job.job_id) };
    if (!window.__foreignRecovery) {
      run.state = 'paused';
      run.jobs[0].state = 'cancelled';
      run.error_code = 'RUN_LOGIN_CLEANED';
    }
    return [receipt];
  },
  startRun: async () => { calls.submitted++; throw new Error('NO_SOLVING_IN_FIXTURE'); },
  resumeRun: async () => { calls.submitted++; throw new Error('NO_SOLVING_IN_FIXTURE'); },
};
window.__analysisTestAuth = { profile: 'cloud', user: { id: 'alice' }, tenantId: id(99), api };
window.__seedPendingBatch = (serverManaged = false) => {
  const scope = `fea-analysis/1:alice:${projects[0]}:3:cloud:${id(99)}:http://127.0.0.1:1`;
  const cases = serverManaged ? ['case:1', 'case:2'] : ['case:1'];
  const plans = cases.map((caseId, index) => ({
    expires_at: new Date(Date.now() + 600000).toISOString(),
    plan: { plan_id: id(60 + index), plan_hash: 'sha256:' + 'b'.repeat(64), revision_id: id(33),
      revision_hash: 'sha256:' + 'a'.repeat(64), request: { kind: 'linear_static', case_ids: [caseId] } },
  }));
  const batch = createStaticBatch(scope, 'fixture', cases, plans);
  batch.status = 'paused'; batch.entries[0].attempted = true; batch.entries[0].state = 'uncertain';
  if (serverManaged) {
    const jobId = id(70);
    batch.serverManaged = true; batch.serverPending = true;
    Object.assign(batch.entries[0], { jobId, state: 'queued', sequence: 1 });
    window.__savedRun = { request: runRequest(batch), state: 'running', error_code: null, jobs: [{
      job_id: jobId, project_id: projects[0], revision_id: batch.revisionId, plan_id: batch.entries[0].planId,
      plan_hash: batch.entries[0].planHash, state: 'queued', event_sequence: 1,
    }, null] };
  }
  const key = 'fea-static-batch/1:' + scope;
  localStorage.setItem(key, JSON.stringify(batch));
  return key;
};
store.dispatch(setModelingMode('3d'));
function Fixture() {
  const [, navigate] = useLocation(), [, refresh] = useState(0);
  window.__navigate = navigate;
  window.__identity = user => { window.__analysisTestAuth.user = { id: user }; refresh(v => v + 1); };
  return <Switch><Route path="/editor/:projectId"><EditorShell/></Route><Route><div><button onClick={() => navigate(`/editor/${projects[0]}`)}>Open Project A</button><button onClick={() => navigate(`/editor/${projects[1]}`)}>Open Project B</button></div></Route></Switch>;
}
createRoot(document.getElementById('root')).render(<StrictMode><Provider store={store}><Fixture/></Provider></StrictMode>);
