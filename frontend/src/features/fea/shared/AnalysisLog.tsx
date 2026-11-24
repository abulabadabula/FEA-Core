export interface AnalysisLogEntry { id: number; time: string; stage: string; level: 'info' | 'warning' | 'error'; message: string; details?: string }

export function AnalysisLog({ entries }: { entries: AnalysisLogEntry[] }) {
  return <details className="rounded border p-3" aria-label="Analysis log">
    <summary className="cursor-pointer">Analysis log ({entries.length})</summary>
    <p className="my-2 text-xs text-muted-foreground">Current workspace session only. No extra server requests. The latest 250 entries are retained.</p>
    <ol className="max-h-80 space-y-2 overflow-auto text-xs" aria-label="Analysis process entries">
      {entries.map(entry => <li key={entry.id} className="rounded border p-2">
        <p className={entry.level === 'error' ? 'text-destructive' : entry.level === 'warning' ? 'text-amber-800' : ''}><time dateTime={entry.time}>{new Date(entry.time).toLocaleTimeString()}</time> · {entry.stage} · {entry.message}</p>
        {entry.details && <pre className="mt-1 whitespace-pre-wrap break-words font-sans">{entry.details}</pre>}
      </li>)}
    </ol>
    {!entries.length && <p className="mt-2 text-xs">Run analysis to record model checks, saved revision feedback, reviewed plans and task progress.</p>}
  </details>;
}
