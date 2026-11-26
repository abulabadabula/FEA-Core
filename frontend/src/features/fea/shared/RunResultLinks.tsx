import { Button } from '@/components/ui/button';
import type { FEAAnalysis } from './useFEAAnalysis';

export function RunResultLinks({analysis:a}:{analysis:FEAAnalysis}){
  const batch=a.batch?.batch;
  const revision=a.modalOverview?.revision_id??a.overview?.revision_id;
  if(!batch||batch.revisionId!==revision)return null;
  const entries=batch.entries.filter(e=>e.state==='succeeded'&&e.jobId);
  if(!entries.length)return null;
  return <section aria-label="Completed run results" className="space-y-2 rounded border p-2"><h4>Completed analyses</h4>
    {entries.map(e=><Button key={e.key} size="sm" variant="outline" className="block w-full text-left" disabled={a.busy} onClick={()=>void a.selectJob(e.jobId!,true)}>{e.caseId} · {e.kind==='modal'?'Modal':'Static'}</Button>)}
  </section>;
}
