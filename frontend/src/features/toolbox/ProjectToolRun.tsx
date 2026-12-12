import { Component, Suspense, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { Link } from 'wouter';
import { useAuth } from '@/contexts/AuthContext';
import { APIError } from '@/lib/backend/api';
import {
  formatCheckNumber, saveCheck, toolboxPath, type CheckInput,
  type SavedCheck, type TargetKind, type ToolInputs,
} from './projectChecks';
import { ToolCheckControlsContext } from './ToolCheckToolbar';
import type { ToolDef } from './toolRegistry';
import { ToolCheckContext, type ToolProps } from './useToolState';
import '@/styles/spreadsheet-ui/index.css';

class ToolInputBoundary extends Component<{ children: ReactNode; onFailure: () => void }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  componentDidCatch() { this.props.onFailure(); }
  render() {
    return this.state.failed
      ? <p role="alert" className="sx-error">This calculator could not open these inputs.</p>
      : this.props.children;
  }
}

export function ProjectToolRun({ projectId, projectName, tool, previous, canCreate = true, agentReaction, agentSection }: {
  projectId: string;
  projectName?: string;
  tool: ToolDef;
  previous?: SavedCheck;
  canCreate?: boolean;
} & Pick<ToolProps, 'agentReaction' | 'agentSection'>) {
  const { api, profile, tenantId, user } = useAuth();
  const [kind, setKind] = useState<TargetKind>(previous?.target_kind ?? 'component');
  const [reference, setReference] = useState(previous?.target_reference ?? '');
  const [inputs, setInputs] = useState<ToolInputs | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [receipt, setReceipt] = useState<{ number: number; payload: string }>();
  const active = useRef<AbortController | null>(null);
  const pending = useRef<{ key: string; payload: string }>();
  const context = useMemo(() => ({ initialInputs: previous?.inputs, publish: setInputs }), [previous]);
  const storageKey = JSON.stringify(['project-toolbox.inputs.v1', profile, tenantId, user?.id, projectId, tool.id]);
  const toolPath = toolboxPath(projectId);
  const targetReference = reference.trim() || (kind === 'project' ? 'Whole project' : '');
  const current: CheckInput | null = inputs && targetReference ? {
    tool_id: tool.id, target_kind: kind, target_reference: targetReference, input_version: 1, inputs,
  } : null;

  useEffect(() => () => { active.current?.abort(); }, []);

  async function record() {
    if (!current || active.current || !canCreate) return;
    const payload = JSON.stringify(current);
    if (new TextEncoder().encode(JSON.stringify(current.inputs)).length > 65536) {
      setError('Check inputs must be at most 64 KiB.');
      return;
    }
    if (pending.current?.payload !== payload) pending.current = { key: crypto.randomUUID(), payload };
    const controller = new AbortController();
    active.current = controller;
    setSaving(true);
    setError('');
    try {
      const saved = await saveCheck(api, projectId, current, pending.current.key, controller.signal);
      if (controller.signal.aborted) return;
      pending.current = undefined;
      setReceipt({ number: saved.number, payload });
    } catch (reason) {
      if (!controller.signal.aborted) {
        if (reason instanceof APIError && reason.status > 0 && reason.status < 500) {
          setError(`Could not save the check (${reason.code}).`);
        } else {
          setError('Could not confirm the save. Retry with the same inputs or check the project history.');
        }
      }
    } finally {
      active.current = null;
      if (!controller.signal.aborted) setSaving(false);
    }
  }

  const payloadChanged = receipt && JSON.stringify(current) !== receipt.payload;
  const feedback = <>
    {previous && <p className="sx-note sx-check-feedback">
      Inputs from {formatCheckNumber(previous.number)}
    </p>}
    {error && <p className="sx-note sx-error sx-check-feedback" role="alert">{error}</p>}
    {receipt && <p className="sx-note sx-check-feedback" role="status">
      Saved <Link className="underline" href={`${toolPath}/checks/${receipt.number}`}>{formatCheckNumber(receipt.number)}</Link>.
      {payloadChanged && ' Current edits are pending a new check.'}
    </p>}
  </>;

  return <ToolCheckContext.Provider value={context}>
    <ToolCheckControlsContext.Provider value={{
      report: tool.id === 'timber-pole-wall' ? undefined : { title: tool.title, id: tool.id, ready: inputs !== null },
      projectName, kind, reference, targetReference, canCreate, saving, canSave: current !== null,
      setKind, setReference, save: record, feedback,
    }}>
      <ToolInputBoundary onFailure={() => setInputs(null)}>
        <Suspense fallback={<p className="sx-note" role="status">Loading calculator…</p>}>
          <fieldset data-calculation="" disabled={saving || !canCreate} className="min-w-0">
            <tool.component storageKey={storageKey} agentReaction={agentReaction} agentSection={agentSection} />
          </fieldset>
        </Suspense>
      </ToolInputBoundary>
    </ToolCheckControlsContext.Provider>
  </ToolCheckContext.Provider>;
}
