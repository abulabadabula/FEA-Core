import { APIError, type FEAApi } from '../../../lib/backend/api.ts';
import type { AnalysisJob, JobResponse, ModalOverview, ResultOverview, ResultDescriptor, ResultManifest, RevisionDetail } from '../../../lib/backend/contracts';
import { analysisJobResponse, indexResultDescriptors, loadAnalysisResult, loadRunPresentations } from '../../../lib/backend/analysisResult.ts';
import { StaticResultPool, RESULT_SET_LIMITS } from './staticResultPool.ts';
import { ModalResultPool } from './modalResultPool.ts';

export interface StaticCaseRecord { job: JobResponse; revision: RevisionDetail; overview: ResultOverview; manifest: ResultManifest }
type CaseRecord = Omit<StaticCaseRecord, 'overview'> & { overview: ResultOverview | ModalOverview };
const caseIdsOf = ({ overview }: CaseRecord) => 'summary' in overview ? overview.summary.case_ids : [overview.provenance.summary.case_id];
const caseKind = ({ overview }: CaseRecord) => 'summary' in overview ? 'linear_static' as const : 'modal' as const;
export class StaticCaseResults {
  readonly pool: StaticResultPool;
  readonly modalPool = new ModalResultPool();
  private records = new Map<string, CaseRecord>();
  private selected: CaseRecord[] = [];
  private currentJob = '';
  private api: FEAApi; private project: string; private revision: RevisionDetail;
  constructor(api: FEAApi, project: string, revision: RevisionDetail, cloud: boolean) {
    this.api = api; this.project = project; this.revision = revision;
    this.pool = new StaticResultPool(api, project, revision.metadata.revision_id, cloud);
  }
  remember(record: CaseRecord, preferred = false) {
    const { job, overview, manifest, revision } = record;
    if (revision.metadata.revision_id !== job.revision_id) throw new Error('RESULT_BINDING_INVALID');
    const ids = caseIdsOf(record);
    if (job.project_id !== this.project || job.state !== 'succeeded' || (job.kind ?? 'analysis') !== 'analysis' || job.revision_id !== this.revision.metadata.revision_id || revision.metadata.content_hash !== this.revision.metadata.content_hash || overview.job_id !== job.job_id || overview.revision_id !== job.revision_id || overview.plan_id !== job.plan_id || overview.provenance.plan_hash !== job.plan_hash || overview.provenance.revision_hash !== revision.metadata.content_hash || manifest.result_id !== overview.result_id || !Array.isArray(ids) || !ids.length || ids.some(id => typeof id !== 'string' || !id)) throw new Error('RESULT_BINDING_INVALID');
    const caseIds = new Set([...this.records.values(), record].flatMap(r => caseIdsOf(r).map(id => JSON.stringify([caseKind(r), id]))));
    if ((!this.records.has(job.job_id) && this.records.size >= RESULT_SET_LIMITS.results) || caseIds.size > RESULT_SET_LIMITS.results || new TextEncoder().encode(JSON.stringify(overview)).length > 1048576) throw new Error('RESULT_SET_CAPACITY_EXCEEDED');
    this.records.set(job.job_id, record);
    if (preferred) this.currentJob = job.job_id;
  }
  metadata(id: string) { return this.records.get(id); }
  cached(id: string) {
    const record = this.records.get(id);
    return record && (!('summary' in record.overview) || this.pool.get(record.overview, record.manifest)) ? record : null;
  }
  options() {
    const seen = new Set<string>();
    const current = this.records.get(this.currentJob);
    return [...(current ? [current] : []), ...this.selected, ...this.records.values()].filter(r => !!this.cached(r.job.job_id)).flatMap(record => caseIdsOf(record).flatMap(caseId => {
      const kind = caseKind(record), key = JSON.stringify([kind, caseId]);
      if (seen.has(key)) return []; seen.add(key);
      return [{ jobId: record.job.job_id, caseId, kind, resultId: record.overview.result_id }];
    }));
  }
  private async findJobs(signal: AbortSignal, inspected?: AnalysisJob[]) {
    if (inspected) {
      if (inspected.length > 100) throw new Error('RESULT_SET_HISTORY_LIMIT');
      if (inspected.some(job => job.project_id !== this.project)) throw new Error('RESULT_BINDING_INVALID');
      return inspected.filter(job => job.state === 'succeeded' && (job.kind ?? 'analysis') === 'analysis' && job.revision_id === this.revision.metadata.revision_id);
    }
    const jobs = new Map<string, JobResponse>();
    let cursor: string | undefined; const cursors = new Set<string>();
    for (let pageNumber = 0; ; pageNumber++) {
      if (pageNumber >= 4) throw new Error('RESULT_SET_HISTORY_LIMIT');
      const page = await this.pool.read(() => this.api.jobs(this.project, cursor, signal), signal);
      signal.throwIfAborted();
      if (!Array.isArray(page.items) || page.items.length > 25 || page.items.some(j => j.project_id !== this.project)) throw new Error('RESULT_BINDING_INVALID');
      for (const job of page.items) if (job.state === 'succeeded' && (job.kind ?? 'analysis') === 'analysis' && job.revision_id === this.revision.metadata.revision_id) jobs.set(job.job_id, job as JobResponse);
      if (!page.next_cursor) break;
      if (cursors.has(page.next_cursor)) throw new Error('API_CURSOR_STALLED');
      cursors.add(page.next_cursor); cursor = page.next_cursor;
    }
    return [...jobs.values()];
  }
  async loadRunMetadata(jobs: AnalysisJob[], signal: AbortSignal) {
    const missing = jobs.filter(job => !this.records.has(job.job_id));
    if (!missing.length || typeof this.api.resultPresentations !== 'function') return;
    let loaded;
    try {
      loaded = await loadRunPresentations(this.api, this.project, missing, this.revision, signal);
    } catch (error) {
      // Older backends and large metadata sets still support automatic loading with individual requests.
      if (error instanceof APIError && (error.status === 404 || error.code === 'QUERY_TOO_LARGE')) return;
      throw error;
    }
    for (const job of missing) {
      const presentation = loaded.get(job.job_id);
      if (presentation) this.remember({ job: analysisJobResponse(job), revision: this.revision, ...presentation });
    }
  }
  async loadAll(signal: AbortSignal, onProgress: (ready: number, total: number) => void, inspected?: AnalysisJob[]) {
    const jobs = await this.findJobs(signal, inspected);
    if (jobs.length <= 5) await this.loadRunMetadata(jobs, signal);
    const records: CaseRecord[] = [], cases = new Set<string>();
    // Keep the result the owner explicitly opened; fill other cases with their latest success.
    const current = this.records.get(this.currentJob);
    const candidates: AnalysisJob[] = [
      ...(current ? [current.job] : []),
      ...jobs.sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at)),
      ...[...this.records.values()].map(record => record.job),
    ];
    const uncached = jobs.filter(job => !this.records.has(job.job_id));
    const available = uncached.length ? indexResultDescriptors(uncached, await this.pool.read(
      () => this.api.resultDescriptors(this.project, uncached.map(job => job.job_id), signal), signal
    )) : new Map<string, ResultDescriptor>();
    const visited = new Set<string>();
    for (const job of candidates) {
      signal.throwIfAborted(); if (visited.has(job.job_id)) continue; visited.add(job.job_id);
      let record = this.records.get(job.job_id);
      if (!record) {
        const descriptor = available.get(job.job_id);
        if (!descriptor) continue;
        const loaded = await loadAnalysisResult(this.api, this.project, job, this.revision, signal, descriptor);
        record = { job: analysisJobResponse(job), revision: this.revision, overview: loaded.overview, manifest: loaded.manifest };
      }
      const kind = caseKind(record);
      const added = caseIdsOf(record).map(id => JSON.stringify([kind, id])).filter(id => !cases.has(id));
      if (!added.length) continue;
      if (records.length >= RESULT_SET_LIMITS.results || cases.size + added.length > RESULT_SET_LIMITS.results) throw new Error('RESULT_SET_CAPACITY_EXCEEDED');
      this.remember(record);
      added.forEach(id => cases.add(id)); records.push(record);
    }
    this.selected = records; onProgress(0, records.length);
    let ready = 0;
    const loadRecords = async (group: CaseRecord[]) => {
      for (const { overview, manifest } of group) {
        signal.throwIfAborted();
        if ('summary' in overview) await this.pool.load(overview, manifest);
        else await this.modalPool.preload(this.api, this.project, this.revision, overview, signal);
        signal.throwIfAborted();
        onProgress(++ready, records.length);
      }
    };
    // The pools enforce their own capacity limits and share the API request budget.
    const outcomes = await Promise.allSettled([
      loadRecords(records.filter(record => 'summary' in record.overview)),
      loadRecords(records.filter(record => !('summary' in record.overview))),
    ]);
    const failed = outcomes.find(outcome => outcome.status === 'rejected');
    if (failed) throw failed.reason;
    return ready;
  }
  dispose() { this.pool.dispose(); this.modalPool.dispose(); this.records.clear(); this.selected = []; }
}
