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
import { useAnalysisDialog } from '../../src/features/fea/shared/useAnalysisDialog';
import { emptyModel } from '../../src/features/fea3d/model';
import '../../src/index.css';

const noop = () => {};
const fixtureKind = new URLSearchParams(location.search).get('module');
const calls = window.__calls = { submit: 0, query: [], display: 0, cancelled: 0, capabilities: 0, downloads: 0, serverExports: 0 };
window.__analysisTestAuth = { profile: fixtureKind === '3d-local' ? 'local' : 'cloud', user: { id: 'local-fixture-user' }, api: {
  capabilities: async () => { calls.capabilities++; return []; },
} };
const native = nativeFixtures.find(value => value.kind === 'beam2d');
const revision = { metadata: { revision_id: 'revision-local', content_hash: native.overview.provenance.revision_hash, source_profile: 'frontend-fea2d-v1' }, canonical_model: native.model };
const overview = { ...native.overview, job_id: 'job-local', revision_id: 'revision-local', plan_id: 'plan-local', attempt_id: 'attempt-local', quality_report: { status: native.overview.quality } };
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
function WorkflowFixture() {
  const [saved, setSaved] = useState(false), [plan, setPlan] = useState(null), [job, setJob] = useState(null), [ready, setReady] = useState(fixtureKind === 'memory-initial'), [slice, setSlice] = useState(null), [busy, setBusy] = useState(false), [failure, setFailure] = useState('');
  const ui = useAnalysisDialog(!!job);
  const [identity, setIdentity] = useState('local-fixture-user');
  window.__changeIdentity = value => setIdentity(value);
  const resultData = useStaticResultData(localAPI, 'project-local', identity, ready ? overview : null, ready ? manifest : null, ready && (ui.dialog?.view === 'results' || fixtureKind === 'memory-initial'));
  const viewer = useResultViewer('project-local', identity, job?.job_id ?? null, ready ? overview : null, ready ? revision : null, noop, resultData, ui.dialog?.view === 'results');
  const complete = () => { setReady(true); setJob({ job_id: 'job-local', revision_id: 'revision-local', state: 'succeeded', attempt_count: 1 }); ui.resultReady(); };
  window.__complete = complete;
  window.__fail = () => { setJob({ job_id: 'job-local', revision_id: 'revision-local', state: 'failed', attempt_count: 1, error_code: 'NUMERICAL_INSTABILITY' }); };
  const a = {
    ...ui, resultData, profile: 'cloud', freeBudget: null, refreshFreeBudget: noop, capabilities: [], busy, error: failure, issues: [], requestedKind: null, setRequestedKind: noop,
    modalMass: { invalidateVerification: noop }, session: { submissionKey: job ? 'same-key' : null, jobId: job?.job_id }, revision: saved ? revision : null, plan, job, signal: null, overview: ready ? overview : null, modalOverview: null, history: null, manifest: ready ? manifest : null, slice, dirty: false, oldResult: false, issueTarget: () => null,
    save: async () => { setBusy(true); await new Promise(r => setTimeout(r, 100)); setSaved(true); setBusy(false); },
    review: async () => { setPlan({ expires_at: new Date(Date.now() + 600000).toISOString(), plan: { plan_id: 'plan-local', revision_id: 'revision-local', revision_hash: 'local-hash', solver: { engine: 'native-2d', engine_version: '0.1.0' }, request: { kind: 'linear_static', case_ids: ['case:1'], output_fields: ['nodal_translation'], wall_time_seconds: 30, memory_mib: 512 }, execution: { settings: {}, budgets: { wall_time_seconds: 30, memory_mib: 512, max_dofs: 300 } } } }); },
    submit: () => { calls.submit++; setJob({ job_id: 'job-local', revision_id: 'revision-local', state: 'queued', phase: 'waiting', attempt_count: 0 }); },
    query: (filter, more) => { calls.query.push({ filter, more }); setSlice({ rows: [], next_cursor: null }); }, clearSlice: () => setSlice(null),
    loadHistory: noop, reconnect: noop, selectJob: noop, redeliver: noop, cancel: () => { calls.cancelled++; },
    viewer,
  };
  return <main className="p-6"><button onClick={() => ui.openAnalysis()}>Open computation</button><button onClick={ui.openResults}>Open results</button><button onClick={() => ui.openAnalysis('check')}>Open checks</button><button onClick={() => setFailure('A local test error')}>Set error</button>
    <AnalysisPanel analysis={a} dimension={2} applyGravity={noop} locateIssue={noop} modelChecks={<ModelCheckSummary issues={[]}/>}/>
  </main>;
}
const kind = new URLSearchParams(location.search).get('module');
const Workspace = kind === '2d' ? (await import('../../src/features/fea2d/TwoWorkspace')).TwoWorkspace : kind?.startsWith('3d') ? (await import('../../src/features/fea3d/ThreeWorkspace')).ThreeWorkspace : WorkflowFixture;
if (kind === '2d') localStorage.setItem(`test-pdf:fea2d:${location.pathname}`, JSON.stringify({ version: 1, nodes: [{ id: 1, x: 0, y: 0, restraints: { ux: true, uy: true, rz: true } }], frames: [], areas: [] }));
if (kind?.startsWith('3d')) localStorage.setItem(`test-pdf:fea3d:${location.pathname}`, JSON.stringify({ model: { ...emptyModel(), nodes: [{ id: 1, x: 0, y: 0, z: 0, restraints: ['UX', 'UY', 'UZ'] }] } }));
createRoot(document.getElementById('root')).render(<StrictMode><Provider store={store}><TooltipProvider><div className="flex h-screen flex-col"><Workspace/></div></TooltipProvider></Provider></StrictMode>);
