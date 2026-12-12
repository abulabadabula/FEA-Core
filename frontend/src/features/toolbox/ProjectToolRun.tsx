import { Component, Suspense, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { Link } from 'wouter';
import { useAuth } from '@/contexts/AuthContext';
import { APIError } from '@/lib/backend/api';
import {
  formatCheckNumber, saveCheck, targetKinds, toolboxPath, type CheckInput,
  type SavedCheck, type TargetKind, type ToolInputs,
} from './projectChecks';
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

export function ProjectToolRun({ projectId, tool, previous, canCreate = true, agentReaction, agentSection }: {
  projectId: string;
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

  return <ToolCheckContext.Provider value={context}>
    <div className="mb-4 rounded-lg border border-border bg-card p-3">
      {previous && <p className="mb-2 text-sm">
        {canCreate ? 'Inputs from ' : 'Saved inputs for '}{formatCheckNumber(previous.number)}
        {canCreate && '. Running a check assigns a new number.'}
        {!canCreate && ` · ${previous.target_reference}`}
      </p>}
      {canCreate && <>
        <div className="flex flex-wrap items-end gap-3">
          <label className="text-sm">Check target
            <select aria-label="Check target" className="block rounded border border-border bg-background p-1.5" value={kind}
              onChange={event => setKind(event.target.value as TargetKind)} disabled={saving}>
              {targetKinds.map(option => <option key={option.id} value={option.id}>{option.label}</option>)}
            </select>
          </label>
          <label className="text-sm">Target reference
            <input className="block w-64 max-w-full rounded border border-border bg-background p-1.5"
              maxLength={160} value={reference} onChange={event => setReference(event.target.value)}
              placeholder={kind === 'project' ? 'Whole project' : 'e.g. B-12 or North frame'} disabled={saving} />
          </label>
          <button type="button" className="sx-btn" disabled={!current || saving} onClick={() => void record()}>
            {saving ? 'Saving…' : 'Run & save check'}
          </button>
        </div>
        {!receipt && <p className="mt-2 text-xs text-muted-foreground">
          Results below are a live preview. Enter a target and run a check to save its inputs and assign a number.
        </p>}
      </>}
      {error && <p className="mt-2 text-sm text-destructive" role="alert">{error}</p>}
      {receipt && <p className="mt-2 text-sm" role="status">
        Saved <Link className="underline" href={`${toolPath}/checks/${receipt.number}`}>{formatCheckNumber(receipt.number)}</Link>.
        {JSON.stringify(current) !== receipt.payload && ' Current edits are pending a new check.'}
      </p>}
    </div>
    <ToolInputBoundary onFailure={() => setInputs(null)}>
      <Suspense fallback={<p className="sx-note" role="status">Loading calculator…</p>}>
        <fieldset disabled={saving || !canCreate} className="min-w-0">
          <tool.component storageKey={storageKey} agentReaction={agentReaction} agentSection={agentSection} />
        </fieldset>
      </Suspense>
    </ToolInputBoundary>
  </ToolCheckContext.Provider>;
}
