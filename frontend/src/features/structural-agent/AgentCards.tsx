import { useEffect, useRef, useState } from 'react';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogTitle, DialogTrigger } from '@/components/ui/dialog';
import { useAuth } from '@/contexts/AuthContext';
import { ProjectToolRun } from '@/features/toolbox/ProjectToolRun';
import { toolboxPath } from '@/features/toolbox/projectChecks';
import { getTool } from '@/features/toolbox/toolRegistry';
import type {
  AgentContext, AgentEvent, CalculatorCard, JobResponse, ModelProposal, ProposalCard,
  Publication, RevisionMetadata, TaskCard,
} from '@/lib/backend/contracts';
import type { WorkspaceAgentPort } from './WorkspaceAgentPort';

function Calculator({ project, card }: { project: string; card: CalculatorCard }) {
  const tool = getTool(card.toolId);
  if (!tool) return null;
  const agentSection = tool.id === 'section-properties' ? card.sectionInput ?? undefined : undefined;
  const agentReaction = tool.id === 'pad-footing' ? card.reaction ?? undefined : undefined;
  if (!agentSection && !agentReaction) {
    return <a className="text-sm underline" href={`${toolboxPath(project)}/tools/${tool.id}`} target="_blank" rel="noopener">
      Open {tool.title}
    </a>;
  }
  return <Dialog>
    <DialogTrigger asChild><Button size="sm" variant="outline">
      {agentSection ? 'Review section properties' : 'Review reaction in Pad Footing'}
    </Button></DialogTrigger>
    <DialogContent className="max-h-[90dvh] max-w-[min(95vw,100rem)] overflow-auto">
      <DialogTitle>{tool.title}</DialogTitle>
      <DialogDescription>Review the proposed inputs and save the check in this project.</DialogDescription>
      <div className="sx-root">
        <ProjectToolRun projectId={project} tool={tool} agentReaction={agentReaction} agentSection={agentSection} />
      </div>
    </DialogContent>
  </Dialog>;
}

function Task({ project, card, openResults }: {
  project: string; card: TaskCard; openResults?: (value: TaskCard) => void;
}) {
  const { api } = useAuth();
  const [task, setTask] = useState<JobResponse>();
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const request = useRef<AbortController>();
  useEffect(() => () => request.current?.abort(), []);

  async function refresh() {
    if (request.current) return;
    const controller = new AbortController();
    request.current = controller;
    setBusy(true);
    setError('');
    try {
      const value = await api.job(project, card.jobId, controller.signal);
      controller.signal.throwIfAborted();
      if (value.project_id !== project || value.job_id !== card.jobId || value.revision_id !== card.revisionId) {
        throw new Error('The task no longer matches the referenced revision.');
      }
      setTask(value);
    } catch (failure) {
      if (!controller.signal.aborted) setError(failure instanceof Error ? failure.message : 'Task unavailable.');
    } finally {
      request.current = undefined;
      if (!controller.signal.aborted) setBusy(false);
    }
  }
  return <div className="space-y-1 text-sm">
    <p role="status">Task {task?.state ?? card.state}{task?.phase ? ` · ${task.phase}` : ''}
      {task?.error_code ? ` · ${task.error_code}` : ''}</p>
    <p className="break-all text-xs">{card.jobId}</p>
    <Button size="sm" variant="outline" onClick={() => void refresh()} disabled={busy}>
      {busy ? 'Reading task…' : 'Refresh task'}
    </Button>
    {(task?.state ?? card.state) === 'succeeded' && openResults && <Button
      size="sm" variant="outline" disabled={busy}
      onClick={() => openResults({ ...card, state: 'succeeded' })}>Open task results</Button>}
    {error && <p role="alert">{error}</p>}
  </div>;
}

function Restore({ project, card, context, port }: {
  project: string; card: ProposalCard; context: AgentContext; port: WorkspaceAgentPort | null;
}) {
  const { api } = useAuth();
  const [revisions, setRevisions] = useState<RevisionMetadata[]>();
  const [target, setTarget] = useState('');
  const [preview, setPreview] = useState<ModelProposal>();
  const [page, setPage] = useState(0);
  const [message, setMessage] = useState('');
  const [applied, setApplied] = useState(false);
  const [busy, setBusy] = useState(false);
  const request = useRef<AbortController>();
  const path = api.root(project);
  useEffect(() => () => request.current?.abort(), []);

  function canReview() {
    return context.projectId === project && context.modelId === card.modelId &&
      context.branchId === card.branchId && context.revisionId === card.revisionId &&
      !!port?.canRestore?.(context, card.etag);
  }

  async function run(action: (signal: AbortSignal) => Promise<void>) {
    if (request.current || applied) return;
    if (!canReview()) {
      setMessage('Open the referenced branch head and resolve workspace edits or model locks first.');
      return;
    }
    const controller = new AbortController();
    request.current = controller;
    setBusy(true);
    setMessage('');
    try {
      await action(controller.signal);
    } catch (error) {
      if (!controller.signal.aborted) setMessage(error instanceof Error ? error.message : 'Proposal unavailable.');
    } finally {
      request.current = undefined;
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  function load() {
    void run(async signal => {
      const value = await api.modelRevisions(project, card.modelId, undefined, signal);
      signal.throwIfAborted();
      setRevisions(value.items.filter(item => item.model_id === card.modelId &&
        item.source_profile === card.sourceProfile && item.revision_id !== card.revisionId));
    });
  }

  function makePreview() {
    void run(async signal => {
      const value = await api.post<ModelProposal>(path + `/branches/${card.branchId}/model-proposals`, {
        base_revision_id: card.revisionId,
        expected_head_etag: card.etag,
        restore_revision_id: target,
      }, { signal });
      signal.throwIfAborted();
      if (value.project_id !== project || value.model_id !== card.modelId ||
          value.branch_id !== card.branchId || value.request.base_revision_id !== card.revisionId ||
          value.request.expected_head_etag !== card.etag || value.request.restore_revision_id !== target ||
          value.source_profile !== card.sourceProfile) {
        throw new Error('The proposed restore does not match the selected revision.');
      }
      setPreview(value);
      setPage(0);
    });
  }

  function apply() {
    if (!preview || preview.issues.some(item => item.severity === 'error')) return;
    void run(async signal => {
      const publication = await api.json<Publication>(path + `/model-proposals/${preview.proposal_id}/apply`, {
        method: 'POST', signal,
        headers: { 'If-Match': card.etag, 'Idempotency-Key': `agent-restore-${preview.proposal_id}` },
      });
      signal.throwIfAborted();
      if (publication.branch.branch_id !== card.branchId || publication.revision.model_id !== card.modelId ||
          publication.revision.base_revision_id !== card.revisionId) {
        throw new Error('Publication could not be confirmed. Reopen the server model to verify its head.');
      }
      setApplied(true);
      setMessage('New revision published. Use Open Server Model to load it into the editor.');
    });
  }

  const changes = preview?.diff ?? [];
  return <Dialog>
    <DialogTrigger asChild><Button size="sm" variant="outline">Review revision restore</Button></DialogTrigger>
    <DialogContent className="max-h-[85dvh] max-w-3xl overflow-auto">
      <DialogTitle>Restore a saved revision</DialogTitle>
      <DialogDescription>Review the proposed changes before publishing a new revision to this branch.</DialogDescription>
      {!revisions && <Button size="sm" variant="outline" disabled={busy} onClick={load}>Load recent revisions</Button>}
      {revisions && <label>Saved revision
        <select className="ml-2 max-w-full rounded border" value={target} disabled={busy || applied}
          onChange={event => { setTarget(event.target.value); setPreview(undefined); }}>
          <option value="">Choose a revision</option>
          {revisions.map(item => <option key={item.revision_id} value={item.revision_id}>
            {item.created_at} · {item.revision_id.slice(0, 8)}
          </option>)}
        </select>
      </label>}
      {revisions?.length === 0 && <p>No compatible prior revisions in the recent history.</p>}
      {target && !preview && <Button size="sm" variant="outline" disabled={busy} onClick={makePreview}>
        Generate preview
      </Button>}
      {preview && <>
        <p>{changes.length} changes{preview.protected_domains.length
          ? ` · Protected: ${preview.protected_domains.join(', ')}` : ''}</p>
        {preview.issues.map((item, index) => <p key={`${item.code}-${index}`}>{item.severity} · {item.message}</p>)}
        {changes.slice(page * 15, (page + 1) * 15).map((change, index) => (
          <details key={`${change.domain}-${change.entity_id}-${index}`}>
            <summary>{change.domain} · {change.entity_id}</summary>
            <pre className="max-h-48 overflow-auto whitespace-pre-wrap">
              {JSON.stringify({ before: change.before, after: change.after }, null, 2)}
            </pre>
          </details>
        ))}
        {changes.length > 15 && <div className="flex gap-2">
          <Button size="sm" variant="outline" disabled={page === 0} onClick={() => setPage(page - 1)}>Previous changes</Button>
          <Button size="sm" variant="outline" disabled={(page + 1) * 15 >= changes.length}
            onClick={() => setPage(page + 1)}>More changes</Button>
        </div>}
        {!applied && <Button size="sm" onClick={apply}
          disabled={busy || changes.length === 0 || preview.issues.some(item => item.severity === 'error')}>
          Apply reviewed restore
        </Button>}
      </>}
      <p role="status">{busy ? 'Working…' : message}</p>
    </DialogContent>
  </Dialog>;
}

export function AgentCards({ project, event, port, notify }: {
  project: string; event: AgentEvent; port: WorkspaceAgentPort | null; notify: (text: string) => void;
}) {
  return event.cards?.length ? <ul className="my-2 space-y-2 text-sm">
    {event.cards.map((card, index) => <li key={`${card.kind}-${index}`} className="rounded border p-2">
      {card.kind === 'calculator' && <Calculator project={project} card={card} />}
      {card.kind === 'task' && <Task project={project} card={card} openResults={event.context && port?.openTaskResults
        ? value => { if (event.context) port.openTaskResults?.(event.context, value, notify); } : undefined} />}
      {card.kind === 'proposal' && event.context && <Restore project={project} card={card} context={event.context} port={port} />}
      {card.kind === 'analysis' && event.context && <div className="flex flex-wrap items-center gap-2">
        <span>{card.analysis === 'modal' ? 'Modal analysis' : 'Static analysis'}{card.caseId ? ` · ${card.caseId}` : ''}</span>
        <Button size="sm" variant="outline" disabled={!port?.openAnalysis} onClick={() => {
          if (event.context) port?.openAnalysis?.(event.context, card, notify);
        }}>Open analysis settings</Button>
      </div>}
    </li>)}
  </ul> : null;
}
