import type { CleanedAnalysisRun } from './contracts';

// Only discard browser references to runs that the authenticated API already cleaned up.
export async function discardCleanedRun(storage: Storage, locks: LockManager, user: string, tenant: string, origin: string, run: CleanedAnalysisRun, signal: AbortSignal) {
  const read = (key: string) => {
    try { return JSON.parse(storage.getItem(key) ?? 'null'); }
    catch { return null; }
  };
  for (const dimension of [2, 3]) {
    const analysis = `fea-analysis/1:${user}:${run.project_id}:${dimension}`;
    const scope = `${analysis}:cloud:${tenant}:${origin}`;
    const batch = 'fea-static-batch/1:' + scope;
    const lock = `fea-model-lock/1:${scope}:${run.model_id}`;
    await locks.request(batch, { ifAvailable: true }, held => {
      signal.throwIfAborted();
      if (!held) return;
      const savedBatch = read(batch), saved = read(analysis);
      const matchedBatch = savedBatch?.scope === scope && savedBatch.id === run.run_id;
      const matchedJob = saved?.binding?.model?.model_id === run.model_id && run.job_ids.includes(saved?.jobId);
      if (matchedBatch) storage.removeItem(batch);
      if (matchedJob) storage.setItem(analysis, JSON.stringify({
        ...saved, jobId: null, planId: null, submissionKey: null,
        spectrumJobId: null, waitingSpectrumJobId: null, sequence: 0,
      }));
      if (matchedBatch || matchedJob) {
        const savedLock = read(lock);
        if (savedLock?.locked && !savedLock.manual && !savedLock.invalidating) storage.removeItem(lock);
      }
    });
  }
}
