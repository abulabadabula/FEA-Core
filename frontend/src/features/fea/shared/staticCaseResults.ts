import type { FEAApi } from '../../../lib/backend/api';
import { APIError } from '../../../lib/backend/api.ts';
import type { JobResponse, ResultOverview, ResultManifest, RevisionDetail } from '../../../lib/backend/contracts';
import { loadAnalysisResult } from '../../../lib/backend/analysisResult.ts';
import { StaticResultPool, RESULT_SET_LIMITS } from './staticResultPool.ts';

export interface StaticCaseRecord { job: JobResponse; revision: RevisionDetail; overview: ResultOverview; manifest: ResultManifest }
export class StaticCaseResults {
  readonly pool: StaticResultPool;
  private records = new Map<string, StaticCaseRecord>();
  private selected: StaticCaseRecord[] = [];
  private currentJob = '';
  private api: FEAApi; private project: string; private revision: RevisionDetail;
  constructor(api: FEAApi, project: string, revision: RevisionDetail, cloud: boolean) {
    this.api = api; this.project = project; this.revision = revision;
    this.pool = new StaticResultPool(api, project, revision.metadata.revision_id, cloud);
  }
  remember(record: StaticCaseRecord, preferred = false) {
    const { job, overview, manifest, revision } = record;
    if (revision.metadata.revision_id !== job.revision_id) throw new Error('RESULT_BINDING_INVALID');
    if (job.project_id !== this.project || job.state !== 'succeeded' || (job.kind ?? 'analysis') !== 'analysis' || job.revision_id !== this.revision.metadata.revision_id || revision.metadata.content_hash !== this.revision.metadata.content_hash || overview.job_id !== job.job_id || overview.revision_id !== job.revision_id || overview.plan_id !== job.plan_id || overview.provenance.plan_hash !== job.plan_hash || overview.provenance.revision_hash !== revision.metadata.content_hash || manifest.result_id !== overview.result_id || !Array.isArray(overview.summary.case_ids) || !overview.summary.case_ids.length || overview.summary.case_ids.some(id => typeof id !== 'string' || !id)) throw new Error('RESULT_BINDING_INVALID');
    const caseIds = new Set([...this.records.values()].flatMap(r => r.overview.summary.case_ids).concat(overview.summary.case_ids));
    if ((!this.records.has(job.job_id) && this.records.size >= RESULT_SET_LIMITS.results) || caseIds.size > RESULT_SET_LIMITS.results || new TextEncoder().encode(JSON.stringify(overview)).length > 1048576) throw new Error('RESULT_SET_CAPACITY_EXCEEDED');
    this.records.set(job.job_id, record);
    if (preferred) this.currentJob = job.job_id;
  }
  cached(id: string) {
    const record = this.records.get(id);
    return record && this.pool.get(record.overview, record.manifest) ? record : null;
  }
  options() {
    const seen = new Set<string>();
    const current = this.records.get(this.currentJob);
    return [...(current ? [current] : []), ...this.selected, ...this.records.values()].filter(r => !!this.cached(r.job.job_id)).flatMap(record => record.overview.summary.case_ids.flatMap(caseId => {
      if (seen.has(caseId)) return []; seen.add(caseId);
      return [{ jobId: record.job.job_id, caseId, resultId: record.overview.result_id }];
    }));
  }
  async loadAll(signal: AbortSignal, onProgress: (ready: number, total: number) => void) {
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
    const records: StaticCaseRecord[] = [], cases = new Set<string>();
    // Keep the result the owner explicitly opened; fill other cases with their latest success.
    const current = this.records.get(this.currentJob);
    const candidates = (current ? [current.job] : []).concat([...jobs.values()].sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at)), [...this.records.values()].map(r => r.job));
    const visited = new Set<string>();
    for (const job of candidates) {
      signal.throwIfAborted(); if (visited.has(job.job_id)) continue; visited.add(job.job_id);
      let record = this.records.get(job.job_id);
      if (!record) {
        let descriptor;
        try { descriptor = await this.pool.read(() => this.api.resultDescriptor(this.project, job.job_id, signal), signal); }
        catch (failure) { if (failure instanceof APIError && failure.status === 404) continue; throw failure; }
        if (descriptor.job_id !== job.job_id || descriptor.revision_id !== job.revision_id || descriptor.plan_id !== job.plan_id) throw new Error('RESULT_BINDING_INVALID');
        if (descriptor.analysis === 'modal') continue;
        const api = {
          resultDescriptor: (...args: Parameters<FEAApi['resultDescriptor']>) => this.api.resultDescriptor(...args), modalSummary: (...args: Parameters<FEAApi['modalSummary']>) => this.api.modalSummary(...args),
          summary: (...args: Parameters<FEAApi['summary']>) => this.pool.read(() => this.api.summary(...args), signal),
          manifest: (...args: Parameters<FEAApi['manifest']>) => this.pool.read(() => this.api.manifest(...args), signal),
        };
        const loaded = await loadAnalysisResult(api, this.project, job, this.revision, signal, descriptor);
        if (loaded.kind !== 'linear_static') continue;
        record = { job, revision: this.revision, overview: loaded.overview, manifest: loaded.manifest };
      }
      const added = record.overview.summary.case_ids.filter(id => !cases.has(id));
      if (!added.length) continue;
      if (records.length >= RESULT_SET_LIMITS.results || cases.size + added.length > RESULT_SET_LIMITS.results) throw new Error('RESULT_SET_CAPACITY_EXCEEDED');
      this.remember(record);
      added.forEach(id => cases.add(id)); records.push(record);
    }
    this.selected = records; onProgress(0, records.length);
    for (let i = 0; i < records.length; i++) {
      signal.throwIfAborted(); await this.pool.load(records[i].overview, records[i].manifest); signal.throwIfAborted(); onProgress(i + 1, records.length);
    }
    return records.length;
  }
  dispose() { this.pool.dispose(); this.records.clear(); this.selected = []; }
}
