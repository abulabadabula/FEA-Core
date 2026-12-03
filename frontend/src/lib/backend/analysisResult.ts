import type { FEAApi } from './api';
import { APIError } from './api.ts';
import type { AnalysisJob, JobResponse, RevisionDetail, ResultOverview, ModalOverview, ResultManifest, ResultDescriptor, ResultPresentation } from './contracts';

export function analysisJobResponse(job: AnalysisJob): JobResponse {
  const path = `/api/v1/projects/${encodeURIComponent(job.project_id)}/analysis-jobs/${encodeURIComponent(job.job_id)}`;
  return { ...job, links: {
    status: path,
    events: path + '/events',
    event_history: path + '/event-history',
    cancel: path + '/cancel',
    result: path + '/result',
  } };
}

export function indexResultDescriptors(jobs: readonly AnalysisJob[], descriptors: ResultDescriptor[]): Map<string, ResultDescriptor> {
  const requested = new Map(jobs.map(job => [job.job_id, job]));
  const available = new Map<string, ResultDescriptor>();
  if (!Array.isArray(descriptors) || descriptors.length > requested.size) throw new APIError('RESULT_BINDING_INVALID');
  for (const descriptor of descriptors) {
    const job = descriptor && requested.get(descriptor.job_id);
    if (!job || available.has(job.job_id) || descriptor.plan_id !== job.plan_id || descriptor.revision_id !== job.revision_id ||
        !descriptor.result_id || !descriptor.attempt_id || !['modal', 'linear_static'].includes(descriptor.analysis)) {
      throw new APIError('RESULT_BINDING_INVALID');
    }
    available.set(job.job_id, descriptor);
  }
  return available;
}

export type LoadedAnalysisResult = { kind: 'modal'; overview: ModalOverview; manifest: ResultManifest } | { kind: 'linear_static'; overview: ResultOverview; manifest: ResultManifest };
function bindPresentation(job: AnalysisJob, revision: RevisionDetail, value: ResultPresentation, descriptor?: ResultDescriptor): LoadedAnalysisResult {
  const { overview, manifest } = value;
  const modal = 'analysis' in overview && overview.analysis === 'modal';
  const analysis = modal ? 'modal' : 'linear_static';
  if (!overview.result_id || !overview.attempt_id || overview.job_id !== job.job_id ||
      revision.metadata.revision_id !== job.revision_id || overview.revision_id !== job.revision_id ||
      overview.plan_id !== job.plan_id || overview.provenance.plan_hash !== job.plan_hash ||
      overview.provenance.revision_hash !== revision.metadata.content_hash ||
      manifest.result_id !== overview.result_id || manifest.revision_id !== job.revision_id ||
      manifest.plan_id !== job.plan_id || manifest.attempt_id !== overview.attempt_id ||
      (descriptor && (descriptor.result_id !== overview.result_id || descriptor.attempt_id !== overview.attempt_id || descriptor.analysis !== analysis)))
    throw new APIError('RESULT_BINDING_INVALID');
  if (modal) {
    if (overview.provenance.summary.shape_is_physical_displacement !== false) throw new APIError('RESULT_BINDING_INVALID');
    return { kind: 'modal', overview, manifest };
  }
  if (!('summary' in overview)) throw new APIError('RESULT_BINDING_INVALID');
  return { kind: 'linear_static', overview, manifest };
}

export async function loadRunPresentations(
  api: Pick<FEAApi, 'resultPresentations'>, project: string, jobs: readonly AnalysisJob[],
  revision: RevisionDetail, signal: AbortSignal, descriptor?: ResultDescriptor,
): Promise<Map<string, LoadedAnalysisResult>> {
  const byId = new Map(jobs.map(job => [job.job_id, job]));
  if (jobs.length > 5 || byId.size !== jobs.length ||
      jobs.some(job => job.project_id !== project || job.revision_id !== revision.metadata.revision_id || job.state !== 'succeeded' || (job.kind ?? 'analysis') !== 'analysis'))
    throw new APIError('RESULT_BINDING_INVALID');
  if (!jobs.length) return new Map();
  const values = await api.resultPresentations(project, revision.metadata.revision_id, [...byId.keys()], signal);
  signal.throwIfAborted();
  if (!Array.isArray(values) || values.length > jobs.length) throw new APIError('RESULT_BINDING_INVALID');
  const loaded = new Map<string, LoadedAnalysisResult>();
  for (const value of values) {
    const id = value?.overview?.job_id;
    const job = byId.get(id);
    if (!job || loaded.has(id) || !value.manifest) throw new APIError('RESULT_BINDING_INVALID');
    loaded.set(id, bindPresentation(job, revision, value, descriptor));
  }
  return loaded;
}

export async function loadAnalysisResult(
  api: Pick<FEAApi, 'resultDescriptor' | 'modalSummary' | 'summary' | 'manifest'> &
    Partial<Pick<FEAApi, 'resultPresentations'>>, project: string, job: AnalysisJob,
  revision: RevisionDetail, signal: AbortSignal, knownDescriptor?: ResultDescriptor,
): Promise<LoadedAnalysisResult> {
  if ((job.kind ?? 'analysis') !== 'analysis') throw new APIError('RESULT_KIND_REQUIRES_TYPED_WORKFLOW');
  if (api.resultPresentations && job.state === 'succeeded') {
    let loaded: Map<string, LoadedAnalysisResult> | undefined;
    try {
      loaded = await loadRunPresentations({ resultPresentations: api.resultPresentations.bind(api) }, project, [job], revision, signal, knownDescriptor);
    } catch (error) {
      // A frontend deployed ahead of its backend can still use the original routes.
      if (!(error instanceof APIError) || error.status !== 404) throw error;
    }
    if (loaded) {
      const item = loaded.get(job.job_id);
      if (!item) throw new APIError('RESOURCE_NOT_FOUND', 404);
      return item;
    }
  }
  const descriptor = knownDescriptor ?? await api.resultDescriptor(project, job.job_id, signal);
  if (!['modal', 'linear_static'].includes(descriptor.analysis) || descriptor.job_id !== job.job_id ||
      descriptor.revision_id !== job.revision_id || descriptor.plan_id !== job.plan_id) throw new APIError('RESULT_BINDING_INVALID');
  const [overview, manifest] = await Promise.all([
    descriptor.analysis === 'modal' ? api.modalSummary(project, descriptor.result_id, signal) : api.summary(project, job.job_id, signal),
    api.manifest(project, descriptor.result_id, signal),
  ]);
  return bindPresentation(job, revision, { overview, manifest }, descriptor);
}
