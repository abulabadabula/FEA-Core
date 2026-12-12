import { useCallback, useEffect, useRef, useState } from 'react';
import { ArrowLeft } from 'lucide-react';
import { Link } from 'wouter';
import { Button } from '@/components/ui/button';
import { useAuth } from '@/contexts/AuthContext';
import { apiProjects } from '@/lib/backend/config';
import { formatCheckNumber, listChecks, projectPath, targetKinds, toolboxPath, type CheckSummary } from './projectChecks';
import { getTool } from './toolRegistry';
import { Toolbox } from './Toolbox';

interface ProjectToolboxProps { projectId: string; embedded?: boolean }

export function ProjectToolbox({ projectId, embedded }: ProjectToolboxProps) {
  const { user, tenantId, profile } = useAuth();
  const scope = JSON.stringify([profile, tenantId, user?.id, projectId]);
  return <ProjectToolboxContent key={scope} projectId={projectId} embedded={embedded} />;
}

function ProjectToolboxContent({ projectId, embedded }: ProjectToolboxProps) {
  const { api } = useAuth();
  const [page, setPage] = useState<Awaited<ReturnType<typeof listChecks>>>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const request = useRef<AbortController | null>(null);
  const load = useCallback(async (before?: number) => {
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    setBusy(true);
    setError('');
    try {
      const next = await listChecks(api, projectId, controller.signal, before);
      if (!controller.signal.aborted) setPage(previous => ({
        ...next,
        items: before && previous ? [...previous.items, ...next.items] : next.items,
      }));
    } catch (reason) {
      if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : 'Could not load checks.');
    } finally {
      if (!controller.signal.aborted) setBusy(false);
    }
  }, [api, projectId]);

  useEffect(() => {
    if (apiProjects) void load();
    return () => request.current?.abort();
  }, [load]);

  const nextBefore = page?.next_before;
  const columns = embedded
    ? 'xl:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)]'
    : 'lg:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]';
  const panels = !apiProjects ? (
    <p role="alert">This project must use the FEA project API to save checks.</p>
  ) : (
    <div className={page?.can_create ? `grid items-start gap-5 ${columns}` : ''}>
      {page?.can_create && <Toolbox projectId={projectId} />}
      <section aria-labelledby="check-history" className="min-w-0 rounded-xl border border-border bg-card p-5">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h2 id="check-history" className="font-semibold">Check history</h2>
          <Button variant="outline" size="sm" disabled={busy} onClick={() => void load()}>Refresh history</Button>
        </div>
        {error && <p role="alert" className="mb-2 text-sm text-destructive">{error}</p>}
        {busy && <p role="status" className="mb-2 text-sm text-muted-foreground">Loading checks…</p>}
        {page && !page.items.length && <p className="text-sm text-muted-foreground">No checks saved for this project yet.</p>}
        {!!page?.items.length && <CheckHistory projectId={projectId} items={page.items} />}
        {nextBefore != null && <Button className="mt-3" variant="outline" size="sm"
          disabled={busy} onClick={() => void load(nextBefore)}>
          Load older checks
        </Button>}
      </section>
    </div>
  );

  if (embedded) return panels;

  return <main className="mx-auto grid max-w-7xl gap-5 px-4 py-6 sm:px-6">
    <header className="grid gap-2">
      <Link href={projectPath(projectId)} className="flex w-fit items-center gap-2 text-sm text-muted-foreground hover:underline">
        <ArrowLeft className="h-4 w-4" aria-hidden="true" />Back to Project
      </Link>
      <h1 className="text-2xl font-semibold">{page ? `${page.project_name} · Toolbox` : 'Project Toolbox'}</h1>
    </header>
    {panels}
  </main>;
}

const checkedAt = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' });

function CheckHistory({ projectId, items }: { projectId: string; items: CheckSummary[] }) {
  return <ul className="divide-y divide-border border-y border-border">
    {items.map(check => <li key={check.number}>
      <Link href={`${toolboxPath(projectId)}/checks/${check.number}`}
        className="grid gap-1 px-2 py-3 text-sm hover:bg-muted/40 focus-visible:outline-ring">
        <span className="flex flex-wrap items-baseline gap-x-3">
          <strong className="text-primary">{formatCheckNumber(check.number)}</strong>
          <span>{getTool(check.tool_id)?.title ?? check.tool_id}</span>
        </span>
        <span className="flex flex-wrap justify-between gap-x-3 text-xs text-muted-foreground">
          <span className="break-all">{targetKinds.find(kind => kind.id === check.target_kind)?.label} · {check.target_reference}</span>
          <time dateTime={check.created_at}>{checkedAt.format(new Date(check.created_at))}</time>
        </span>
      </Link>
    </li>)}
  </ul>;
}
