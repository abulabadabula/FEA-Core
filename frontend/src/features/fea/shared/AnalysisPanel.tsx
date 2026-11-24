import { BatchCaseSelection, StaticBatchControls, BatchResultLinks } from './StaticBatchControls';
import { viewFields } from './useResultViewer';
import { createPortal } from 'react-dom';
import { StaticResultTable } from './StaticResultTable';
import { analysisErrorFeedback } from '@/lib/backend/errorFeedback';
import { ProjectPDeltaDefinition } from './ProjectPDeltaDefinition';
import { DirectHistoryControls, ProjectDirectDefinition } from './DirectHistoryControls';
import type { DirectHistoryDefinition } from '@/lib/backend/contracts';
import type { LayerShellTarget } from '@/lib/backend/materialStaticProject';
import { MaterialStaticControls, ProjectMaterialStaticDefinition } from './MaterialStaticControls';
import { SpectrumWaitingControls } from './SpectrumWaitingControls';
import { PDeltaControls } from './PDeltaControls';
import { AxialControls } from './AxialControls';
import { ProjectSpectrumDefinitions, ProjectHistoryDefinitions, ProjectUnilateralDefinition } from './ProjectSpectrumDefinitions';
import { PlanMassTrace } from './ModalMassControls';
import { useEffect, useRef, useState } from 'react';
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription } from '@/components/ui/dialog';

import type { ReactNode } from 'react';

import type { FEAAnalysis } from './useFEAAnalysis';

import type { PDeltaSettings, ModalInput, SpectrumSettings, ModalHistorySettings, CanonicalAxialSettings, HingePathDefinition, LayeredPathDefinition } from '@/lib/backend/contracts';

import { Button } from '@/components/ui/button';

import { engineKey, type LocatedIssue } from '@/lib/backend/staticPlan';

import { defaultStaticCase, parseDisplacements, staticPlanChoice, type DisplacementDraft } from '@/lib/backend/planParameters';

import { PrescribedDisplacements } from './PrescribedDisplacements';

import { GravityFields } from './GravityFields';

import { selfWeightGravityIssue, type Gravity, type SelfWeightPattern } from './gravity';

import { StaticResultControls } from './StaticResultControls';

import { ResultExportPanel } from './ResultExportPanel';

import { RuntimeStatus } from './RuntimeStatus';

import { analysisIssueMessage, groupAnalysisIssues } from '@/lib/backend/analysisIssues';

import { modalChoice, modalDraft, parseModalDraft, validateModalInput } from '@/lib/backend/modalPlan';

import { ModalRequestFields } from './ModalRequestFields';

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

export function AnalysisPanel({ analysis: a, locateIssue, dimension, gravity, applyGravity, openLoadCases, meshEditor, modelChecks, modalInput, applyModalInput, spectrumDefinitions = EMPTY_SPECTRA, applySpectrumDefinitions, historyDefinitions = EMPTY_HISTORIES, applyHistoryDefinitions, unilateralAnalysis, applyUnilateralAnalysis, materialStaticPath, applyMaterialStaticPath, directHistory, applyDirectHistory, pDeltaAnalysis, applyPDeltaAnalysis, sourceStaticCases = [], sourceShells = [], sourceFrames = [], modalNodes = [], modalPatterns = [], selfWeightPatterns, modelCheckErrors = false, resultTargets }: { resultTargets?: {left:HTMLElement|null;right:HTMLElement|null;bottom:HTMLElement|null}; analysis: FEAAnalysis; locateIssue: (issue: LocatedIssue) => void; dimension: 2 | 3; openLoadCases?: () => void; gravity?: Gravity; applyGravity: (value: Gravity | undefined) => void; meshEditor?:ReactNode; modelChecks?:ReactNode; spectrumDefinitions?: SpectrumSettings[]; applySpectrumDefinitions?: (value: SpectrumSettings[] | undefined) => void; historyDefinitions?: ModalHistorySettings[]; applyHistoryDefinitions?: (value: ModalHistorySettings[] | undefined) => void; directHistory?: DirectHistoryDefinition; applyDirectHistory?: (value: DirectHistoryDefinition | undefined) => void; materialStaticPath?: HingePathDefinition | LayeredPathDefinition; applyMaterialStaticPath?: (value: HingePathDefinition | LayeredPathDefinition | undefined) => void; unilateralAnalysis?: CanonicalAxialSettings; applyUnilateralAnalysis?: (value: CanonicalAxialSettings | undefined) => void; pDeltaAnalysis?: PDeltaSettings; applyPDeltaAnalysis?: (value: PDeltaSettings | undefined) => void; sourceStaticCases?: string[]; sourceShells?: LayerShellTarget[]; sourceFrames?: string[]; modalInput?: ModalInput; applyModalInput?: (value: ModalInput | undefined) => void; modalNodes?: string[]; modalPatterns?: string[]; selfWeightPatterns?: SelfWeightPattern[]; modelCheckErrors?: boolean }) {

  const [caseChoice, setCaseChoice] = useState<{ revision: string; id: string } | null>(null);

  const [engine, setEngine] = useState('');
  const [batchSelection, setBatchSelection] = useState<{ revision: string; ids: string[]; enabled: boolean } | null>(null);

  const [kind, setKind] = useState<'linear_static' | 'modal'>(dimension === 3 && modalInput ? 'modal' : 'linear_static');

  const [draft, setDraft] = useState(() => modalDraft(modalInput));

  useEffect(() => { setDraft(modalDraft(modalInput)); }, [modalInput]);

  useEffect(() => { if (a.plan?.plan.request.kind === 'modal') setKind('modal'); }, [a.plan]);

  useEffect(() => { if (a.requestedKind === 'modal') { setKind('modal'); setEngine(''); a.setRequestedKind(null); } }, [a.requestedKind, a.setRequestedKind]);
  const modal = dimension === 3 && kind === 'modal';
  const cloudSpatialAvailable = a.capabilities.some(item => ['native-3d', 'native-shell-3d', 'native-connected-3d'].includes(item.engine));

  const parsed = parseModalDraft(draft, modalInput);

  let modalError = parsed.error;

  if (parsed.input) { try { validateModalInput(parsed.input, new Set(modalNodes), new Set(modalPatterns)); } catch (error) { modalError = (error as Error).message; } }

  const modalChanged = !!modalError || !modalInput || !parsed.input || modalChoice(parsed.input) !== modalChoice(modalInput);

  useEffect(() => { if (modalChanged) a.modalMass.invalidateVerification(); }, [modalChanged, a.modalMass.invalidateVerification]);
  const [prescribed, setPrescribed] = useState<DisplacementDraft[]>([]);

  const [resultMode, setResultMode] = useState<'visualization' | 'table' | 'export'>('visualization');
  useEffect(() => { if (a.viewer.probe) setResultMode('visualization'); }, [a.viewer.probe]);

  const cases = [...(a.revision?.canonical_model.load_cases ?? []), ...(a.revision?.canonical_model.load_combinations ?? [])];

  const revisionId = a.revision?.metadata.revision_id ?? '';

  const requested = a.plan?.plan.revision_id === revisionId ? a.plan.plan.request.case_ids : [];

  const caseId = caseChoice?.revision === revisionId && cases.some(c => c.id === caseChoice.id)

    ? caseChoice.id : defaultStaticCase(a.revision?.canonical_model, requested);

  const batchMode = dimension === 3 && !modal && !!a.batch && (batchSelection?.revision === revisionId ? batchSelection.enabled : !!a.batch.batch && !a.plan);
  const batchIds = (batchSelection?.revision === revisionId ? batchSelection.ids : a.batch?.batch?.revisionId === revisionId ? a.batch.batch.entries.map(e => e.caseId) : caseId ? [caseId] : []).filter(id => cases.some(c => c.id === id && (!c.kind || c.kind === 'linear_static' || c.kind === 'linear_add')));
  const setBatchCases = (ids: string[], enabled = batchMode) => setBatchSelection({ revision: revisionId, ids, enabled });
  const displacements = parseDisplacements(prescribed, a.revision?.canonical_model ?? null);

  useEffect(() => {

    if (a.plan) setPrescribed((a.plan.plan.execution?.settings.compiler?.prescribed_displacements ?? []).map(d => ({ ...d, value: String(d.value) })));

  }, [a.plan]);

  const submitted = a.session.submissionKey && a.session.jobId;

  const pending = a.session.submissionKey && !a.session.jobId;

  const expired = !!a.plan && Date.parse(a.plan.expires_at) <= Date.now();

  const choiceChanged = !!a.plan && (a.plan.plan.request.kind !== kind || (modal ? (modalChanged || (!!a.reviewChoice && !!modalInput && a.reviewChoice !== modalChoice(modalInput, engine))) : (!!displacements.error || !a.plan.plan.request.case_ids.includes(caseId) || (!!a.reviewChoice && a.reviewChoice !== staticPlanChoice(caseId, engine, displacements.values)))));

  const diagnostics = groupAnalysisIssues(a.issues);
  const gravityIssue = selfWeightGravityIssue(selfWeightPatterns ?? [], gravity);
  const checksBlocked = !modal && (modelCheckErrors || !!gravityIssue);

  const scrollBody = useRef<HTMLElement>(null);
  useEffect(() => { scrollBody.current?.scrollTo({ top: 0 }); }, [a.dialog?.view, a.dialog?.step, resultMode]);
  const lastPlan = useRef(a.plan?.plan.plan_id);
  useEffect(() => {
    const changed = lastPlan.current !== a.plan?.plan.plan_id;
    lastPlan.current = a.plan?.plan.plan_id;
    if (changed && a.plan && a.dialog?.view === 'analysis') a.openAnalysis('submit');
  }, [a.plan, a.dialog?.view, a.openAnalysis]);
  const lastBatch = useRef(a.batch?.batch?.id);
  useEffect(() => {
    const id = a.batch?.batch?.id, changed = id !== lastBatch.current;
    lastBatch.current = id;
    if (changed && id && a.dialog?.view === 'analysis') a.openAnalysis('submit');
  }, [a.batch?.batch?.id, a.dialog?.view, a.openAnalysis]);
  const results = a.dialog?.view === 'results';
  const step = a.dialog?.step ?? 'check';
  const hasResults = !!(a.overview || a.modalOverview || [a.pdelta?.status, a.axial?.status, a.materialStatic?.status, a.directHistory?.status].some(value => value?.job.state === 'succeeded'));
  const running = !!a.session.jobId && (!a.job || !['succeeded', 'failed', 'cancelled'].includes(a.job.state));
  const taskDirectory = <details className="rounded border p-3"><summary className="cursor-pointer">Previous tasks</summary>
    <div className="flex flex-wrap gap-2"><Button size="sm" variant="outline" disabled={a.busy} onClick={() => a.loadHistory()}>Restore server jobs</Button><Button size="sm" variant="outline" disabled={!a.session.jobId} onClick={a.reconnect}>{a.profile === 'cloud' ? 'Refresh task status' : 'Reconnect events'}</Button></div>

    {a.history && <ul aria-label="Server jobs" className="max-h-40 overflow-auto">{a.history.items.filter(item => item.kind !== 'result_export' && item.kind !== 'spectrum_export' && item.kind !== 'modal_history').map(item => <li key={item.job_id}><button className="mb-1 w-full rounded border p-1 text-left break-all" disabled={a.busy} onClick={() => a.selectJob(item.job_id)}>{item.kind === 'response_spectrum' ? 'Spectrum · ' : item.kind === 'p_delta' ? 'EB second-order · ' : item.kind === 'unilateral_axial' ? 'Axial one-way · ' : ''}{item.state} · {item.job_id}</button></li>)}</ul>}

    {a.history?.next_cursor && a.history.items.length < 200 && <Button size="sm" variant="outline" disabled={a.busy} onClick={() => a.loadHistory(true)}>More jobs</Button>}

    </details>;
  const resultContent = <>
    {!hasResults && <div role="status" className="rounded border p-4"><p>{running ? 'Computation is still running. Results will be available after completion.' : 'No completed result is selected. Choose a completed task above, or run an analysis.'}</p><Button className="mt-3" size="sm" variant="outline" onClick={() => a.openAnalysis('submit')}>View task status</Button></div>}
    {dimension === 3 && a.profile !== 'cloud' && <details className="space-y-3 rounded border p-3"><summary className="cursor-pointer">Advanced analysis results</summary>
    <PDeltaControls mode="results" analysis={a} definition={pDeltaAnalysis} scopeBlocked={a.busy || a.dirty || !!pending || !a.revision} blocked={a.busy || a.dirty || !!pending || expired || !a.plan || a.plan.plan.revision_id !== a.revision?.metadata.revision_id} locateIssue={locateIssue}/>
    <DirectHistoryControls mode="results" analysis={a} definition={directHistory} scopeCase={caseId} blocked={a.busy || a.dirty || !!pending || expired || !a.plan || a.plan.plan.revision_id !== a.revision?.metadata.revision_id} locateIssue={locateIssue}/>
    <MaterialStaticControls mode="results" analysis={a} definition={materialStaticPath} blocked={a.busy || a.dirty || !!pending || expired || !a.plan || a.plan.plan.revision_id !== a.revision?.metadata.revision_id} locateIssue={locateIssue}/>
    <AxialControls mode="results" analysis={a} definition={unilateralAnalysis} scopeBlocked={a.busy || a.dirty || !!pending || !a.revision} blocked={a.busy || a.dirty || !!pending || expired || !a.plan || a.plan.plan.revision_id !== a.revision?.metadata.revision_id} locateIssue={locateIssue}/>

    </details>}
    <ModalResultTable historyDefinitions={historyDefinitions} spectrumDefinitions={spectrumDefinitions} modalInput={modalChanged ? undefined : modalInput} analysis={a}/>

    {a.overview && <div className="space-y-2">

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
  if (a.postprocessing && resultTargets) return <>
    {resultTargets.left && createPortal(<div className="space-y-3 p-3 text-xs" aria-label="Result display controls">{a.error&&<p role="alert">{a.error}</p>}{resultContent}</div>,resultTargets.left)}
    {resultTargets.right && createPortal(<div className="space-y-3 p-3 text-xs" aria-label="Result directory"><h3>Result directory</h3><BatchResultLinks analysis={a}/>{a.oldResult&&<p role="status">Historical result · frozen revision</p>}{a.overview&&<p className="break-all">{a.overview.revision_id}</p>}{a.overview&&<div className="space-y-2">{a.overview.summary.case_ids.map(id=><details key={id} open={a.viewer.settings.caseId===id}><summary>{id}</summary>{(['deformation','diagram','surface'] as const).filter(mode=>viewFields(a.overview,mode).length>0).map(mode=><button key={mode} type="button" className="block w-full rounded border p-2 text-left disabled:opacity-40" onClick={()=>a.viewer.configure({caseId:id,mode})}>{mode==='deformation'?'Deformed shape':mode==='diagram'?'Member response':'Area / shell samples'}</button>)}</details>)}</div>}{a.modalOverview&&<details open><summary>Modal · {a.modalOverview.provenance.summary.case_id}</summary>{a.modalOverview.provenance.summary.modes.map(mode=><button type="button" key={mode.mode_id} className="block w-full rounded border p-2 text-left" onClick={()=>void a.loadModalView(mode.mode_id)}>{mode.mode_id} · {mode.frequency_hz.toPrecision(6)} Hz</button>)}</details>}{taskDirectory}</div>,resultTargets.right)}
  </>;
  return <Dialog open={a.open} onOpenChange={a.setOpen}>
    <DialogContent className="flex max-h-[90dvh] w-[calc(100vw-2rem)] max-w-4xl flex-col gap-0 overflow-hidden p-0">
      <DialogHeader className="shrink-0 border-b px-6 py-5 pr-12">
        <DialogTitle>{results ? 'Analysis results' : 'Run analysis'}</DialogTitle>
        <DialogDescription>{results ? 'Results load once. Switch tables, inspect graphs or download selected data from browser memory.' : 'Check and save the model, select a load case, then submit a reviewed plan.'}</DialogDescription>
      </DialogHeader>
      {!results && <nav aria-label="Analysis steps" className="grid shrink-0 grid-cols-3 gap-1 border-b bg-muted/40 p-2">
        {([['check', '1. Check & save'], ['configure', '2. Case & plan'], ['submit', '3. Submit & status']] as const).map(([id, label]) => <Button key={id} size="sm" variant={step === id ? 'default' : 'ghost'} aria-current={step === id ? 'step' : undefined} onClick={() => a.openAnalysis(id)}>{label}</Button>)}
      </nav>}
      <section ref={scrollBody} aria-label={results ? 'Postprocessing' : 'Analysis workflow'} className="min-h-0 flex-1 space-y-4 overflow-y-auto p-6 text-sm" aria-busy={a.busy}>

    {a.error && <p role="alert" className="break-all text-red-700">{a.error}</p>}
    {a.busy && <p role="status" className="rounded border bg-muted/40 p-3">{a.batch?.active ? 'Processing the case batch sequentially; no parallel submissions.' : 'Waiting for the backend response…'}</p>}
    {!results && step === 'check' && <>
    <h3 className="font-semibold">Model checks</h3>
    {modelChecks}
    <details className="rounded border p-3"><summary className="cursor-pointer">Runtime and free-tier limits</summary>
    <RuntimeStatus engines={a.capabilities.map(item => `${item.engine} ${item.engine_version}`)}/>

    {a.profile === 'cloud' && <div className="space-y-1 rounded border p-2" aria-label="Free cloud computation">
      <p>Free cloud: {cloudSpatialAvailable ? '2D/3D linear static' : '2D linear static only'} · {dimension === 3 && cloudSpatialAvailable ? '6000' : '300'} DOFs · 30 seconds · 512 MiB · 1 MiB results · one running task.</p>
      {cloudSpatialAvailable && <p>3D: supported frames, plates/shells and rigid floor connections. At most 1000 source and meshed nodes, 2000 elements and one load case per job. Sequential batches can submit up to 5 independent jobs; each case counts separately. Member results use three stations. Dense meshes or oversized results are refused; no automatic capacity purchase.</p>}
      <p>Limits: {a.freeBudget?.limits.account_day ?? 20} submissions per account/day; {a.freeBudget?.limits.global_day ?? 30} across the site/day and {a.freeBudget?.limits.global_month ?? 80}/month (UTC). Admitted jobs count toward these limits. VM and CPU budgets apply separately, including retries.</p>
      <Button size="sm" variant="outline" disabled={a.busy} onClick={a.refreshFreeBudget}>Check remaining free quota</Button>
      {a.freeBudget && <p>{a.freeBudget.accepting && a.freeBudget.profile_valid && a.freeBudget.resource_available ? 'Available' : 'Paused'} · Remaining: account today {a.freeBudget.remaining.account_day}; site today {a.freeBudget.remaining.global_day}; site this month {a.freeBudget.remaining.global_month}.</p>}
      {dimension === 3 && <p>{cloudSpatialAvailable ? 'Modal, time-history and nonlinear analysis remain local only.' : 'Online 3D, modal and nonlinear analysis remain unavailable. Use the local worker for these models.'}</p>}
    </div>}
    </details>
    </>}
    {!results && <>
    {!!diagnostics.errors.length && <ul aria-label="Analysis issues" className="space-y-2">{diagnostics.errors.map((issue, i) => <li key={`${issue.code}:${issue.pointer}:${i}`} className="rounded border border-red-300 p-2 break-all"><p>{issue.code}</p><p>{issueMessage(issue)}</p><p>{issue.pointer}</p><p>{issue.entity_ids?.join(', ')}</p>{a.issueTarget(issue) && <Button size="sm" variant="outline" onClick={() => locateIssue(issue)}>Inspect issue</Button>}</li>)}</ul>}

    {!!diagnostics.notices.length && <details className="rounded border p-2 text-muted-foreground"><summary className="cursor-pointer">Warnings and information ({diagnostics.notices.length})</summary>{!!diagnostics.unusedSections && <p className="mt-2">{diagnostics.unusedSections} unassigned library sections are retained. These warnings do not block saving or analysis.</p>}<ul aria-label="Analysis warnings" className="mt-2 space-y-2">{diagnostics.notices.map((issue, i) => <li key={`${issue.code}:${issue.pointer}:${i}`} className="break-all"><p>{issue.code}</p><p>{issueMessage(issue)}</p><p>{issue.pointer}</p></li>)}</ul></details>}

    </>}
    {!results && step === 'check' && <>
    <details open={!!gravityIssue || diagnostics.errors.some(issue => issue.code === 'GRAVITY_REQUIRED')} aria-label="Gravity and mesh settings" className="rounded border p-3"><summary className="cursor-pointer">Gravity and mesh settings</summary>
    <GravityFields dimension={dimension} gravity={gravity} onApply={applyGravity} disabled={a.busy || !!pending}/>

    {meshEditor}
    </details>
    <p className="text-xs text-muted-foreground">Save revision stores a versioned input snapshot. It does not submit a solve or confirm analysis readiness.</p>
    <Button size="sm" disabled={a.busy || !!pending} onClick={a.save}>Save revision</Button>

    {a.revision && <div className="space-y-1"><p role="status">{a.dirty ? 'Current edits are not saved. Save again before continuing.' : 'Input revision saved. Analysis readiness still requires plan review.'}</p><details className="text-xs text-muted-foreground"><summary className="cursor-pointer">Saved revision details</summary><p className="break-all">{a.revision.metadata.revision_id}</p></details></div>}

    <p className="text-xs text-muted-foreground">Plan review checks whether the saved model is supported by the selected solver.</p>

    {a.revision?.metadata.source_profile === 'frontend-fea3d-workspace-v1' && <p>Full property library saved. Analysis uses assigned sections.</p>}

    <div className="flex justify-end"><Button size="sm" disabled={!a.revision || a.dirty || a.busy || checksBlocked} onClick={() => a.openAnalysis('configure')}>Continue to load case</Button></div>
    </>}
    {!results && step === 'configure' && <>
    <h3 className="font-semibold">Select analysis and load case</h3>
    {!modal && gravityIssue && <div role="alert" className="space-y-2 rounded border border-red-300 p-3"><p>{gravityIssue}</p><Button size="sm" variant="outline" onClick={() => a.openAnalysis('check')}>Edit gravity settings</Button></div>}
    {checksBlocked && !gravityIssue && <div role="alert" className="space-y-2 rounded border border-red-300 p-3"><p>Resolve the errors in step 1 before reviewing a static analysis plan.</p><Button size="sm" variant="outline" onClick={() => a.openAnalysis('check')}>Review model checks</Button></div>}
    {(!a.revision || a.dirty) && <p role="status" className="rounded border border-amber-300 p-3">Save the current model in step 1 before reviewing a plan.</p>}
    {dimension === 3 && <label className="block">Analysis type<select aria-label="Analysis type" className="w-full rounded border bg-background p-1" value={kind} disabled={a.busy || !!pending} onChange={e => { setKind(e.target.value as 'linear_static' | 'modal'); setEngine(''); }}><option value="linear_static">Linear static</option><option value="modal" disabled={a.profile === 'cloud'}>Modal / normalized shapes{a.profile === 'cloud' ? ' (local only)' : ''}</option></select></label>}

    {dimension === 3 && a.profile !== 'cloud' && <details className="space-y-3 rounded border p-3"><summary className="cursor-pointer">Advanced project definitions</summary>
    {dimension === 3 && applyPDeltaAnalysis && <ProjectPDeltaDefinition value={pDeltaAnalysis} cases={sourceStaticCases} onApply={applyPDeltaAnalysis} disabled={a.busy || !!pending}/>}
    {dimension === 3 && applyDirectHistory && <ProjectDirectDefinition value={directHistory} onApply={applyDirectHistory} frames={sourceFrames} nodes={modalNodes} patterns={modalPatterns} disabled={a.busy || !!pending}/>}
    {dimension === 3 && applyMaterialStaticPath && <ProjectMaterialStaticDefinition value={materialStaticPath} onApply={applyMaterialStaticPath} shells={sourceShells} frames={sourceFrames} nodes={modalNodes} cases={cases.filter(c => c.kind === 'linear_static' || c.kind === 'linear_add').map(c => c.id)} disabled={a.busy || !!pending}/>}
    {dimension === 3 && applyUnilateralAnalysis && <ProjectUnilateralDefinition value={unilateralAnalysis} frames={sourceFrames} cases={cases.filter(c => c.kind === 'linear_static' || c.kind === 'linear_add').map(c => c.id)} onApply={applyUnilateralAnalysis} disabled={a.busy || !!pending}/>}

    {dimension === 3 && applyHistoryDefinitions && <ProjectHistoryDefinitions definitions={historyDefinitions} onApply={applyHistoryDefinitions} nodes={modalNodes} patterns={modalPatterns} disabled={a.busy || !!pending}/>}

    {dimension === 3 && applySpectrumDefinitions && <ProjectSpectrumDefinitions definitions={spectrumDefinitions} onApply={applySpectrumDefinitions} disabled={a.busy || !!pending}/>}

    </details>}
    {modal && <ModalRequestFields draft={draft} onChange={setDraft} onApply={() => { if (parsed.input && !modalError) applyModalInput?.(parsed.input); }} changed={modalChanged} error={modalError} disabled={a.busy || !!pending} nodes={modalNodes} patterns={modalPatterns}/>}

    {modal && modalInput && <Button size="sm" variant="outline" disabled={a.busy || !!pending} onClick={() => applyModalInput?.(undefined)}>Remove modal request</Button>}
    {!modal && a.revision && !cases.some(c=>c.kind==='linear_static'||c.kind==='linear_add') && <div role="status" className="rounded border p-2">
      <p>No static load case is defined. Create a Linear Static case and choose its load pattern(s), then save the revision again.</p>
      {openLoadCases && <Button size="sm" variant="outline" disabled={a.busy} onClick={openLoadCases}>Define a static load case</Button>}
    </div>}
    {dimension === 3 && !modal && a.batch && <label className="flex items-center gap-2"><input type="checkbox" aria-label="Submit cases sequentially" checked={batchMode} disabled={a.busy || !!pending || !a.revision || a.dirty} onChange={event => setBatchCases(batchIds, event.target.checked)}/>Select multiple cases for separate sequential jobs</label>}
    {batchMode && <BatchCaseSelection cases={cases} selected={batchIds} onChange={setBatchCases} disabled={a.busy || !!pending || !a.revision || a.dirty}/>}
    {!modal && !batchMode && <label className="block">Static case or linear combination<select aria-label="Analysis load case" disabled={a.busy || !!pending || !a.revision} className="mt-1 w-full rounded border bg-background p-1" value={caseId} onChange={event => setCaseChoice({ revision: revisionId, id: event.target.value })}>

      {!cases.length && <option value="">Save a complete model first</option>}

      {cases.map(item => <option key={item.id} value={item.id} disabled={item.kind !== 'linear_static' && item.kind !== 'linear_add'}>{item.id} · {item.kind}</option>)}

    </select></label>}

    <details className="space-y-3 rounded border p-3"><summary className="cursor-pointer">Engine and prescribed movements</summary>
    <label className="block">Native engine<select aria-label="Analysis native engine" disabled={a.busy || !!pending || !a.revision} className="mt-1 w-full rounded border bg-background p-1" value={engine} onChange={event => setEngine(event.target.value)}><option value="">Automatic verified native selection</option>{a.capabilities.filter(c => c.engine.startsWith('native-') && c.verified_rules?.some(r => r.analysis === kind)).map(c => <option key={engineKey(c)} value={engineKey(c)}>{engineKey(c)}</option>)}{engine && !a.capabilities.some(c => engineKey(c) === engine) && <option value={engine}>Unavailable · {engine}</option>}</select></label>

    {!modal && <PrescribedDisplacements model={a.revision?.canonical_model ?? null} rows={prescribed} onChange={setPrescribed} disabled={a.busy || !!pending}/>}

    {!modal && displacements.error && <p role="alert">{displacements.error}</p>}

    </details>
    {!batchMode && <Button size="sm" variant="outline" disabled={a.busy || a.dirty || !!pending || checksBlocked || (!!a.batch && !a.batch.replaceable) || (modal ? modalChanged || !modalInput : !caseId || !!displacements.error)} onClick={() => modal && modalInput ? a.reviewModal(modalInput, engine) : a.review(caseId, engine, displacements.values)}>Review analysis plan</Button>}
    {batchMode && a.batch && <Button size="sm" variant="outline" disabled={a.busy || a.dirty || !!pending || checksBlocked || !a.revision || !batchIds.length || !!displacements.error || !a.batch.replaceable} onClick={() => a.batch.review(batchIds, engine, displacements.values)}>Review selected cases ({batchIds.length} {batchIds.length === 1 ? 'plan' : 'plans'})</Button>}
    {dimension === 3 && a.profile !== 'cloud' && !modal && !batchMode && <Button size="sm" variant="outline" disabled={a.busy || a.dirty || !!pending || !caseId || !!displacements.error} onClick={() => a.reviewPDeltaScope(caseId, engine, displacements.values)}>Create EB second-order input scope</Button>}
    </>}
    {!results && step === 'submit' && <>
    <h3 className="font-semibold">Submit and follow progress</h3>
    {!modal && a.batch && (batchMode || a.batch.batch || a.batch.error) && <StaticBatchControls analysis={a} ids={batchIds} engine={engine} prescribed={displacements.values} blocked={a.dirty || checksBlocked || !!displacements.error}/>}
    {!a.plan && !a.batch?.batch && <p>No reviewed plan yet. Complete the checks and select a load case first.</p>}
    {dimension === 3 && a.profile !== 'cloud' && <details className="space-y-3 rounded border p-3"><summary className="cursor-pointer">Advanced analysis tasks</summary>
    <PDeltaControls analysis={a} definition={pDeltaAnalysis} scopeBlocked={a.busy || a.dirty || !!pending || !a.revision} blocked={a.busy || a.dirty || !!pending || expired || !a.plan || a.plan.plan.revision_id !== a.revision?.metadata.revision_id} locateIssue={locateIssue}/>
    <DirectHistoryControls analysis={a} definition={directHistory} scopeCase={caseId} blocked={a.busy || a.dirty || !!pending || expired || !a.plan || a.plan.plan.revision_id !== a.revision?.metadata.revision_id} locateIssue={locateIssue}/>
    <MaterialStaticControls analysis={a} definition={materialStaticPath} blocked={a.busy || a.dirty || !!pending || expired || !a.plan || a.plan.plan.revision_id !== a.revision?.metadata.revision_id} locateIssue={locateIssue}/>
    <AxialControls analysis={a} definition={unilateralAnalysis} scopeBlocked={a.busy || a.dirty || !!pending || !a.revision} blocked={a.busy || a.dirty || !!pending || expired || !a.plan || a.plan.plan.revision_id !== a.revision?.metadata.revision_id} locateIssue={locateIssue}/>

    </details>}
    {a.plan && !batchMode && <div className="space-y-1 rounded border p-2">

      <h4 className="font-semibold">Reviewed plan</h4>
      <p>{a.plan.plan.solver.engine} {a.plan.plan.solver.engine_version}</p>

      <details><summary className="cursor-pointer">Revision and solver details</summary>
      <p className="break-all">Frozen revision {a.plan.plan.revision_id} · {a.plan.plan.revision_hash}</p>

      {a.plan.plan.execution?.modal && <p>Frozen mass contributions {a.plan.plan.execution.modal.mass_contributions.length} / Reduced DOFs {a.plan.plan.execution.modal.reduced_dofs} / Requested modes {a.plan.plan.execution.modal.analysis.settings.modes}</p>}
      {a.plan.plan.execution?.modal && <p aria-label="Frozen modal method">Frozen modal method: {a.plan.plan.execution.modal.analysis.settings.method ?? 'reciprocal_symmetric_dense/1 (legacy default)'} · Reduced DOF budget {a.plan.plan.execution.modal.analysis.settings.max_reduced_dofs ?? 600}. Method changes require a new plan.</p>}
      {a.plan.plan.execution?.modal && <p aria-label="Frozen modal verification">Frozen modal verification: {a.plan.plan.execution.modal.reference_version ?? 'dense_spectral/1 (legacy default)'}. Verification changes require a new plan.</p>}

      {a.plan.plan.execution?.modal && <PlanMassTrace key={a.plan.plan.plan_id} rows={a.plan.plan.execution.modal.mass_contributions} geometry={a.plan.plan.execution.modal.geometry} model={a.revision?.metadata.revision_id === a.plan.plan.revision_id ? a.revision.canonical_model : undefined}/>}
      </details>
      <p>Cases: {a.plan.plan.request.case_ids.join(', ')}</p>

      <details><summary className="cursor-pointer">Outputs and resource limits</summary>
      <p>Outputs: {a.plan.plan.request.output_fields.join(', ')}</p>

      <p>Requested: {a.plan.plan.request.wall_time_seconds}s · {a.plan.plan.request.memory_mib} MiB</p>

      <p>Effective: {a.plan.plan.execution?.budgets.wall_time_seconds}s · {a.plan.plan.execution?.budgets.memory_mib} MiB · {a.plan.plan.execution?.budgets.max_dofs} DOFs</p>

      <details><summary>Frozen compiler and solver parameters</summary><pre className="overflow-auto whitespace-pre-wrap break-all">{JSON.stringify(a.plan.plan.execution, null, 2)}</pre></details>

      <p className="break-all">Plan hash {a.plan.plan.plan_hash}</p>

      </details>
      <p>Valid until {new Date(a.plan.expires_at).toLocaleTimeString()}{expired ? ' · Expired' : ''}</p>

      {choiceChanged && <p role="status">Selection changed. Review a new plan.</p>}

      <Button size="sm" disabled={a.busy || ((a.dirty || choiceChanged) && !pending) || (!!submitted) || (expired && !pending)} onClick={() => { const input = modalInput ?? a.plan?.plan.execution?.modal?.analysis; return modal && input ? a.submitModal(input, engine) : a.submit(caseId, engine, displacements.values); }}>{pending ? 'Retry same submission' : 'Submit reviewed plan'}</Button>

    </div>}

    {a.job && <div role="status" className="space-y-1 rounded border p-2 break-all">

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

    </div>}

    {dimension === 3 && modal && a.job?.kind === 'analysis' && <SpectrumWaitingControls parent={a.job} definitions={spectrumDefinitions} blocked={a.busy || a.dirty || a.oldResult || modalChanged || (!!a.plan && a.plan.plan.plan_id !== a.job.plan_id) || (!!a.revision && a.revision.metadata.revision_id !== a.job.revision_id)} selectedId={a.session.waitingSpectrumJobId} onOpen={id => { void a.selectJob(id); }}/>}

    </>}
    {taskDirectory}
    {results && resultContent}
      </section>
      <footer className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-t bg-muted/30 px-6 py-3">
        <span className="text-xs text-muted-foreground">{running ? 'Task in progress · closing does not cancel it' : results ? 'Results belong to the saved revision' : 'Submitting uses the existing free-tier limits'}</span>
        <div className="flex gap-2">
          {!results && <Button size="sm" variant="outline" onClick={a.openResults}>View results</Button>}
          {results && <Button size="sm" variant="outline" onClick={() => a.openAnalysis()}>Run analysis</Button>}
          <Button size="sm" variant="outline" onClick={() => a.setOpen(false)}>{results ? 'Return to model canvas' : 'Close'}</Button>
        </div>
      </footer>
    </DialogContent>
  </Dialog>;

}

