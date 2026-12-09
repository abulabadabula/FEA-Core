import { createContext, useContext, useMemo, useState, type ReactNode } from 'react';
import { Button } from '@/components/ui/button';
import { useRoute } from 'wouter';
import { useAuth } from '@/contexts/AuthContext';
import { AgentConversation } from './AgentConversation';
import type { FocusReceipt, SelectionReference, WorkspaceAgentPort } from './WorkspaceAgentPort';

const AgentContext = createContext<{
  openAgent: () => void;
  register: (port: WorkspaceAgentPort | null) => void;
} | null>(null);

export const useStructuralAgent = () => useContext(AgentContext);

type DockState = 'closed' | 'expanded' | 'collapsed';

export function AgentProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<DockState>('closed');
  const [port, setPort] = useState<WorkspaceAgentPort | null>(null);
  const commands = useMemo(() => ({ openAgent: () => setState('expanded'), register: setPort }), []);
  return (
    <AgentContext.Provider value={commands}>
      {children}
      {state !== 'closed' && <AgentDock expanded={state === 'expanded'} port={port}
        toggle={() => setState(state === 'expanded' ? 'collapsed' : 'expanded')} />}
    </AgentContext.Provider>
  );
}

function AgentDock({ expanded, port, toggle }: {
  expanded: boolean;
  port: WorkspaceAgentPort | null;
  toggle: () => void;
}) {
  const [reference, setReference] = useState<SelectionReference | null>(null);
  const [receipt, setReceipt] = useState<FocusReceipt | null>(null);
  const { profile } = useAuth();
  const [, route] = useRoute('/editor/:projectId');
  return (
    <section aria-label="Structural Agent" className="shrink-0 border-t border-border bg-background">
      <div className="flex items-center justify-between gap-2 px-4 py-1">
        <h2 className="text-sm font-semibold">Structural Agent</h2>
        <Button variant="ghost" size="sm" aria-expanded={expanded} aria-controls="structural-agent-selection" onClick={toggle}>
          {expanded ? 'Collapse' : 'Expand'}
        </Button>
      </div>
      <div id="structural-agent-selection" hidden={!expanded} className="max-h-[28dvh] overflow-auto px-4 pb-3 text-sm">
        {port ? <Button size="sm" variant="outline" onClick={() => {
          setReference(port.readContext());
          setReceipt(null);
        }}>Reference current selection</Button> : <p>Open a 2D or 3D FEA workspace to reference its selected frames.</p>}
        {reference && (
          <div className="mt-2 space-y-1">
            {reference.frames.length > 0 && <p className="text-xs text-muted-foreground">
              {reference.context.dirty ? 'Unpublished local working copy' : `Revision ${reference.context.revisionId}`}
            </p>}
            {reference.issues.map(issue => <p key={issue}>{issue}</p>)}
            <ul className="divide-y divide-border">
              {reference.frames.map(frame => (
                <li key={frame.id} className="flex flex-wrap items-center justify-between gap-2 py-1">
                  <div>
                    <strong>{frame.name}</strong> <span className="text-xs text-muted-foreground">{frame.id}</span>
                    <div className="text-xs">
                      Endpoints {frame.endpoints.join(' → ')} · Section {frame.sectionName ?? (frame.sectionId ? 'Unavailable' : 'Unassigned')}
                      {frame.sectionId && ` (${frame.sectionId})`}
                    </div>
                  </div>
                  <Button size="sm" variant="outline" aria-label={`Locate ${frame.name}`} onClick={() => {
                    if (port) port.focus(reference.context, frame.id, setReceipt);
                    else setReceipt({ status: 'stale', message: 'The original workspace is no longer active.' });
                  }}>Locate</Button>
                </li>
              ))}
            </ul>
          </div>
        )}
        <div role="status" className="text-xs text-muted-foreground">{receipt?.message}</div>
        {profile === 'local' && route?.projectId && <AgentConversation project={route.projectId} port={port} />}
      </div>
    </section>
  );
}
