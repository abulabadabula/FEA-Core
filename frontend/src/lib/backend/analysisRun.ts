import { APIError } from './api.ts';
import { waitForVisiblePoll } from './statusPolling.ts';
import type { FEAApi } from './api';
import type { AnalysisJob, RunRequest, RunStatus } from './contracts';
import { validateBatchJob, type StaticBatch } from './staticBatch.ts';

export function runRequest(batch: StaticBatch): RunRequest {
  return { run_id: batch.id, revision_id: batch.revisionId, entries: batch.entries.map(entry => ({
    plan_id: entry.planId, expected_plan_hash: entry.planHash, idempotency_key: entry.key,
  })) };
}

export function acceptRunStatus(batch: StaticBatch, value: RunStatus, project: string, now = Date.now()): StaticBatch {
  const expected = runRequest(batch);
  if (value.request.run_id !== expected.run_id || value.request.revision_id !== expected.revision_id ||
      value.request.entries.length !== expected.entries.length ||
      expected.entries.some((entry, index) => Object.entries(entry).some(([key, wanted]) =>
        value.request.entries[index][key as keyof typeof entry] !== wanted)) ||
      value.jobs.length !== batch.entries.length)
    throw new APIError('BATCH_RUN_BINDING_INVALID');
  let unfinished = false;
  const entries = batch.entries.map((entry, index) => {
    const job = value.jobs[index];
    if (!job) {
      unfinished = true;
      if (entry.jobId) throw new APIError('BATCH_RUN_BINDING_INVALID');
      return entry;
    }
    if (unfinished) throw new APIError('BATCH_RUN_BINDING_INVALID');
    validateBatchJob(job, batch, entry, project);
    if (job.state !== 'succeeded') unfinished = true;
    const terminal = ['succeeded', 'failed', 'cancelled'].includes(job.state);
    return { ...entry, jobId: job.job_id, attempted: true, state: job.state, sequence: job.event_sequence,
      observedElapsedMs: entry.observedElapsedMs ?? (terminal && batch.startedAt ? Math.max(0, now - batch.startedAt) : undefined) };
  });
  if (value.state === 'completed' && entries.some(e => e.state !== 'succeeded')) throw new APIError('BATCH_RUN_BINDING_INVALID');
  return { ...batch, entries, serverManaged: true, serverPending: value.state === 'running',
    status: value.state === 'completed' ? 'completed' : value.state === 'paused' ? 'paused' : 'running',
    error: value.error_code ?? '' };
}

export type RunPollTiming = {
  scheduleDelayMs: number;
  clientWaitMs: number;
  requestMs: number;
  wasHidden: boolean;
};

type FollowOptions = {
  onCompleted?: (jobs: AnalysisJob[]) => void;
  onPollTiming?: (timing: RunPollTiming) => void;
  wait?: typeof waitForVisiblePoll;
};

export async function followServerRun(api: FEAApi, project: string, initial: StaticBatch,
  signal: AbortSignal, save: (batch: StaticBatch) => void,
  progress: (job: string, state: string, phase?: string | null, error?: string | null) => void,
  assertIdentity: () => void, options: FollowOptions = {}): Promise<StaticBatch> {
  const resuming = !!initial.serverManaged;
  let batch: StaticBatch = { ...initial, serverManaged: true, serverPending: true,
    startedAt: initial.startedAt ?? Date.now(), status: 'running', error: '' };
  assertIdentity(); save(batch); // Persist all request keys before the single start POST.
  try {
    let value: RunStatus;
    if (resuming) {
      try { value = await api.resumeRun(project, batch.id, signal); }
      catch (error) {
        if (!(error instanceof APIError) || error.status !== 404) throw error;
        value = await api.startRun(project, runRequest(batch), signal);
      }
    } else value = await api.startRun(project, runRequest(batch), signal);
    const started = performance.now();
    const deadline = started + 120000;
    let nextAt = started + 5000;
    const watchDeadline = AbortSignal.timeout(120000);
    const watchSignal = AbortSignal.any([signal, watchDeadline]);
    while (true) {
      signal.throwIfAborted(); assertIdentity();
      batch = acceptRunStatus(batch, value, project); save(batch);
      for (const job of value.jobs) if (job) progress(job.job_id, job.state, job.phase, job.error_code);
      if (value.state !== 'running') {
        if (value.state === 'completed') options.onCompleted?.(value.jobs.filter(job => job !== null));
        return batch;
      }
      try {
        const wasHidden = await (options.wait ?? waitForVisiblePoll)(nextAt, deadline, watchSignal);
        const dispatch = performance.now();
        let sent = dispatch;
        value = await api.runStatus(project, batch.id, watchSignal, () => {
          if (typeof document !== 'undefined' && document.hidden) throw new APIError('BATCH_TAB_HIDDEN');
          sent = performance.now();
        });
        options.onPollTiming?.({
          scheduleDelayMs: Math.max(0, dispatch - nextAt),
          clientWaitMs: sent - dispatch,
          requestMs: performance.now() - sent,
          wasHidden,
        });
        nextAt = sent + 5000;
      } catch (failure) {
        if (!signal.aborted && (watchDeadline.aborted || (failure instanceof Error && failure.message === 'JOB_WATCH_PAUSED'))) {
          throw new APIError('JOB_WATCH_PAUSED');
        }
        if (failure instanceof APIError && failure.code === 'BATCH_TAB_HIDDEN') continue;
        throw failure;
      }
    }
  } catch (error) {
    assertIdentity();
    batch = { ...batch, status: 'paused', error: signal.aborted ? 'BATCH_PAUSED' :
      error instanceof APIError ? error.code : 'BATCH_REQUEST_UNCONFIRMED' };
    save(batch);
    return batch;
  }
}
