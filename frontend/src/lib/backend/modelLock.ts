import { APIError, MAX_RESULT_DESCRIPTOR_JOBS } from './api.ts';
import { indexResultDescriptors } from './analysisResult.ts';
import type { FEAApi } from './api';
import type { AnalysisJob, ResultDescriptor } from './contracts';

export interface ModelResultState { active: number; results: string[]; unsupported: boolean; jobs: AnalysisJob[]; available: { job: AnalysisJob; descriptor: ResultDescriptor }[] }
export class ModelLockService {
  private api: FEAApi; private project: string; private model: string; private cloud: boolean;
  constructor(api: FEAApi, project: string, model: string, cloud: boolean) { this.api = api; this.project = project; this.model = model; this.cloud = cloud; }
  private async read<T>(work: () => Promise<T>, signal: AbortSignal) {
    signal.throwIfAborted(); return work();
  }
  async inspect(signal: AbortSignal, firstResultOnly = false, preferredRevision?: string): Promise<ModelResultState> {
    const revisions = new Set<string>(), seen = new Set<string>(); let before: string | undefined;
    for (let page = 0; ; page++) {
      if (page >= 5) throw new Error('MODEL_LOCK_HISTORY_LIMIT');
      const value = await this.read(() => this.api.modelRevisions(this.project, this.model, before, signal), signal);
      if (!Array.isArray(value.items) || value.items.length > 100 || value.items.some(r => r.model_id !== this.model)) throw new Error('API_MODEL_BINDING_INVALID');
      value.items.forEach(r => revisions.add(r.revision_id));
      if (!value.next_cursor) break;
      if (seen.has(value.next_cursor)) throw new Error('API_CURSOR_STALLED'); seen.add(value.next_cursor); before = value.next_cursor;
    }
    const jobs = []; seen.clear(); let cursor: string | undefined;
    for (let page = 0; ; page++) {
      if (page >= 5) throw new Error('MODEL_LOCK_HISTORY_LIMIT');
      const value = await this.read(() => this.api.modelAnalysisJobs(this.project, cursor, signal), signal);
      if (!Array.isArray(value.items) || value.items.length > 100 || value.items.some(j => j.project_id !== this.project)) throw new Error('API_JOB_BINDING_INVALID');
      jobs.push(...value.items.filter(j => revisions.has(j.revision_id)));
      if (!value.next_cursor) break;
      if (seen.has(value.next_cursor)) throw new Error('API_CURSOR_STALLED'); seen.add(value.next_cursor); cursor = value.next_cursor;
    }
    jobs.sort((a, b) => Number(b.revision_id === preferredRevision) - Number(a.revision_id === preferredRevision) || (b.created_at ?? '').localeCompare(a.created_at ?? ''));
    const result: ModelResultState = { active: jobs.filter(j => !['succeeded', 'failed', 'cancelled'].includes(j.state)).length, results: [], unsupported: false, jobs, available: [] };
    const succeeded = jobs.filter(job => job.state === 'succeeded');
    result.unsupported = succeeded.some(job => !['analysis', 'result_export', 'spectrum_export'].includes(job.kind ?? 'analysis'));
    const candidates = succeeded.filter(job => (job.kind ?? 'analysis') === 'analysis');
    for (let offset = 0; offset < candidates.length; offset += MAX_RESULT_DESCRIPTOR_JOBS) {
      const group = candidates.slice(offset, offset + MAX_RESULT_DESCRIPTOR_JOBS);
      const descriptors = await this.read(() => this.api.resultDescriptors(this.project, group.map(job => job.job_id), signal), signal);
      signal.throwIfAborted();
      const available = indexResultDescriptors(group, descriptors);
      for (const job of group) {
        const descriptor = available.get(job.job_id);
        if (!descriptor) continue;
        if (!result.results.includes(descriptor.result_id)) result.results.push(descriptor.result_id);
        result.available.push({ job, descriptor });
        if (firstResultOnly) return result;
      }
    }
    return result;
  }
  async unlock(signal: AbortSignal, progress: (done: number, total: number) => void): Promise<void> {
    const initial = await this.inspect(signal);
    if (initial.active) throw new Error('MODEL_ANALYSIS_RUNNING');
    if (initial.unsupported) throw new Error('MODEL_HAS_TYPED_RESULTS');
    if (initial.results.length > 50) throw new Error('MODEL_UNLOCK_RESULT_LIMIT');
    progress(0, initial.results.length);
    for (let i = 0; i < initial.results.length; i++) {
      signal.throwIfAborted();
      try { await this.api.deleteAnalysisResult(this.project, initial.results[i], signal); }
      catch (failure) { if (!(failure instanceof APIError && failure.status === 404)) throw failure; }
      progress(i + 1, initial.results.length);
    }
    const final = await this.inspect(signal);
    if (final.active || final.results.length || final.unsupported) throw new Error('MODEL_UNLOCK_NOT_CONFIRMED');
  }
}
