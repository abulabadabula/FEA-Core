import { useState } from 'react';
import { LockKeyhole, LockKeyholeOpen } from 'lucide-react';
import { Dialog, DialogContent, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Button } from '@/components/ui/button';
import type { FEAAnalysis } from './useFEAAnalysis';
import { useInspectionNavigation } from './InspectionNavigation';

const messages: Record<string, string> = {
  LOAD_SAVED_MODEL_TO_UNLOCK: 'Open the saved server model first, so result deletion can be limited to that model.',
  OPEN_MATCHING_MODEL_TO_UNLOCK: 'The selected results belong to a different saved model. Open that model before unlocking or deleting its results.',
  MODEL_UNLOCK_PAUSED: 'Deletion paused. Some results may already be deleted. The model stays locked; retry to reconcile the remaining results.',
  MODEL_UNLOCK_REQUIRES_RECOVERY: 'Results were cleared in another tab. Resolve this tab’s pending task before enabling editing.',
  AUTH_FORBIDDEN: 'Your account cannot delete this model’s results. The model remains locked.',
  MODEL_ANALYSIS_RUNNING: 'A model task is still running. Finish or cancel it and confirm its final state before unlocking.',
  MODEL_UNLOCK_NOT_CONFIRMED: 'Unlock was not confirmed. The model stays locked. Retry to check the remaining results.',
  MODEL_HAS_TYPED_RESULTS: 'This model also has advanced analysis results. Their server deletion workflow must be completed before unlocking.',
  MODEL_LOCK_HISTORY_LIMIT: 'This model history exceeds the bounded free-tier scan. The model stays locked for manual review.',
  MODEL_UNLOCK_RESULT_LIMIT: 'More than 50 results need deletion. The model stays locked for a bounded maintenance review.',
};
export function ModelLockControls({ analysis: a }: { analysis: FEAAnalysis }) {
  const [open, setOpen] = useState(false);
  const { navigate } = useInspectionNavigation();
  const state = a.modelLock;
  if (!state) return null;
  const Icon = state.locked ? LockKeyhole : LockKeyholeOpen;
  return <>
    <button type="button" aria-label={state.locked ? 'Unlock model' : 'Lock model'} title={state.locked ? 'Locked model — view only. Unlocking deletes analysis results.' : 'Lock model for viewing'} className="flex h-8 shrink-0 items-center gap-1 rounded border px-2 text-xs" disabled={state.checking || state.busy} onClick={() => state.locked ? setOpen(true) : navigate(state.lock)}>
      <Icon className="h-4 w-4"/>{state.checking ? 'Checking lock…' : state.locked ? 'Locked' : 'Unlocked'}
    </button>
    <Dialog open={open || state.busy} onOpenChange={value => { if (!state.busy) setOpen(value); }}><DialogContent><DialogHeader><DialogTitle>Unlock model and delete results?</DialogTitle></DialogHeader>
      <p className="text-sm">Unlocking deletes this server model’s available analysis results for all load cases across its saved revisions. Geometry, materials, loads and saved model revisions are kept.</p>
      <p className="text-sm">Postprocessing and cached result displays will be cleared. Run analysis again to obtain new results. Download any results you need before continuing.</p>
      {state.unresolved && <p role="alert" className="text-sm text-destructive">A task or submission is still active or uncertain. Resolve it first; no results will be deleted.</p>}
      {state.error && <p role="alert" className="break-words text-sm text-destructive">{messages[state.error] ?? state.error}</p>}
      {state.busy && <p role="status">Deleting results… {state.done}/{state.total || '…'} · The model remains locked until deletion is confirmed.</p>}
      <div className="flex gap-2"><Button variant="destructive" disabled={state.busy || state.checking || state.unresolved} onClick={() => { void state.unlock().then(done => { if (done) setOpen(false); }); }}>Unlock and delete results</Button><Button variant="outline" onClick={() => state.busy ? state.cancel() : setOpen(false)}>{state.busy ? 'Pause deletion' : 'Keep locked'}</Button></div>
    </DialogContent></Dialog>
  </>;
}
