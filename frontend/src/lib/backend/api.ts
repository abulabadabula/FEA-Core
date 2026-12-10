import { AnalysisPacing, type RequestOperation } from './analysisPacing.ts';
import type { PDeltaMemberQuery, PDeltaMemberPage } from './contracts';
import type { PDeltaDeformation, PDeltaDeformationQuery } from './contracts';
import type { DirectRequest, DirectReview, DirectSubmission, DirectStatus, DirectMetadata, DirectChannelQuery, DirectChannelPage, DirectPeakQuery, DirectPeak, DirectHingeQuery, DirectHingePage, DirectMotionQuery, DirectMotionPage } from './contracts';
import type { MaterialStaticRequest, MaterialStaticReview, MaterialStaticSubmission, MaterialStaticStatus, MaterialPathQuery, MaterialPathPage, MaterialStateQuery, MaterialHingePage, MaterialDofPage, MaterialIterationPage, MaterialLayerQuery, MaterialLayerPage } from './contracts';
import { checkSpectrumExchange, SPECTRUM_EXCHANGE_BYTES } from './spectrumExchange.ts';
import type { AxialRequest, AxialReview, AxialSubmission, AxialStatus, AxialQuery, AxialStatePage, AxialDofPage, AxialTransitionPage } from './contracts';
import type { HistoryDependencyQuery, HistoryReview, HistorySubmission, HistoryStatus, HistoryMetadata, HistorySliceQuery, HistorySlicePage } from './contracts';
import type { PDeltaRequest, PDeltaReview, PDeltaSubmission, PDeltaStatus, PDeltaQuery, PDeltaResponsePage, PDeltaIterationPage } from './contracts';
import type {
  AuthenticatedIdentity, CreatedModel, StoredModel, Branch, FrozenPlan, JobPage, JobResponse, PlanInput, CompileSettings,
  Project, ProjectPage, Publication, ResultManifest, ResultOverview, ResultQuery,
  ResultSlice, RevisionDetail, SavedDraft, ValidationReport, ErrorIssue, SolverCapabilities, PlanPreview,
  ExportRequest, ExportStatus, ArtifactRef,
  RuntimeReadiness, RevisionPage,
  SavedSnapshot, PreparedAnalysis, PrescribedDisplacement,
  ModalReferenceQuery, ModalContext, ModalContributionPage, ModalContributionQuery, ModalOverview, ModalShapePage, ModalShapeQuery, ModalGeometryOverview,
  ResultDescriptor,
  SpectrumDependencyQuery, SpectrumDependencyReview,
  SpectrumSubmission, SpectrumStatus, SpectrumPeakQuery, SpectrumPeakPage,
  SpectrumCSVRequest, SpectrumExportStatus, SpectrumWaitingSubmission, SpectrumWaitingStatus,
} from './contracts';
import { decodeResultPageAsync,MAX_RESULT_BYTES,RESULT_BINARY_MEDIA } from './binaryResults.ts';
import { diagnosticSeverity } from './analysisIssues.ts';

async function readResultBytes(response:Response,signal:AbortSignal,maximum=MAX_RESULT_BYTES):Promise<ArrayBuffer>{
  if(!response.body)throw new APIError('API_EMPTY_RESPONSE');
  const declared=response.headers.get('Content-Length');
  if(declared!==null&&(!/^\d+$/.test(declared)||Number(declared)>maximum)){await response.body.cancel().catch(()=>{});throw new APIError('API_RESPONSE_TOO_LARGE');}
  const reader=response.body.getReader(),chunks:Uint8Array[]=[];let length=0;
  const aborted=()=>{void reader.cancel(signal.reason).catch(()=>{});};
  signal.addEventListener('abort',aborted,{once:true});
  try{
    while(true){signal.throwIfAborted();const {done,value}=await reader.read();if(done)break;length+=value.byteLength;if(length>maximum)throw new APIError('API_RESPONSE_TOO_LARGE');chunks.push(value);}
    signal.throwIfAborted();
    if(declared!==null&&Number(declared)!==length)throw new APIError('API_PROTOCOL_INVALID');
    const bytes=new Uint8Array(length);let offset=0;for(const chunk of chunks){bytes.set(chunk,offset);offset+=chunk.byteLength;}return bytes.buffer;
  }finally{signal.removeEventListener('abort',aborted);await reader.cancel().catch(()=>{});reader.releaseLock();}
}

export class APIError extends Error {
  code: string; status: number; traceId?: string; issues: ErrorIssue[];
  constructor(code: string, status = 0, traceId?: string, issues: ErrorIssue[] = []) { super(code); this.code = code; this.status = status; this.traceId = traceId; this.issues = issues; }
}

async function readJSON(response: Response): Promise<unknown> {
  if (!response.body) throw new APIError('API_EMPTY_RESPONSE');
  const reader = response.body.getReader();
  const chunks: Uint8Array[] = [];
  let length = 0;
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      length += value.byteLength;
      if (length > 16_777_216) throw new APIError('API_RESPONSE_TOO_LARGE');
      chunks.push(value);
    }
    const bytes = new Uint8Array(length);
    let offset = 0;
    for (const chunk of chunks) { bytes.set(chunk, offset); offset += chunk.byteLength; }
    return JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(bytes));
  } catch (error) {
    if (error instanceof APIError || (error instanceof Error && error.name === 'AbortError')) throw error;
    throw new APIError('API_PROTOCOL_INVALID');
  } finally { await reader.cancel().catch(() => {}); reader.releaseLock(); }
}

export interface ResultPageMetrics {
  receivedBytes: number; decodedBytes: number; decodeMs: number; elapsedMs: number; cacheValidated: boolean;
}

export const MAX_RESULT_DESCRIPTOR_JOBS = 100;

export class FEAApi {
  private resultCache=new Map<string,{etag:string;value:ResultSlice;bytes:number}>();
  private resultCacheToken:string|null=null;
  private budget=new AnalysisPacing();
  private budgetIdentity:string|null=null;
  private pacing?:{cloud:boolean;identity:()=>string|null};
  private base: URL;
  private getToken: () => string | null;
  constructor(baseUrl: string, getToken: () => string | null, pacing?:{cloud:boolean;identity:()=>string|null}) {
    this.pacing=pacing;
    this.getToken = getToken;
    this.base = new URL(baseUrl);
    if (!['http:', 'https:'].includes(this.base.protocol) || this.base.username || this.base.password ||
        this.base.search || this.base.hash || this.base.pathname !== '/') throw new APIError('API_BASE_URL_INVALID');
  }
  async request(path: string, options: RequestInit = {}, onStart?:()=>void): Promise<Response> {
    const url = new URL(path, this.base);
    if (url.origin !== this.base.origin || !url.pathname.startsWith('/api/v1/') ||
        [...url.searchParams.keys()].some(name => ['token', 'access_token', 'api_key'].includes(name.toLowerCase()))) throw new APIError('API_PATH_INVALID');
    const headers = new Headers(options.headers);
    const token = this.getToken();
    const identity=this.pacing?.identity()??null;
    if(this.pacing?.cloud&&identity&&token){
      if(identity!==this.budgetIdentity){this.budgetIdentity=identity;this.budget=new AnalysisPacing();}
      const method=(options.method??'GET').toUpperCase();
      let operation:RequestOperation=['GET','HEAD','OPTIONS'].includes(method)?'read':'write';
      if(method==='POST'&&/\/(validation|compilation|analysis-plan-preview|queries|envelope-queries|modal-shapes)$/.test(url.pathname))operation='heavy';
      if(url.pathname.includes('/artifacts/'))operation=operation==='read'?'heavy':'write';
      await this.budget.wait(operation,options.signal??new AbortController().signal);
      if(token!==this.getToken()||identity!==this.pacing.identity())throw new APIError('API_IDENTITY_CHANGED');
      if(operation==='write'&&typeof document!=='undefined'&&document.hidden)throw new APIError('BATCH_TAB_HIDDEN');
    }
    options.signal?.throwIfAborted();onStart?.();
    if (token) headers.set('Authorization', `Bearer ${token}`);
    return fetch(url, { ...options, headers, credentials: 'same-origin', cache: 'no-store', redirect: 'error' });
  }
  async check(response: Response): Promise<Response> {
    if (response.ok) return response;
    let code = 'API_HTTP_ERROR';
    let issues: ErrorIssue[] = [];
    try {
      const value = await readJSON(response) as { code?: unknown; issues?: unknown };
      if (typeof value.code === 'string' && /^[A-Z][A-Z0-9_]{0,127}$/.test(value.code)) code = value.code;
      if (Array.isArray(value.issues)) issues = value.issues.slice(0, 256).flatMap(item => {
        if (!item || typeof item.code !== 'string' || !/^[A-Za-z][A-Za-z0-9_.:-]{0,127}$/.test(item.code) || typeof item.pointer !== 'string') return [];
        return [{ code: item.code, pointer: item.pointer.slice(0, 512), message: typeof item.message === 'string' ? item.message.slice(0, 512) : '', entity_ids: Array.isArray(item.entity_ids) ? item.entity_ids.filter((id: unknown) => typeof id === 'string' && id.length <= 128).slice(0, 32) : [], ...(['error', 'warning', 'info'].includes(item.severity) ? { severity: item.severity as ErrorIssue['severity'] } : {}) }];
      }).sort((a, b) => Number(diagnosticSeverity(a) !== 'error') - Number(diagnosticSeverity(b) !== 'error')).slice(0, 32);
    } catch { /* Error payloads are never displayed or logged. */ }
    throw new APIError(code, response.status, response.headers.get('X-Request-ID') ?? undefined, issues);
  }
  async json<T>(path: string, options: RequestInit = {}, timeoutMs = 15000, onRequestStart?: () => void): Promise<T> {
    const controller = new AbortController();
    const aborted = () => controller.abort(options.signal?.reason);
    if (options.signal?.aborted) aborted();
    options.signal?.addEventListener('abort', aborted, { once: true });
    let timer: ReturnType<typeof setTimeout> | undefined;
    const start = () => {
      timer = setTimeout(() => controller.abort(new DOMException('Request timed out', 'TimeoutError')), timeoutMs);
      onRequestStart?.();
    };
    try {
      const response = await this.check(await this.request(path, { ...options, signal: controller.signal },start));
      if (response.status === 204) return undefined as T;
      return await readJSON(response) as T;
    } finally { clearTimeout(timer); options.signal?.removeEventListener('abort', aborted); }
  }
  post<T>(path: string, body: unknown, options: RequestInit = {}, timeoutMs?: number): Promise<T> {
    const headers = new Headers(options.headers); headers.set('Content-Type', 'application/json');
    return this.json<T>(path, { ...options, method: 'POST', headers, body: JSON.stringify(body) }, timeoutMs);
  }
  async identity(): Promise<Pick<AuthenticatedIdentity, 'principal_id' | 'kind' | 'expires_at'>> {
    const value = await this.json<Pick<AuthenticatedIdentity, 'principal_id' | 'kind' | 'expires_at'>>('/api/v1/auth/me');
    if (typeof value.principal_id !== 'string' || !Number.isFinite(Date.parse(value.expires_at))) throw new APIError('API_PROTOCOL_INVALID');
    return value;
  }
  cleanupLoginRuns(signal: AbortSignal): Promise<import('./contracts').CleanedAnalysisRun[]> {
    return this.post('/api/v1/auth/analysis-cleanup', {}, { signal });
  }
  cleanupModelRuns(project: string, model: string, signal: AbortSignal): Promise<import('./contracts').CleanedAnalysisRun[]> {
    return this.post(this.root(project) + `/models/${encodeURIComponent(model)}/analysis-recovery`, {}, { signal });
  }
  root(project: string): string { return `/api/v1/projects/${encodeURIComponent(project)}`; }
  async runtimeStatus(signal?:AbortSignal):Promise<RuntimeReadiness>{
    const controller=new AbortController(),abort=()=>controller.abort(signal?.reason);
    if(signal?.aborted)abort();signal?.addEventListener('abort',abort,{once:true});
    let timer:ReturnType<typeof setTimeout>|undefined;const start=()=>{timer=setTimeout(()=>controller.abort(new DOMException('Request timed out','TimeoutError')),15000);};
    try{
      const response=await this.request('/api/v1/health/ready',{signal:controller.signal},start);
      if(![200,503].includes(response.status))await this.check(response);
      const value=await readJSON(response) as RuntimeReadiness;
      controller.signal.throwIfAborted();
      const keys=['database','schema','role','storage','engines','worker','scheduler'];
      const cloudKeys=['queue','snapshot','admission'];
      if(cloudKeys.some(key=>Object.prototype.hasOwnProperty.call(value?.checks??{},key)))keys.push(...cloudKeys);
      const states=['not_checked','not_configured','unavailable','ok','migration_required','rls_invalid','target_probe_required','not_required','configured','manual_recovery'];
      if(!value||!['ready','not_ready'].includes(value.status)||value.code!==(value.status==='ready'?'READY':'DEPENDENCIES_UNAVAILABLE')||!['analysis','modeling_only'].includes(value.mode)||!value.checks||Object.keys(value.checks).length!==keys.length||!keys.every(key=>states.includes(value.checks[key]))||((response.status===200)!==(value.status==='ready'))||(value.status==='ready'&&!Object.entries(value.checks).every(([key,state])=>state==='ok'||state==='not_required'||(value.mode==='analysis'&&cloudKeys.every(name=>Object.prototype.hasOwnProperty.call(value.checks,name))&&((state==='configured'&&['storage','snapshot','queue'].includes(key))||(state==='manual_recovery'&&key==='scheduler'))))))throw new APIError('API_PROTOCOL_INVALID');
      return value;
    }finally{clearTimeout(timer);signal?.removeEventListener('abort',abort);}
  }
  async projects(tenant: string, signal?: AbortSignal): Promise<Project[]> {
    let offset: number | null = 0;
    const result: Project[] = [];
    while (offset !== null) {
      const page: ProjectPage = await this.json(`/api/v1/projects?tenant_id=${encodeURIComponent(tenant)}&limit=100&offset=${offset}`, { signal });
      result.push(...page.items);
      if (page.next_offset !== null && page.next_offset <= offset) throw new APIError('API_CURSOR_STALLED');
      offset = page.next_offset;
    }
    return result;
  }
  createModel(project: string, dimension: 2 | 3, signal?: AbortSignal): Promise<CreatedModel> {
    return this.post(this.root(project) + '/models', { name: `${dimension}D analysis model`, dimension }, { signal });
  }
  models(project: string, offset = 0, signal?: AbortSignal): Promise<StoredModel[]> {
    return this.json(this.root(project) + `/models?limit=25&offset=${offset}`, { signal });
  }
  branches(project: string, model: string, signal?: AbortSignal): Promise<Branch[]> {
    return this.json(this.root(project) + `/models/${encodeURIComponent(model)}/branches`, { signal });
  }
  modelRevisions(project: string, model: string, before?: string, signal?: AbortSignal): Promise<RevisionPage> {
    return this.json(this.root(project) + `/models/${encodeURIComponent(model)}/revisions?limit=100` + (before ? `&before=${encodeURIComponent(before)}` : ''), { signal });
  }
  modelAnalysisJobs(project: string, cursor?: string, signal?: AbortSignal): Promise<JobPage> {
    return this.json(this.root(project) + '/analysis-jobs?limit=100' + (cursor ? `&cursor=${encodeURIComponent(cursor)}` : ''), { signal });
  }
  pdeltaResultJobs(project: string, jobs: string[], signal?: AbortSignal): Promise<string[]> {
    const query = new URLSearchParams(jobs.map(job => ['job_id', job]));
    return this.json(this.root(project) + '/pdelta-result-jobs?' + query, { signal });
  }
  async deletePDeltaResult(project: string, job: string, signal?: AbortSignal): Promise<void> {
    await this.json(this.root(project) + `/pdelta-jobs/${encodeURIComponent(job)}/result`, { method: 'DELETE', signal });
  }
  async deleteAnalysisResult(project: string, result: string, signal?: AbortSignal): Promise<void> {
    await this.json(this.root(project) + `/results/${encodeURIComponent(result)}`, { method: 'DELETE', signal });
  }
  async saveRevision(project: string, binding: CreatedModel, source: string, profile: string, signal?: AbortSignal,
    previous?: { id: string; etag: string } | null, onDraft?: (draft: { id: string; etag: string }) => void, beforePublish?: () => Promise<void>): Promise<Publication> {
    const path = this.root(project) + `/branches/${binding.branch.branch_id}`;
    const input = { source_document: source, source_profile: profile, base_revision_id: binding.branch.head_revision_id };
    const draft: SavedDraft = previous
      ? await this.json(path + `/drafts/${encodeURIComponent(previous.id)}`, { method: 'PUT', body: JSON.stringify(input), signal, headers: { 'If-Match': previous.etag, 'Content-Type': 'application/json' } })
      : await this.post(path + '/drafts', input, { signal });
    onDraft?.({ id: draft.draft.draft_id, etag: draft.etag });
    await beforePublish?.();
    return this.post(path + '/revisions', { ...input, draft_id: draft.draft.draft_id, draft_etag: draft.etag }, { signal, headers: { 'If-Match': binding.etag } });
  }
  saveSnapshot(project:string,binding:CreatedModel,source:string,profile:string,signal?:AbortSignal):Promise<SavedSnapshot>{
    return this.post(this.root(project)+`/branches/${binding.branch.branch_id}/snapshots`,
      {source_document:source,source_profile:profile,base_revision_id:binding.branch.head_revision_id},
      {signal,headers:{'If-Match':binding.etag}});
  }
  prepareAnalysis(project:string,binding:CreatedModel,source:string,profile:string,ids:string[],engine:string,prescribed:PrescribedDisplacement[],signal?:AbortSignal,modal?:import('./contracts').ModalInput):Promise<PreparedAnalysis>{
    return this.json(this.root(project)+`/branches/${binding.branch.branch_id}/analysis-preparation`,
      {method:'POST',signal,headers:{'If-Match':binding.etag,'Content-Type':'application/json'},
       body:JSON.stringify({source_document:source,source_profile:profile,base_revision_id:binding.branch.head_revision_id,case_ids:ids,engine,prescribed,...(modal?{modal}:{})})},30000);
  }
  revision(project: string, revision: string, signal?: AbortSignal): Promise<RevisionDetail> {
    return this.json(this.root(project) + `/revisions/${revision}`, { signal });
  }
  validate(project: string, revision: string, signal?: AbortSignal, settings?: CompileSettings): Promise<ValidationReport> {
    return this.post(this.root(project) + `/revisions/${revision}/validation`, settings ?? {}, { signal });
  }
  plan(project: string, revision: string, request: PlanInput, signal?: AbortSignal): Promise<FrozenPlan> {
    return this.post(this.root(project) + '/analysis-plans', { revision_id: revision, request }, { signal });
  }
  capabilities(project: string, signal?: AbortSignal): Promise<SolverCapabilities[]> {
    return this.json(this.root(project) + '/capabilities', { signal });
  }
  preview(project: string, revision: string, request: PlanInput, signal?: AbortSignal): Promise<PlanPreview> {
    return this.post(this.root(project) + `/revisions/${revision}/analysis-plan-preview`, request, { signal });
  }
  submit(project: string, plan: FrozenPlan, key: string, signal?: AbortSignal): Promise<JobResponse> {
    return this.post(this.root(project) + '/analysis-jobs', { plan_id: plan.plan.plan_id, expected_plan_hash: plan.plan.plan_hash }, { signal, headers: { 'Idempotency-Key': key } });
  }
  jobs(project: string, cursor?: string, signal?: AbortSignal): Promise<JobPage> {
    return this.json(this.root(project) + '/analysis-jobs?limit=25' + (cursor ? `&cursor=${encodeURIComponent(cursor)}` : ''), { signal });
  }
  startRun(project: string, request: import('./contracts').RunRequest, signal?: AbortSignal): Promise<import('./contracts').RunStatus> {
    return this.post(this.root(project) + '/analysis-runs', request, { signal });
  }
  runStatus(project: string, run: string, signal?: AbortSignal, onRequestStart?: () => void): Promise<import('./contracts').RunStatus> {
    return this.json(this.root(project) + '/analysis-runs/' + run, { signal }, 15000, onRequestStart);
  }
  resumeRun(project: string, run: string, signal?: AbortSignal): Promise<import('./contracts').RunStatus> {
    return this.post(this.root(project) + '/analysis-runs/' + run + '/resume', {}, { signal });
  }
  pauseRun(project: string, run: string, signal?: AbortSignal): Promise<import('./contracts').RunStatus> {
    return this.post(this.root(project) + '/analysis-runs/' + run + '/pause', {}, { signal });
  }
  job(project: string, id: string, signal?: AbortSignal): Promise<JobResponse> { return this.json(this.root(project) + `/analysis-jobs/${encodeURIComponent(id)}`, { signal }); }
  cancel(project: string, id: string, signal?: AbortSignal): Promise<JobResponse> { return this.post(this.root(project) + `/analysis-jobs/${encodeURIComponent(id)}/cancel`, {}, { signal }); }
  summary(project: string, job: string, signal?: AbortSignal): Promise<ResultOverview> { return this.json(this.root(project) + `/analysis-jobs/${job}/result`, { signal }); }
  resultDescriptor(project: string, job: string, signal?: AbortSignal): Promise<ResultDescriptor> { return this.json(this.root(project) + `/analysis-jobs/${encodeURIComponent(job)}/result-descriptor`, { signal }); }
  resultPresentations(project: string, revision: string, ids: readonly string[], signal?: AbortSignal): Promise<import('./contracts').ResultPresentation[]> {
    const search = new URLSearchParams({ revision_id: revision });
    for (const id of ids) search.append('job_id', id);
    return this.json(this.root(project) + '/analysis-result-presentations?' + search, { signal });
  }
  resultDescriptors(project: string, jobs: readonly string[], signal?: AbortSignal): Promise<ResultDescriptor[]> {
    if (!jobs.length || jobs.length > MAX_RESULT_DESCRIPTOR_JOBS) throw new APIError('RESULT_DESCRIPTOR_BATCH_INVALID');
    const query = new URLSearchParams();
    for (const job of jobs) query.append('job_id', job);
    return this.json(this.root(project) + '/analysis-result-descriptors?' + query, { signal });
  }
  modalResult(project: string, job: string, signal?: AbortSignal): Promise<ModalOverview> { return this.json(this.root(project) + `/analysis-jobs/${encodeURIComponent(job)}/modal-result`, { signal }); }
  submitWaitingSpectrum(project: string, parent: string, body: SpectrumWaitingSubmission, key: string, signal?: AbortSignal): Promise<SpectrumWaitingStatus> {
    return this.post(this.root(project) + `/analysis-jobs/${encodeURIComponent(parent)}/spectrum-dependencies`, body, {signal, headers: {'Idempotency-Key': key}});
  }
  spectrumDependencyStatus(project: string, job: string, signal?: AbortSignal): Promise<SpectrumWaitingStatus> {
    return this.json(this.root(project) + `/spectrum-dependencies/${encodeURIComponent(job)}`, {signal});
  }
  frozenPlan(project: string, id: string, signal?: AbortSignal): Promise<FrozenPlan> {
    return this.json(this.root(project) + `/analysis-plans/${encodeURIComponent(id)}`, {signal});
  }
  submitSpectrumCSV(project: string, source: string, body: SpectrumCSVRequest, key: string, signal?: AbortSignal): Promise<SpectrumExportStatus> {
    return this.post(this.root(project) + `/spectrum-jobs/${encodeURIComponent(source)}/exports`, body, {signal, headers: {'Idempotency-Key': key}});
  }
  spectrumExportStatus(project: string, job: string, signal?: AbortSignal): Promise<SpectrumExportStatus> {
    return this.json(this.root(project) + `/spectrum-exports/${encodeURIComponent(job)}`, {signal});
  }
  materialStaticLayers(project: string, job: string, query: MaterialLayerQuery, signal?: AbortSignal): Promise<MaterialLayerPage> { return this.post(this.root(project) + `/material-static-jobs/${encodeURIComponent(job)}/layers`, query, {signal}); }
  reviewDirect(project: string, plan: string, body: DirectRequest, signal?: AbortSignal): Promise<DirectReview> { return this.post(this.root(project) + `/analysis-plans/${encodeURIComponent(plan)}/direct-history-review`, body, {signal}); }
  submitDirect(project: string, plan: string, body: DirectSubmission, key: string, signal?: AbortSignal): Promise<DirectStatus> { return this.post(this.root(project) + `/analysis-plans/${encodeURIComponent(plan)}/direct-history-jobs`, body, {signal, headers: {'Idempotency-Key': key}}); }
  directStatus(project: string, job: string, signal?: AbortSignal): Promise<DirectStatus> { return this.json(this.root(project) + `/direct-history-jobs/${encodeURIComponent(job)}`, {signal}); }
  directMetadata(project: string, job: string, signal?: AbortSignal): Promise<DirectMetadata> { return this.json(this.root(project) + `/direct-history-jobs/${encodeURIComponent(job)}/metadata`, {signal}); }
  directChannel(project: string, job: string, query: DirectChannelQuery, signal?: AbortSignal): Promise<DirectChannelPage> { return this.post(this.root(project) + `/direct-history-jobs/${encodeURIComponent(job)}/channel`, query, {signal}); }
  directPeak(project: string, job: string, query: DirectPeakQuery, signal?: AbortSignal): Promise<DirectPeak> { return this.post(this.root(project) + `/direct-history-jobs/${encodeURIComponent(job)}/peak`, query, {signal}); }
  directMotion(project: string, job: string, query: DirectMotionQuery, signal?: AbortSignal): Promise<DirectMotionPage> { return this.post(this.root(project) + `/direct-history-jobs/${encodeURIComponent(job)}/motion`, query, {signal}); }
  directHinges(project: string, job: string, query: DirectHingeQuery, signal?: AbortSignal): Promise<DirectHingePage> { return this.post(this.root(project) + `/direct-history-jobs/${encodeURIComponent(job)}/hinges`, query, {signal}); }
  reviewMaterialStatic(project: string, plan: string, body: MaterialStaticRequest, signal?: AbortSignal): Promise<MaterialStaticReview> { return this.post(this.root(project) + `/analysis-plans/${encodeURIComponent(plan)}/material-static-review`, body, {signal}); }
  submitMaterialStatic(project: string, plan: string, body: MaterialStaticSubmission, key: string, signal?: AbortSignal): Promise<MaterialStaticStatus> { return this.post(this.root(project) + `/analysis-plans/${encodeURIComponent(plan)}/material-static-jobs`, body, {signal, headers: {'Idempotency-Key': key}}); }
  materialStaticStatus(project: string, job: string, signal?: AbortSignal): Promise<MaterialStaticStatus> { return this.json(this.root(project) + `/material-static-jobs/${encodeURIComponent(job)}`, {signal}); }
  materialStaticPath(project: string, job: string, query: MaterialPathQuery, signal?: AbortSignal): Promise<MaterialPathPage> { return this.post(this.root(project) + `/material-static-jobs/${encodeURIComponent(job)}/path`, query, {signal}); }
  materialStaticHinges(project: string, job: string, query: MaterialStateQuery, signal?: AbortSignal): Promise<MaterialHingePage> { return this.post(this.root(project) + `/material-static-jobs/${encodeURIComponent(job)}/hinges`, query, {signal}); }
  materialStaticDofs(project: string, job: string, query: MaterialStateQuery, signal?: AbortSignal): Promise<MaterialDofPage> { return this.post(this.root(project) + `/material-static-jobs/${encodeURIComponent(job)}/dofs`, query, {signal}); }
  materialStaticIterations(project: string, job: string, query: MaterialStateQuery, signal?: AbortSignal): Promise<MaterialIterationPage> { return this.post(this.root(project) + `/material-static-jobs/${encodeURIComponent(job)}/iterations`, query, {signal}); }
  reviewAxial(project: string, plan: string, body: AxialRequest, signal?: AbortSignal): Promise<AxialReview> { return this.post(this.root(project) + `/analysis-plans/${encodeURIComponent(plan)}/axial-review`, body, {signal}); }
  submitAxial(project: string, plan: string, body: AxialSubmission, key: string, signal?: AbortSignal): Promise<AxialStatus> { return this.post(this.root(project) + `/analysis-plans/${encodeURIComponent(plan)}/axial-jobs`, body, {signal, headers: {'Idempotency-Key': key}}); }
  axialStatus(project: string, job: string, signal?: AbortSignal): Promise<AxialStatus> { return this.json(this.root(project) + `/axial-jobs/${encodeURIComponent(job)}`, {signal}); }
  axialStates(project: string, job: string, query: AxialQuery, signal?: AbortSignal): Promise<AxialStatePage> { return this.post(this.root(project) + `/axial-jobs/${encodeURIComponent(job)}/states`, query, {signal}); }
  axialDofs(project: string, job: string, query: AxialQuery, signal?: AbortSignal): Promise<AxialDofPage> { return this.post(this.root(project) + `/axial-jobs/${encodeURIComponent(job)}/dofs`, query, {signal}); }
  axialTransitions(project: string, job: string, query: AxialQuery, signal?: AbortSignal): Promise<AxialTransitionPage> { return this.post(this.root(project) + `/axial-jobs/${encodeURIComponent(job)}/transitions`, query, {signal}); }
  reviewPDelta(project: string, plan: string, body: PDeltaRequest, signal?: AbortSignal): Promise<PDeltaReview> { return this.post(this.root(project) + `/analysis-plans/${encodeURIComponent(plan)}/pdelta-review`, body, {signal}); }
  submitPDelta(project: string, plan: string, body: PDeltaSubmission, key: string, signal?: AbortSignal): Promise<PDeltaStatus> { return this.post(this.root(project) + `/analysis-plans/${encodeURIComponent(plan)}/pdelta-jobs`, body, {signal, headers: {'Idempotency-Key': key}}); }
  pdeltaStatus(project: string, job: string, signal?: AbortSignal): Promise<PDeltaStatus> { return this.json(this.root(project) + `/pdelta-jobs/${encodeURIComponent(job)}`, {signal}); }
  pdeltaMember(project: string, job: string, query: PDeltaMemberQuery, signal?: AbortSignal): Promise<PDeltaMemberPage> { return this.post(this.root(project) + `/pdelta-jobs/${encodeURIComponent(job)}/member`, query, {signal}); }
  pdeltaDeformation(project: string, job: string, query: PDeltaDeformationQuery, signal?: AbortSignal): Promise<PDeltaDeformation> { return this.post(this.root(project) + `/pdelta-jobs/${encodeURIComponent(job)}/deformation`, query, {signal}); }
  pdeltaResponses(project: string, job: string, query: PDeltaQuery, signal?: AbortSignal): Promise<PDeltaResponsePage> { return this.post(this.root(project) + `/pdelta-jobs/${encodeURIComponent(job)}/responses`, query, {signal}); }
  pdeltaIterations(project: string, job: string, query: PDeltaQuery, signal?: AbortSignal): Promise<PDeltaIterationPage> { return this.post(this.root(project) + `/pdelta-jobs/${encodeURIComponent(job)}/iterations`, query, {signal}); }
  reviewHistory(project: string, result: string, body: HistoryDependencyQuery, signal?: AbortSignal): Promise<HistoryReview> { return this.post(this.root(project) + `/results/${encodeURIComponent(result)}/history-review`, body, { signal }); }
  submitHistory(project: string, result: string, body: HistorySubmission, key: string, signal?: AbortSignal): Promise<HistoryStatus> { return this.post(this.root(project) + `/results/${encodeURIComponent(result)}/history-jobs`, body, {signal, headers: {'Idempotency-Key': key}}); }
  historyStatus(project: string, job: string, signal?: AbortSignal): Promise<HistoryStatus> { return this.json(this.root(project) + `/history-jobs/${encodeURIComponent(job)}`, {signal}); }
  historyMetadata(project: string, job: string, signal?: AbortSignal): Promise<HistoryMetadata> { return this.json(this.root(project) + `/history-jobs/${encodeURIComponent(job)}/metadata`, {signal}); }
  historySamples(project: string, job: string, query: HistorySliceQuery, signal?: AbortSignal): Promise<HistorySlicePage> { return this.post(this.root(project) + `/history-jobs/${encodeURIComponent(job)}/samples`, query, {signal}); }
  submitSpectrum(project: string, result: string, body: SpectrumSubmission, key: string, signal?: AbortSignal): Promise<SpectrumStatus> { return this.post(this.root(project) + `/results/${encodeURIComponent(result)}/spectrum-jobs`, body, {signal,headers:{'Idempotency-Key':key}}); }
  spectrumStatus(project: string, job: string, signal?: AbortSignal): Promise<SpectrumStatus> { return this.json(this.root(project) + `/spectrum-jobs/${encodeURIComponent(job)}`, {signal}); }
  spectrumPeaks(project: string, job: string, query: SpectrumPeakQuery, signal?: AbortSignal): Promise<SpectrumPeakPage> { return this.post(this.root(project) + `/spectrum-jobs/${encodeURIComponent(job)}/peaks`, query, {signal}); }
  spectrumDependency(project: string, result: string, query: SpectrumDependencyQuery, signal?: AbortSignal): Promise<SpectrumDependencyReview> { return this.post(this.root(project) + `/results/${encodeURIComponent(result)}/spectrum-dependency`, query, { signal }); }
  verifyModalReference(project: string, result: string, query: ModalReferenceQuery, signal?: AbortSignal): Promise<ModalContext> { return this.post(this.root(project) + `/results/${encodeURIComponent(result)}/modal-reference`, query, { signal }); }
  modalContext(project: string, result: string, signal?: AbortSignal): Promise<ModalContext> { return this.json(this.root(project) + `/results/${encodeURIComponent(result)}/modal-context`, { signal }); }
  modalContributions(project: string, result: string, query: ModalContributionQuery, signal?: AbortSignal): Promise<ModalContributionPage> { return this.json(this.root(project) + `/results/${encodeURIComponent(result)}/modal-contributions`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(query), signal }); }
  modalGeometry(project: string, result: string, signal?: AbortSignal): Promise<ModalGeometryOverview> { return this.json(this.root(project) + `/results/${encodeURIComponent(result)}/modal-geometry`, { signal }); }
  modalSummary(project: string, result: string, signal?: AbortSignal): Promise<ModalOverview> { return this.json(this.root(project) + `/results/${encodeURIComponent(result)}/modal-summary`, { signal }); }
  modalShapes(project: string, result: string, query: ModalShapeQuery, signal?: AbortSignal): Promise<ModalShapePage> { return this.post(this.root(project) + `/results/${encodeURIComponent(result)}/modal-shapes`, query, { signal }); }
  manifest(project: string, id: string, signal?: AbortSignal): Promise<ResultManifest> { return this.json(this.root(project) + `/results/${id}/manifest`, { signal }); }
  submitExport(project:string,result:string,request:ExportRequest,key:string,signal?:AbortSignal):Promise<ExportStatus>{
    return this.post(this.root(project)+`/results/${encodeURIComponent(result)}/exports`,request,{signal,headers:{'Idempotency-Key':key}});
  }
  exportStatus(project:string,id:string,signal?:AbortSignal):Promise<ExportStatus>{
    return this.json(this.root(project)+`/export-jobs/${encodeURIComponent(id)}`,{signal});
  }
  async downloadSpectrum(project: string, job: string, signal?: AbortSignal): Promise<Blob> {
    const controller = new AbortController(), token = this.getToken(), abort = () => controller.abort(signal?.reason);
    if (signal?.aborted) abort(); signal?.addEventListener('abort', abort, { once: true });
    let timer:ReturnType<typeof setTimeout>|undefined;const start=()=>{timer=setTimeout(() => controller.abort(new DOMException('Download timed out', 'TimeoutError')), 30000);};
    try {
      const expected = await this.spectrumStatus(project, job, controller.signal);
      if (expected.job.job_id !== job || expected.job.project_id !== project || expected.job.state !== 'succeeded' || !expected.output) throw new APIError('SPECTRUM_RESULT_NOT_READY');
      const response = await this.check(await this.request(this.root(project) + `/spectrum-jobs/${encodeURIComponent(job)}/exchange`, { signal: controller.signal },start));
      if (response.status !== 200) throw new APIError('API_PROTOCOL_INVALID');
      const bytes = await readResultBytes(response, controller.signal, SPECTRUM_EXCHANGE_BYTES);
      await checkSpectrumExchange(bytes, expected);
      const current = await this.spectrumStatus(project, job, controller.signal);
      if (JSON.stringify(current.source) !== JSON.stringify(expected.source) || JSON.stringify(current.output) !== JSON.stringify(expected.output)) throw new APIError('API_PROTOCOL_INVALID');
      controller.signal.throwIfAborted();
      if (token !== this.getToken()) throw new APIError('API_IDENTITY_CHANGED');
      return new Blob([bytes], { type: 'application/json' });
    } finally { clearTimeout(timer); signal?.removeEventListener('abort', abort); }
  }
  downloadExport(project:string,reference:ArtifactRef,signal?:AbortSignal):Promise<Blob>{
    return this.downloadArtifact(project,reference,signal);
  }
  async downloadArtifact(project:string,reference:ArtifactRef,signal?:AbortSignal,maximum=16_777_216):Promise<Blob>{
    if(!Number.isSafeInteger(maximum)||maximum<1||maximum>16_777_216)throw new APIError('API_RESPONSE_TOO_LARGE');
    if(reference.byte_length>maximum||reference.byte_length<0)throw new APIError('API_RESPONSE_TOO_LARGE');
    const controller=new AbortController(),token=this.getToken(),abort=()=>controller.abort(signal?.reason);
    if(signal?.aborted)abort();signal?.addEventListener('abort',abort,{once:true});
    let timer:ReturnType<typeof setTimeout>|undefined;const start=()=>{timer=setTimeout(()=>controller.abort(new DOMException('Download timed out','TimeoutError')),30000);};
    try{
      const response=await this.check(await this.request(this.root(project)+`/artifacts/${encodeURIComponent(reference.artifact_id)}/download`,{signal:controller.signal},start));
      if(response.status!==200)throw new APIError('API_PROTOCOL_INVALID');
      const bytes=await readResultBytes(response,controller.signal,maximum);
      const checksum='sha256:'+Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes))).map(v=>v.toString(16).padStart(2,'0')).join('');
      controller.signal.throwIfAborted();
      if(token!==this.getToken())throw new APIError('API_IDENTITY_CHANGED');
      if(bytes.byteLength!==reference.byte_length||checksum!==reference.checksum)throw new APIError('API_PROTOCOL_INVALID');
      return new Blob([bytes],{type:reference.media_type});
    }finally{clearTimeout(timer);signal?.removeEventListener('abort',abort);}
  }
  async query(project:string,id:string,query:ResultQuery,signal?:AbortSignal,observe?:(metrics:ResultPageMetrics)=>void):Promise<ResultSlice>{
    const started=performance.now();
    const token=this.getToken();
    if(token!==this.resultCacheToken){this.resultCache.clear();this.resultCacheToken=token;}
    const key=JSON.stringify([project,id,query]),cached=this.resultCache.get(key);
    const controller=new AbortController(),abort=()=>controller.abort(signal?.reason);
    if(signal?.aborted)abort();signal?.addEventListener('abort',abort,{once:true});
    let timer:ReturnType<typeof setTimeout>|undefined;const start=()=>{timer=setTimeout(()=>controller.abort(new DOMException('Request timed out','TimeoutError')),15000);};
    try{
      controller.signal.throwIfAborted();
      const headers=new Headers({'Content-Type':'application/json',Accept:RESULT_BINARY_MEDIA});
      if(cached)headers.set('If-None-Match',cached.etag);
      const response=await this.request(this.root(project)+`/results/${encodeURIComponent(id)}/queries`,{method:'POST',headers,body:JSON.stringify(query),signal:controller.signal},start);
      if(token!==this.getToken()){this.resultCache.clear();throw new APIError('API_IDENTITY_CHANGED');}
      controller.signal.throwIfAborted();
      if(response.status===304){if(!cached||response.headers.get('ETag')!==cached.etag)throw new APIError('API_PROTOCOL_INVALID');observe?.({receivedBytes:0,decodedBytes:cached.bytes,decodeMs:0,elapsedMs:performance.now()-started,cacheValidated:true});return structuredClone(cached.value);}
      await this.check(response);
      const bytes=await readResultBytes(response,controller.signal),length=bytes.byteLength;
      let value:ResultSlice;
      const decodeStarted=performance.now();
      if(response.headers.get('Content-Type')?.split(';')[0]===RESULT_BINARY_MEDIA){
        const expected=response.headers.get('X-Content-SHA256');
        const digest='sha256:'+Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes))).map(v=>v.toString(16).padStart(2,'0')).join('');
        if(expected!==digest)throw new APIError('API_PROTOCOL_INVALID');
        value=await decodeResultPageAsync(bytes,controller.signal);
      }else if(response.headers.get('Content-Type')?.split(';')[0]==='application/json'){
        value=JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(bytes)) as ResultSlice;
      }else throw new APIError('API_PROTOCOL_INVALID');
      controller.signal.throwIfAborted();
      if(token!==this.getToken()){this.resultCache.clear();throw new APIError('API_IDENTITY_CHANGED');}
      if(value.result_id!==id||!Array.isArray(value.rows)||value.rows.length>1000||!value.provenance)throw new APIError('API_PROTOCOL_INVALID');
      const etag=response.headers.get('ETag');
      if(etag){this.resultCache.delete(key);this.resultCache.set(key,{etag,value:structuredClone(value),bytes:length});while(this.resultCache.size>2||Array.from(this.resultCache.values()).reduce((sum,item)=>sum+item.bytes,0)>MAX_RESULT_BYTES*2)this.resultCache.delete(this.resultCache.keys().next().value!);}
      observe?.({receivedBytes:length,decodedBytes:length,decodeMs:performance.now()-decodeStarted,elapsedMs:performance.now()-started,cacheValidated:false});
      return value;
    }catch(error){this.resultCache.clear();controller.abort();throw error;}
    finally{clearTimeout(timer);signal?.removeEventListener('abort',abort);}
  }
}
