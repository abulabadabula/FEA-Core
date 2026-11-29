import { useEffect, useState } from 'react';
import { Button } from '@/components/ui/button';
import type { PDeltaSettings } from '@/lib/backend/contracts';
import { parsePDeltaSettings } from '@/lib/backend/pdeltaProject';

const defaults = { load_steps: 4, max_iterations: 30, displacement_tolerance: 1e-8, residual_tolerance: 1e-8, max_reduced_dofs: 600 };
const fields = [
  ['load_steps', 'Load steps', 1, 100, 1],
  ['max_iterations', 'Maximum iterations per step', 2, 100, 1],
  ['displacement_tolerance', 'Relative displacement tolerance', 1e-12, 1e-5, 'any'],
  ['residual_tolerance', 'Relative residual tolerance', 1e-12, 1e-5, 'any'],
  ['max_reduced_dofs', 'Maximum reduced DOFs', 1, 1200, 1],
] as const;

export function ProjectPDeltaDefinition({ value, cases, onApply, disabled, singleCase = false }: {
  value?: PDeltaSettings; cases: string[]; onApply: (value: PDeltaSettings | undefined) => void; disabled: boolean; singleCase?: boolean;
}) {
  const [draft, setDraft] = useState(() => ({ ...defaults, ...value, case_ids: value?.case_ids ?? [] }));
  useEffect(() => { setDraft({ ...defaults, ...value, case_ids: value?.case_ids ?? [] }); }, [value]);
  let parsed: PDeltaSettings | undefined, error = '';
  try {
    const settings = parsePDeltaSettings(JSON.stringify(draft), new Set(cases));
    if (singleCase && (settings.case_ids.length !== 1 || draft.max_reduced_dofs > 600 || draft.load_steps * draft.max_iterations > 1200)) {
      throw new Error('Select one case with at most 600 reduced DOFs and 1200 step-iterations.');
    }
    parsed = settings;
  }
  catch (failure) { error = failure instanceof Error ? failure.message : 'PDELTA_SETTINGS_INVALID'; }
  const choices = [...new Set([...cases, ...draft.case_ids])];
  return <fieldset className="min-w-0 space-y-2 rounded border p-2" disabled={disabled}>
    <legend>Project P-Delta settings</legend>
    <p>{singleCase ? 'Select one static case for 3D Euler–Bernoulli frame analysis.' : 'EB initial-force iteration. Selected static cases and linear-add combinations solve independently.'}</p>
    {choices.map(id => <label key={id} className="block"><input type="checkbox" checked={draft.case_ids.includes(id)} onChange={e => setDraft(previous => ({ ...previous, case_ids: e.target.checked ? (singleCase ? [id] : [...previous.case_ids, id]) : previous.case_ids.filter(c => c !== id) }))}/> {id}{!cases.includes(id) && ' (unavailable)'}</label>)}
    {!choices.length && <p>Define a linear static case first.</p>}
    {fields.map(([key, label, min, max, step]) => <label key={key} className="block">{label}<input type="number" className="w-full rounded border bg-background p-1" min={min} max={singleCase && key === 'max_reduced_dofs' ? 600 : max} step={step} value={Number.isFinite(draft[key]) ? draft[key] : ''} onChange={e => setDraft(previous => ({ ...previous, [key]: e.target.value === '' ? NaN : Number(e.target.value) }))}/></label>)}
    {error && <p role="status">{error}</p>}
    <Button size="sm" variant="outline" disabled={disabled || !parsed} onClick={() => { if (parsed) onApply(parsed); }}>Apply project P-Delta settings</Button>
    <Button size="sm" variant="outline" disabled={disabled || !value} onClick={() => onApply(undefined)}>Remove project P-Delta settings</Button>
    <p>Apply stores settings in project JSON and undo history. Save the revision before creating its input scope.</p>
  </fieldset>;
}
