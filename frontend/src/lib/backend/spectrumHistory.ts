import type { FEAApi } from './api';
import type { JobResponse, ModalOverview, SpectrumStatus } from './contracts';

export function checkSpectrumStatus(value: SpectrumStatus, project: string, parent: string, id: string): void {
  if (value.job.kind !== 'response_spectrum' || value.job.project_id !== project || value.job.job_id !== id || value.source.source_result_id !== parent) throw new Error('SPECTRUM_STATUS_BINDING_INVALID');
}

export async function resolveSpectrumHistory(api: Pick<FEAApi, 'spectrumStatus' | 'modalSummary' | 'job' | 'revision'>, project: string, selected: JobResponse, dimension: 2 | 3, signal: AbortSignal) {
  if (selected.kind !== 'response_spectrum' || selected.project_id !== project) throw new Error('SPECTRUM_HISTORY_BINDING_INVALID');
  const status = await api.spectrumStatus(project, selected.job_id, signal);
  checkSpectrumStatus(status, project, status.source.source_result_id, selected.job_id);
  if ((['revision_id', 'plan_id', 'plan_hash'] as const).some(k => status.job[k] !== selected[k])) throw new Error('SPECTRUM_HISTORY_BINDING_INVALID');
  const modal: ModalOverview = await api.modalSummary(project, status.source.source_result_id, signal);
  const reference = status.source.query.modal, provenance = modal.provenance;
  if (modal.result_id !== status.source.source_result_id || modal.analysis !== 'modal' || modal.quality !== 'passed' || modal.revision_id !== status.job.revision_id || modal.plan_id !== status.job.plan_id || provenance.plan_hash !== status.job.plan_hash || provenance.raw_checksum !== status.source.source_raw_checksum || reference.revision_id !== modal.revision_id || reference.compiled_hash !== provenance.compiled_hash || reference.implementation_hash !== provenance.implementation_hash || reference.mesh_hash !== (provenance.mesh?.mesh_hash ?? null) || reference.input_hash !== provenance.quality.input_hash) throw new Error('SPECTRUM_HISTORY_PARENT_INVALID');
  const [parent, revision] = await Promise.all([api.job(project, modal.job_id, signal), api.revision(project, modal.revision_id, signal)]);
  signal.throwIfAborted();
  if ((parent.kind ?? 'analysis') !== 'analysis' || parent.state !== 'succeeded' || parent.job_id !== modal.job_id || parent.project_id !== project || parent.revision_id !== modal.revision_id || parent.plan_id !== modal.plan_id || parent.plan_hash !== provenance.plan_hash || revision.metadata.revision_id !== modal.revision_id || revision.metadata.content_hash !== provenance.revision_hash) throw new Error('SPECTRUM_HISTORY_PARENT_INVALID');
  if (revision.canonical_model.dimension !== dimension) throw new Error('RESULT_DIMENSION_MISMATCH');
  return { parent, revision, modal, status };
}
