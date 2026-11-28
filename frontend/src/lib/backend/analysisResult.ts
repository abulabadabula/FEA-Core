import type { FEAApi } from './api';
import { APIError } from './api.ts';
import type { AnalysisJob, JobResponse, RevisionDetail, ResultOverview, ModalOverview, ResultManifest, ResultDescriptor } from './contracts';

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
export async function loadAnalysisResult(api: Pick<FEAApi, 'resultDescriptor' | 'modalSummary' | 'summary' | 'manifest'>, project: string, job: JobResponse, revision: RevisionDetail, signal: AbortSignal, knownDescriptor?: ResultDescriptor): Promise<LoadedAnalysisResult> {
  if ((job.kind ?? 'analysis') !== 'analysis') throw new APIError('RESULT_KIND_REQUIRES_TYPED_WORKFLOW');
  const descriptor = knownDescriptor ?? await api.resultDescriptor(project, job.job_id, signal);
  if (!['modal', 'linear_static'].includes(descriptor.analysis)) throw new APIError('RESULT_BINDING_INVALID');
  if (descriptor.job_id !== job.job_id || descriptor.revision_id !== job.revision_id || descriptor.plan_id !== job.plan_id) throw new APIError('RESULT_BINDING_INVALID');
  const [overview, manifest] = await Promise.all([
    descriptor.analysis === 'modal' ? api.modalSummary(project, descriptor.result_id, signal) : api.summary(project, job.job_id, signal),
    api.manifest(project, descriptor.result_id, signal),
  ]);
  if (overview.result_id !== descriptor.result_id || overview.job_id !== job.job_id || overview.revision_id !== job.revision_id || overview.plan_id !== job.plan_id || overview.attempt_id !== descriptor.attempt_id || overview.provenance.plan_hash !== job.plan_hash || overview.provenance.revision_hash !== revision.metadata.content_hash || manifest.result_id !== descriptor.result_id || manifest.revision_id !== job.revision_id || manifest.plan_id !== job.plan_id || manifest.attempt_id !== descriptor.attempt_id) throw new APIError('RESULT_BINDING_INVALID');
  if (descriptor.analysis === 'modal') {
    const modal = overview as ModalOverview;
    if (modal.analysis !== 'modal' || modal.provenance.summary.shape_is_physical_displacement !== false) throw new APIError('RESULT_BINDING_INVALID');
    return { kind: 'modal', overview: modal, manifest };
  }
  return { kind: 'linear_static', overview: overview as ResultOverview, manifest };
}
