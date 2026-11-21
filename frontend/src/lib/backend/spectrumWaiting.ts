import type { FEAApi } from './api';
import type { FrozenPlan, JobResponse, SpectrumWaitingStatus, SpectrumWaitingSubmission } from './contracts';
import { canonical } from '../../features/fea/shared/modalView.ts';
import { parseSpectrum } from './spectrumView.ts';

type Store = Pick<Storage, 'getItem' | 'setItem'>;
export type WaitingDraft = { text: string; wall: string; memory: string };
export type WaitingPending = { version: 1; scope: string; body: string; key: string; jobId: string | null; attempted?: boolean; rejected?: boolean };
const uuid = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i;
export const emptyWaitingDraft = (): WaitingDraft => ({ text: '', wall: '', memory: '' });
const bytes = (text: string) => new TextEncoder().encode(text).length;
export function readWaitingDraft(store: Store, scope: string): WaitingDraft {
  const raw = store.getItem(scope + ':draft');
  if (!raw) return emptyWaitingDraft();
  if (bytes(raw) > 1049600) throw new Error('SPECTRUM_WAIT_STORAGE_INVALID');
  const v = JSON.parse(raw);
  if (v?.scope !== scope || v.version !== 1 || !v.draft || typeof v.draft.text !== 'string' || bytes(v.draft.text) > 1048576 || typeof v.draft.wall !== 'string' || v.draft.wall.length > 16 || typeof v.draft.memory !== 'string' || v.draft.memory.length > 16) throw new Error('SPECTRUM_WAIT_STORAGE_INVALID');
  return v.draft;
}
export function saveWaitingDraft(store: Store, scope: string, draft: WaitingDraft): void {
  const raw = JSON.stringify({ version: 1, scope, draft });
  readWaitingDraft({ getItem: () => raw, setItem: () => {} }, scope);
  store.setItem(scope + ':draft', raw);
}
export function readWaitingPending(store: Store, scope: string): WaitingPending | null {
  const raw = store.getItem(scope + ':submission');
  if (!raw) return null;
  if (bytes(raw) > 2099200) throw new Error('SPECTRUM_WAIT_STORAGE_INVALID');
  const v = JSON.parse(raw) as WaitingPending;
  if (!v || v.version !== 1 || v.scope !== scope || typeof v.body !== 'string' || bytes(v.body) > 2097152 || !uuid.test(v.key) || (v.jobId !== null && !uuid.test(v.jobId))) throw new Error('SPECTRUM_WAIT_STORAGE_INVALID');
  if ((v.attempted !== undefined && typeof v.attempted !== 'boolean') || (v.rejected !== undefined && typeof v.rejected !== 'boolean') || (v.rejected && (!v.attempted || v.jobId !== null))) throw new Error('SPECTRUM_WAIT_STORAGE_INVALID');
  const body = JSON.parse(v.body) as SpectrumWaitingSubmission;
  parseSpectrum(JSON.stringify(body.settings));
  if (!/^sha256:[a-f0-9]{64}$/.test(body.expected_plan_hash) || !Number.isInteger(body.wall_time_seconds) || body.wall_time_seconds < 1 || body.wall_time_seconds > 120 || !Number.isInteger(body.memory_mib) || body.memory_mib < 32 || body.memory_mib > 2048) throw new Error('SPECTRUM_WAIT_STORAGE_INVALID');
  return v;
}
export function prepareWaitingPending(store: Store, scope: string, body: SpectrumWaitingSubmission, key: () => string, restart?: SpectrumWaitingStatus): WaitingPending {
  let previous = readWaitingPending(store, scope);
  const serialized = JSON.stringify(body);
  if (restart) {
    if (!previous?.jobId || restart.job.job_id !== previous.jobId || !['failed', 'cancelled'].includes(restart.job.state)) throw new Error('SPECTRUM_WAIT_RECOVERY_BINDING_INVALID');
    previous = null;
  }
  if (previous?.body === serialized) return previous;
  if (previous && !previous.jobId && !previous.rejected) throw new Error('SPECTRUM_WAIT_RECOVERY_REQUIRED');
  const value: WaitingPending = { version: 1, scope, body: serialized, key: key(), jobId: null, attempted: false, rejected: false };
  const raw = JSON.stringify(value);
  readWaitingPending({ getItem: () => raw, setItem: () => {} }, scope);
  store.setItem(scope + ':submission', raw);
  return value;
}
export function finishWaitingPending(store: Store, scope: string, key: string, jobId: string): WaitingPending {
  const previous = readWaitingPending(store, scope);
  if (!previous || previous.key !== key || !uuid.test(jobId) || (previous.jobId !== null && previous.jobId !== jobId)) throw new Error('SPECTRUM_WAIT_RECOVERY_BINDING_INVALID');
  const value = { ...previous, jobId, rejected: false };
  store.setItem(scope + ':submission', JSON.stringify(value)); return value;
}
export function checkWaitingPlan(plan: FrozenPlan, parent: JobResponse, project: string): void {
  if ((parent.kind ?? 'analysis') !== 'analysis' || parent.project_id !== project || plan.plan.request.kind !== 'modal' || !plan.plan.execution?.modal || plan.plan.plan_id !== parent.plan_id || plan.plan.plan_hash !== parent.plan_hash || plan.plan.revision_id !== parent.revision_id) throw new Error('SPECTRUM_WAIT_PARENT_INVALID');
}
export function checkWaitingStatus(v: SpectrumWaitingStatus, parent: JobResponse, id?: string, plan?: FrozenPlan): void {
  if (v.job.kind !== 'response_spectrum' || v.job.project_id !== parent.project_id || (id && v.job.job_id !== id) || v.job.plan_id !== parent.plan_id || v.job.plan_hash !== parent.plan_hash || v.job.revision_id !== parent.revision_id || v.dependency.source_job_id !== parent.job_id || v.dependency.source_plan_hash !== parent.plan_hash || v.dependency.query.modal.revision_id !== parent.revision_id || (v.resolved && canonical(v.resolved.query) !== canonical(v.dependency.query)) || (v.job.state === 'succeeded' && (!v.resolved || !v.output))) throw new Error('SPECTRUM_WAIT_STATUS_INVALID');
  if (plan) {
    checkWaitingPlan(plan, parent, parent.project_id);
    const frozen = plan.plan.execution!.modal!, ref = v.dependency.query.modal;
    if (canonical(ref.input) !== canonical(frozen.analysis) || ref.mass_hash !== frozen.mass_hash || ref.dependency_hash !== frozen.modal_dependency_hash || ref.compiled_hash !== frozen.compiled_hash || ref.implementation_hash !== frozen.runtime_source_hash || ref.mesh_hash !== (plan.plan.execution?.mesh?.mesh_hash ?? null)) throw new Error('SPECTRUM_WAIT_PARENT_INVALID');
  }
}
export async function resolveWaitingHistory(api: Pick<FEAApi, 'spectrumDependencyStatus' | 'job' | 'revision' | 'frozenPlan'>, project: string, selected: JobResponse, dimension: 2 | 3, signal: AbortSignal) {
  const waiting = await api.spectrumDependencyStatus(project, selected.job_id, signal);
  const parent = await api.job(project, waiting.dependency.source_job_id, signal);
  checkWaitingStatus(waiting, parent, selected.job_id);
  if (selected.kind !== 'response_spectrum' || (['project_id', 'plan_id', 'plan_hash', 'revision_id'] as const).some(k => selected[k] !== waiting.job[k])) throw new Error('SPECTRUM_WAIT_STATUS_INVALID');
  const [revision, plan] = await Promise.all([api.revision(project, parent.revision_id, signal), api.frozenPlan(project, parent.plan_id, signal)]);
  signal.throwIfAborted(); checkWaitingPlan(plan, parent, project); checkWaitingStatus(waiting, parent, selected.job_id, plan);
  if (revision.metadata.revision_id !== parent.revision_id || revision.metadata.content_hash !== plan.plan.revision_hash || revision.canonical_model.dimension !== dimension) throw new Error('SPECTRUM_WAIT_PARENT_INVALID');
  return { waiting, parent, revision, plan };
}

// Hold the origin-wide scope Web Lock through send and acknowledgement.
export function beginWaitingAttempt(store: Store, scope: string, key: string): boolean {
  const previous = readWaitingPending(store, scope);
  if (!previous || previous.key !== key) throw new Error('SPECTRUM_WAIT_RECOVERY_BINDING_INVALID');
  const mayReject = previous.attempted === false || previous.rejected === true;
  store.setItem(scope + ':submission', JSON.stringify({ ...previous, attempted: true, rejected: false }));
  return mayReject;
}
export function rejectWaitingAttempt(store: Store, scope: string, key: string): void {
  const previous = readWaitingPending(store, scope);
  if (!previous || previous.key !== key || previous.jobId !== null) throw new Error('SPECTRUM_WAIT_RECOVERY_BINDING_INVALID');
  store.setItem(scope + ':submission', JSON.stringify({ ...previous, attempted: true, rejected: true }));
}

// Authorization/not-found errors may occur after commit during the final status read.
export function waitingRejectionIsDefinite(code: string, status: number): boolean {
  return status >= 400 && status < 500 && [
    'REQUEST_SCHEMA_INVALID', 'JSON_INVALID', 'IDEMPOTENCY_KEY_INVALID',
    'SPECTRUM_REVIEW_CONFLICT', 'SPECTRUM_DEPENDENCY_FAILED', 'PLAN_LIMITS_CHANGED',
  ].includes(code);
}
