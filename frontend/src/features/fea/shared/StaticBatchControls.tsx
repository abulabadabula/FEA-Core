import { Button } from '@/components/ui/button';
import { MAX_BATCH_CASES, staticBatchChoice } from '@/lib/backend/staticBatch';
import type { FEAAnalysis } from './useFEAAnalysis';
import type { PrescribedDisplacement, ModalInput } from '@/lib/backend/contracts';
import { analysisErrorFeedback } from '@/lib/backend/errorFeedback';
import { CaseResultsControls } from './CaseResultsControls';

const explanations: Record<string, string> = {
  BATCH_PAUSED: 'Paused. An already submitted task is not cancelled. Resume manually to check it before continuing.',
  BATCH_TASK_STOPPED: 'A task failed or was cancelled. No following case was submitted. Select the cases you still want and review a new batch; failed tasks are never retried automatically.',
  BATCH_REQUEST_UNCONFIRMED: 'The request could not be confirmed. Resume with the saved plan and request key; do not create a replacement task.',
  BATCH_RECOVERY_INVALID: 'The browser recovery record is invalid and has been retained. Use Previous tasks to inspect server jobs; no new batch will be submitted from this record.',
  BATCH_STORAGE_UNAVAILABLE: 'Browser recovery storage is unavailable. The batch is stopped to prevent duplicate submissions.',
  BATCH_RESOLVE_CURRENT_TASK_FIRST: 'Resolve the current saved task before replacing this batch. No later case has been submitted.',
  BATCH_OTHER_TAB_BUSY: 'Another tab is handling this batch. Use that tab, or wait until it pauses.',
  BATCH_RECOVERY_CHANGED: 'The saved batch changed in another tab. Its list has been refreshed. Check it before continuing.',
  BATCH_BROWSER_LOCK_REQUIRED: 'This browser does not support safe cross-tab run coordination. Use a current supported browser.',
  BATCH_TAB_HIDDEN: 'The page became hidden. Resume manually with the page visible; no new task starts in the background.',
  PLAN_EXPIRED: 'An unsubmitted plan expired. Review the remaining cases again. Existing jobs and results are retained.',
  BATCH_SELECTION_CHANGED: 'The selection or parameters changed. Review a new batch before submitting remaining cases.',
  JOB_WATCH_PAUSED: 'Status watching reached its time limit. Resume manually to check the existing task; this does not create a new submission.',
};
export function BatchCaseSelection({ cases, selected, onChange, disabled, maximum = MAX_BATCH_CASES }: {
  cases: { id: string; kind?: string }[]; selected: string[]; onChange: (ids: string[]) => void; disabled: boolean; maximum?: number;
}) {
  return <fieldset disabled={disabled} className="space-y-2 rounded border p-3" aria-label="Batch load cases">
    <legend>Static cases and linear combinations</legend>
    <p className="text-xs text-muted-foreground">Select up to {maximum}. Each case gets an independent plan, job and result, and counts once toward the existing submission quota.</p>
    {cases.filter(c => !c.kind || c.kind === 'linear_static' || c.kind === 'linear_add').map(c => <label key={c.id} className="flex items-center gap-2">
      <input type="checkbox" aria-label={`Batch case ${c.id}`} checked={selected.includes(c.id)} disabled={!selected.includes(c.id) && selected.length >= maximum}
        onChange={event => onChange(cases.filter(value => value.id === c.id ? event.target.checked : selected.includes(value.id)).map(value => value.id))}/>
      {c.id} · {c.kind ?? 'linear_static'}
    </label>)}
    <p>{selected.length} selected · {selected.length} separate submissions if admitted.</p>
  </fieldset>;
}
export function StaticBatchControls({ analysis: a, ids, engine, prescribed, blocked, modal }: {
  analysis: FEAAnalysis; ids: string[]; engine: string; prescribed: PrescribedDisplacement[]; blocked: boolean; modal?: ModalInput;
}) {
  const controller = a.batch;
  if (!controller) return null;
  const batch = controller.batch;
  const error = controller.error || batch?.error;
  const choice = staticBatchChoice(ids, engine, prescribed, modal);
  const changed = !!batch && choice !== batch.choice;
  const unresolved = !!batch?.entries.some(e => e.attempted && e.state !== 'rejected' && !['succeeded', 'failed', 'cancelled'].includes(e.state));
  const stopped = !!batch?.entries.some(e => e.state === 'failed' || e.state === 'cancelled');
  return <section aria-label="Sequential case batch" className="space-y-3 rounded border p-3">
    <h4 className="font-semibold">Sequential case batch</h4>
    {error && <p role="alert" className="break-words">{explanations[error] ?? analysisErrorFeedback(error)}</p>}
    {batch && <>
      <p role="status">{controller.active ? 'Processing sequentially' : batch.status === 'completed' ? 'Completed' : 'Paused / waiting for manual submission'} · {batch.entries.filter(e => e.state === 'succeeded').length}/{batch.entries.length} succeeded</p>
      <p className="text-xs text-muted-foreground">{batch.serverManaged ? 'The server starts the next task after success and resource release. Closing this page pauses observation; the submitted run continues. Quota failures pause remaining tasks.' : 'All tasks use the same saved revision. The next case starts after success. Quota failures pause remaining tasks.'}</p>
      <ul className="space-y-2">{batch.entries.map(entry => <li key={entry.key} className="flex flex-wrap items-center gap-2 rounded border p-2">
        <span>{entry.caseId} � {entry.kind??'linear_static'}</span><span className="text-muted-foreground">{entry.state}</span>
        {entry.jobId && (entry.state === 'succeeded'
          ? <Button size="sm" variant="outline" disabled={a.busy} onClick={() => a.selectJob(entry.jobId!, true)}>View case result</Button>
          : <Button size="sm" variant="outline" disabled={a.busy} onClick={() => { a.openTasks(); void a.selectJob(entry.jobId!); }}>View task status</Button>)}
      </li>)}</ul>
      {changed && <p className="text-amber-800">Selection changed. A fresh review is required for new submissions. An uncertain existing task can still be resolved using its original request.</p>}
      <details className="text-xs text-muted-foreground"><summary>Saved revision and plans</summary><p className="break-all">{batch.revisionId}</p>{batch.entries.map(e => <p key={e.key} className="break-all">{e.caseId} · {e.planId} · valid until {new Date(e.expiresAt).toLocaleTimeString()}</p>)}</details>
      <div className="flex flex-wrap gap-2">
        {controller.active ? <Button size="sm" variant="outline" onClick={controller.pause}>{batch.serverManaged ? 'Stop following run' : 'Pause batch'}</Button> : batch.status !== 'completed' && <Button size="sm" disabled={a.busy || stopped || ((!unresolved && !batch.serverManaged) && (blocked || changed || !!controller.error))}
          onClick={() => controller.start(choice)}>{unresolved && (blocked || changed) ? 'Resolve current task only' : batch.entries.some(e => e.attempted) ? 'Resume saved batch' : `Start sequential batch (${batch.entries.length} ${batch.entries.length === 1 ? 'job' : 'jobs'})`}</Button>}
        {batch.serverManaged && <Button size="sm" variant="outline" disabled={a.busy} onClick={() => void controller.refreshStatus()}>Refresh saved run status</Button>}
        <Button size="sm" variant="outline" disabled={a.busy || !controller.replaceable} onClick={controller.clear}>Clear batch list</Button>
        {batch.serverPending && !controller.active && <Button size="sm" variant="outline" disabled={a.busy} onClick={() => void controller.stopRemaining()}>Pause remaining tasks on server</Button>}
      </div>
      <p className="text-xs text-muted-foreground">{batch.serverManaged ? 'Closing this window stops observation. The server run continues. Pausing remaining tasks leaves the current task running. Use Resume saved batch to continue or recover the same request.' : 'Pausing this window leaves the current server task running. Reloading never auto-submits remaining cases.'} Clearing this list preserves server jobs and results.</p>
    </>}
  </section>;
}

export function BatchResultLinks({ analysis: a }: { analysis: FEAAnalysis }) {
  if (a.caseResults) return <CaseResultsControls analysis={a}/>;
  const entries = a.batch?.batch?.entries.filter(e => e.state === 'succeeded' && e.jobId) ?? [];
  if (!entries.length) return null;
  return <section aria-label="Batch case results" className="space-y-2 rounded border p-2"><h4>Batch case results</h4>
    {entries.map(entry => <Button key={entry.key} size="sm" variant="outline" className="block w-full text-left" disabled={a.busy} onClick={() => a.selectJob(entry.jobId!, true)}>{entry.caseId}</Button>)}
  </section>;
}
