import { Button } from '@/components/ui/button';
import type { FEAAnalysis } from './useFEAAnalysis';

export function CaseResultsControls({ analysis: a, showSelector = true }: { analysis: FEAAnalysis; showSelector?: boolean }) {
  const collection = a.caseResults;
  if (!collection || !(a.overview || a.modalOverview)) return null;
  const mixed = collection.analyses.some(entry => entry.kind === 'modal');
  const selected = collection.entries.find(e => e.jobId === a.overview?.job_id && e.caseId === a.viewer.settings.caseId);
  const message = collection.error === 'RESULT_SET_PAUSED' ? 'Loading paused. Resume manually; downloaded cases remain in memory.' : collection.error === 'RESULT_SET_CAPACITY_EXCEEDED' ? 'The result set exceeds the browser memory limit. Loaded cases remain available; the full set is not ready.' : collection.error === 'RESULT_SET_HISTORY_LIMIT' ? 'The project history exceeds the bounded scan (100 tasks). The full set is not ready.' : collection.error;
  return <section aria-label="Cached case results" className="space-y-2 rounded border p-2 text-xs">
    <h4 className="font-semibold">Case results in memory</h4>
    <p role="status">{collection.status === 'ready' ? mixed ? `All completed analyses loaded · ${collection.analyses.length} cases` : `All completed static cases loaded · ${collection.entries.length} cases` : collection.status === 'loading' ? `Loading completed analyses… ${collection.ready}/${collection.total || '…'} results` : `${collection.entries.length} static cases available in memory`}</p>
    {message && <p role="alert" className="break-words text-destructive">{message}</p>}
    {showSelector && <label className="block">Result load case<select aria-label="Cached result load case" className="mt-1 w-full rounded border bg-background p-1" disabled={a.busy || !collection.entries.length} value={selected ? JSON.stringify([selected.jobId, selected.caseId]) : ''} onChange={event => { const [job, caseId] = JSON.parse(event.target.value); a.selectCaseResult(job, caseId); }}>
      <option value="" disabled>Choose a loaded case</option>{collection.entries.map(entry => <option key={JSON.stringify([entry.jobId, entry.caseId])} value={JSON.stringify([entry.jobId, entry.caseId])}>{entry.caseId}</option>)}
    </select></label>}
    {collection.status === 'loading' ? <Button size="sm" variant="outline" onClick={collection.cancel}>Pause result loading</Button> : <Button size="sm" variant="outline" disabled={a.busy} onClick={() => void collection.load()}>{collection.status === 'ready' ? 'Check for new completed cases' : 'Load all case results'}</Button>}
    <p>One saved revision only. Switching loaded cases uses memory; tables, plots and exports need no further download.</p>
  </section>;
}
