import type { QueueTiming } from '@/lib/backend/contracts';
import type { FEAAnalysis } from './useFEAAnalysis';

const labels: Record<string, string> = {
  queue_wait: 'Admission to worker start', input_load: 'Read frozen input',
  run_handoff: 'Previous Sandbox release to database claim',
  sandbox_start: 'Restore Sandbox and open session', input_upload: 'Upload input and runtime',
  runtime_unpack: 'Verify and unpack runtime', process_bootstrap: 'Process startup and bootstrap',
  input_decode: 'Decode input', imports: 'Load compiler and solver modules',
  validation_compile: 'Validate and compile', engine_setup: 'Bind verified engine',
  assembly: 'Prepare and assemble', solve: 'Numerical solve', postprocessing: 'Recover and verify',
  result_encoding: 'Encode result files', output_download: 'Download Sandbox output',
  output_listing: 'List Sandbox output directory',
  sandbox_cleanup: 'Destroy Sandbox', output_validation: 'Validate output',
  artifact_upload_verify: 'Save and verify artifacts',
  worker_before_commit: 'Worker total before publication commit',
  process_total: 'Numerical process total', child_total: 'Child execution total',
  sandbox_command: 'Sandbox command total',
};
export const timingNumber = (ms: number | undefined) =>
  ms === undefined || !Number.isFinite(ms) || ms < 0 ? '—' : ms < 1000 ? ms.toFixed(1) + ' ms' : (ms / 1000).toFixed(2) + ' s';

function queueToClaim(queue: QueueTiming | null | undefined) {
  return queue && queue.created_to_received_ms !== null
    ? queue.created_to_received_ms + queue.received_to_claim_ms
    : undefined;
}

export function AnalysisTimings({ analysis: a }: { analysis: FEAAnalysis }) {
  const selected = a.overview ?? a.modalOverview;
  if (!selected) return null;
  const stages = selected.timings_ms ?? {};
  const queue = selected.queue_timing;
  const transfers = selected.output_transfers ?? [];
  return <details className="space-y-2 rounded border p-2" aria-label="Analysis timings">
    <summary className="cursor-pointer font-semibold">Analysis timings</summary>
    <div className="overflow-x-auto"><table className="w-full text-left" aria-label="Case timing comparison">
      <thead><tr><th>Case</th><th>Task elapsed</th><th>Queue to claim</th><th>Serial handoff</th><th>Solve</th><th>Observed since preparation</th></tr></thead>
      <tbody>{a.caseResults.analyses.map(entry => {
        const record = a.caseResults.cached(entry.jobId);
        if (!record) return null;
        const start = Date.parse(record.job.created_at), finish = Date.parse(record.job.finished_at ?? '');
        const observed = a.batch.batch?.entries.find(task => task.jobId === entry.jobId)?.observedElapsedMs;
        return <tr key={entry.jobId + entry.caseId} className="border-t">
          <td>{entry.caseId}</td><td>{timingNumber(Number.isFinite(start) && Number.isFinite(finish) ? finish - start : undefined)}</td>
          <td>{timingNumber(queueToClaim(record.overview.queue_timing))}</td>
          <td>{timingNumber(record.overview.timings_ms?.run_handoff)}</td>
          <td>{timingNumber(record.overview.timings_ms?.solve)}</td><td>{timingNumber(observed)}</td>
        </tr>;
      })}</tbody>
    </table></div>
    {a.batch.batch?.revisionId === selected.revision_id && a.batch.batch.preparationMs !== undefined &&
      <p>Preparation request and plan validation: {timingNumber(a.batch.batch.preparationMs)}</p>}
    <p>Task elapsed includes queueing and publication. Observed time starts before input preparation and includes earlier cases and polling waits.</p>
    <p>Serial handoff measures the time from releasing the previous task's Sandbox to claiming this task in the same worker.</p>
    {queue && <>
      <p className="font-medium">Queue delivery for selected task</p>
      <dl className="grid grid-cols-[1fr_auto] gap-x-2 gap-y-1">
        <dt>Message created to subscriber received</dt><dd>{timingNumber(queue.created_to_received_ms ?? undefined)}</dd>
        <dt>Subscriber received to database claim</dt><dd>{timingNumber(queue.received_to_claim_ms)}</dd>
        <dt>Delivery number for this message</dt><dd>{queue.delivery_count ?? '—'}</dd>
      </dl>
      <p>Queue to claim starts when the queue creates the message. Time between systems is approximate.</p>
    </>}
    {Object.keys(stages).length ? <>
      <p className="font-medium">Selected task stages</p>
      <dl className="grid grid-cols-[1fr_auto] gap-x-2 gap-y-1">{Object.entries(stages).map(([stage, ms]) =>
        <div key={stage} className="contents"><dt>{labels[stage] ?? stage}</dt><dd className="font-mono">{timingNumber(ms)}</dd></div>)}</dl>
      <p>Totals include their child stages. Worker timings end before the final database commit. Unmeasured values appear as —.</p>
    </> : <p>This saved result predates stage timing.</p>}
    {transfers.length > 0 && <div className="overflow-x-auto">
      <table className="w-full text-left" aria-label="Sandbox output downloads">
        <caption className="text-left font-medium">Sandbox output downloads</caption>
        <thead><tr><th>File</th><th>Bytes read</th><th>Download time</th></tr></thead>
        <tbody>{transfers.map(file => <tr key={file.name} className="border-t">
          <td>{file.name}</td><td>{file.bytes_read.toLocaleString()}</td><td>{timingNumber(file.elapsed_ms)}</td>
        </tr>)}</tbody>
      </table>
    </div>}
  </details>;
}
