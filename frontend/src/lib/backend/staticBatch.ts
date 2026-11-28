import { APIError } from './api.ts';
import type { AnalysisJob, FrozenPlan, JobResponse, PrescribedDisplacement, ModalInput } from './contracts';
import { staticPlanChoice } from './planParameters.ts';

export const MAX_BATCH_CASES = 5;
export const CLOUD_BATCH_SUBMISSION_INTERVAL = 0;
const uuid = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i;
const hash = /^sha256:[0-9a-f]{64}$/i;
const jobStates = new Set(['queued', 'running', 'retry_wait', 'cancel_requested', 'succeeded', 'failed', 'cancelled']);
const terminal = new Set(['succeeded', 'failed', 'cancelled']);
const safeFirstRejections = new Set(['PLAN_EXPIRED', 'PLAN_LIMITS_CHANGED', 'QUEUE_BUDGET_EXCEEDED', 'CLOUD_QUOTA_EXHAUSTED', 'CLOUD_RESOURCE_QUOTA_EXHAUSTED', 'CLOUD_ANALYSIS_PAUSED', 'CLOUD_PROFILE_MISMATCH', 'FREE_TIER_QUOTA_EXHAUSTED']);
export type BatchEntryState = JobResponse['state'] | 'reviewed' | 'submitting' | 'uncertain' | 'rejected';
export interface BatchEntry {
  observedElapsedMs?: number;
  kind?: 'linear_static' | 'modal';
  caseId: string; planId: string; planHash: string; expiresAt: string;
  key: string; attempted: boolean; jobId: string | null; state: BatchEntryState; sequence: number;
}
export interface StaticBatch {
  serverManaged?: boolean;
  serverPending?: boolean;
  startedAt?: number;
  preparationMs?: number;
  version: 1; id: string; scope: string; revisionId: string; revisionHash: string;
  choice: string; status: 'reviewed' | 'running' | 'paused' | 'completed'; error: string;
  lastSubmissionAt: number; entries: BatchEntry[];
}
// Modal parameters belong to the immutable source/revision and plan hash, not the recovery journal.
export const staticBatchChoice = (ids: string[], engine: string, prescribed: PrescribedDisplacement[] = [], modal?: ModalInput) => JSON.stringify(modal ? [ids, staticPlanChoice('', engine, prescribed), ['modal', modal.case_id]] : [ids, staticPlanChoice('', engine, prescribed)]);
export function selectedBatchCases(ids: string[]): string[] {
  if (ids.length < 1 || ids.length > MAX_BATCH_CASES || new Set(ids).size !== ids.length || ids.some(id => !id || id.length > 128)) throw new APIError('BATCH_CASE_SELECTION_INVALID');
  return [...ids];
}
export function validateBatchPlan(plan: FrozenPlan, batch: Pick<StaticBatch, 'revisionId' | 'revisionHash'>, entry: Pick<BatchEntry, 'caseId' | 'planId' | 'planHash' | 'expiresAt' | 'kind'>): void {
  if (plan.plan.plan_id !== entry.planId || plan.plan.plan_hash !== entry.planHash || plan.plan.revision_id !== batch.revisionId || plan.plan.revision_hash !== batch.revisionHash || !Number.isFinite(Date.parse(plan.expires_at)) || Date.parse(plan.expires_at) !== Date.parse(entry.expiresAt) || plan.plan.request.kind !== (entry.kind ?? 'linear_static') || plan.plan.request.case_ids.length !== 1 || plan.plan.request.case_ids[0] !== entry.caseId) throw new APIError('BATCH_PLAN_BINDING_INVALID');
}
export function createStaticBatch(scope: string, choice: string, ids: string[], plans: FrozenPlan[]): StaticBatch {
  selectedBatchCases(ids);
  if (plans.length !== ids.length) throw new APIError('BATCH_PLAN_BINDING_INVALID');
  const batch: StaticBatch = { version: 1, id: crypto.randomUUID(), scope, choice,
    revisionId: plans[0].plan.revision_id, revisionHash: plans[0].plan.revision_hash,
    status: 'reviewed', error: '', lastSubmissionAt: 0,
    entries: plans.map((plan, i) => ({ kind: plan.plan.request.kind === 'modal' ? 'modal' : 'linear_static', caseId: ids[i], planId: plan.plan.plan_id, planHash: plan.plan.plan_hash,
      expiresAt: plan.expires_at, key: crypto.randomUUID(), attempted: false, jobId: null, state: 'reviewed', sequence: 0 })),
  };
  batch.entries.forEach((entry, i) => validateBatchPlan(plans[i], batch, entry));
  return parseStaticBatch(JSON.stringify(batch), scope)!;
}
/** Recovery records contain IDs/hashes only, never tokens, model data or result files. */
export function parseStaticBatch(text: string | null, scope: string): StaticBatch | null {
  if (text === null) return null;
  if (text.length > 32768) throw new APIError('BATCH_RECOVERY_INVALID');
  let b: StaticBatch;
  try { b = JSON.parse(text); } catch { throw new APIError('BATCH_RECOVERY_INVALID'); }
  if (b && (b.serverManaged !== undefined && typeof b.serverManaged !== 'boolean' ||
      b.serverPending !== undefined && typeof b.serverPending !== 'boolean' ||
      b.serverPending && !b.serverManaged ||
      b.startedAt !== undefined && (!Number.isFinite(b.startedAt) || b.startedAt < 0)))
    throw new APIError('BATCH_RECOVERY_INVALID');
  if (!b || b.version !== 1 || b.scope !== scope || !uuid.test(b.id) || !uuid.test(b.revisionId) || !hash.test(b.revisionHash) ||
      typeof b.choice !== 'string' || b.choice.length > 16384 || !['reviewed', 'running', 'paused', 'completed'].includes(b.status) || typeof b.error !== 'string' || b.error.length > 256 || !Number.isFinite(b.lastSubmissionAt) || b.lastSubmissionAt < 0 || !Array.isArray(b.entries) || b.entries.length < 1 || b.entries.length > MAX_BATCH_CASES || b.entries.some(e => !e || typeof e !== 'object') ||
      new Set(b.entries.map(e => e.caseId)).size !== b.entries.length || new Set(b.entries.map(e => e.key)).size !== b.entries.length || new Set(b.entries.map(e => e.planId)).size !== b.entries.length ||
      b.entries.some(e => !e || e.kind !== undefined && !['linear_static', 'modal'].includes(e.kind) || typeof e.caseId !== 'string' || !e.caseId || e.caseId.length > 128 || !uuid.test(e.planId) || !hash.test(e.planHash) || !Number.isFinite(Date.parse(e.expiresAt)) || !uuid.test(e.key) || typeof e.attempted !== 'boolean' || !Number.isSafeInteger(e.sequence) || e.sequence < 0 || e.jobId !== null && !uuid.test(e.jobId) || ![...jobStates, 'reviewed', 'submitting', 'uncertain', 'rejected'].includes(e.state) ||
        e.jobId !== null && (!e.attempted || !jobStates.has(e.state)) || e.jobId === null && jobStates.has(e.state) || !e.attempted && e.state !== 'reviewed' || e.attempted && e.state === 'reviewed')) throw new APIError('BATCH_RECOVERY_INVALID');
  return b;
}
export function canReplaceBatch(batch: StaticBatch | null): boolean {
  return !batch || !batch.serverPending && batch.entries.every(e => !e.attempted || e.state === 'rejected' || e.jobId !== null && terminal.has(e.state));
}
export function validateBatchJob(job: AnalysisJob, batch: StaticBatch, entry: BatchEntry, project: string): void {
  if (!uuid.test(job.job_id) || job.project_id !== project || job.revision_id !== batch.revisionId || job.plan_id !== entry.planId || job.plan_hash !== entry.planHash || entry.jobId !== null && entry.jobId !== job.job_id || job.kind !== undefined && job.kind !== 'analysis' || !jobStates.has(job.state)) throw new APIError('BATCH_JOB_BINDING_INVALID');
}
export interface BatchIO {
  project: string; signal: AbortSignal; interval: number;
  now: () => number; assertIdentity: () => void; assertCurrentSource: () => void;
  save: (batch: StaticBatch) => void;
  plan: (id: string, signal: AbortSignal) => Promise<FrozenPlan>;
  submit: (plan: FrozenPlan, key: string, signal: AbortSignal) => Promise<JobResponse>;
  job: (id: string, signal: AbortSignal) => Promise<JobResponse>;
  watch: (id: string, after: number, signal: AbortSignal, onJob: (job: JobResponse) => void, onSequence: (sequence: number) => void) => Promise<JobResponse>;
  delay: (ms: number, signal: AbortSignal) => Promise<void>;
}
/** No retries, skips or parallel submissions. An explicit resume reuses the same key. */
export async function runStaticBatch(initial: StaticBatch, io: BatchIO): Promise<StaticBatch> {
  let batch = initial;
  const check = () => { io.signal.throwIfAborted(); io.assertIdentity(); };
  const save = (next: StaticBatch) => { io.assertIdentity(); io.save(next); batch = next; };
  const update = (i: number, patch: Partial<BatchEntry>) => save({ ...batch, entries: batch.entries.map((e, index) => index === i ? { ...e, ...patch } : e) });
  try {
    check(); save({ ...batch, status: 'running', error: '' });
    for (let i = 0; i < batch.entries.length; i++) {
      check(); let entry = batch.entries[i], job: JobResponse;
      if (entry.jobId) {
        job = await io.job(entry.jobId, io.signal); check();
        validateBatchJob(job, batch, entry, io.project);
      } else {
        const plan = await io.plan(entry.planId, io.signal); check(); validateBatchPlan(plan, batch, entry);
        const recovering = entry.attempted && entry.state !== 'rejected';
        if (!recovering) {
          io.assertCurrentSource();
          if (Date.parse(plan.expires_at) <= io.now()) throw new APIError('PLAN_EXPIRED');
        }
        const wait = Math.max(0, batch.lastSubmissionAt + io.interval - io.now());
        if (wait) await io.delay(wait, io.signal);
        check();
        if (!recovering) { io.assertCurrentSource(); if (Date.parse(plan.expires_at) <= io.now()) throw new APIError('PLAN_EXPIRED'); }
        const mayReject = !entry.attempted || entry.state === 'rejected';
        save({ ...batch, lastSubmissionAt: io.now() });
        update(i, { attempted: true, state: 'submitting' }); // Durable before POST, including every retry.
        try {
          job = await io.submit(plan, entry.key, io.signal); check();
          validateBatchJob(job, batch, entry, io.project);
        } catch (error) {
          io.assertIdentity();
          update(i, { state: mayReject && error instanceof APIError && error.status >= 400 && error.status < 500 && safeFirstRejections.has(error.code) ? 'rejected' : 'uncertain' });
          throw error;
        }
        update(i, { jobId: job.job_id, state: job.state }); entry = batch.entries[i];
      }
      update(i, { state: job.state });
      if (!terminal.has(job.state)) {
        job = await io.watch(job.job_id, entry.sequence, io.signal,
          value => { check(); validateBatchJob(value, batch, batch.entries[i], io.project); if (batch.entries[i].state !== value.state) update(i, { state: value.state }); },
          sequence => { check(); update(i, { sequence }); });
        check(); validateBatchJob(job, batch, batch.entries[i], io.project); update(i, { state: job.state });
      }
      if (job.state !== 'succeeded') throw new APIError(terminal.has(job.state) ? 'BATCH_TASK_STOPPED' : 'JOB_WATCH_PAUSED');
    }
    save({ ...batch, status: 'completed', error: '' }); return batch;
  } catch (error) {
    const code = io.signal.aborted ? 'BATCH_PAUSED' : error instanceof Error && /^[A-Z_]+$/.test(error.message) ? error.message : 'BATCH_REQUEST_UNCONFIRMED';
    save({ ...batch, status: 'paused', error: code }); return batch;
  }
}
