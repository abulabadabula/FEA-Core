import { freeModalIssue } from '@/lib/backend/freeModal';
import { PostprocessingExplorer } from './PostprocessingExplorer';
import { AnalysisLog } from './AnalysisLog';
import { BatchCaseSelection, StaticBatchControls } from './StaticBatchControls';
import { CaseResultsControls } from './CaseResultsControls';
import { createPortal } from 'react-dom';
import { StaticResultTable } from './StaticResultTable';
import { analysisErrorFeedback } from '@/lib/backend/errorFeedback';
import { freePDeltaIssue } from '@/lib/backend/pdeltaProject';
import { DirectHistoryControls, ProjectDirectDefinition } from './DirectHistoryControls';
import type { DirectHistoryDefinition } from '@/lib/backend/contracts';
import type { LayerShellTarget } from '@/lib/backend/materialStaticProject';
import { MaterialStaticControls, ProjectMaterialStaticDefinition } from './MaterialStaticControls';
import { SpectrumWaitingControls } from './SpectrumWaitingControls';
import { PDeltaControls, PDeltaFailureDetails } from './PDeltaControls';
import { AxialControls } from './AxialControls';
import { ProjectSpectrumDefinitions, ProjectHistoryDefinitions, ProjectUnilateralDefinition } from './ProjectSpectrumDefinitions';
import { useEffect, useId, useRef, useState } from 'react';
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription } from '@/components/ui/dialog';

import type { ReactNode } from 'react';

import type { FEAAnalysis } from './useFEAAnalysis';

import type { PDeltaSettings, ModalInput, SpectrumSettings, ModalHistorySettings, CanonicalAxialSettings, HingePathDefinition, LayeredPathDefinition } from '@/lib/backend/contracts';

import { Button } from '@/components/ui/button';

import { engineKey, type LocatedIssue } from '@/lib/backend/staticPlan';

import { defaultStaticCase, parseDisplacements, type DisplacementDraft } from '@/lib/backend/planParameters';

import { PrescribedDisplacements } from './PrescribedDisplacements';

import { GravityFields } from './GravityFields';

import { selfWeightGravityIssue, type Gravity, type SelfWeightPattern } from './gravity';

import { StaticResultControls } from './StaticResultControls';

import { ResultExportPanel } from './ResultExportPanel';

import { RuntimeStatus } from './RuntimeStatus';

import { analysisIssueMessage, groupAnalysisIssues } from '@/lib/backend/analysisIssues';

import { validateModalInput } from '@/lib/backend/modalPlan';



import { ModalResultTable } from './ModalResultTable';

const issueMessage = analysisIssueMessage;
function resultDownloadMessage(code: string) {
  if (code === 'RESULT_DATA_TOO_LARGE' || code === 'API_RESPONSE_TOO_LARGE') return 'This result exceeds the browser cache limit (4 MiB file, 20,000 rows). No partial result was cached. Use a smaller result or the local operator tools.';
  if (code === 'AUTH_INVALID' || code === 'ACTION_FORBIDDEN' || code === 'API_IDENTITY_CHANGED') return 'This result could not be authorized. Sign in with an account that can access the project, then retry.';
  if (code === 'RESULT_BINDING_INVALID' || code === 'RESULT_BINARY_INVALID' || code === 'API_PROTOCOL_INVALID') return 'Result verification failed. No data will be displayed or exported. Retry the download; if it continues, check the result source.';
  return code;
}
const EMPTY_SPECTRA: SpectrumSettings[] = [];
const EMPTY_HISTORIES: ModalHistorySettings[] = [];

export function AnalysisPanel({ analysis: a, locateIssue, dimension, gravity, applyGravity, openLoadCases, meshEditor, modelChecks, modelCheckItems = [], inputCases, inputSupports, modalInput, spectrumDefinitions = EMPTY_SPECTRA, applySpectrumDefinitions, historyDefinitions = EMPTY_HISTORIES, applyHistoryDefinitions, unilateralAnalysis, applyUnilateralAnalysis, materialStaticPath, applyMaterialStaticPath, directHistory, applyDirectHistory, nonlinearCases = [], sourceShells = [], sourceFrames = [], modalNodes = [], modalPatterns = [], selfWeightPatterns, modelCheckErrors = false, resultTargets }: { resultTargets?: {left:HTMLElement|null;right:HTMLElement|null;bottom:HTMLElement|null;onSelect?:()=>void}; analysis: FEAAnalysis; locateIssue: (issue: LocatedIssue) => void; dimension: 2 | 3; openLoadCases?: () => void; gravity?: Gravity; applyGravity: (value: Gravity | undefined) => void; meshEditor?:ReactNode; modelChecks?:ReactNode; modelCheckItems?:{message:string;severity?:'error'|'warning'}[]; inputCases?:{id:string;kind:string}[]; inputSupports?:import('@/lib/backend/contracts').CanonicalModel['supports']; spectrumDefinitions?: SpectrumSettings[]; applySpectrumDefinitions?: (value: SpectrumSettings[] | undefined) => void; historyDefinitions?: ModalHistorySettings[]; applyHistoryDefinitions?: (value: ModalHistorySettings[] | undefined) => void; directHistory?: DirectHistoryDefinition; applyDirectHistory?: (value: DirectHistoryDefinition | undefined) => void; materialStaticPath?: HingePathDefinition | LayeredPathDefinition; applyMaterialStaticPath?: (value: HingePathDefinition | LayeredPathDefinition | undefined) => void; unilateralAnalysis?: CanonicalAxialSettings; applyUnilateralAnalysis?: (value: CanonicalAxialSettings | undefined) => void; nonlinearCases?: {id: string; name: string; settings: Required<PDeltaSettings> | null}[]; sourceShells?: LayerShellTarget[]; sourceFrames?: string[]; modalInput?: ModalInput; modalNodes?: string[]; modalPatterns?: string[]; selfWeightPatterns?: SelfWeightPattern[]; modelCheckErrors?: boolean }) {



  const [engine, setEngine] = useState('');
  const [batchSelection, setBatchSelection] = useState<{ revision: string; ids: string[]; enabled: boolean } | null>(null);

  const [modal, setModal] = useState(!!modalInput);
  const [staticEnabled,setStaticEnabled]=useState(true);
  const [nonlinearMode, setNonlinearMode] = useState(false);
  const [nonlinearId, setNonlinearId] = useState('');
  const selectedNonlinear = nonlinearCases.find(item => item.id === nonlinearId) ?? nonlinearCases[0];
  const kind=modal&&!staticEnabled?'modal':'linear_static';




  useEffect(() => { if (a.requestedKind === 'modal') { setNonlinearMode(false); setModal(true); setEngine(''); a.setRequestedKind(null); } }, [a.requestedKind, a.setRequestedKind]);
  const cloudSpatialAvailable = a.capabilities.some(item => ['native-3d', 'native-shell-3d', 'native-connected-3d'].includes(item.engine));

  const local = a.profile !== 'cloud';
  const canUsePDelta = dimension === 3 && (local || a.freeBudget?.pdelta === true);
  const cloudModalAvailable = a.capabilities.some(item => item.engine === 'native-modal-3d' && item.verified_rules?.some(rule => rule.analysis === 'modal' && rule.dimension === dimension));
  let modalError='';
  if(modalInput){try{validateModalInput(modalInput,new Set(modalNodes),new Set(modalPatterns));}catch(error){modalError=(error as Error).message;}}
  if(modalInput&&!modalError&&a.profile==='cloud')modalError=freeModalIssue(modalInput);
  const modalChanged=!!modalError||!modalInput;

  useEffect(() => { if (modalChanged) a.modalMass.invalidateVerification(); }, [modalChanged, a.modalMass.invalidateVerification]);
  const [prescribed, setPrescribed] = useState<DisplacementDraft[]>([]);

  const [resultMode, setResultMode] = useState<'visualization' | 'table' | 'export'>('visualization');
  useEffect(() => { if (a.viewer.probe) setResultMode('visualization'); }, [a.viewer.probe]);

  const cases = inputCases ?? [...(a.revision?.canonical_model.load_cases ?? []), ...(a.revision?.canonical_model.load_combinations ?? [])];

  const revisionId = a.revision?.metadata.revision_id ?? '';
  const selectionKey = a.inputKey ?? revisionId;

  const requested = a.plan?.plan.revision_id === revisionId ? a.plan.plan.request.case_ids : [];

  const defaultCaseId = defaultStaticCase(a.revision?.canonical_model, requested);
  const caseId = cases.some(item => item.id === defaultCaseId && (item.kind === 'linear_static' || item.kind === 'linear_add'))
    ? defaultCaseId : cases.find(item => item.kind === 'linear_static' || item.kind === 'linear_add')?.id ?? '';
  const batchMode=staticEnabled;
  const batchIds = (batchSelection ? batchSelection.ids : a.batch?.batch?.revisionId === revisionId ? a.batch.batch.entries.map(e => e.caseId) : caseId ? [caseId] : []).filter(id => cases.some(c => c.id === id && (!c.kind || c.kind === 'linear_static' || c.kind === 'linear_add')));
  const setBatchCases = (ids: string[], enabled = batchMode) => setBatchSelection({ revision: selectionKey, ids, enabled });
  const agentReview = a.agentReview;
  const consumeAgentReview = a.setAgentReview;
  useEffect(() => {
    if (!agentReview) return;
    consumeAgentReview(null);
    if (agentReview.revisionId !== revisionId) return;
    const { card } = agentReview;
    const modalRequested = card.analysis === 'modal';
    setNonlinearMode(false);
    setEngine('');
    setModal(modalRequested);
    setStaticEnabled(!modalRequested);
    if (card.caseId && !modalRequested && cases.some(item => item.id === card.caseId && item.kind === 'linear_static')) {
      setBatchSelection({ revision: selectionKey, ids: [card.caseId], enabled: true });
    }
  }, [agentReview, consumeAgentReview, revisionId, selectionKey, cases]);
  const restoredBatch=useRef('');
  useEffect(()=>{
    const saved=a.batch?.batch;
    if(!saved||saved.id===restoredBatch.current||saved.revisionId!==revisionId)return;
    restoredBatch.current=saved.id;
    const statics=saved.entries.filter(e=>e.kind!=='modal').map(e=>e.caseId);
    setNonlinearMode(false);setStaticEnabled(statics.length>0);setModal(saved.entries.some(e=>e.kind==='modal'));
    setBatchSelection({revision:selectionKey,ids:statics,enabled:statics.length>0});
  },[a.batch?.batch?.id,revisionId]);
  const supportModel = inputSupports ? {supports:inputSupports} : a.revision?.canonical_model ?? null;
  const displacements = parseDisplacements(prescribed, supportModel);

  useEffect(() => {

    if (a.plan?.plan.request.kind==='linear_static') setPrescribed((a.plan.plan.execution?.settings.compiler?.prescribed_displacements ?? []).map(d => ({ ...d, value: String(d.value) })));

  }, [a.plan]);


  const pending = a.session.submissionKey && !a.session.jobId;
  const readinessId = useId();
  const modalSetupMessage = !modalInput
    ? 'Define the model mass source in Define > Mass Sources, then configure Define > Modal Modes.'
    : modalError;
  const nonlinearBlocker = !selectedNonlinear ? 'Define a nonlinear static load case to continue.'
    : !selectedNonlinear.settings ? 'This case requires a material nonlinear solver.'
    : !canUsePDelta ? 'P-Delta is unavailable for this deployment.'
    : local ? '' : freePDeltaIssue(selectedNonlinear.settings);
  const runBlocker = a.busy ? 'An analysis operation is in progress.'
    : pending || a.pdelta.hasUncertainSubmission ? 'Resolve the saved submission before starting another analysis.'
    : a.modelLock?.locked ? 'Model locked. View existing results, resume an unfinished run, or unlock to change the model.'
    : nonlinearMode ? nonlinearBlocker
    : !staticEnabled && !modal ? 'Select at least one analysis to run.'
    : (staticEnabled ? batchIds.length : 0) + (modal ? 1 : 0) > 5 ? 'Select at most 5 static and modal tasks in total.'
    : staticEnabled && !batchIds.length ? 'Select at least one static case, or turn off Static analysis.'
    : staticEnabled && displacements.error ? displacements.error
    : modal && a.profile === 'cloud' && !cloudModalAvailable ? `The deployed engine list does not advertise ${dimension}D modal analysis.`
    : modal && modalSetupMessage ? modalSetupMessage
    : '';

  const expired = !!a.plan && Date.parse(a.plan.expires_at) <= Date.now();



  const diagnostics = groupAnalysisIssues(a.issues);
  const gravityIssue = selfWeightGravityIssue(selfWeightPatterns ?? [], gravity);
  const checksBlocked = !modal && (modelCheckErrors || !!gravityIssue);

  const scrollBody = useRef<HTMLElement>(null);
  useEffect(() => { scrollBody.current?.scrollTo({ top: 0 }); }, [a.dialog?.view, a.dialog?.step, resultMode]);
  const results = a.dialog?.view === 'results';
  const tasks = a.dialog?.view === 'tasks';
  const analysis = !results && !tasks;
  const hasResults = !!(a.overview || a.modalOverview || a.pdelta?.status?.output || [a.axial?.status, a.materialStatic?.status, a.directHistory?.status].some(value => value?.job.state === 'succeeded'));
  const running = !!a.session.jobId && (!a.job || !['succeeded', 'failed', 'cancelled'].includes(a.job.state));
  const taskFeedback = a.job && <div role="status" className="space-y-1 rounded border p-2 break-all">

      <h4 className="font-semibold">Task feedback</h4><p>{a.signal?.state ?? a.job.state} · {a.signal?.phase ?? a.job.phase ?? 'Waiting'}</p>

      {running && <p>The request is being processed. You can close this window and return to this task; do not submit it again.</p>}
      {a.job.state === 'succeeded' && !hasResults && <p>Computation finished. Loading result metadata…</p>}
      {hasResults && a.job.state === 'succeeded' && <Button size="sm" onClick={a.openResults}>Choose result data</Button>}
      <details><summary>Task details</summary><p>Job {a.job.job_id}</p><p>Revision {a.job.revision_id} · Attempts {a.job.attempt_count}</p></details>

      {a.job.error_code && <p>{analysisErrorFeedback(a.job.error_code)}</p>}

      {a.job.error_code === 'NUMERICAL_INSTABILITY' && <p>No stable stiffness solution. Check restraints, end releases and connectivity in this frozen revision. A successful result was not published.</p>}

      <Button size="sm" variant="outline" disabled={a.busy} onClick={a.reconnect}>Refresh task status</Button>
      {a.profile === 'cloud' && !['succeeded', 'failed', 'cancelled'].includes(a.job.state) && <Button size="sm" variant="outline" disabled={a.busy} onClick={a.redeliver}>Recover this task (no new submission)</Button>}
      {!['succeeded', 'failed', 'cancelled'].includes(a.job.state) && <Button size="sm" variant="outline" disabled={a.busy} onClick={a.cancel}>Cancel job</Button>}

    </div>;
  const taskDirectory = <details open={tasks} className="rounded border p-3"><summary className="cursor-pointer">Previous tasks</summary>
    <div className="flex flex-wrap gap-2"><Button size="sm" variant="outline" disabled={a.busy} onClick={() => a.loadHistory()}>Restore server jobs</Button><Button size="sm" variant="outline" disabled={a.busy||!a.session.jobId} onClick={a.reconnect}>{a.profile === 'cloud' ? 'Refresh task status' : 'Reconnect events'}</Button></div>

    {!!a.modelLock?.jobs.length && <ul aria-label="Saved model tasks" className="max-h-48 overflow-auto">{a.modelLock.jobs.map(item => <li key={item.job_id}><button type="button" className="mb-1 w-full rounded border p-2 text-left break-all" disabled={a.busy} onClick={() => void a.selectJob(item.job_id, item.state === 'succeeded')}>
      {item.state} · {item.job_id}<br/>{item.revision_id === a.revision?.metadata.revision_id ? 'Current saved revision' : 'Historical revision'} · {item.revision_id}
    </button></li>)}</ul>}
    {tasks && !a.session.jobId && <p>Select a saved task to inspect its status or view its available results. No analysis is submitted.</p>}
    {a.history && <ul aria-label="Server jobs" className="max-h-40 overflow-auto">{a.history.items.filter(item => item.kind !== 'result_export' && item.kind !== 'spectrum_export' && item.kind !== 'modal_history').map(item => <li key={item.job_id}><button className="mb-1 w-full rounded border p-1 text-left break-all" disabled={a.busy} onClick={() => a.selectJob(item.job_id)}>{item.kind === 'response_spectrum' ? 'Spectrum · ' : item.kind === 'p_delta' ? 'EB second-order · ' : item.kind === 'unilateral_axial' ? 'Axial one-way · ' : ''}{item.state} · {item.job_id}</button></li>)}</ul>}

    {a.history?.next_cursor && a.history.items.length < 200 && <Button size="sm" variant="outline" disabled={a.busy} onClick={() => a.loadHistory(true)}>More jobs</Button>}

    </details>;
  const resultContent = <>
    {!hasResults && <div role="status" className="rounded border p-4"><p>{a.error ? 'Saved results could not be loaded. Inspect task status and retry.' : running && a.job ? 'Computation is still running. Results will be available after completion.' : a.session.jobId ? 'Loading saved result metadata…' : 'No completed result is selected. Open task status to choose a saved task.'}</p><Button className="mt-3" size="sm" variant="outline" onClick={a.openTasks}>View task status</Button></div>}
    {(canUsePDelta || dimension === 3 && !!a.pdelta.status) && <details className="space-y-3 rounded border p-3"><summary className="cursor-pointer">P-Delta results</summary>
    <PDeltaControls analysis={a}/>
    </details>}
    {dimension === 3 && local && <details className="space-y-3 rounded border p-3"><summary className="cursor-pointer">Other analysis results</summary>
    <DirectHistoryControls mode="results" analysis={a} definition={directHistory} scopeCase={caseId} blocked={a.busy || a.dirty || !!pending || expired || !a.plan || a.plan.plan.revision_id !== a.revision?.metadata.revision_id} locateIssue={locateIssue}/>
    <MaterialStaticControls mode="results" analysis={a} definition={materialStaticPath} blocked={a.busy || a.dirty || !!pending || expired || !a.plan || a.plan.plan.revision_id !== a.revision?.metadata.revision_id} locateIssue={locateIssue}/>
    <AxialControls mode="results" analysis={a} definition={unilateralAnalysis} scopeBlocked={a.busy || a.dirty || !!pending || !a.revision} blocked={a.busy || a.dirty || !!pending || expired || !a.plan || a.plan.plan.revision_id !== a.revision?.metadata.revision_id} locateIssue={locateIssue}/>

    </details>}
    <ModalResultTable historyDefinitions={historyDefinitions} spectrumDefinitions={spectrumDefinitions} modalInput={modalChanged ? undefined : modalInput} analysis={a}/>

    {a.overview && <div className="space-y-2">
      {!resultTargets && <CaseResultsControls analysis={a}/>}

      <div className="flex flex-wrap items-center justify-between gap-2"><h3 className="font-semibold">Analysis result · {a.overview.quality}</h3><details className="text-xs text-muted-foreground"><summary className="cursor-pointer">Result source</summary><p className="break-all">Saved revision {a.overview.revision_id}</p><p>{a.manifest?.engine} {a.manifest?.engine_version}</p></details></div>

      {a.oldResult && <p role="status" className="text-amber-800">Current model differs. These results belong to the frozen revision.</p>}



      <details open={!resultTargets} aria-label="Result memory status" className="rounded border bg-muted/30 px-3 py-2 text-xs"><summary>Result data · {a.resultData.status}</summary>
        {a.resultData.data ? <p>{a.resultData.data.rows.length} rows ready in memory · {(a.resultData.data.byteLength / 1024).toFixed(1)} KiB downloaded once · tables, graphs and exports ready.</p> : a.resultData.status === 'error' ? <><p role="alert">{resultDownloadMessage(a.resultData.error)}</p><Button className="mt-2" size="sm" variant="outline" onClick={() => void a.resultData.load().catch(() => {})}>Retry result download</Button></> : <><p>Downloading and verifying the complete result file…</p><Button className="mt-2" size="sm" variant="outline" onClick={a.resultData.cancel}>Stop download</Button></>}
      </details>
      <nav aria-label="Result presentation" className="flex flex-wrap gap-2 border-b pb-3">
        {([['visualization', 'Model visualization'], ['table', 'Data table'], ['export', 'Export']] as const).map(([id, label]) => <Button key={id} size="sm" variant={resultMode === id ? 'default' : 'outline'} aria-pressed={resultMode === id} onClick={() => setResultMode(id)}>{label}</Button>)}
      </nav>
      {a.resultData.data && <div><StaticResultControls viewer={a.viewer} overview={a.overview} oldResult={a.oldResult}/></div>}

      {a.resultData.data && resultTargets?.bottom && createPortal(<div hidden={resultMode !== 'export'} className="p-3"><ResultExportPanel overview={a.overview} data={a.resultData.data} active={true}/></div>,resultTargets.bottom)}

      {a.resultData.data && resultTargets?.bottom && createPortal(<div hidden={resultMode !== 'table'} className="p-3"><StaticResultTable key={a.overview.result_id} data={a.resultData.data} onProbe={row => { setResultMode('visualization'); void a.viewer.select(row); }}/></div>,resultTargets.bottom)}
      {!resultTargets&&a.resultData.data&&<><div hidden={resultMode!=='table'}><StaticResultTable data={a.resultData.data} onProbe={row=>{setResultMode('visualization');void a.viewer.select(row);}}/></div><div hidden={resultMode!=='export'}><ResultExportPanel overview={a.overview} data={a.resultData.data} active={resultMode==='export'}/></div>{a.viewer.scene&&<Button onClick={()=>a.setOpen(false)}>Show on model canvas</Button>}</>}
    </div>}
    </>;
  if (a.postprocessing && resultTargets) {
    return <PostprocessingExplorer analysis={a} targets={resultTargets} emptyOutput={resultContent} taskDirectory={taskDirectory}/>;
  }
  return <Dialog open={a.open} onOpenChange={a.setOpen}>
    <DialogContent className="flex max-h-[90dvh] w-[calc(100vw-2rem)] max-w-4xl flex-col gap-0 overflow-hidden p-0">
      <DialogHeader className="shrink-0 border-b px-6 py-5 pr-12">
        <DialogTitle>{results ? 'Analysis results' : tasks ? 'Analysis tasks' : 'Run analysis'}</DialogTitle>
        <DialogDescription>{results ? 'Results load once. Switch tables, inspect graphs or download selected data from browser memory.' : tasks ? 'Inspect saved tasks and open completed results without running another analysis.' : 'Select the load cases to run. Model checks, saving, review and submission follow automatically.'}</DialogDescription>
      </DialogHeader>
      <section ref={scrollBody} aria-label={results ? 'Postprocessing' : tasks ? 'Task status' : 'Analysis workflow'} className="min-h-0 flex-1 space-y-4 overflow-y-auto p-6 text-sm" aria-busy={a.busy}>

    {a.error && <p role="alert" className="break-all text-red-700">{a.error}</p>}
    {a.busy && <p role="status" className="rounded border bg-muted/40 p-3">{a.batch?.active ? 'Processing the case batch sequentially; no parallel submissions.' : 'Waiting for the backend response…'}</p>}
    {analysis && <>
    {!!diagnostics.errors.length && <ul aria-label="Analysis issues" className="space-y-2">{diagnostics.errors.map((issue, i) => <li key={`${issue.code}:${issue.pointer}:${i}`} className="rounded border border-red-300 p-2 break-all"><p>{issue.code}</p><p>{issueMessage(issue)}</p><p>{issue.pointer}</p><p>{issue.entity_ids?.join(', ')}</p>{a.issueTarget(issue) && <Button size="sm" variant="outline" onClick={() => locateIssue(issue)}>Inspect issue</Button>}</li>)}</ul>}

    {!!diagnostics.notices.length && <details className="rounded border p-2 text-muted-foreground"><summary className="cursor-pointer">Warnings and information ({diagnostics.notices.length})</summary>{!!diagnostics.unusedSections && <p className="mt-2">{diagnostics.unusedSections} unassigned library sections are retained. These warnings do not block saving or analysis.</p>}<ul aria-label="Analysis warnings" className="mt-2 space-y-2">{diagnostics.notices.map((issue, i) => <li key={`${issue.code}:${issue.pointer}:${i}`} className="break-all"><p>{issue.code}</p><p>{issueMessage(issue)}</p><p>{issue.pointer}</p></li>)}</ul></details>}

    </>}
    {analysis && <>
    {dimension === 3 && <fieldset aria-label="Run type" disabled={a.busy || !!pending} className="flex flex-wrap gap-4 rounded border p-3">
      <legend>Run type</legend>
      <label className="flex items-center gap-2"><input type="radio" name="run-type" checked={!nonlinearMode}
        onChange={() => setNonlinearMode(false)}/>Linear static and modal</label>
      <label className="flex items-center gap-2"><input type="radio" name="run-type" checked={nonlinearMode}
        onChange={() => setNonlinearMode(true)}/>Nonlinear static</label>
    </fieldset>}
    {nonlinearMode ? <fieldset aria-label="Nonlinear cases to run" disabled={a.busy || !!pending || !!a.modelLock?.locked}
      className="space-y-2 rounded border p-3">
      <legend>Nonlinear case to run</legend>
      {nonlinearCases.length ? <label className="block">Load case
        <select aria-label="Nonlinear load case" className="mt-1 w-full rounded border bg-background p-2"
          value={selectedNonlinear?.id ?? ''} onChange={event => setNonlinearId(event.target.value)}>
          {nonlinearCases.map(item => <option key={item.id} value={item.id}>{item.name} · {item.settings ? 'P-Delta' : 'Material nonlinear'}</option>)}
        </select>
      </label> : <p role="status">No nonlinear static case is defined.</p>}
      {openLoadCases && <Button variant="outline" size="sm" onClick={openLoadCases}>Edit Load Cases</Button>}
    </fieldset> : <>
    <fieldset disabled={a.busy||!!pending||a.modelLock?.locked} aria-label="Analyses to run" className="space-y-2 rounded border p-3">
      <legend>Analyses to run</legend>
      <label className="flex items-center gap-2"><input type="checkbox" aria-label="Run static analysis" checked={staticEnabled} onChange={e=>{setStaticEnabled(e.target.checked);setEngine('');}}/>Static analysis</label>
      <label className="flex items-center gap-2"><input type="checkbox" aria-label="Run modal analysis" checked={modal} disabled={a.profile==='cloud'&&!cloudModalAvailable||!modal&&staticEnabled&&batchIds.length>=5} onChange={e=>{setModal(e.target.checked);setEngine('');}}/>Modal analysis</label>
      {a.profile==='cloud'&&!cloudModalAvailable&&<p role="status">The deployed engine list does not advertise {dimension}D modal analysis.</p>}
      <p>Select static cases, modal analysis, or both. Up to 5 independent tasks run sequentially from the same saved model; each task uses one quota admission.</p>
    </fieldset>
    {modal&&modalInput&&<p className="text-xs text-muted-foreground">Modal case: {modalInput.case_id} · Eigen · {modalInput.settings.modes} modes. Settings: Define &gt; Mass Sources / Modal Modes.</p>}

    {staticEnabled&&!cases.some(c=>c.kind==='linear_static'||c.kind==='linear_add')&&<div role="status"><p>No static case is defined.</p>{openLoadCases&&<Button onClick={openLoadCases}>Define a static load case</Button>}</div>}
    {staticEnabled&&<BatchCaseSelection cases={cases} selected={batchIds} onChange={setBatchCases} disabled={a.busy||!!pending||!!a.modelLock?.locked} maximum={modal?4:5}/>}
    <details className="space-y-3 rounded border p-3"><summary className="cursor-pointer">Engine and prescribed movements</summary>
      <label className="block">Native engine<select aria-label="Analysis native engine" disabled={a.busy||!!pending} className="mt-1 w-full rounded border bg-background p-1" value={engine} onChange={event=>setEngine(event.target.value)}><option value="">Automatic verified native selection</option>{a.capabilities.filter(c=>c.engine.startsWith('native-')&&c.verified_rules?.some(r=>r.analysis===kind)).map(c=><option key={engineKey(c)} value={engineKey(c)}>{engineKey(c)}</option>)}</select></label>
      {staticEnabled&&<PrescribedDisplacements model={supportModel} rows={prescribed} onChange={setPrescribed} disabled={a.busy||!!pending||!!a.modelLock?.locked}/>}
      {displacements.error&&<p role="alert">{displacements.error}</p>}
    </details>
    </>}
<details className="rounded border p-3"><summary className="cursor-pointer">Model checks and free-tier limits</summary>
    <h3 className="font-semibold">Model checks</h3>
    {modelChecks}
    <details className="rounded border p-3"><summary className="cursor-pointer">Runtime and free-tier limits</summary>
    <RuntimeStatus engines={a.capabilities.map(item => `${item.engine} ${item.engine_version}`)}/>

    {a.profile === 'cloud' && <div className="space-y-1 rounded border p-2" aria-label="Free cloud computation">
      <p>Free cloud: {cloudSpatialAvailable ? '2D/3D linear static' : '2D linear static only'} · {dimension === 3 && cloudSpatialAvailable ? '6000' : '300'} DOFs · 30 seconds · 512 MiB · 1 MiB results · one running task.</p>
      {cloudSpatialAvailable && <p>3D: supported frames, plates/shells and rigid floor connections. At most 1000 source and meshed nodes, 2000 elements and one load case per job. Sequential batches can submit up to 5 independent jobs; each case counts separately. Member results use three stations. Dense meshes or oversized results are refused; no automatic capacity purchase.</p>}
      <p>Limits: {a.freeBudget?.limits.account_day ?? 20} submissions per account/day; {a.freeBudget?.limits.global_day ?? 30} across the site/day and {a.freeBudget?.limits.global_month ?? 80}/month (UTC). Admitted jobs count toward these limits. VM and CPU budgets apply separately, including retries.</p>
      <Button size="sm" variant="outline" disabled={a.busy} onClick={a.refreshFreeBudget}>Check remaining free quota</Button>
      {canUsePDelta && <p>P-Delta: one 3D Euler–Bernoulli frame case, at most 600 reduced DOFs. Shares the same cloud quotas.</p>}
      {a.freeBudget && <p>{a.freeBudget.accepting && a.freeBudget.profile_valid && a.freeBudget.resource_available ? 'Available' : 'Paused'} · Remaining: account today {a.freeBudget.remaining.account_day}; site today {a.freeBudget.remaining.global_day}; site this month {a.freeBudget.remaining.global_month}.</p>}
      <p>{cloudModalAvailable ? 'Modal: one explicit 2D/3D case, at most 6 modes and 600 reduced DOFs, 30 seconds / 512 MiB / 1 MiB. Shares static quotas. Sparse modal, response spectrum, time history and material nonlinear analysis are local features.' : cloudSpatialAvailable ? 'Modal is unavailable in the deployed engine list. Time-history and nonlinear analysis remain local only.' : 'Online modal engines are unavailable.'}</p>
    </div>}
    </details>
    </details>

    <details open={!!gravityIssue} aria-label="Gravity and mesh settings" className="rounded border p-3"><summary className="cursor-pointer">Gravity and mesh settings</summary><fieldset disabled={a.modelLock?.locked||a.busy}><GravityFields dimension={dimension} gravity={gravity} onApply={applyGravity} disabled={a.busy||!!pending}/>{meshEditor}</fieldset></details>
<fieldset disabled={a.busy || a.modelLock?.locked}>
    {dimension === 3 && a.profile !== 'cloud' && <details className="space-y-3 rounded border p-3"><summary className="cursor-pointer">Advanced project definitions</summary>
    {dimension === 3 && applyDirectHistory && <ProjectDirectDefinition value={directHistory} onApply={applyDirectHistory} frames={sourceFrames} nodes={modalNodes} patterns={modalPatterns} disabled={a.busy || !!pending}/>}
    {dimension === 3 && applyMaterialStaticPath && <ProjectMaterialStaticDefinition value={materialStaticPath} onApply={applyMaterialStaticPath} shells={sourceShells} frames={sourceFrames} nodes={modalNodes} cases={cases.filter(c => c.kind === 'linear_static' || c.kind === 'linear_add').map(c => c.id)} disabled={a.busy || !!pending}/>}
    {dimension === 3 && applyUnilateralAnalysis && <ProjectUnilateralDefinition value={unilateralAnalysis} frames={sourceFrames} cases={cases.filter(c => c.kind === 'linear_static' || c.kind === 'linear_add').map(c => c.id)} onApply={applyUnilateralAnalysis} disabled={a.busy || !!pending}/>}

    {dimension === 3 && applyHistoryDefinitions && <ProjectHistoryDefinitions definitions={historyDefinitions} onApply={applyHistoryDefinitions} nodes={modalNodes} patterns={modalPatterns} disabled={a.busy || !!pending}/>}

    {dimension === 3 && applySpectrumDefinitions && <ProjectSpectrumDefinitions definitions={spectrumDefinitions} onApply={applySpectrumDefinitions} disabled={a.busy || !!pending}/>}

    </details>}
</fieldset>
    <div className="space-y-2 rounded border bg-muted/30 p-3">
      <Button aria-describedby={readinessId} disabled={!!runBlocker} onClick={()=>void a.runAnalysis({ids:!nonlinearMode&&staticEnabled?batchIds:[],engine,prescribed:!nonlinearMode&&staticEnabled?displacements.values:[],checks:[...modelCheckItems,...(!modelCheckItems.length&&modelCheckErrors?[{message:'Resolve model check errors before analysis.',severity:'error' as const}]:[]),...(gravityIssue?[{message:gravityIssue,severity:'error' as const}]:[])],modal:!nonlinearMode&&modal?modalInput:undefined,pdelta:nonlinearMode?selectedNonlinear?.settings??undefined:undefined})}>Run Analysis</Button>
      <p id={readinessId} role="status" aria-label="Analysis readiness">{a.runActive ? a.runStage : runBlocker || 'Ready. One click checks, saves, reviews and submits the selected analysis.'}</p>

      <p className="text-xs text-muted-foreground">Each selected case uses one existing quota admission. The model is read-only during preparation and stays locked once submission begins. Closing this window does not cancel a task.</p>
    </div>
    <AnalysisLog entries={a.analysisLog??[]}/>
    {a.batch&&(a.batch.batch||a.batch.error)&&<StaticBatchControls analysis={a} ids={[...(staticEnabled?batchIds:[]),...(modal&&modalInput?[modalInput.case_id]:[])]} engine={engine} prescribed={staticEnabled?displacements.values:[]} modal={modal?modalInput:undefined} blocked={a.dirty||checksBlocked||staticEnabled&&!!displacements.error||modal&&modalChanged}/>}
    {pending&&a.plan&&<Button variant="outline" disabled={a.busy} onClick={()=>{const input=modalInput??a.plan?.plan.execution?.modal?.analysis;return a.plan?.plan.request.kind==='modal'&&input?a.submitModal(input,engine):a.submit(caseId,engine,displacements.values);}}>Resolve saved submission</Button>}
    {(a.pdelta.status || a.pdelta.hasSavedSubmission || a.pdelta.error) && <section className="space-y-2 rounded border p-3" aria-label="Nonlinear task status">
      {a.pdelta.status && <p role="status">P-Delta · {a.pdelta.status.job.state}{a.pdelta.status.job.error_code ? ` · ${analysisErrorFeedback(a.pdelta.status.job.error_code)}` : ''}</p>}
      {a.pdelta.error && <p role="alert">{analysisErrorFeedback(a.pdelta.error)}</p>}
      <PDeltaFailureDetails status={a.pdelta.status}/>
      <div className="flex flex-wrap gap-2">
        {a.pdelta.hasSavedSubmission && <Button size="sm" variant="outline" disabled={a.runActive || !!a.pdelta.busy} onClick={a.pdelta.recover}>Recover saved submission</Button>}
        {a.pdelta.status && <Button size="sm" variant="outline" disabled={!!a.pdelta.busy}
          onClick={() => a.pdelta.status && a.pdelta.refresh(a.pdelta.status.job.job_id)}>Refresh nonlinear task</Button>}
        {a.pdelta.status && !['succeeded','failed','cancelled'].includes(a.pdelta.status.job.state) &&
          <Button size="sm" variant="outline" disabled={!!a.pdelta.busy} onClick={a.pdelta.cancel}>Cancel nonlinear task</Button>}
        {a.pdelta.status?.output && <Button size="sm" variant="outline" onClick={a.openResults}>View nonlinear results</Button>}
      </div>
    </section>}
    {dimension === 3 && local && <details className="space-y-3 rounded border p-3"><summary className="cursor-pointer">Other analysis tasks</summary>
    <DirectHistoryControls analysis={a} definition={directHistory} scopeCase={caseId} blocked={a.busy || a.dirty || !!pending || expired || !a.plan || a.plan.plan.revision_id !== a.revision?.metadata.revision_id} locateIssue={locateIssue}/>
    <MaterialStaticControls analysis={a} definition={materialStaticPath} blocked={a.busy || a.dirty || !!pending || expired || !a.plan || a.plan.plan.revision_id !== a.revision?.metadata.revision_id} locateIssue={locateIssue}/>
    <AxialControls analysis={a} definition={unilateralAnalysis} scopeBlocked={a.busy || a.dirty || !!pending || !a.revision} blocked={a.busy || a.dirty || !!pending || expired || !a.plan || a.plan.plan.revision_id !== a.revision?.metadata.revision_id} locateIssue={locateIssue}/>

    </details>}
    {taskFeedback}

    {dimension === 3 && modal && a.job?.kind === 'analysis' && <SpectrumWaitingControls parent={a.job} definitions={spectrumDefinitions} blocked={a.busy || a.dirty || a.oldResult || modalChanged || (!!a.plan && a.plan.plan.plan_id !== a.job.plan_id) || (!!a.revision && a.revision.metadata.revision_id !== a.job.revision_id)} selectedId={a.session.waitingSpectrumJobId} onOpen={id => { void a.selectJob(id); }}/>}

    </>}
    {tasks && taskFeedback}
    {taskDirectory}
    {results && resultContent}
      </section>
      <footer className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-t bg-muted/30 px-6 py-3">
        <span className="text-xs text-muted-foreground">{running ? 'Task in progress · closing does not cancel it' : results ? 'Results belong to the saved revision' : tasks ? 'Viewing saved tasks does not submit an analysis' : 'Submitting uses the existing free-tier limits'}</span>
        <div className="flex gap-2">
          {!results && <Button size="sm" variant="outline" disabled={!!a.modelLock&&!a.modelLock.hasResults} onClick={a.openResults}>View results</Button>}
          {results && <Button size="sm" variant="outline" onClick={() => a.openAnalysis()}>Run analysis</Button>}
          <Button size="sm" variant="outline" onClick={() => a.setOpen(false)}>{results ? 'Return to model canvas' : 'Close'}</Button>
        </div>
      </footer>
    </DialogContent>
  </Dialog>;

}

