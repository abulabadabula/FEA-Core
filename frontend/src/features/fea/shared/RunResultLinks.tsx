import { Button } from '@/components/ui/button';
import type { FEAAnalysis } from './useFEAAnalysis';

export function RunResultLinks({analysis:a}:{analysis:FEAAnalysis}){
  const batch=a.batch?.batch;
  const revision=a.modalOverview?.revision_id??a.overview?.revision_id;
  if(!revision)return null;
  const entries = [...(a.caseResults?.analyses ?? [])].map(({ jobId, caseId, kind }) => ({ jobId, caseId, kind }));
  if (batch?.revisionId === revision) {
    for (const entry of batch.entries) {
      if (entry.state === 'succeeded' && entry.jobId && !entries.some(e => e.jobId === entry.jobId && e.caseId === entry.caseId)) {
        entries.push({ jobId: entry.jobId, caseId: entry.caseId, kind: entry.kind ?? 'linear_static' });
      }
    }
  }
  if(!entries.length)return null;
  return <section aria-label="Completed run results" className="space-y-2 rounded border p-2"><h4>Completed analyses</h4>
    {entries.map(e=><Button key={JSON.stringify([e.jobId,e.caseId])} size="sm" variant="outline" className="block w-full text-left" disabled={a.busy} onClick={()=>{
      if(e.kind==='linear_static' && a.caseResults?.cached(e.jobId)) a.selectCaseResult(e.jobId,e.caseId);
      else void a.selectJob(e.jobId,true);
    }}>{e.caseId} · {e.kind==='modal'?'Modal':'Static'}</Button>)}
  </section>;
}
