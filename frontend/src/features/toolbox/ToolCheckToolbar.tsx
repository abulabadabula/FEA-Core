import { createContext, useContext, type ReactNode } from 'react';
import { SheetButton } from './reports/SheetButton';
import { Save } from 'lucide-react';
import { targetKinds, type TargetKind } from './projectChecks';

export const ToolCheckControlsContext = createContext<{
  projectName?: string;
  report?: { title: string; id: string; ready: boolean };
  kind: TargetKind;
  reference: string;
  targetReference: string;
  canCreate: boolean;
  saving: boolean;
  canSave: boolean;
  setKind: (kind: TargetKind) => void;
  setReference: (reference: string) => void;
  save: () => void;
  feedback: ReactNode;
} | null>(null);

export function useToolCheckControls() {
  return useContext(ToolCheckControlsContext);
}

export function ToolCheckToolbar({ children, actions, setReporting }: { children?: ReactNode; actions?: ReactNode; setReporting?: (on: boolean) => void }) {
  const check = useToolCheckControls();

  return <>
    <div className="sx-toolbar">
      {check && <>
        <label className="sx-field sx-check-field">
          Check target
          <select className="sx-select" aria-label="Check target" value={check.kind}
            onChange={event => check.setKind(event.target.value as TargetKind)}>
            {targetKinds.map(option => <option key={option.id} value={option.id}>{option.label}</option>)}
          </select>
        </label>
        <label className="sx-field sx-check-field">
          Target reference
          <input className="sx-select sx-check-reference" maxLength={160} spellCheck={false}
            required={check.canCreate && check.kind !== 'project'}
            value={check.reference} onChange={event => check.setReference(event.target.value)}
            placeholder={check.kind === 'project' ? 'Whole project' : ''} />
        </label>
      </>}
      {children}
      {(check?.canCreate || actions) && (
        <span className="sx-panel-actions sx-check-actions">
          {check?.canCreate && (
            <button type="button" className="sx-btn" disabled={!check.canSave || check.saving} onClick={check.save}>
              <Save size={13} aria-hidden="true" />
              {check.saving ? 'Saving…' : 'Run & save check'}
            </button>
          )}
          {check?.report && <SheetButton setReporting={setReporting} {...check.report} project={check.projectName ?? ''} reference={check.targetReference} />}
          {actions}
        </span>
      )}
    </div>
    {check?.feedback}
  </>;
}
