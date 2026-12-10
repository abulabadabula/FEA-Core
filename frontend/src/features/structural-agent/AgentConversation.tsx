import { useEffect, useRef, useState } from 'react';
import { Button } from '@/components/ui/button';
import { useAuth } from '@/contexts/AuthContext';
import { useAppSelector } from '@/app/store/hooks';
import type { AgentEgressPolicy, AgentEvent, AgentSectionProperties, AgentSession, AgentSessionPage, AgentTimeline, AgentTurn } from '@/lib/backend/contracts';
import { AgentCards } from './AgentCards';
import type { FocusReceipt, WorkspaceAgentPort } from './WorkspaceAgentPort';

type PendingTurn = { turn: AgentTurn; replyTo?: string };
type TurnMode = NonNullable<AgentTurn['mode']>;
const workflowPrompts = {
  sections: 'Query selected frame sections',
  beam: 'Inspect selected beam',
  footing: 'Review footing reaction',
  checks: 'Check saved model',
  task: 'Review current analysis task',
  analysis: 'Review analysis settings',
  restore: 'Review revision restore',
} satisfies Record<Exclude<TurnMode, 'conversation'>, string>;

const sectionFields = [
  ['A', 'm²'], ['Iy', 'm⁴'], ['Iz', 'm⁴'], ['J', 'm⁴'], ['Ay', 'm²'], ['Az', 'm²'],
] as const;
const sectionNumber = new Intl.NumberFormat('en', { maximumSignificantDigits: 8 });

function SectionProperties({ values }: { values?: AgentSectionProperties | null }) {
  if (!values) return <p className="text-xs text-muted-foreground">Section properties unavailable. Reselect the frame and ask again.</p>;
  return <dl aria-label="Section properties" className="flex flex-wrap gap-x-4 gap-y-1 text-xs tabular-nums">
    {sectionFields.map(([label, unit]) => {
      const value = values[label];
      if (value == null) return null;
      const formatted = value > 0 && value < 0.0001 ? value.toExponential(5) : sectionNumber.format(value);
      return <div className="flex gap-1" key={label}><dt>{label}</dt><dd>{formatted} {unit}</dd></div>;
    })}
  </dl>;
}

function AnswerEvidence({ event }: { event: AgentEvent }) {
  const notes = [
    ['Assumptions', event.assumptions],
    ['Missing inputs', event.missingInputs],
    ['AI suggestions (unverified)', event.suggestions],
  ] as const;
  return <>
    {event.evidence?.map(item => <details className="text-xs" key={item.id}>
      <summary>{item.label} · {item.tool.replace(/_/g, ' ')}</summary>
      {item.reference && <p className="break-all">{item.source} {item.reference}</p>}
      <pre className="max-h-44 overflow-auto whitespace-pre-wrap break-all">
        {JSON.stringify(item.values, null, 2)}
      </pre>
    </details>)}
    {notes.map(([label, items]) => items?.length ? <div key={label} className="text-xs">
      <p className="font-medium">{label}</p>
      <ul className="ml-4 list-disc">{items.map((item, index) => <li key={index}>{item}</li>)}</ul>
    </div> : null)}
  </>;
}

export function AgentConversation({ project, port }: { project: string; port: WorkspaceAgentPort | null }) {
  const { api } = useAuth();
  const pdfPage = useAppSelector(state => state.ui.modelingMode === 'start' &&
    !state.ui.pdfWorkspaceHidden && state.pdf.totalPages > 0 ? state.pdf.currentPage : null);
  const root = () => api.root(project) + '/agent/sessions';
  const [session, setSession] = useState<string | null>(null);
  const [recent, setRecent] = useState<AgentSession[]>([]);
  const [before, setBefore] = useState<number | null>(null);
  const [events, setEvents] = useState<AgentEvent[]>([]);
  const [cursor, setCursor] = useState(0);
  const [hasMore, setHasMore] = useState(false);
  const [prompt, setPrompt] = useState('');
  const [providerAllowed, setProviderAllowed] = useState(false);
  const [policy, setPolicy] = useState<AgentEgressPolicy>();
  const [policyError, setPolicyError] = useState(false);
  const [policyAttempt, setPolicyAttempt] = useState(0);
  const [replyTo, setReplyTo] = useState<string>();
  const [pending, setPending] = useState<PendingTurn | null>(null);
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  const active = useRef<AbortController | null>(null);
  const createKey = useRef<string>();
  const mounted = useRef(false);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; active.current?.abort(); };
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    setPolicy(undefined);
    setPolicyError(false);
    void api.json<AgentEgressPolicy>(api.root(project) + '/agent/egress', { signal: controller.signal })
      .then(value => {
        if (!controller.signal.aborted) setPolicy(value);
      }).catch(() => {
        if (!controller.signal.aborted) setPolicyError(true);
      });
    return () => controller.abort();
  }, [api, project, policyAttempt]);
  const canSend = policy?.level === 'L0' && providerAllowed;

  function merge(value: AgentTimeline) {
    setEvents(previous => [...new Map([...previous, ...value.events].map(event =>
      [event.cursor, event])).values()].sort((a, b) => a.cursor - b.cursor));
  }

  async function request(action: (signal: AbortSignal) => Promise<void>) {
    if (active.current || !mounted.current) return;
    const controller = new AbortController();
    active.current = controller;
    setBusy(true);
    setNotice('');
    try {
      await action(controller.signal);
    } catch (error) {
      if (!controller.signal.aborted) setNotice(error instanceof Error ? error.message : 'Agent request failed.');
    } finally {
      if (active.current === controller) {
        active.current = null;
        if (!controller.signal.aborted) setBusy(false);
      }
    }
  }

  async function loadRecent(older = false) {
    await request(async signal => {
      const page = await api.json<AgentSessionPage>(root() + (older ? `?before=${before}` : ''), { signal });
      signal.throwIfAborted();
      setRecent(previous => older ? [...previous, ...page.items] : page.items);
      setBefore(page.nextCursor ?? null);
    });
  }

  async function read(id: string, after: number, replace = false) {
    await request(async signal => {
      const value = await api.json<AgentTimeline>(root() + `/${id}?after=${after}`, { signal });
      signal.throwIfAborted();
      if (replace) { setEvents(value.events); setSession(id); setReplyTo(undefined); }
      else merge(value);
      setCursor(value.cursor);
      setHasMore(value.hasMore ?? false);
    });
  }

  async function send(next: PendingTurn) {
    setPending(next);
    await request(async signal => {
      let id = session;
      if (!id) {
        createKey.current ??= crypto.randomUUID();
        const started = await api.post<AgentSession>(root(), { clientRequestId: createKey.current }, { signal });
        signal.throwIfAborted();
        id = started.sessionId;
        setSession(id);
      }
      const path = root() + `/${id}/`;
      const value = next.replyTo
        ? await api.post<AgentTimeline>(path + 'decisions', {
            clientRequestId: next.turn.clientTurnId, actionId: next.replyTo, turn: next.turn,
          }, { signal }, 30000)
        : await api.post<AgentTimeline>(path + 'turns', next.turn, { signal }, 30000);
      signal.throwIfAborted();
      merge(value);
      setPending(null);
      setPrompt('');
      setReplyTo(undefined);
      setProviderAllowed(false);
      if (!value.events.some(event => event.kind !== 'message' && event.kind !== 'step')) {
        setNotice('This turn is still processing. Refresh the session to check for its response.');
      }
    });
  }

  function submit(mode: TurnMode) {
    if (mode === 'conversation' && (!canSend || !prompt.trim())) return;
    const current = port?.readContext();
    const context = current?.context;
    if (context && context.selected.length > 20) {
      setNotice('Select up to 20 objects for this turn.');
      return;
    }
    const turn: AgentTurn = {
      clientTurnId: crypto.randomUUID(),
      prompt: mode === 'conversation' ? prompt.trim() : workflowPrompts[mode],
      context: context ? { ...context, projectId: project, selected: [...context.selected],
        supportedUiActions: [...context.supportedUiActions] } : null,
      localFrames: context?.dirty ? (current?.frames ?? []).map(frame => ({
        ...frame, endpoints: [...frame.endpoints],
      })) : [],
      attachmentRefs: pdfPage === null ? [] : [`pdf-page:${pdfPage}`],
      providerAllowed: mode === 'conversation' && providerAllowed,
      mode,
    };
    void send({ turn, replyTo });
  }

  function locate(event: AgentEvent, targetId: string) {
    const report = (receipt: FocusReceipt) => {
      if (!mounted.current) return;
      if (!session || !event.actionId) { setNotice(receipt.message); return; }
      const body = { clientRequestId: crypto.randomUUID(), actionId: event.actionId, targetId, status: receipt.status };
      void request(async signal => {
        const value = await api.post<AgentTimeline>(root() + `/${session}/receipts`, body, { signal });
        signal.throwIfAborted();
        merge(value);
        setNotice(receipt.message);
      });
    };
    if (port && event.context) port.focus(event.context, targetId, report);
    else report({ status: 'stale', message: 'Open the referenced workspace to locate this frame.' });
  }

  return (
    <div className="mt-3 space-y-2 border-t border-border pt-2">
      <div className="flex flex-wrap gap-2">
        <Button size="sm" variant="outline" disabled={busy} onClick={() => void loadRecent()}>Recent conversations</Button>
        {recent.length > 0 && <select aria-label="Restore conversation" className="max-w-full rounded border px-2"
          value={session ?? ''} disabled={busy || !!pending} onChange={event => void read(event.target.value, 0, true)}>
          <option value="" disabled>Restore conversation</option>
          {recent.map(item => <option key={item.sessionId} value={item.sessionId}>Conversation {item.cursor}</option>)}
        </select>}
        {before !== null && <Button size="sm" variant="outline" disabled={busy} onClick={() => void loadRecent(true)}>Older conversations</Button>}
        {session && <Button size="sm" variant="outline" disabled={busy} onClick={() => void read(session, cursor)}>
          {hasMore ? 'Load more events' : 'Refresh conversation'}
        </Button>}
        {session && <Button size="sm" variant="outline" disabled={busy || !!pending} onClick={() => {
          setSession(null); setEvents([]); setCursor(0); setHasMore(false); setReplyTo(undefined); createKey.current = undefined;
        }}>New conversation</Button>}
      </div>
      {events.length > 0 && <ol aria-label="Conversation" className="space-y-2">
        {events.filter(event => event.kind !== 'receipt' && event.kind !== 'step').map(event => (
          <li key={event.cursor} className="rounded border p-2">
            <p>{event.text}</p>
            {event.attachmentRefs?.length ? <p className="text-xs">{event.attachmentRefs.join(', ')}</p> : null}
            {event.kind === 'error' && <p className="text-xs">{event.errorCode}</p>}
            <AnswerEvidence event={event} />
            <AgentCards project={project} event={event} port={port} notify={setNotice} />
            {event.kind === 'ask' && event.actionId && !events.some(item => item.replyTo === event.actionId) &&
              <Button size="sm" variant="ghost" disabled={busy || !!pending}
                aria-pressed={replyTo === event.actionId} onClick={() => setReplyTo(event.actionId ?? undefined)}>Reply</Button>}
            {event.kind === 'frames' && <>
              <p className="text-xs text-muted-foreground">
                {event.source === 'local' ? 'Unpublished local working copy' : `Revision ${event.context?.revisionId}`}
              </p>
              {event.frames?.map(frame => (
                <div key={frame.id} className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <p>{frame.name} · {frame.endpoints.join(' → ')} · {frame.sectionName ?? frame.sectionId ?? 'Unassigned'}</p>
                    {event.showProperties && <SectionProperties values={frame.properties} />}
                  </div>
                  <Button size="sm" variant="outline" disabled={busy} aria-label={`Locate ${frame.name} from conversation`}
                    onClick={() => locate(event, frame.id)}>Locate</Button>
                </div>
              ))}
            </>}
          </li>
        ))}
      </ol>}
      <form className="space-y-2" onSubmit={event => { event.preventDefault(); submit('conversation'); }}>
        <label className="block">
          <span>{replyTo ? 'Reply to clarification' : 'Ask about the structure'}</span>
          <textarea value={prompt} maxLength={2400} rows={2} disabled={busy || !!pending}
            onChange={event => setPrompt(event.target.value)} className="block w-full rounded border bg-background p-1" />
        </label>
        {pdfPage !== null && <p className="text-xs">PDF page {pdfPage} reference</p>}
        {policy?.level === 'L0' && <label className="flex items-center gap-2 text-xs">
          <input type="checkbox" checked={providerAllowed} disabled={busy || !!pending}
            onChange={event => setProviderAllowed(event.target.checked)} />
          Send this de-identified prompt, workspace type, counts and evidence placeholders to Gemini
        </label>}
        {policy?.level === 'off' && <p className="text-xs">Gemini is disabled for this project.</p>}
        {!policy && !policyError && <p className="text-xs">Loading Gemini policy…</p>}
        {policyError && <Button size="sm" type="button" variant="outline"
          onClick={() => setPolicyAttempt(value => value + 1)}>Retry loading Gemini policy</Button>}
        {replyTo && <p className="text-xs text-muted-foreground">A reply can include the previously approved question.</p>}
        <div className="flex flex-wrap gap-2">
          <Button size="sm" type="submit" disabled={busy || !!pending || !prompt.trim() || !canSend}>Send</Button>
          <Button size="sm" type="button" variant="outline" disabled={busy || !!pending} onClick={() => submit('sections')}>Query sections</Button>
          {port && <details className="w-full text-sm">
            <summary>Workflows</summary>
            <div className="mt-1 flex flex-wrap gap-2">
              <Button size="sm" type="button" variant="outline" disabled={busy || !!pending} onClick={() => submit('beam')}>Inspect beam</Button>
              <Button size="sm" type="button" variant="outline" disabled={busy || !!pending} onClick={() => submit('checks')}>Check saved model</Button>
              <Button size="sm" type="button" variant="outline" disabled={busy || !!pending} onClick={() => submit('footing')}>Review footing reaction</Button>
              <Button size="sm" type="button" variant="outline" disabled={busy || !!pending} onClick={() => submit('task')}>Review current task</Button>
              <Button size="sm" type="button" variant="outline" disabled={busy || !!pending} onClick={() => submit('analysis')}>Review analysis settings</Button>
              <Button size="sm" type="button" variant="outline" disabled={busy || !!pending} onClick={() => submit('restore')}>Review revision restore</Button>
            </div>
          </details>}
          {pending && !busy && <>
            <Button size="sm" type="button" onClick={() => void send(pending)}>Recover last request</Button>
            <Button size="sm" type="button" variant="ghost" onClick={() => {
              setPending(null);
              setNotice('Refresh the conversation to check whether the server received that request.');
            }}>Dismiss retry</Button>
          </>}
        </div>
      </form>
      <p role="status" className="text-xs text-muted-foreground">{busy ? 'Working…' : notice}</p>
    </div>
  );
}
