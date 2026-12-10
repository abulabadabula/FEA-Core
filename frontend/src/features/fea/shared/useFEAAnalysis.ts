import { staticBatchChoice } from '@/lib/backend/staticBatch';
import { freeModalIssue } from '@/lib/backend/freeModal';
import { freePDeltaIssue } from '@/lib/backend/pdeltaProject';
import { canonical } from './modalView';
import { toast } from 'sonner';
import { checkSavedSnapshot } from '@/lib/backend/snapshot';
import type { AnalysisLogEntry } from './AnalysisLog';
import { useStaticResultData } from './useStaticResultData';
import { useStaticCaseResults } from './useStaticCaseResults';
import type { ModelResultState } from '@/lib/backend/modelLock';
import { useModelLock } from './useModelLock';
import { useStaticBatch } from './useStaticBatch';
import { apiOrigin } from '@/lib/backend/config';
import type { AnalysisStep } from './useAnalysisDialog';
import { validateBatchJob } from '@/lib/backend/staticBatch';
import { checkModelRecovery, type LoadedServerModel } from '@/lib/backend/serverModels';
import { useAnalysisDialog } from './useAnalysisDialog';
import { selfWeightGravityIssue } from './gravity';
import { useDirectHistory } from './useDirectHistory';
import { useMaterialStatic } from './useMaterialStatic';
import { useModalMass } from './useModalMass';
import { useSpectrum } from './useSpectrum';
import { useHistory } from './useHistory';
import { usePDelta } from './usePDelta';
import { useAxial } from './useAxial';
import { useCallback, useEffect, useRef, useState } from 'react';
import { useRoute } from 'wouter';
import { useAuth } from '@/contexts/AuthContext';
import { APIError } from '@/lib/backend/api';
import { analysisErrorFeedback, unknownSubmissionFeedback } from '@/lib/backend/errorFeedback';
import { watchJob } from '@/lib/backend/events';
import { buildStaticPlan, issueEntity, type LocatedIssue } from '@/lib/backend/staticPlan';
import { staticPlanChoice } from '@/lib/backend/planParameters';
import { buildModalPlan, modalChoice } from '@/lib/backend/modalPlan';
import { analysisJobResponse, loadAnalysisResult } from '@/lib/backend/analysisResult';
import { resolveSpectrumHistory } from '@/lib/backend/spectrumHistory';
import { resolveWaitingHistory } from '@/lib/backend/spectrumWaiting';
import type { ModalInput, ModalOverview, ModalShapePage, PDeltaSettings } from '@/lib/backend/contracts';
import { useModalViewer } from './useModalViewer';
import { useResultViewer } from './useResultViewer';
import type { PrescribedDisplacement } from '@/lib/backend/contracts';
import type { MeshBuildResult, MeshSettings, PublishedMesh, MeshCapabilities } from '@/lib/backend/contracts';
import type { CreatedModel, FrozenPlan, JobPage, JobResponse, ResultManifest, ResultOverview, ResultQuery, ResultSlice, RevisionDetail, SolverCapabilities } from '@/lib/backend/contracts';

interface Session {
  version: 1;
  binding: CreatedModel | null;
  draft: { id: string; etag: string } | null;
  revisionId: string | null;
  planId: string | null;
  submissionKey: string | null;
  jobId: string | null;
  spectrumJobId?: string | null;
  waitingSpectrumJobId?: string | null;
  sequence: number;
}
const empty = (): Session => ({ version: 1, binding: null, draft: null, revisionId: null, planId: null, submissionKey: null, jobId: null, spectrumJobId: null, waitingSpectrumJobId: null, sequence: 0 });
const uuid = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i;
function read(key: string): Session {
  try {
    const raw = localStorage.getItem(key);
    if (!raw || raw.length > 32768) return empty();
    const value = JSON.parse(raw) as Session;
    if (value.version !== 1 || !Number.isSafeInteger(value.sequence) || value.sequence < 0 ||
        [value.revisionId, value.planId, value.jobId].some(id => id !== null && !uuid.test(id))) return empty();
    if (value.binding && (!uuid.test(value.binding.model.model_id) || !uuid.test(value.binding.branch.branch_id) || typeof value.binding.etag !== 'string')) return empty();
    if (value.draft && (!uuid.test(value.draft.id) || typeof value.draft.etag !== 'string')) return empty();
    if (value.submissionKey !== null && (typeof value.submissionKey !== 'string' || value.submissionKey.length > 128)) return empty();
    if (value.spectrumJobId != null && (!uuid.test(value.spectrumJobId) || !value.jobId)) return empty();
    if (value.waitingSpectrumJobId != null && (!uuid.test(value.waitingSpectrumJobId) || !value.jobId || value.spectrumJobId)) return empty();
    return value;
  } catch { return empty(); }
}
export function useFEAAnalysis(dimension: 2 | 3, source: string, sourceProfile: string) {
  const { profile, api, user, tenantId } = useAuth();
  const [, params] = useRoute('/editor/:projectId');
  const project = params?.projectId ?? '';
  const key = `fea-analysis/1:${user?.id}:${project}:${dimension}`;
  const analysisScope = `${key}:${profile}:${tenantId}:${apiOrigin}`;
  async function pace(_write:boolean,signal:AbortSignal){signal.throwIfAborted();if(document.hidden)throw new APIError('BATCH_TAB_HIDDEN');}
  const activeIdentity = useRef(key); activeIdentity.current = key;
  const [session, setSession] = useState(() => read(key));
  const [sessionScope, setSessionScope] = useState(analysisScope);
  const identityReady = sessionScope === analysisScope;
  const current = useRef(session);
  const [revision, setRevision] = useState<RevisionDetail | null>(null);
  const latestRevision=useRef(revision);latestRevision.current=revision;
  const saveToastId=useRef(crypto.randomUUID());
  useEffect(()=>()=>{toast.dismiss(saveToastId.current);},[analysisScope]);
  const [meshReview,setMeshReview]=useState<{scope:string;source:string;revision:string;settings:MeshSettings;preview:MeshBuildResult;published:PublishedMesh|null}|null>(null);
  const meshPreview=meshReview?.scope===key&&meshReview.source===source&&meshReview.revision===revision?.metadata.revision_id?meshReview.preview:null;
  const publishedMesh=meshPreview?meshReview?.published??null:null;
  const [plan, setPlan] = useState<FrozenPlan | null>(null);
  const [job, setJob] = useState<JobResponse | null>(null);
  const [signal, setSignal] = useState<{ state: string; phase: string | null } | null>(null);
  const [jobRevision, setJobRevision] = useState<RevisionDetail | null>(null);
  const [overview, setOverview] = useState<ResultOverview | null>(null);
  const [modalOverview, setModalOverview] = useState<ModalOverview | null>(null);
  const [modalPage, setModalPage] = useState<ModalShapePage | null>(null);
  const [manifest, setManifest] = useState<ResultManifest | null>(null);
  const [slice, setSlice] = useState<ResultSlice | null>(null);
  const [history, setHistory] = useState<JobPage | null>(null);
  const [error, setError] = useState('');
  const [issues, setIssues] = useState<LocatedIssue[]>([]);
  const [freeBudget, setFreeBudget] = useState<{ profile?: string; pdelta?: boolean; accepting: boolean; profile_valid: boolean; resource_available: boolean; limits: { account_day: number; global_day: number; global_month: number; dofs?: number; nodes?: number; elements?: number; case_count?: number }; remaining: { account_day: number; global_day: number; global_month: number } } | null>(null);
  const [capabilities, setCapabilities] = useState<SolverCapabilities[]>([]);
  const [reviewChoice, setReviewChoice] = useState('');
  const [busy, setBusy] = useState(false);
  const runRequest = useRef<object|null>(null);
  const [runActive, setRunActive] = useState(false);
  const [runStage, setRunStage] = useState('Ready');
  const logSequence = useRef(0), logScope = useRef(analysisScope); logScope.current = analysisScope;
  const [logState, setLogState] = useState<{scope:string; entries:AnalysisLogEntry[]}>({scope:analysisScope,entries:[]});
  const progressSeen = useRef(new Map<string,string>());
  const appendLog = useCallback((stage:string, message:string, details='', level:AnalysisLogEntry['level']='info') => {
    if (logScope.current !== analysisScope) return;
    const entry:AnalysisLogEntry={id:++logSequence.current,time:new Date().toISOString(),stage,level,message:message.slice(0,1000),details:details.slice(0,16000)};
    setLogState(value=>({scope:analysisScope,entries:[...(value.scope===analysisScope?value.entries:[]).slice(-249),entry]}));
  },[analysisScope]);
  const operating = useRef(false);
  useEffect(()=>{runRequest.current=null;operating.current=false;setBusy(false);setRunActive(false);setRunStage('Ready');progressSeen.current.clear();},[analysisScope]);
  const workspaceRestoreEpoch = useRef(0);
  const [modelInspectionEpoch, inspectModelAgain] = useState(0);
  const discoveredResults = useRef<{scope:string; model:string; available:ModelResultState['available']}>({scope:'',model:'',available:[]});
  const completedRun = useRef<{ scope: string; revisionId: string; jobs: JobResponse[] } | null>(null);
  function jobFromCompletedRun(id: string): JobResponse | undefined {
    const run = completedRun.current, saved = latestRevision.current;
    if (run?.scope !== analysisScope || run.revisionId !== saved?.metadata.revision_id ||
        saved.metadata.model_id !== current.current.binding?.model.model_id) return;
    return run.jobs.find(job => job.job_id === id && job.project_id === project);
  }
  const [watchEpoch, setWatchEpoch] = useState(0);
  const { dialog, open, openAnalysis, openTasks, openResults: showResults, postprocessing, exitResults, setOpen } = useAnalysisDialog(!!session.submissionKey);
  const [requestedKind, setRequestedKind] = useState<'modal' | null>(null);
  const [agentReview, setAgentReview] = useState<{
    revisionId: string; card: import('@/lib/backend/contracts').AnalysisCard;
  } | null>(null);
  const caseResults = useStaticCaseResults(api, project, analysisScope, identityReady ? jobRevision : null, identityReady ? job : null, identityReady ? overview ?? modalOverview : null, identityReady ? manifest : null, postprocessing && identityReady, profile === 'cloud');
  const modalViewer = useModalViewer(api, project, analysisScope, session.jobId, modalOverview, jobRevision, dialog?.view === 'results', caseResults.modalPool);
  const modalMass = useModalMass(api, project, key, session.jobId, modalOverview, source, modalViewer.hide);
  const spectrum = useSpectrum(api, project, key, source, modalOverview, revision, session.spectrumJobId ?? null);
  const modalHistory = useHistory(api, project, key, source, modalOverview, revision);
  const pdelta = usePDelta(api, project, key, source);
  const axial = useAxial(api, project, key, source, plan);
  const materialStatic = useMaterialStatic(api, project, key, source, plan);
  const directHistory = useDirectHistory(api, project, key, source, plan);
  const clearReadFailure=useCallback(()=>setSlice(null),[]);
  const resultData = useStaticResultData(api, project, analysisScope, identityReady ? overview : null, identityReady ? manifest : null, postprocessing && identityReady, caseResults.pool);
  const viewer=useResultViewer(project,key,session.jobId,overview,jobRevision,clearReadFailure,resultData,dialog?.view === 'results');
  const [caseSelection, setCaseSelection] = useState<{ jobId: string; caseId: string } | null>(null);
  useEffect(() => {
    if (caseSelection && overview?.job_id === caseSelection.jobId && overview.summary.case_ids.includes(caseSelection.caseId)) {
      viewer.configure({ caseId: caseSelection.caseId }); setCaseSelection(null);
    }
  }, [caseSelection, overview?.result_id]);
  // A newly selected graph owns the canvas until another result is selected.
  useEffect(()=>{if(viewer.scene){modalViewer.hide();spectrum.hideMap();pdelta.hideDeformation();directHistory.hideMotion();}},[viewer.scene?.resultId,viewer.scene?.settings.mode,viewer.scene?.settings.caseId,viewer.scene?.settings.field]);
  useEffect(()=>{if(modalViewer.geometry){viewer.hide();spectrum.hideMap();pdelta.hideDeformation();directHistory.hideMotion();}},[modalViewer.geometry?.resultId,modalViewer.geometry?.modeId]);
  useEffect(()=>{if(spectrum.map){viewer.hide();modalViewer.hide();pdelta.hideDeformation();directHistory.hideMotion();}},[spectrum.map]);
  useEffect(()=>{if(pdelta.memberScene||pdelta.deformationScene){viewer.hide();modalViewer.hide();spectrum.hideMap();directHistory.hideMotion();}},[pdelta.memberScene?.analysisId,pdelta.deformationScene?.revisionId,pdelta.deformationScene?.caseId]);
  useEffect(()=>{if(directHistory.motionScene){viewer.hide();modalViewer.hide();spectrum.hideMap();pdelta.hideDeformation();}},[directHistory.motionScene?.jobId]);
  const lifetime = useRef(new AbortController());
  const resultRequest = useRef<AbortController|null>(null);
  const resultEpoch = useRef(0);
  const clearSlice=useCallback(()=>{resultEpoch.current++;resultRequest.current?.abort();setSlice(null);viewer.hide();},[viewer.hide]);
  useEffect(()=>{clearSlice();return ()=>{resultRequest.current?.abort();};},[overview?.result_id,api,project,clearSlice]);
  useEffect(() => {
    lifetime.current = new AbortController();
    return () => lifetime.current.abort();
  }, []);
  const sourceRef = useRef(source); sourceRef.current = source;
  const commit = useCallback((patch: Partial<Session>) => {
    lifetime.current.signal.throwIfAborted();
    const next = { ...current.current, waitingSpectrumJobId: patch.jobId !== undefined && patch.jobId !== current.current.jobId ? null : current.current.waitingSpectrumJobId ?? null, spectrumJobId: patch.jobId !== undefined && patch.jobId !== current.current.jobId ? null : current.current.spectrumJobId ?? null, ...patch };
    try { localStorage.setItem(key, JSON.stringify(next)); }
    catch { throw new APIError('LOCAL_ANALYSIS_STORAGE_UNAVAILABLE'); }
    current.current = next; setSession(next);
  }, [key]);
  const report = (failure: unknown) => {
    setError(failure instanceof APIError ? `${analysisErrorFeedback(failure.code)}${failure.traceId ? ` · ${failure.traceId}` : ''}` : failure instanceof Error && /^[A-Z_]+$/.test(failure.message) ? analysisErrorFeedback(failure.message) : unknownSubmissionFeedback);
    setIssues(failure instanceof APIError ? failure.issues : []);
    appendLog('Stopped', failure instanceof APIError ? failure.code : failure instanceof Error && /^[A-Z_]+$/.test(failure.message) ? failure.message : 'Request could not be confirmed. Resolve the saved task before starting another run.',
      failure instanceof APIError ? [failure.traceId ? `Trace: ${failure.traceId}` : '', ...failure.issues.map(issue=>`${issue.code} ${issue.pointer ?? ''} ${issue.message ?? ''}`)].join('\n') : '', 'error');
  };
  async function run(work: (signal: AbortSignal) => Promise<void>) {
    if (operating.current) return;
    operating.current = true; setBusy(true); setError(''); setIssues([]);
    const signal = lifetime.current.signal;
    try { await work(signal); } catch (failure) { if (!signal.aborted) report(failure); }
    finally { operating.current = false; if (!signal.aborted) setBusy(false); }
  }
  useEffect(() => {
    const controller = new AbortController();
    const restoreEpoch = workspaceRestoreEpoch.current;
    resultEpoch.current++; resultRequest.current?.abort();
    const restored = read(key); current.current = restored; setSession(restored);
    setSessionScope(analysisScope);
    setOpen(false); setFreeBudget(null); setRevision(null); setPlan(null); setJob(null); setJobRevision(null); setOverview(null); setModalOverview(null); setModalPage(null); setManifest(null); setSlice(null);
    void (async () => {
      const [saved, reviewed, deployed] = await Promise.all([
        restored.revisionId ? api.revision(project, restored.revisionId, controller.signal) : null,
        restored.planId ? api.json<FrozenPlan>(api.root(project) + `/analysis-plans/${restored.planId}`, { signal: controller.signal }) : null,
        api.capabilities(project, controller.signal),
      ]);
      if (!controller.signal.aborted) {
        setCapabilities(deployed);
        if (restoreEpoch === workspaceRestoreEpoch.current) { setRevision(saved); setPlan(reviewed); setReviewChoice(reviewed && !(restored.submissionKey && restored.jobId) ? 'RESTORED_REVIEW_REQUIRED' : ''); }
      }
    })().catch(failure => { if (!controller.signal.aborted && restoreEpoch === workspaceRestoreEpoch.current) report(failure); });
    return () => controller.abort();
  }, [api, key, project, setOpen, analysisScope]);

  useEffect(() => {
    if (!identityReady || !session.jobId) return;
    const id = session.jobId;
    const resultGeneration = workspaceRestoreEpoch.current;
    const cached = caseResults.metadata(id);
    if (cached) {
      setJob(cached.job); setJobRevision(cached.revision); setManifest(cached.manifest);
      setOverview('summary' in cached.overview ? cached.overview : null);
      setModalOverview('summary' in cached.overview ? null : cached.overview); setModalPage(null); setSignal(null);
      return;
    }
    const controller = new AbortController();
    setOverview(null); setModalOverview(null); setModalPage(null); setManifest(null); setSlice(null); setSignal(null);
    resultEpoch.current++; resultRequest.current?.abort();
    void (async () => {
      const initial = jobFromCompletedRun(id) ?? await api.job(project, id, controller.signal);
      if (initial.project_id !== project || initial.job_id !== id) throw new APIError('API_JOB_BINDING_INVALID');
      if (initial.kind === 'response_spectrum') {
        const selected = await resolveSpectrumSelection(initial, controller.signal);
        if (!controller.signal.aborted) {
          if (selected.kind === 'waiting') {
            commit({ jobId: selected.value.parent.job_id, waitingSpectrumJobId: id, spectrumJobId: null, planId: selected.value.plan.plan.plan_id, submissionKey: null, sequence: 0 });
            setPlan(selected.value.plan);
          } else commit({ jobId: selected.value.parent.job_id, spectrumJobId: id, waitingSpectrumJobId: null, planId: null, submissionKey: null, sequence: 0 });
        }
        return;
      }
      const saved = latestRevision.current;
      const frozen = saved?.metadata.revision_id === initial.revision_id && saved.metadata.model_id === current.current.binding?.model.model_id ? saved : await api.revision(project, initial.revision_id, controller.signal);
      if (frozen.canonical_model.dimension !== dimension) throw new APIError('RESULT_DIMENSION_MISMATCH');
      if (controller.signal.aborted || resultGeneration !== workspaceRestoreEpoch.current) return;
      setJob(initial); setJobRevision(frozen);
      const terminal = ['succeeded', 'failed', 'cancelled'].includes(initial.state) ? initial : await watchJob(api, project, id, {
        pollOnly: profile === 'cloud',
        after: current.current.sequence, signal: controller.signal,
        onEvent: event => { if (!controller.signal.aborted && resultGeneration === workspaceRestoreEpoch.current) setSignal({ state: event.state, phase: event.phase ?? null }); },
        onSequence: sequence => { if (!controller.signal.aborted && resultGeneration === workspaceRestoreEpoch.current) commit({ sequence }); },
        onStatus: value => { if (!controller.signal.aborted && resultGeneration === workspaceRestoreEpoch.current) setJob(value); },
      });
      if (terminal.state === 'succeeded') {
        const discovered = discoveredResults.current;
        const known = discovered.scope === analysisScope && discovered.model === frozen.metadata.model_id ? discovered.available.find(value => value.job.job_id === id)?.descriptor : undefined;
        const loaded = await loadAnalysisResult(api, project, terminal, frozen, controller.signal, known);
        if (!controller.signal.aborted && resultGeneration === workspaceRestoreEpoch.current) {
          setOverview(loaded.kind === 'linear_static' ? loaded.overview : null);
          setModalOverview(loaded.kind === 'modal' ? loaded.overview : null);
          setManifest(loaded.manifest);
        }
      }
    })().catch(failure => { if (!controller.signal.aborted) report(failure); });
    return () => controller.abort();
  }, [api, project, session.jobId, dimension, commit, watchEpoch, analysisScope, identityReady]);

  function verifyInput(text:string,scope:string,signal:AbortSignal) {
    signal.throwIfAborted();
    if(logScope.current!==scope)throw new APIError('ANALYSIS_IDENTITY_CHANGED');
    if(sourceRef.current!==text)throw new APIError('SAVE_CURRENT_EDITS_FIRST');
  }
  async function inputBinding(signal:AbortSignal,text:string,scope:string) {
    let binding=current.current.binding;
    if(!binding){await pace(true,signal);verifyInput(text,scope,signal);binding=await api.createModel(project,dimension,signal);verifyInput(text,scope,signal);commit({binding});appendLog('Save','Server model created.',`Model: ${binding.model.model_id}`);}
    return binding;
  }
  async function acceptSnapshot(value:import('@/lib/backend/contracts').SavedSnapshot,binding:CreatedModel,text:string,scope:string,signal:AbortSignal) {
    await checkSavedSnapshot(value,binding,project,dimension,text,sourceProfile);verifyInput(text,scope,signal);
    commit({binding:value.binding,draft:null,revisionId:value.revision.metadata.revision_id,planId:null,submissionKey:null});
    latestRevision.current=value.revision;setPlan(null);setRevision(value.revision);setMeshReview(null);
    appendLog('Save',value.reused?'Existing snapshot reused.':'Snapshot committed by the server.',`Revision: ${value.revision.metadata.revision_id}\nBranch: ${value.binding.branch.branch_id}\nVersion: ${value.binding.branch.version}`);
    appendLog('Save','Saved input hash verified from the acknowledgement.',`Input hash: ${value.revision.metadata.source_hash}\nNo additional read-back request.`);
  }
  async function saveInput(signal:AbortSignal):Promise<RevisionDetail> {
    const text=sourceRef.current,scope=analysisScope;verifyInput(text,scope,signal);
    const saved=latestRevision.current;
    if(saved&&saved.source_document===text&&saved.metadata.revision_id===current.current.revisionId&&saved.metadata.model_id===current.current.binding?.model.model_id&&!current.current.draft){
      appendLog('Save','Current input is already saved on the server.',`Revision: ${saved.metadata.revision_id}`);return saved;
    }
    setRunStage('Saving model');appendLog('Save','Saving the current model input in one snapshot request.');
    const binding=await inputBinding(signal,text,scope);
    await pace(true,signal);verifyInput(text,scope,signal);
    const result=await api.saveSnapshot(project,binding,text,sourceProfile,signal);
    verifyInput(text,scope,signal);await acceptSnapshot(result,binding,text,scope,signal);
    return result.revision;
  }
  async function prepareRunInput(ids:string[],engine:string,prescribed:PrescribedDisplacement[],signal:AbortSignal,modal?:ModalInput) {
    const text=sourceRef.current,scope=analysisScope;verifyInput(text,scope,signal);
    const binding=await inputBinding(signal,text,scope);
    setRunStage('Saving and checking model');appendLog('Prepare','Sending the current model and selected cases together.','The server saves/reuses the snapshot, handles any mesh, and reviews all selected cases. No task is submitted by preparation.');
    const started=performance.now();await pace(true,signal);verifyInput(text,scope,signal);
    const result=await api.prepareAnalysis(project,binding,text,sourceProfile,ids,engine,prescribed,signal,modal);
    verifyInput(text,scope,signal);await acceptSnapshot(result.snapshot,binding,text,scope,signal);
    appendLog('Timing','Server preparation finished.',`Client elapsed (including any request-window wait): ${(performance.now()-started).toFixed(0)} ms\n${Object.entries(result.timings_ms??{}).map(([stage,ms])=>`${stage}: ${Number(ms).toFixed(0)} ms`).join('\n')}`);
    if(result.error_code)throw new APIError(result.error_code,422,result.trace_id??undefined,(result.issues??[]).slice(0,32).map(issue=>({...issue,pointer:issue.pointer??''})));
    const plans=result.plans??[],selectedIds=[...ids,...(modal?[modal.case_id]:[])];
    if(plans.length!==selectedIds.length||plans.some((p,i)=>p.plan.revision_id!==result.snapshot.revision.metadata.revision_id||p.plan.revision_hash!==result.snapshot.revision.metadata.content_hash||p.plan.request.kind!==(i<ids.length?'linear_static':'modal')||p.plan.request.case_ids.length!==1||p.plan.request.case_ids[0]!==selectedIds[i]))throw new APIError('PLAN_INPUT_BINDING_INVALID');
    if(result.mesh)appendLog('Mesh','Generated mesh validated and frozen.',`${result.mesh.nodes} nodes · ${result.mesh.elements} elements\nHash: ${result.mesh.mesh_hash}`);
    plans.forEach(logPlan);setPlan(plans[plans.length-1]);
    return {revision:result.snapshot.revision,plans};
  }
  const save = () => {
    if(operating.current||runRequest.current||batch.active){toast.info('An operation is already in progress.');return;}
    const scope=analysisScope;
    return run(async signal=>{
      toast.loading('Saving model to server...', {id:saveToastId.current,description:'Your local changes are kept. Requests may wait for the free request window.'});
      try{
        modelLock.assertEditable();const saved=await saveInput(signal);
        if(logScope.current===scope)toast.success('Model saved to server',{id:saveToastId.current,description:`Revision ${saved.metadata.revision_id}`,duration:6000});
      }catch(failure){
        if(logScope.current===scope)toast.error('Model was not saved',{id:saveToastId.current,description:failure instanceof APIError?`${analysisErrorFeedback(failure.code)}${failure.traceId?` - ${failure.traceId}`:''}`:'Unable to confirm saving. Your local changes are kept.',duration:10000});
        throw failure;
      }
    });
  };
  const previewMesh=(settings:MeshSettings)=>run(async signal=>{
    if(current.current.submissionKey&&!current.current.jobId)throw new APIError('RESOLVE_PENDING_SUBMISSION_FIRST');
    setMeshReview(null);setPlan(null);commit({planId:null,submissionKey:null});
    if(!revision||revision.source_document!==sourceRef.current)throw new APIError('SAVE_CURRENT_EDITS_FIRST');
    const text=sourceRef.current,id=revision.metadata.revision_id;
    const deployed=await api.json<MeshCapabilities>(api.root(project)+`/revisions/${id}/mesh-capabilities`,{signal});
    if(!deployed.profiles?.some(p=>p.generator_version===settings.generator_version&&p.dimensions?.includes(dimension)))throw new APIError('MESH_PROFILE_UNAVAILABLE');
    const preview=await api.post<MeshBuildResult>(api.root(project)+`/revisions/${id}/mesh-validation`,settings,{signal});
    if(sourceRef.current!==text)throw new APIError('MESH_SOURCE_CHANGED');
    setMeshReview({scope:key,source:text,revision:id,settings,preview,published:null});
  });
  const approveMesh=()=>run(async signal=>{
    if(current.current.submissionKey&&!current.current.jobId)throw new APIError('RESOLVE_PENDING_SUBMISSION_FIRST');
    if(!meshReview||!meshPreview?.mesh||!revision||meshReview.source!==sourceRef.current)throw new APIError('PREVIEW_CURRENT_MESH_FIRST');
    const reviewed=meshReview;
    const published=await api.post<PublishedMesh>(api.root(project)+`/revisions/${reviewed.revision}/meshes`,reviewed.settings,{signal});
    if(sourceRef.current!==reviewed.source||published.mesh_hash!==reviewed.preview.mesh?.mesh_hash)throw new APIError('MESH_SOURCE_CHANGED');
    setPlan(null);commit({planId:null,submissionKey:null});setMeshReview({...reviewed,published});
  });
  const review = (caseId: string, engine = '', prescribed: PrescribedDisplacement[] = [], forceSpatial = false, extraCases: string[] = []) => run(async signal => {
    if (batch.active || !batch.replaceable) throw new APIError('BATCH_RESOLVE_CURRENT_TASK_FIRST');
    if (!revision || revision.source_document !== sourceRef.current) throw new APIError('SAVE_CURRENT_EDITS_FIRST');
    if (current.current.submissionKey && !current.current.jobId) throw new APIError('RESOLVE_PENDING_SUBMISSION_FIRST');
    if (selfWeightGravityIssue((revision.canonical_model.load_patterns ?? []).map(pattern => ({ name: pattern.id, selfWeight: pattern.self_weight_multiplier })), revision.canonical_model.gravity)) throw new APIError('GRAVITY_REQUIRED');
    commit({ planId: null }); setPlan(null);
    const deployed = await api.capabilities(project, signal);
    if (!signal.aborted) setCapabilities(deployed);
    const meshSettings=revision.canonical_model.metadata?.mesh_settings;
    const hasOpenings=revision.canonical_model.elements.some(e=>e.kind==='surface'&&e.openings?.length);
    if((meshSettings||hasOpenings)&&!publishedMesh)throw new APIError('APPROVE_CURRENT_MESH_FIRST');
    const mesh=meshPreview?.mesh;
    const request = buildStaticPlan(mesh?.generation?.generated_model??revision.canonical_model, deployed, caseId, engine, prescribed, forceSpatial, extraCases);
    if(publishedMesh&&mesh)request.settings={...request.settings,mesh:{artifact_id:publishedMesh.artifact.artifact_id,mesh_hash:publishedMesh.mesh_hash},compiler:{...mesh.compiler_settings,prescribed_displacements:prescribed}};
    if (forceSpatial && request.settings?.compiler?.constraint_policy !== 'spatial_rigid_3d') throw new APIError('PDELTA_SPATIAL_MESH_SCOPE_REQUIRED');
    const value = await api.plan(project, revision.metadata.revision_id, request, signal);
    commit({ planId: value.plan.plan_id, submissionKey: null }); setPlan(value); setReviewChoice(staticPlanChoice(caseId, engine, prescribed));
  });
  const submit = (caseId: string, engine = '', prescribed: PrescribedDisplacement[] = []) => run(async signal => {
    if (batch.active || !batch.replaceable) throw new APIError('BATCH_RESOLVE_CURRENT_TASK_FIRST');
    if (plan?.plan.request.kind !== 'linear_static') throw new APIError('REVIEW_CURRENT_REVISION_FIRST');
    if (!plan || !revision || plan.plan.revision_id !== revision.metadata.revision_id || (!current.current.submissionKey && (revision.source_document !== sourceRef.current || (reviewChoice && reviewChoice !== staticPlanChoice(caseId, engine, prescribed)) || !plan.plan.request.case_ids.includes(caseId)))) throw new APIError('REVIEW_CURRENT_REVISION_FIRST');
    const submissionKey = current.current.submissionKey ?? crypto.randomUUID();
    commit({ submissionKey, jobId: null, sequence: 0 }); // Persist before the potentially ambiguous POST.
    const submitted = await api.submit(project, plan, submissionKey, signal);
    commit({ jobId: submitted.job_id }); setJob(submitted);
  });
  const reviewModal = (input: ModalInput, engine = '') => run(async signal => {
    if (batch.active || !batch.replaceable) throw new APIError('BATCH_RESOLVE_CURRENT_TASK_FIRST');
    if (!revision || revision.source_document !== sourceRef.current) throw new APIError('SAVE_CURRENT_EDITS_FIRST');
    if (current.current.submissionKey && !current.current.jobId) throw new APIError('RESOLVE_PENDING_SUBMISSION_FIRST');
    commit({ planId: null }); setPlan(null);
    const deployed = await api.capabilities(project, signal);
    if (!signal.aborted) setCapabilities(deployed);
    const hasOpenings = revision.canonical_model.elements.some(e => e.kind === 'surface' && e.openings?.length);
    if ((revision.canonical_model.metadata?.mesh_settings || hasOpenings) && !publishedMesh) throw new APIError('APPROVE_CURRENT_MESH_FIRST');
    const mesh = meshPreview?.mesh;
    const request = buildModalPlan(mesh?.generation?.generated_model ?? revision.canonical_model, deployed, input, engine, profile === 'cloud');
    if (publishedMesh && mesh) request.settings = { ...request.settings, mesh: { artifact_id: publishedMesh.artifact.artifact_id, mesh_hash: publishedMesh.mesh_hash }, compiler: mesh.compiler_settings };
    const value = await api.plan(project, revision.metadata.revision_id, request, signal);
    commit({ planId: value.plan.plan_id, submissionKey: null }); setPlan(value); setReviewChoice(modalChoice(input, engine));
  });
  const submitModal = (input: ModalInput, engine = '') => run(async signal => {
    if (batch.active || !batch.replaceable) throw new APIError('BATCH_RESOLVE_CURRENT_TASK_FIRST');
    if (!plan || plan.plan.request.kind !== 'modal' || !revision || plan.plan.revision_id !== revision.metadata.revision_id || (!current.current.submissionKey && (revision.source_document !== sourceRef.current || !reviewChoice || reviewChoice !== modalChoice(input, engine)))) throw new APIError('REVIEW_CURRENT_REVISION_FIRST');
    const submissionKey = current.current.submissionKey ?? crypto.randomUUID();
    commit({ submissionKey, jobId: null, sequence: 0 });
    const submitted = await api.submit(project, plan, submissionKey, signal);
    commit({ jobId: submitted.job_id }); setJob(submitted);
  });
  const loadHistory = (more = false) => run(async signal => {
    const page = await api.jobs(project, more ? history?.next_cursor ?? undefined : undefined, signal);
    if (signal.aborted) return;
    setHistory(more && history ? { ...page, items: [...history.items, ...page.items].slice(0, 200) } : page);
  });
  async function resolveSpectrumSelection(value: JobResponse, signal: AbortSignal) {
    try { return { kind: 'ready' as const, value: await resolveSpectrumHistory(api, project, value, dimension, signal) }; }
    catch (failure) {
      if (!(failure instanceof APIError) || failure.code !== 'SPECTRUM_DEPENDENCY_WAITING') throw failure;
      return { kind: 'waiting' as const, value: await resolveWaitingHistory(api, project, value, dimension, signal) };
    }
  }
  const showResultsDialog = (revisionId = jobRevision?.metadata.revision_id ?? revision?.metadata.revision_id) => {
    if (revisionId && !modelLock.checking && !modelLock.busy && !modelLock.error) {
      const run = completedRun.current;
      const recent = run?.scope === analysisScope && run.revisionId === revisionId ? run.jobs : [];
      const jobs = new Map([...modelLock.jobs, ...recent]
        .filter(job => job.revision_id === revisionId).map(job => [job.job_id, job]));
      if (jobs.size) caseResults.seedJobs(revisionId, [...jobs.values()]);
    }
    showResults();
  };
  const selectJob = (id: string, showResults = false) => run(async signal => {
    if (current.current.submissionKey && !current.current.jobId) throw new APIError('RESOLVE_PENDING_SUBMISSION_FIRST');
    const cached = caseResults.metadata(id);
    if (cached) {
      viewer.hide(); modalViewer.hide(); setSlice(null); setModalPage(null);
      commit({ jobId: id, spectrumJobId: null, waitingSpectrumJobId: null, sequence: 0, planId: null, submissionKey: null });
      setPlan(null); setJob(cached.job); setJobRevision(cached.revision); setManifest(cached.manifest);
      setOverview('summary' in cached.overview ? cached.overview : null);
      setModalOverview('summary' in cached.overview ? null : cached.overview);
      if (showResults) showResultsDialog(cached.revision.metadata.revision_id); return;
    }
    viewer.hide();modalViewer.hide();setSlice(null);setOverview(null);setModalOverview(null);setModalPage(null);
    const value = jobFromCompletedRun(id) ?? await api.job(project, id, signal);
    const batchEntry = showResults ? batch.batch?.entries.find(entry => entry.jobId === id) : undefined;
    if (batchEntry && batch.batch) validateBatchJob(value, batch.batch, batchEntry, project);
    if (value.kind === 'direct_history') { await directHistory.refresh(id); return; }
    if (value.kind === 'material_static') { await materialStatic.refresh(id); return; }
    if (value.kind === 'unilateral_axial') { await axial.refresh(id); return; }
    if (value.kind === 'p_delta') {
      await pdelta.refresh(id);
      if (showResults && value.state === 'succeeded') showResultsDialog();
      return;
    }
    if (value.kind === 'modal_history') throw new APIError('USE_MODAL_HISTORY_RESULTS_CONTROLS');
    if (value.kind === 'response_spectrum') {
      const selected = await resolveSpectrumSelection(value, signal);
      signal.throwIfAborted();
      if (activeIdentity.current !== key) throw new APIError('ANALYSIS_IDENTITY_CHANGED');
      const resolved = selected.value;
      commit({ jobId: resolved.parent.job_id, spectrumJobId: selected.kind === 'ready' ? id : null, waitingSpectrumJobId: selected.kind === 'waiting' ? id : null, sequence: 0, planId: selected.kind === 'waiting' ? selected.value.plan.plan.plan_id : null, submissionKey: null });
      setPlan(selected.kind === 'waiting' ? selected.value.plan : null); setJob(resolved.parent); setWatchEpoch(epoch => epoch + 1);
      return;
    }
    const saved = latestRevision.current;
    const frozen = saved?.metadata.revision_id === value.revision_id ? saved : await api.revision(project, value.revision_id, signal);
    if (frozen.canonical_model.dimension !== dimension) throw new APIError('RESULT_DIMENSION_MISMATCH');
    if (activeIdentity.current !== key) throw new APIError('ANALYSIS_IDENTITY_CHANGED');
    commit({ jobId: id, spectrumJobId: null, waitingSpectrumJobId: null, sequence: 0, planId: null, submissionKey: null }); setPlan(null); setJob(value); setJobRevision(frozen); setWatchEpoch(epoch => epoch + 1);
    if (showResults) showResultsDialog(frozen.metadata.revision_id);
  });
  const refreshFreeBudget = () => run(async signal => {
    const value = await api.json<NonNullable<typeof freeBudget>>(api.root(project) + '/analysis-jobs/free-budget', { signal });
    if (!signal.aborted) setFreeBudget(value);
  });
  const redeliver = () => run(async signal => {
    if (!current.current.jobId) return;
    const value = await api.post<JobResponse>(api.root(project) + `/analysis-jobs/${current.current.jobId}/delivery`, {}, { signal });
    if (!signal.aborted) { setJob(value); setWatchEpoch(epoch => epoch + 1); }
  });
  const cancel = () => run(async signal => { if (current.current.jobId) { const value = await api.cancel(project, current.current.jobId, signal); if (!signal.aborted) setJob(value); } });
  const query = (filter: ResultQuery, more = false) => run(async signal => {
    if (!overview) return;
    setSlice(null);
    viewer.hide();
    resultRequest.current?.abort();
    const controller=new AbortController(),epoch=++resultEpoch.current;
    resultRequest.current=controller;
    const abort=()=>controller.abort(signal.reason);
    signal.addEventListener('abort',abort,{once:true});
    if(signal.aborted)abort();
    try{
      const value = await resultData.query({ ...filter, cursor: more ? slice?.next_cursor ?? null : null }, controller.signal, () => {});
      if (value.result_id !== overview.result_id || value.provenance.plan_hash !== overview.provenance.plan_hash) throw new APIError('RESULT_BINDING_INVALID');
      if (!controller.signal.aborted&&epoch===resultEpoch.current) setSlice(value);
    }catch(error){if(!controller.signal.aborted)throw error;}
    finally{signal.removeEventListener('abort',abort);if(resultRequest.current===controller)resultRequest.current=null;}
  });
  const queryModalShape = (modeId: string, more = false) => run(async signal => {
    modalViewer.hide();
    if (!modalOverview) return;
    const offset = more && modalPage?.mode_id === modeId ? modalPage.next_offset : 0;
    setModalPage(null); viewer.hide();
    if (offset === null) return;
    resultRequest.current?.abort();
    const controller = new AbortController(), epoch = ++resultEpoch.current;
    resultRequest.current = controller;
    const abort = () => controller.abort(signal.reason);
    signal.addEventListener('abort', abort, { once: true });
    if (signal.aborted) abort();
    try {
      const geometry = caseResults.modalPool.get(modalOverview, modeId);
      const rows = geometry?.nodes.flatMap(node => node.rows).sort((a, b) => a.index - b.index);
      const value = rows ? { result_id: modalOverview.result_id, mode_id: modeId, provenance: modalOverview.provenance,
        shape_is_physical_displacement: false as const, rows: rows.slice(offset, offset + 200), next_offset: offset + 200 < rows.length ? offset + 200 : null }
        : await api.modalShapes(project, modalOverview.result_id, { mode_id: modeId, offset, limit: 200 }, controller.signal);
      if (value.result_id !== modalOverview.result_id || value.mode_id !== modeId || value.shape_is_physical_displacement !== false || value.provenance.plan_hash !== modalOverview.provenance.plan_hash || value.provenance.revision_hash !== modalOverview.provenance.revision_hash) throw new APIError('RESULT_BINDING_INVALID');
      if (!controller.signal.aborted && epoch === resultEpoch.current) setModalPage(value);
    } catch (error) { if (!controller.signal.aborted) throw error; }
    finally { signal.removeEventListener('abort', abort); if (resultRequest.current === controller) resultRequest.current = null; }
  });
  function reviewSpatialCases(caseIds: string[]) {
    if (!caseIds.length) return;
    return review(caseIds[0], '', [], true, caseIds.slice(1));
  }
  async function prepareRunMesh(frozen:RevisionDetail,signal:AbortSignal,automatic:boolean) {
      let mesh=meshPreview?.mesh, published=publishedMesh;
      const meshSettings=frozen.canonical_model.metadata?.mesh_settings as MeshSettings | undefined;
      if(automatic && !published && (meshSettings || frozen.canonical_model.elements.some(e=>e.kind==='surface'&&e.openings?.length))) {
        if(!meshSettings)throw new APIError('MESH_SETTINGS_REQUIRED');
        appendLog('Mesh','Validating the saved mesh definition.');
        await pace(false,signal);
        const deployedMesh=await api.json<MeshCapabilities>(api.root(project)+`/revisions/${frozen.metadata.revision_id}/mesh-capabilities`,{signal});
        if(!deployedMesh.profiles?.some(p=>p.generator_version===meshSettings.generator_version&&p.dimensions?.includes(dimension)))throw new APIError('MESH_PROFILE_UNAVAILABLE');
        await pace(true,signal);
        const preview=await api.post<MeshBuildResult>(api.root(project)+`/revisions/${frozen.metadata.revision_id}/mesh-validation`,meshSettings,{signal});
        if(!preview.quality.passed || !preview.mesh)throw new APIError('MESH_VALIDATION_FAILED',422,undefined,(preview.quality.issues ?? []).map(issue=>({...issue,pointer:issue.pointer??''})));
        if(sourceRef.current!==frozen.source_document)throw new APIError('MESH_SOURCE_CHANGED');
        await pace(true,signal);
        published=await api.post<PublishedMesh>(api.root(project)+`/revisions/${frozen.metadata.revision_id}/meshes`,meshSettings,{signal});
        if(published.mesh_hash!==preview.mesh.mesh_hash)throw new APIError('MESH_SOURCE_CHANGED');
        mesh=preview.mesh;setMeshReview({scope:key,source:frozen.source_document,revision:frozen.metadata.revision_id,settings:meshSettings,preview,published});
        appendLog('Mesh','Generated mesh validated and frozen.',`${mesh.nodes.length} nodes · ${mesh.elements.length} elements\nHash: ${published.mesh_hash}`);
      } else if((meshSettings||frozen.canonical_model.elements.some(e=>e.kind==='surface'&&e.openings?.length))&&!published) throw new APIError('APPROVE_CURRENT_MESH_FIRST');
    return {mesh,published};
  }
  const batch = useStaticBatch({
    api, project, scope: `${key}:${profile}:${tenantId}:${apiOrigin}`, cloud: profile === 'cloud', revision, source,
    onFailure: report,
    beforeRequest: pace,
    onProgress: (id,state,phase,error)=>{
      const key=`progress:${id}`, stamp=`${state}:${phase??''}:${error??''}`;
      if(progressSeen.current.get(key)===stamp)return;
      progressSeen.current.set(key,stamp);appendLog('Task',`${state}${phase?` - ${phase}`:''}`,`Job: ${id}${error?`\n${error}`:''}`,state==='failed'?'error':'info');
    },
    onCompleted: (value, jobs) => {
      const replies = jobs.map(analysisJobResponse);
      completedRun.current = { scope: analysisScope, revisionId: value.revisionId, jobs: replies };
    },
    onPollTiming: ({ scheduleDelayMs, clientWaitMs, requestMs, wasHidden }) => {
      appendLog('Status poll', 'Read run status.',
        `Schedule delay: ${Math.round(scheduleDelayMs)} ms · Request budget wait: ${Math.round(clientWaitMs)} ms · HTTP: ${Math.round(requestMs)} ms · Hidden while waiting: ${wasHidden ? 'yes' : 'no'}`);
    },
    onUpdate: value => {
      for(const entry of value.entries){
        const stamp=`${entry.state}:${entry.jobId ?? ''}`;
        if(progressSeen.current.get(entry.key)===stamp)continue;
        progressSeen.current.set(entry.key,stamp);
        if(entry.attempted) setRunStage(value.status==='completed'?'Completed':'Following task progress');
        appendLog('Task',`${entry.caseId}: ${entry.state}`,`Plan: ${entry.planId}${entry.jobId ? `\nJob: ${entry.jobId}` : ''}`,['failed','cancelled','rejected','uncertain'].includes(entry.state)?'warning':'info');
      }
      if(value.error)appendLog('Stopped',value.error,'An existing task may still be running. Resume the saved run to reconcile it; no new request key is created.','warning');
    },
    assertAvailable: () => {
      if (operating.current) throw new APIError('BATCH_OTHER_OPERATION_ACTIVE');
      if (current.current.submissionKey && !current.current.jobId || current.current.jobId && (!job || !['succeeded', 'failed', 'cancelled'].includes(job.state))) throw new APIError('BATCH_SINGLE_TASK_ACTIVE');
    },
    reviewPlans: async (ids, engine, prescribed, signal, prepared) => {
      const frozen = prepared ?? revision;
      if (!frozen || frozen.source_document !== sourceRef.current) throw new APIError('SAVE_CURRENT_EDITS_FIRST');
      if (selfWeightGravityIssue((frozen.canonical_model.load_patterns ?? []).map(p => ({ name: p.id, selfWeight: p.self_weight_multiplier })), frozen.canonical_model.gravity)) throw new APIError('GRAVITY_REQUIRED');
      commit({ planId: null }); setPlan(null); setReviewChoice(''); setError(''); setIssues([]);
      await pace(false,signal);
      const deployed = await api.capabilities(project, signal);
      signal.throwIfAborted(); setCapabilities(deployed);
      const {mesh,published}=await prepareRunMesh(frozen,signal,!!prepared);
      setRunStage('Reviewing analysis plans');
      const plans:FrozenPlan[]=[];
      for (const caseId of ids) {
        signal.throwIfAborted();
        if (frozen.source_document !== sourceRef.current) throw new APIError('SAVE_CURRENT_EDITS_FIRST');
        const request = buildStaticPlan(mesh?.generation?.generated_model ?? frozen.canonical_model, deployed, caseId, engine, prescribed);
        if (published && mesh) request.settings = { ...request.settings, mesh: { artifact_id: published.artifact.artifact_id, mesh_hash: published.mesh_hash }, compiler: { ...mesh.compiler_settings, prescribed_displacements: prescribed } };
        appendLog('Plan',`Reviewing ${caseId} against the deployed solver.`);
        await pace(true,signal);
        const value=await api.plan(project,frozen.metadata.revision_id,request,signal);
        if(sourceRef.current!==frozen.source_document)throw new APIError('SAVE_CURRENT_EDITS_FIRST');
        if(value.plan.revision_id!==frozen.metadata.revision_id || value.plan.revision_hash!==frozen.metadata.content_hash)throw new APIError('PLAN_INPUT_BINDING_INVALID');
        plans.push(value);logPlan(value);
        if(prepared){setPlan(value);setReviewChoice(staticPlanChoice(caseId,engine,prescribed));}
      }
      return plans;
    },
  });
  function logPlan(value:FrozenPlan) {
    const p=value.plan;
    appendLog('Plan','Analysis plan accepted by the server.',`Cases: ${p.request.case_ids.join(', ')}\nEngine: ${p.solver.engine} ${p.solver.engine_version}\nEffective limits: ${p.execution?.budgets.wall_time_seconds}s · ${p.execution?.budgets.memory_mib} MiB · ${p.execution?.budgets.max_dofs} DOFs\nOutputs: ${p.request.output_fields.join(', ')}\nParameters: ${JSON.stringify(p.execution?.settings??{})}\nPlan: ${p.plan_id}\nHash: ${p.plan_hash}\nExpires: ${value.expires_at}`);
  }
  async function runNonlinearCase(settings: Required<PDeltaSettings>, signal: AbortSignal, assertScope: () => void) {
    const caseId = settings.case_ids[0];
    const frozen = await saveInput(signal);
    assertScope();
    const deployed = await api.capabilities(project, signal);
    assertScope();
    setCapabilities(deployed);
    const { mesh, published } = await prepareRunMesh(frozen, signal, true);
    assertScope();
    const request = buildStaticPlan(mesh?.generation?.generated_model ?? frozen.canonical_model, deployed, caseId, '', [], true);
    if (published && mesh) {
      if (mesh.compiler_settings.constraint_policy !== 'spatial_rigid_3d') {
        throw new APIError('PDELTA_SPATIAL_MESH_SCOPE_REQUIRED');
      }
      request.settings = { ...request.settings, mesh: { artifact_id: published.artifact.artifact_id, mesh_hash: published.mesh_hash },
        compiler: mesh.compiler_settings };
    }
    setRunStage('Reviewing nonlinear case');
    await pace(true, signal);
    const reviewed = await api.plan(project, frozen.metadata.revision_id, request, signal);
    assertScope();
    const plan = reviewed.plan;
    if (plan.revision_id !== frozen.metadata.revision_id || plan.revision_hash !== frozen.metadata.content_hash ||
        plan.request.kind !== 'linear_static' || plan.request.case_ids.length !== 1 || plan.request.case_ids[0] !== caseId || !plan.execution) {
      throw new APIError('PLAN_INPUT_BINDING_INVALID');
    }
    logPlan(reviewed);
    const {wall_time_seconds, memory_mib} = plan.execution.budgets;
    if (typeof wall_time_seconds !== 'number' || typeof memory_mib !== 'number') {
      throw new APIError('PLAN_INPUT_BINDING_INVALID');
    }
    const body = {
      settings,
      wall_time_seconds: Math.min(30, wall_time_seconds),
      memory_mib: Math.min(profile === 'cloud' ? 512 : 256, memory_mib),
    };
    await pace(true, signal);
    const review = await api.reviewPDelta(project, plan.plan_id, body, signal);
    assertScope();
    if (review.issues?.some(issue => issue.severity === 'error') || !review.task || !review.review_hash) {
      throw new APIError('PDELTA_REVIEW_CONFLICT', 422, undefined,
        (review.issues ?? []).map(issue => ({ ...issue, pointer: issue.pointer ?? '' })));
    }
    const task = review.task;
    if (task.source_plan_id !== plan.plan_id || task.source_plan_hash !== plan.plan_hash ||
        task.revision_id !== plan.revision_id || task.compiled_hash !== plan.execution.compiled_hash ||
        canonical(task.settings) !== canonical(settings) || task.wall_time_seconds !== body.wall_time_seconds ||
        task.memory_mib !== body.memory_mib) {
      throw new APIError('PDELTA_REVIEW_BINDING_INVALID');
    }
    setRunStage('Submitting nonlinear case');
    await pace(true, signal);
    const initial = await pdelta.start({task, expected_review_hash: review.review_hash}, signal);
    assertScope();
    const id = initial.job.job_id;
    setRunStage('Following nonlinear task');
    appendLog('Task', `${caseId}: ${initial.job.state}`, `Job: ${id}`);
    const terminal = ['succeeded', 'failed', 'cancelled'].includes(initial.job.state) ? initial.job
      : await watchJob(api, project, id, {
          pollOnly: profile === 'cloud', after: 0, signal,
          onEvent: event => appendLog('Task', `${caseId}: ${event.state}`, event.phase ?? ''),
          onSequence: () => {},
          onStatus: value => setRunStage(`Nonlinear case · ${value.phase ?? value.state}`),
        });
    assertScope();
    await pdelta.refresh(id);
    assertScope();
    setRunStage(terminal.state === 'succeeded' ? 'Completed' : 'Stopped');
    appendLog('Task', `${caseId}: ${terminal.state}`, terminal.error_code ?? '');
  }

  async function runAnalysis(options:{ids:string[];engine:string;prescribed:PrescribedDisplacement[];checks:{message:string;severity?:'error'|'warning'}[];modal?:ModalInput;pdelta?:Required<PDeltaSettings>}) {
    if(runRequest.current || operating.current || batch.active)return;
    const scope=analysisScope, text=sourceRef.current;
    const assertScope=()=>{lifetime.current.signal.throwIfAborted();if(logScope.current!==scope)throw new APIError('ANALYSIS_IDENTITY_CHANGED');if(sourceRef.current!==text)throw new APIError('SAVE_CURRENT_EDITS_FIRST');};
    const token={};runRequest.current=token;
    try {
      modelLock.assertEditable();batch.assertFinished();
      if (pdelta.hasUncertainSubmission) throw new APIError('PDELTA_PENDING_REQUIRES_RECOVERY');
      if(options.modal&&profile==='cloud'&&freeModalIssue(options.modal))throw new APIError('CLOUD_MODAL_LIMIT');
      if(current.current.submissionKey&&!current.current.jobId || current.current.jobId&&(!job||!['succeeded','failed','cancelled'].includes(job.state)))throw new APIError('RESOLVE_PENDING_SUBMISSION_FIRST');
      setRunActive(true);setRunStage('Checking model');setError('');setIssues([]);progressSeen.current.clear();
      appendLog('Run','Run Analysis requested.',`Selected cases: ${[...options.ids,...(options.modal?[options.modal.case_id]:[]), ...(options.pdelta?.case_ids ?? [])].join(', ')}`);
      for(const issue of options.checks)appendLog('Model check',issue.message,'',issue.severity??'warning');
      if(options.checks.some(issue=>issue.severity==='error'))throw new APIError('MODEL_CHECK_FAILED');
      commit({jobId:null,planId:null,submissionKey:null,sequence:0});setJob(null);setJobRevision(null);setOverview(null);setModalOverview(null);setManifest(null);setPlan(null);clearSlice();
      appendLog('Model check','Local checks passed. Solver support is checked in the plan; stability is evaluated during the solve.');
      if (options.pdelta) {
        if (dimension !== 3 || options.ids.length || options.modal || options.pdelta.case_ids.length !== 1) {
          throw new APIError('BATCH_CASE_SELECTION_INVALID');
        }
        if (profile === 'cloud' && (!freeBudget?.pdelta || freePDeltaIssue(options.pdelta))) {
          throw new APIError('CLOUD_PLAN_UNSUPPORTED');
        }
        await runNonlinearCase(options.pdelta, lifetime.current.signal, assertScope);
        return;
      }
      if(options.ids.length+(options.modal?1:0)<1||options.ids.length+(options.modal?1:0)>5||new Set([...options.ids,...(options.modal?[options.modal.case_id]:[])]).size!==options.ids.length+(options.modal?1:0))throw new APIError('BATCH_CASE_SELECTION_INVALID');
      const ids = [...options.ids, ...(options.modal ? [options.modal.case_id] : [])];
      const choice = staticBatchChoice(ids, options.engine, options.prescribed, options.modal);
      const result=await batch.execute(ids,options.engine,options.prescribed,async signal=>{
        assertScope();
        return prepareRunInput(options.ids,options.engine,options.prescribed,signal,options.modal);
      },choice);
      assertScope();
      if(result?.status==='completed'){
        setRunStage('Completed');appendLog('Complete','All selected analyses completed. The model is locked.');
        const completed=result.entries.filter(e=>e.state==='succeeded'&&e.jobId),last=completed[completed.length-1];
        if(last?.jobId)await selectJob(last.jobId);
      }else{setRunStage('Stopped');appendLog('Stopped','Analysis paused. Inspect the log and saved run before continuing.','','warning');}
    } catch(failure){if(logScope.current===scope){setRunStage('Stopped');report(failure);}}
    finally{if(runRequest.current===token)runRequest.current=null;if(logScope.current===scope){setRunActive(false);}}
  }
  useEffect(()=>{
    if(!job)return;
    appendLog('Task',`${signal?.state??job.state}${signal?.phase??job.phase?` · ${signal?.phase??job.phase}`:''}`,`Job: ${job.job_id}${job.error_code?`\n${job.error_code}`:''}`,job.state==='failed'?'error':'info');
  },[job?.job_id,job?.state,job?.phase,signal?.state,signal?.phase,appendLog]);
  const boundModel = identityReady ? session.binding?.model.model_id ?? '' : '';
  const sameModel = !!boundModel && (revision?.metadata.model_id === boundModel || jobRevision?.metadata.model_id === boundModel);
  const started = identityReady && sameModel && (!!session.submissionKey || !!session.jobId || !!batch.batch?.serverPending || !!batch.batch?.entries.some(e => e.attempted && e.state !== 'rejected'));
  const currentPDelta = profile === 'cloud' && revision?.metadata.model_id === boundModel &&
    pdelta.status?.source.revision_id === revision?.metadata.revision_id ? pdelta.status : undefined;
  const pdeltaActive = !!currentPDelta && !['succeeded', 'failed', 'cancelled'].includes(currentPDelta.job.state);
  const unresolved = busy || pdeltaActive || batch.active || !batch.replaceable || !!(session.submissionKey && !session.jobId) || !!(session.jobId && (!job || !['succeeded', 'failed', 'cancelled'].includes(job.state)));
  const modelLock = useModelLock({ api, project, model: boundModel, scope: analysisScope, cloud: profile === 'cloud', revision: session.revisionId ?? undefined, inspectionEpoch: modelInspectionEpoch, started, unresolved, preparing: runActive || pdeltaActive,
    resultAvailable: identityReady && !!(overview || modalOverview || currentPDelta?.output),
    assertCanUnlock: () => {
      if (boundModel && jobRevision?.metadata.model_id && jobRevision.metadata.model_id !== boundModel) throw new APIError('OPEN_MATCHING_MODEL_TO_UNLOCK');
      batch.assertFinished();
      const stored = read(key);
      if (stored.submissionKey && !stored.jobId || stored.jobId && stored.jobId !== current.current.jobId) throw new APIError('RESOLVE_PENDING_SUBMISSION_FIRST');
      if (stored.binding && current.current.binding && stored.binding.model.model_id !== current.current.binding.model.model_id) throw new APIError('ANALYSIS_MODEL_CHANGED_IN_ANOTHER_TAB');
    },
    onInvalidate: () => {
      workspaceRestoreEpoch.current++; completedRun.current = null; caseResults.clearSeed(); caseResults.cancel(); clearSlice(); modalViewer.hide(); spectrum.hideMap(); pdelta.clear(); directHistory.hideMotion(); exitResults();
      setOverview(null); setModalOverview(null); setModalPage(null); setManifest(null); setJobRevision(null); setSlice(null);
    },
    onUnlocked: async () => {
      await batch.clearFinished();
      const stored = read(key);
      if (stored.submissionKey && !stored.jobId || stored.jobId && stored.jobId !== current.current.jobId) throw new APIError('RESOLVE_PENDING_SUBMISSION_FIRST');
      commit({ ...empty(), binding: current.current.binding, revisionId: revision?.metadata.revision_id ?? null });
      setPlan(null); setReviewChoice(''); setMeshReview(null); setJob(null); setHistory(null); setSignal(null); setError(''); setIssues([]);
    },
  });
  discoveredResults.current = {scope: analysisScope, model: boundModel, available: modelLock.available};
  const openResults = () => {
    if (!modelLock.hasResults) { report(new APIError('MODEL_RESULTS_UNAVAILABLE')); return; }
    if (!overview && !modalOverview && !current.current.jobId && !currentPDelta?.output) {
      // Reuse the lock inspection, scoped to this model and frozen revision. Opening
      // results never prepares, submits, recovers or resumes a computation.
      const candidate = modelLock.available.find(value => value.job.revision_id === revision?.metadata.revision_id);
      if (!candidate) { openTasks(); return; }
      if (current.current.submissionKey || operating.current || modelLock.unresolved) { openTasks(); return; }
      try { commit({jobId: candidate.job.job_id, sequence: 0}); }
      catch (failure) { report(failure); return; }
      setError('');
      showResultsDialog(candidate.job.revision_id);
      return;
    }
    showResultsDialog();
  };
  function assertNoModelOperation() {
    if (modelLock.busy || pdelta.busy || operating.current || batch.active) throw new APIError('MODEL_OPERATION_ACTIVE');
  }
  async function restoreServerModel(loaded: LoadedServerModel, signal: AbortSignal, backup: () => void) {
    assertNoModelOperation();
    const model = loaded.binding.model.model_id;
    if (loaded.binding.model.project_id !== project || loaded.binding.model.dimension !== dimension || loaded.revision.metadata.revision_id !== loaded.binding.branch.head_revision_id) throw new APIError('API_MODEL_BINDING_INVALID');
    const cleaned = profile === 'cloud' ? checkModelRecovery(await api.cleanupModelRuns(project, model, signal), project, model) : [];
    signal.throwIfAborted();
    const cleanedRuns = new Set(cleaned.map(run => run.run_id));
    const cleanedJobs = new Set(cleaned.flatMap(run => run.job_ids));
    await batch.clearFinished({ signal, cleanedRuns, backup: () => {
      assertNoModelOperation();
      const saved = read(key);
      const task = current.current.jobId;
      const confirmed = !!task && current.current.binding?.model.model_id === model && cleanedJobs.has(task);
      if ((saved.submissionKey && !saved.jobId) || (saved.jobId && saved.jobId !== task)
        || (current.current.submissionKey && !task) || (task && !confirmed && (job?.job_id !== task
          || !['succeeded', 'failed', 'cancelled'].includes(job.state)))) {
        throw new APIError('RESOLVE_CURRENT_TASK_BEFORE_LOADING_MODEL');
      }
      backup();
      if (cleaned.length) {
        const lockKey = `fea-model-lock/1:${analysisScope}:${model}`;
        const lock = JSON.parse(localStorage.getItem(lockKey) ?? 'null');
        if (lock?.locked && !lock.manual && !lock.invalidating) localStorage.removeItem(lockKey);
      }
    } });
    signal.throwIfAborted();
    completedRun.current = null; caseResults.clearSeed();
    inspectModelAgain(epoch => epoch + 1);
    setLogState({scope:analysisScope,entries:[]});progressSeen.current.clear();setRunStage('Ready');
    // Preserve the existing branch and its optimistic concurrency ETag for saves.
    commit({ ...empty(), binding: loaded.binding, revisionId: loaded.revision.metadata.revision_id });
    workspaceRestoreEpoch.current++;
    clearSlice(); modalViewer.hide(); spectrum.hideMap(); pdelta.clear(); directHistory.hideMotion(); exitResults();
    latestRevision.current=loaded.revision; setRevision(loaded.revision); setPlan(null); setReviewChoice(''); setMeshReview(null); setJob(null); setJobRevision(null); setOverview(null); setModalOverview(null); setModalPage(null); setManifest(null); setHistory(null); setSignal(null); setError(''); setIssues([]);
  }
  useEffect(() => {
    if (profile !== 'cloud' || dimension !== 3 || !dialog || !identityReady || freeBudget) return;
    const controller = new AbortController();
    void api.json<NonNullable<typeof freeBudget>>(api.root(project) + '/analysis-jobs/free-budget', {
      signal: controller.signal,
    }).then(value => {
      if (!controller.signal.aborted) setFreeBudget(value);
    }).catch(() => {});
    return () => controller.abort();
  }, [api, dimension, dialog, freeBudget, identityReady, profile, project]);

  const openBatchAnalysis = useCallback((step?: AnalysisStep) => openAnalysis(step ?? (batch.batch ? 'submit' : undefined)), [openAnalysis, batch.batch?.id]);
  const openAgentReview = (revisionId: string, card: import('@/lib/backend/contracts').AnalysisCard) => {
    setAgentReview({ revisionId, card });
    openAnalysis('configure');
  };
  return { batch, resultData, profile, freeBudget, refreshFreeBudget, redeliver, directHistory, materialStatic, axial, pdelta, modalHistory, open, setOpen, dialog, openAnalysis: openBatchAnalysis, openTasks, openResults, postprocessing, exitResults, requestedKind, setRequestedKind, openModalInputs: () => { setRequestedKind('modal'); openAnalysis('configure'); }, modalMass, spectrum, session, revision, plan, job, signal, jobRevision, overview, modalOverview, modalPage, manifest, slice, history, busy: busy || batch.active || modelLock.busy || runActive, error, issues, capabilities, reviewChoice, viewer, modalViewer, loadModalView: (modeId: string) => { spectrum.hideMap(); setModalPage(null); viewer.hide(); return modalViewer.load(modeId); }, meshPreview, publishedMesh, previewMesh, approveMesh,
    agentReview, setAgentReview, openAgentReview, modelLock, runAnalysis, runActive, runStage, analysisLog:logState.scope===analysisScope?logState.entries:[], inputKey:source, caseResults, selectCaseResult: (jobId: string, caseId: string) => {
      const cached = caseResults.cached(jobId);
      if (!cached || !('summary' in cached.overview) || !cached.overview.summary.case_ids.includes(caseId)) { report(new APIError('RESULT_CASE_NOT_CACHED')); return; }
      setCaseSelection({ jobId, caseId }); void selectJob(jobId, true);
    },
    restoreServerModel, issueTarget: (issue: LocatedIssue) => issueEntity(issue, revision?.canonical_model, source),
    dirty: !!revision && revision.source_document !== source, oldResult: !!jobRevision && jobRevision.source_document !== source,
    save, review, reviewAxialCases: reviewSpatialCases, reviewMaterialScope: (caseId: string, preload: string | null | undefined) => review(caseId, '', [], true, preload ? [preload] : []), reviewPDeltaScope: (caseId: string, engine = '', prescribed: PrescribedDisplacement[] = []) => review(caseId, engine, prescribed, true), submit, reviewModal, submitModal, queryModalShape, loadHistory, selectJob, cancel, query, clearSlice, reconnect: () => { setError(''); setIssues([]); setWatchEpoch(epoch => epoch + 1); } };
}
export type FEAAnalysis = ReturnType<typeof useFEAAnalysis>;
