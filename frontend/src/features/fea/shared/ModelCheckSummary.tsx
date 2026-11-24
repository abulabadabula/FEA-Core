import { Button } from '@/components/ui/button';

export interface ModelCheckItem {
  message: string;
  severity?: 'error' | 'warning';
  inspect?: () => void;
}

export function ModelCheckSummary({ issues }: { issues: ModelCheckItem[] }) {
  return <div className="space-y-2" aria-label="Model check summary">
    <p className="text-muted-foreground">Geometry, assignments and self-weight prerequisites are checked locally. Saving preserves the input; plan review validates it for the selected analysis and solver. Structural stability is evaluated during the solve.</p>
    {!issues.length && <p className="rounded border bg-muted/30 p-3">Local checks passed. Run Analysis will automatically validate the solver plan.</p>}
    {issues.map((issue, index) => <div key={index} className={`rounded border p-3 ${issue.severity === 'error' ? 'border-red-300' : 'border-amber-300'}`}>
      <p>{issue.severity && <span className="mr-2 font-medium">{issue.severity.toUpperCase()}</span>}{issue.message}</p>
      {issue.inspect && <Button className="mt-2" size="sm" variant="outline" onClick={issue.inspect}>Inspect objects</Button>}
    </div>)}
  </div>;
}
