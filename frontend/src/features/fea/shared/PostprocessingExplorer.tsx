import { useEffect, useState, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { TreeRow } from '@/components/structure/StructureTree';
import { AnalysisTimings } from './AnalysisTimings';
import { CaseResultsControls } from './CaseResultsControls';
import { ModalResultExplorer } from './ModalResultExplorer';
import { resultTreeKeys } from './ResultTree';
import { StaticResultExplorer } from './StaticResultExplorer';
import type { FEAAnalysis } from './useFEAAnalysis';

type Tab = 'run' | 'output' | 'report';
export type ResultTargets = { left: HTMLElement | null; right: HTMLElement | null; onSelect?: () => void };

function caseKey(jobId: string, caseId: string) {
  return JSON.stringify([jobId, caseId]);
}

export function PostprocessingExplorer({ analysis: a, targets, emptyOutput, taskDirectory }: {
  analysis: FEAAnalysis; targets: ResultTargets; emptyOutput: ReactNode; taskDirectory: ReactNode;
}) {
  const [tab, setTab] = useState<Tab>('run');
  const [outputTree, setOutputTree] = useState<HTMLDivElement | null>(null);
  const [runTree, setRunTree] = useState<HTMLDivElement | null>(null);
  const [report, setReport] = useState<'Tables' | 'Reports'>('Tables');
  const overview = a.overview ?? a.modalOverview;
  const revisionId = overview?.revision_id ?? a.jobRevision?.metadata.revision_id ?? a.batch.batch?.revisionId;
  const staticCaseId = a.overview?.summary.case_ids.includes(a.viewer.settings.caseId)
    ? a.viewer.settings.caseId
    : a.overview?.summary.case_ids[0] ?? '';
  const caseId = a.modalOverview?.provenance.summary.case_id ?? staticCaseId;
  const pdelta = a.pdelta.status?.job.state === 'succeeded' && a.pdelta.status.output ? a.pdelta.status : null;
  const pdeltaCase = pdelta?.source.settings.case_ids[0];
  const pdeltaKey = pdelta && pdeltaCase ? caseKey(pdelta.job.job_id, pdeltaCase) : '';
  const activeCase = overview && caseId ? caseKey(overview.job_id, caseId) : pdeltaKey;
  const entries = [...a.caseResults.analyses];
  if (overview && caseId && !entries.some(entry => caseKey(entry.jobId, entry.caseId) === activeCase)) {
    entries.unshift({ jobId: overview.job_id, caseId, resultId: overview.result_id, kind: a.modalOverview ? 'modal' : 'linear_static' });
  }
  const batch = a.batch.batch;
  const batchEntries = batch?.revisionId === revisionId ? batch?.entries ?? [] : [];
  const options: { jobId: string; caseId: string; kind: 'linear_static' | 'modal' | 'p_delta'; key: string }[] =
    entries.map(entry => ({ ...entry, key: caseKey(entry.jobId, entry.caseId) }));
  if (pdelta && pdeltaCase) options.push({ jobId: pdelta.job.job_id, caseId: pdeltaCase, kind: 'p_delta', key: pdeltaKey });
  for (const entry of batchEntries) {
    if (!entry.jobId || entry.state !== 'succeeded') continue;
    const key = caseKey(entry.jobId, entry.caseId);
    if (!options.some(option => option.key === key)) {
      options.push({ jobId: entry.jobId, caseId: entry.caseId, kind: entry.kind ?? 'linear_static', key });
    }
  }

  const staticProbe = a.viewer.probe;
  const modalProbe = a.modalViewer.probe;
  useEffect(() => {
    if (staticProbe || modalProbe) setTab('output');
  }, [staticProbe, modalProbe]);
  useEffect(() => {
    if (pdeltaKey && activeCase === pdeltaKey) setTab('output');
  }, [activeCase, pdeltaKey]);

  const selectTab = (value: string) => {
    setTab(value as Tab);
    targets.onSelect?.();
  };
  const selectCase = (key: string) => {
    const entry = options.find(option => option.key === key);
    if (!entry || key === activeCase) return;
    if (entry.kind === 'linear_static' && a.caseResults.cached(entry.jobId)) a.selectCaseResult(entry.jobId, entry.caseId);
    else void a.selectJob(entry.jobId, true);
    targets.onSelect?.();
  };

  const outputTargets = { ...targets, left: tab === 'output' ? targets.left : null, right: outputTree };
  const runTargets = { ...targets, left: tab === 'run' ? targets.left : null, right: runTree };
  const right = <aside aria-label="Result directory" className="p-2 text-xs">
    <Tabs value={tab} onValueChange={selectTab}>
      <TabsList aria-label="Postprocessing tabs" className="grid h-auto w-full grid-cols-[1.15fr_1.1fr_.75fr]">
        <TabsTrigger value="run" className="min-w-0 whitespace-normal px-1 text-xs">Run information</TabsTrigger>
        <TabsTrigger value="output" className="min-w-0 whitespace-normal px-1 text-xs">Result Output</TabsTrigger>
        <TabsTrigger value="report" className="min-w-0 whitespace-normal px-1 text-xs">Report</TabsTrigger>
      </TabsList>
      <TabsContent value="run" forceMount className="space-y-2 data-[state=inactive]:hidden">
        <div ref={setRunTree}/>
        {taskDirectory}
      </TabsContent>
      <TabsContent value="output" forceMount className="space-y-2 data-[state=inactive]:hidden">
        <label className="block font-medium">Calculated case
          <select className="mt-1 w-full rounded border bg-background p-2 font-normal" value={activeCase}
            disabled={a.busy || !options.length} onChange={event => selectCase(event.target.value)}>
            <option value="" disabled>{options.length ? 'Choose a calculated case' : 'No calculated cases'}</option>
            {options.map(entry => <option key={entry.key} value={entry.key}>{entry.caseId} · {entry.kind === 'modal' ? 'Modal' : entry.kind === 'p_delta' ? 'P-Delta' : 'Static'}</option>)}
          </select>
        </label>
        <div ref={setOutputTree}/>
        <CaseResultsControls analysis={a} showSelector={false}/>
      </TabsContent>
      <TabsContent value="report" className="space-y-2">
        <div role="tree" aria-label="Report directory" onKeyDown={resultTreeKeys}>
          {(['Tables', 'Reports'] as const).map(item => <TreeRow key={item} label={item} selected={report === item}
            onClick={() => { setReport(item); targets.onSelect?.(); }}/>)}
        </div>
      </TabsContent>
    </Tabs>
  </aside>;

  return <>
    {targets.right && createPortal(right, targets.right)}
    <AnalysisTimings key={revisionId} analysis={a} revisionId={revisionId} entries={entries} targets={runTargets}/>
    {a.modalOverview ? <ModalResultExplorer key={a.modalOverview.result_id} analysis={a} targets={outputTargets}/>
      : a.overview ? <StaticResultExplorer key={a.overview.revision_id} analysis={a} caseId={staticCaseId} targets={outputTargets}/>
      : outputTargets.left && createPortal(<aside aria-label="Result details" className="space-y-3 p-3 text-xs">{a.error && <p role="alert">{a.error}</p>}{emptyOutput}</aside>, outputTargets.left)}
    {tab === 'report' && targets.left && createPortal(<aside aria-label="Report details" className="space-y-2 p-3 text-xs">
      <h3 className="text-sm font-semibold">{report}</h3>
      <p className="text-muted-foreground">{report === 'Tables' ? 'Generated tables will appear here.' : 'Generated reports will appear here.'}</p>
    </aside>, targets.left)}
  </>;
}
