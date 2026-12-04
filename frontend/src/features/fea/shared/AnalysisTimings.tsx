import { useState } from 'react';
import { createPortal } from 'react-dom';
import { TreeRow } from '@/components/structure/StructureTree';
import { Button } from '@/components/ui/button';
import type { JobResponse, ModalOverview, ResultManifest, ResultOverview } from '@/lib/backend/contracts';
import type { BatchEntry } from '@/lib/backend/staticBatch';
import { ResultBranch, resultTreeKeys } from './ResultTree';
import type { ResultTargets } from './PostprocessingExplorer';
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

const timingNumber = (ms: number | undefined) =>
  ms === undefined || !Number.isFinite(ms) || ms < 0 ? '—' : ms < 1000 ? ms.toFixed(1) + ' ms' : (ms / 1000).toFixed(2) + ' s';

type CaseEntry = { jobId: string | null; caseId: string; kind: 'linear_static' | 'modal' };
type RunCase = CaseEntry & {
  key: string;
  job?: JobResponse | null;
  overview?: ResultOverview | ModalOverview;
  manifest?: ResultManifest;
  batchEntry?: BatchEntry;
};
type Selection = { caseKey: string; step: string };
const runSummary: Selection = { caseKey: '', step: 'summary' };
const caseLabel = (entry: CaseEntry) => entry.caseId + ' · ' + (entry.kind === 'modal' ? 'Modal' : 'Static');
const stateLabel = (entry: RunCase) => (entry.job?.state ?? entry.batchEntry?.state ?? 'succeeded').replace(/_/g, ' ');
const elapsedTime = (job?: JobResponse | null) => job?.finished_at ? Date.parse(job.finished_at) - Date.parse(job.created_at) : undefined;

function CaseSummary({ entry }: { entry: RunCase }) {
  const { job, overview, manifest, batchEntry } = entry;
  const queue = overview?.queue_timing;
  const queueToClaim = queue?.created_to_received_ms == null ? undefined : queue.created_to_received_ms + queue.received_to_claim_ms;
  return <>
    <dl className="grid grid-cols-[1fr_auto] gap-x-2 gap-y-1">
      <dt>Status</dt><dd className="capitalize">{stateLabel(entry)}</dd>
      {job?.phase && <><dt>Latest phase</dt><dd className="capitalize">{job.phase}</dd></>}
      <dt>Task elapsed</dt><dd>{timingNumber(elapsedTime(job))}</dd>
      <dt>Queue to claim</dt><dd>{timingNumber(queueToClaim)}</dd>
      <dt>Serial handoff</dt><dd>{timingNumber(overview?.timings_ms?.run_handoff)}</dd>
      <dt>Numerical solve</dt><dd>{timingNumber(overview?.timings_ms?.solve)}</dd>
      {batchEntry?.observedElapsedMs !== undefined && <><dt>Observed since preparation</dt><dd>{timingNumber(batchEntry.observedElapsedMs)}</dd></>}
      {job && <><dt>Attempts</dt><dd>{job.attempt_count}</dd></>}
      {overview?.quality && <><dt>Result quality</dt><dd>{overview.quality}</dd></>}
    </dl>
    {job?.error_code && <p role="status" className="break-words">{job.error_code}</p>}
    <dl className="space-y-1 border-t pt-2">
      {manifest && <div><dt>Engine</dt><dd>{manifest.engine} {manifest.engine_version}</dd></div>}
      {(overview?.revision_id ?? job?.revision_id) && <div><dt>Frozen revision</dt><dd className="break-all font-mono">{overview?.revision_id ?? job?.revision_id}</dd></div>}
      {entry.jobId && <div><dt>Task</dt><dd className="break-all font-mono">{entry.jobId}</dd></div>}
      {batchEntry && <div><dt>Plan</dt><dd className="break-all font-mono">{batchEntry.planId}</dd></div>}
    </dl>
    {!Object.keys(overview?.timings_ms ?? {}).length && <p className="text-muted-foreground">No stage timings are available for this case.</p>}
  </>;
}

function StepDetails({ entry, step }: { entry: RunCase; step: string }) {
  const queue = entry.overview?.queue_timing;
  if (step === 'summary') return <CaseSummary entry={entry}/>;
  if (step === 'queue' && queue) return <>
    <dl className="grid grid-cols-[1fr_auto] gap-x-2 gap-y-1">
      <dt>Message created to subscriber received</dt><dd>{timingNumber(queue.created_to_received_ms ?? undefined)}</dd>
      <dt>Subscriber received to database claim</dt><dd>{timingNumber(queue.received_to_claim_ms)}</dd>
      <dt>Delivery number</dt><dd>{queue.delivery_count ?? '—'}</dd>
    </dl>
    <p className="text-muted-foreground">Time measured between systems is approximate.</p>
  </>;
  if (step === 'transfers') return <div className="overflow-x-auto">
    <table className="w-full text-left" aria-label="Sandbox output downloads">
      <thead><tr><th className="pr-2">File</th><th className="pr-2">Bytes read</th><th>Download time</th></tr></thead>
      <tbody>{entry.overview?.output_transfers?.map(file => <tr key={file.name} className="border-t">
        <td className="pr-2">{file.name}</td><td className="pr-2">{file.bytes_read.toLocaleString()}</td><td>{timingNumber(file.elapsed_ms)}</td>
      </tr>)}</tbody>
    </table>
  </div>;
  return <dl className="grid grid-cols-[1fr_auto] gap-2"><dt>Duration</dt><dd className="font-mono">{timingNumber(entry.overview?.timings_ms?.[step])}</dd></dl>;
}

export function AnalysisTimings({ analysis: a, revisionId, entries, targets }: {
  analysis: FEAAnalysis; revisionId?: string; entries: CaseEntry[]; targets: ResultTargets;
}) {
  const [selection, setSelection] = useState<Selection>(runSummary);
  const [collapsed, setCollapsed] = useState<string[]>([]);
  const batch = a.batch.batch?.revisionId === revisionId ? a.batch.batch : null;
  const activeOverview = a.overview ?? a.modalOverview;
  const describe = (entry: CaseEntry, key: string, batchEntry?: BatchEntry): RunCase => {
    const saved = entry.jobId ? a.caseResults.metadata(entry.jobId) : null;
    const active = entry.jobId === activeOverview?.job_id ? activeOverview : null;
    const job = entry.jobId === a.job?.job_id && a.job.revision_id === revisionId ? a.job : saved?.job;
    return { ...entry, key, batchEntry, job, overview: active ?? saved?.overview, manifest: (active ? a.manifest : saved?.manifest) ?? undefined };
  };
  const cases = (batch?.entries ?? []).map(entry => describe({
    caseId: entry.caseId, jobId: entry.jobId, kind: entry.kind ?? 'linear_static',
  }, entry.planId, entry));
  for (const entry of entries) {
    if (!cases.some(item => item.jobId === entry.jobId && item.caseId === entry.caseId && item.kind === entry.kind)) {
      cases.push(describe(entry, JSON.stringify([entry.jobId, entry.caseId])));
    }
  }
  const selected = cases.find(entry => entry.key === selection.caseKey);
  const step = selection.step;
  const choose = (caseKey: string, nextStep: string) => {
    setSelection({ caseKey, step: nextStep });
    targets.onSelect?.();
  };
  const selectCase = (entry: RunCase) => {
    setCollapsed(previous => previous.includes(entry.key) ? previous.filter(key => key !== entry.key) : [...previous, entry.key]);
    choose(entry.key, 'summary');
  };

  const right = <div role="tree" aria-label="Run information" onKeyDown={resultTreeKeys}>
    <TreeRow label="Run summary" selected={!selected && step !== 'preparation'} onClick={() => choose('', 'summary')}/>
    {batch?.preparationMs !== undefined && <TreeRow label="Preparation and plan validation" detail={timingNumber(batch.preparationMs)}
      selected={step === 'preparation'} onClick={() => choose('', 'preparation')}/>}
    {cases.map(entry => {
      const stages = Object.entries(entry.overview?.timings_ms ?? {});
      const stepRow = (id: string, label: string, detail?: string) => <TreeRow key={id} label={label} depth={1}
        accessibleLabel={label === 'Case summary' ? caseLabel(entry) + ' · ' + label : label}
        detail={detail} selected={selected?.key === entry.key && step === id} onClick={() => choose(entry.key, id)}/>;
      return <ResultBranch key={entry.key} label={caseLabel(entry)} detail={stateLabel(entry)}
        open={!collapsed.includes(entry.key)} onClick={() => selectCase(entry)}>
        {stepRow('summary', 'Case summary')}
        {entry.overview?.queue_timing && stepRow('queue', 'Queue delivery')}
        {stages.map(([id, ms]) => stepRow(id, labels[id] ?? id, timingNumber(ms)))}
        {!!entry.overview?.output_transfers?.length && stepRow('transfers', 'Sandbox output downloads')}
      </ResultBranch>;
    })}
  </div>;

  const title = selected ? step === 'summary' ? caseLabel(selected) : labels[step] ??
    (step === 'queue' ? 'Queue delivery' : step === 'transfers' ? 'Sandbox output downloads' : step)
    : step === 'preparation' ? 'Preparation and plan validation' : 'Run summary';
  const left = <aside aria-label="Run details" className="space-y-3 p-3 text-xs">
    <header className="space-y-1 border-b pb-2">
      <h3 className="text-sm font-semibold">{title}</h3>
      {selected && step !== 'summary' && <p className="text-muted-foreground">{caseLabel(selected)}</p>}
    </header>
    {a.error && <p role="alert" className="break-words text-destructive">{a.error}</p>}
    {a.oldResult && <p role="status" className="rounded border border-amber-400 p-2">Historical result · frozen revision</p>}
    {selected ? <StepDetails entry={selected} step={step}/>
      : step === 'preparation' ? <p>Duration {timingNumber(batch?.preparationMs)}</p>
      : <>
        {batch && <p className="capitalize">{batch.status} run</p>}
        {batch?.error && <p role="status" className="break-words">{batch.error}</p>}
        {cases.length ? <div className="overflow-x-auto"><table aria-label="Case timing comparison" className="w-full text-left">
          <thead><tr><th className="pr-2">Case</th><th className="pr-2">Status</th><th>Task elapsed</th></tr></thead>
          <tbody>{cases.map(entry => <tr key={entry.key} className="border-t">
            <td className="pr-2">{caseLabel(entry)}</td><td className="pr-2 capitalize">{stateLabel(entry)}</td><td>{timingNumber(elapsedTime(entry.job))}</td>
          </tr>)}</tbody>
        </table></div> : <p>No run information is available yet.</p>}
      </>}
    <Button size="sm" variant="outline" onClick={a.openTasks}>View task status</Button>
  </aside>;

  return <>{targets.left && createPortal(left, targets.left)}{targets.right && createPortal(right, targets.right)}</>;
}
