import { Button } from '@/components/ui/button';

export interface ModelCheckItem {
  message: string;
  severity?: 'error' | 'warning';
  inspect?: () => void;
}

export function ModelCheckSummary({ issues }: { issues: ModelCheckItem[] }) {
  return <div className="space-y-2" aria-label="Model check summary">
    <p className="text-muted-foreground">Geometry and assignment checks run locally. Structural stability is evaluated by the solver after submission.</p>
    {!issues.length && <p className="rounded border bg-muted/30 p-3">Basic checks passed.</p>}
    {issues.map((issue, index) => <div key={index} className={`rounded border p-3 ${issue.severity === 'error' ? 'border-red-300' : 'border-amber-300'}`}>
      <p>{issue.severity && <span className="mr-2 font-medium">{issue.severity.toUpperCase()}</span>}{issue.message}</p>
      {issue.inspect && <Button className="mt-2" size="sm" variant="outline" onClick={issue.inspect}>Inspect objects</Button>}
    </div>)}
  </div>;
}
