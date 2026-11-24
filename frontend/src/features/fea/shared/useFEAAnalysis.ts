import { useStaticResultData } from './useStaticResultData';
import { useStaticBatch } from './useStaticBatch';
import { apiOrigin } from '@/lib/backend/config';
import type { AnalysisStep } from './useAnalysisDialog';
import { validateBatchJob } from '@/lib/backend/staticBatch';
import type { LoadedServerModel } from '@/lib/backend/serverModels';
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
import { loadAnalysisResult } from '@/lib/backend/analysisResult';
import { resolveSpectrumHistory } from '@/lib/backend/spectrumHistory';
import { resolveWaitingHistory } from '@/lib/backend/spectrumWaiting';
import type { ModalInput, ModalOverview, ModalShapePage } from '@/lib/backend/contracts';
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
  const activeIdentity = useRef(key); activeIdentity.current = key;
  const [session, setSession] = useState(() => read(key));
  const current = useRef(session);
  const [revision, setRevision] = useState<RevisionDetail | null>(null);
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
  const [freeBudget, setFreeBudget] = useState<{ profile?: string; accepting: boolean; profile_valid: boolean; resource_available: boolean; limits: { account_day: number; global_day: number; global_month: number; dofs?: number; nodes?: number; elements?: number; case_count?: number }; remaining: { account_day: number; global_day: number; global_month: number } } | null>(null);
  const [capabilities, setCapabilities] = useState<SolverCapabilities[]>([]);
  const [reviewChoice, setReviewChoice] = useState('');
  const [busy, setBusy] = useState(false);
  const operating = useRef(false);
  const workspaceRestoreEpoch = useRef(0);
  const [watchEpoch, setWatchEpoch] = useState(0);
  const { dialog, open, openAnalysis, openResults, postprocessing, exitResults, setOpen } = useAnalysisDialog(!!session.submissionKey);
  const [requestedKind, setRequestedKind] = useState<'modal' | null>(null);
  const modalViewer = useModalViewer(api, project, key, session.jobId, modalOverview, jobRevision, dialog?.view === 'results');
  const modalMass = useModalMass(api, project, key, session.jobId, modalOverview, source, modalViewer.hide);
  const spectrum = useSpectrum(api, project, key, source, modalOverview, revision, session.spectrumJobId ?? null);
  const modalHistory = useHistory(api, project, key, source, modalOverview, revision);
  const pdelta = usePDelta(api, project, key, source, plan);
  const axial = useAxial(api, project, key, source, plan);
  const materialStatic = useMaterialStatic(api, project, key, source, plan);
  const directHistory = useDirectHistory(api, project, key, source, plan);
  const clearReadFailure=useCallback(()=>setSlice(null),[]);
  const resultData = useStaticResultData(api, project, key, overview, manifest, dialog?.view === 'results');
  const viewer=useResultViewer(project,key,session.jobId,overview,jobRevision,clearReadFailure,resultData,dialog?.view === 'results');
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
  }, [api, key, project, setOpen]);

  useEffect(() => {
    if (!session.jobId) return;
    const id = session.jobId;
    const controller = new AbortController();
    setOverview(null); setModalOverview(null); setModalPage(null); setManifest(null); setSlice(null); setJobRevision(null); setSignal(null);
    resultEpoch.current++; resultRequest.current?.abort();
    void (async () => {
      const initial = await api.job(project, id, controller.signal);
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
      const frozen = await api.revision(project, initial.revision_id, controller.signal);
      if (frozen.canonical_model.dimension !== dimension) throw new APIError('RESULT_DIMENSION_MISMATCH');
      if (controller.signal.aborted) return;
      setJob(initial); setJobRevision(frozen);
      const terminal = await watchJob(api, project, id, {
        pollOnly: profile === 'cloud',
        after: current.current.sequence, signal: controller.signal,
        onEvent: event => { if (!controller.signal.aborted) setSignal({ state: event.state, phase: event.phase ?? null }); },
        onSequence: sequence => { if (!controller.signal.aborted) commit({ sequence }); },
        onStatus: value => { if (!controller.signal.aborted) setJob(value); },
      });
      if (terminal.state === 'succeeded') {
        const loaded = await loadAnalysisResult(api, project, initial, frozen, controller.signal);
        if (!controller.signal.aborted) {
          setOverview(loaded.kind === 'linear_static' ? loaded.overview : null);
          setModalOverview(loaded.kind === 'modal' ? loaded.overview : null);
          setManifest(loaded.manifest);
        }
      }
    })().catch(failure => { if (!controller.signal.aborted) report(failure); });
    return () => controller.abort();
  }, [api, project, session.jobId, dimension, commit, watchEpoch]);

  const save = () => run(async signal => {
    const text = sourceRef.current;
    let binding = current.current.binding;
    if (!binding) { binding = await api.createModel(project, dimension, signal); commit({ binding }); }
    const publication = await api.saveRevision(project, binding, text, sourceProfile, signal, current.current.draft, draft => commit({ draft }));
    commit({ binding: { ...binding, branch: publication.branch, etag: publication.etag }, revisionId: publication.revision.revision_id, planId: null, submissionKey: null });
    const frozen = await api.revision(project, publication.revision.revision_id, signal);
    if (!signal.aborted) { setPlan(null); setRevision(frozen); setMeshReview(null); }
  });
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
    const request = buildModalPlan(mesh?.generation?.generated_model ?? revision.canonical_model, deployed, input, engine);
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
  const selectJob = (id: string, showResults = false) => run(async signal => {
    viewer.hide();setSlice(null);setOverview(null);setModalOverview(null);setModalPage(null);
    if (current.current.submissionKey && !current.current.jobId) throw new APIError('RESOLVE_PENDING_SUBMISSION_FIRST');
    const value = await api.job(project, id, signal);
    const batchEntry = showResults ? batch.batch?.entries.find(entry => entry.jobId === id) : undefined;
    if (batchEntry && batch.batch) validateBatchJob(value, batch.batch, batchEntry, project);
    if (value.kind === 'direct_history') { await directHistory.refresh(id); return; }
    if (value.kind === 'material_static') { await materialStatic.refresh(id); return; }
    if (value.kind === 'unilateral_axial') { await axial.refresh(id); return; }
    if (value.kind === 'p_delta') { await pdelta.refresh(id); return; }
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
    const frozen = await api.revision(project, value.revision_id, signal);
    if (frozen.canonical_model.dimension !== dimension) throw new APIError('RESULT_DIMENSION_MISMATCH');
    if (activeIdentity.current !== key) throw new APIError('ANALYSIS_IDENTITY_CHANGED');
    commit({ jobId: id, spectrumJobId: null, waitingSpectrumJobId: null, sequence: 0, planId: null, submissionKey: null }); setPlan(null); setJob(value); setWatchEpoch(epoch => epoch + 1);
    if (showResults) openResults();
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
      const value = await api.modalShapes(project, modalOverview.result_id, { mode_id: modeId, offset, limit: 200 }, controller.signal);
      if (value.result_id !== modalOverview.result_id || value.mode_id !== modeId || value.shape_is_physical_displacement !== false || value.provenance.plan_hash !== modalOverview.provenance.plan_hash || value.provenance.revision_hash !== modalOverview.provenance.revision_hash) throw new APIError('RESULT_BINDING_INVALID');
      if (!controller.signal.aborted && epoch === resultEpoch.current) setModalPage(value);
    } catch (error) { if (!controller.signal.aborted) throw error; }
    finally { signal.removeEventListener('abort', abort); if (resultRequest.current === controller) resultRequest.current = null; }
  });
  function reviewSpatialCases(caseIds: string[]) {
    if (!caseIds.length) return;
    return review(caseIds[0], '', [], true, caseIds.slice(1));
  }
  const batch = useStaticBatch({
    api, project, scope: `${key}:${profile}:${tenantId}:${apiOrigin}`, cloud: profile === 'cloud', revision, source,
    onFailure: report,
    assertAvailable: () => {
      if (operating.current) throw new APIError('BATCH_OTHER_OPERATION_ACTIVE');
      if (current.current.submissionKey && !current.current.jobId || current.current.jobId && (!job || !['succeeded', 'failed', 'cancelled'].includes(job.state))) throw new APIError('BATCH_SINGLE_TASK_ACTIVE');
    },
    reviewPlans: async (ids, engine, prescribed, signal) => {
      if (dimension !== 3 || !revision || revision.source_document !== sourceRef.current) throw new APIError('SAVE_CURRENT_EDITS_FIRST');
      if (selfWeightGravityIssue((revision.canonical_model.load_patterns ?? []).map(p => ({ name: p.id, selfWeight: p.self_weight_multiplier })), revision.canonical_model.gravity)) throw new APIError('GRAVITY_REQUIRED');
      commit({ planId: null }); setPlan(null); setReviewChoice(''); setError(''); setIssues([]);
      const deployed = await api.capabilities(project, signal);
      signal.throwIfAborted(); setCapabilities(deployed);
      if ((revision.canonical_model.metadata?.mesh_settings || revision.canonical_model.elements.some(e => e.kind === 'surface' && e.openings?.length)) && !publishedMesh) throw new APIError('APPROVE_CURRENT_MESH_FIRST');
      const mesh = meshPreview?.mesh, plans: FrozenPlan[] = [];
      for (const caseId of ids) {
        signal.throwIfAborted();
        if (revision.source_document !== sourceRef.current) throw new APIError('SAVE_CURRENT_EDITS_FIRST');
        const request = buildStaticPlan(mesh?.generation?.generated_model ?? revision.canonical_model, deployed, caseId, engine, prescribed);
        if (publishedMesh && mesh) request.settings = { ...request.settings, mesh: { artifact_id: publishedMesh.artifact.artifact_id, mesh_hash: publishedMesh.mesh_hash }, compiler: { ...mesh.compiler_settings, prescribed_displacements: prescribed } };
        plans.push(await api.plan(project, revision.metadata.revision_id, request, signal));
      }
      return plans;
    },
  });
  function assertServerModelLoadAvailable() {
    if (operating.current || batch.active) throw new APIError('MODEL_OPERATION_ACTIVE');
    if (batch.batch) throw new APIError('CLEAR_BATCH_BEFORE_LOADING_MODEL');
    if (current.current.submissionKey && !current.current.jobId || current.current.jobId && (!job || !['succeeded', 'failed', 'cancelled'].includes(job.state))) throw new APIError('RESOLVE_CURRENT_TASK_BEFORE_LOADING_MODEL');
  }
  function restoreServerModel(loaded: LoadedServerModel) {
    assertServerModelLoadAvailable();
    if (loaded.binding.model.project_id !== project || loaded.binding.model.dimension !== dimension || loaded.revision.metadata.revision_id !== loaded.binding.branch.head_revision_id) throw new APIError('API_MODEL_BINDING_INVALID');
    // Preserve the existing branch and its optimistic concurrency ETag for saves.
    commit({ ...empty(), binding: loaded.binding, revisionId: loaded.revision.metadata.revision_id });
    workspaceRestoreEpoch.current++;
    clearSlice(); modalViewer.hide(); spectrum.hideMap(); pdelta.hideDeformation(); directHistory.hideMotion(); exitResults();
    setRevision(loaded.revision); setPlan(null); setReviewChoice(''); setMeshReview(null); setJob(null); setJobRevision(null); setOverview(null); setModalOverview(null); setModalPage(null); setManifest(null); setHistory(null); setSignal(null); setError(''); setIssues([]);
  }
  const openBatchAnalysis = useCallback((step?: AnalysisStep) => openAnalysis(step ?? (batch.batch ? 'submit' : undefined)), [openAnalysis, batch.batch?.id]);
  return { batch, resultData, profile, freeBudget, refreshFreeBudget, redeliver, directHistory, materialStatic, axial, pdelta, modalHistory, open, setOpen, dialog, openAnalysis: openBatchAnalysis, openResults, postprocessing, exitResults, requestedKind, setRequestedKind, openModalInputs: () => { setRequestedKind('modal'); openAnalysis('configure'); }, modalMass, spectrum, session, revision, plan, job, signal, jobRevision, overview, modalOverview, modalPage, manifest, slice, history, busy: busy || batch.active, error, issues, capabilities, reviewChoice, viewer, modalViewer, loadModalView: (modeId: string) => { spectrum.hideMap(); setModalPage(null); viewer.hide(); return modalViewer.load(modeId); }, meshPreview, publishedMesh, previewMesh, approveMesh,
    assertServerModelLoadAvailable, restoreServerModel, issueTarget: (issue: LocatedIssue) => issueEntity(issue, revision?.canonical_model, source),
    dirty: !!revision && revision.source_document !== source, oldResult: !!jobRevision && jobRevision.source_document !== source,
    save, review, reviewPDeltaCases: reviewSpatialCases, reviewAxialCases: reviewSpatialCases, reviewMaterialScope: (caseId: string, preload: string | null | undefined) => review(caseId, '', [], true, preload ? [preload] : []), reviewPDeltaScope: (caseId: string, engine = '', prescribed: PrescribedDisplacement[] = []) => review(caseId, engine, prescribed, true), submit, reviewModal, submitModal, queryModalShape, loadHistory, selectJob, cancel, query, clearSlice, reconnect: () => setWatchEpoch(epoch => epoch + 1) };
}
export type FEAAnalysis = ReturnType<typeof useFEAAnalysis>;
