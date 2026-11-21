import { useEffect, useState } from 'react';
import { Button } from '@/components/ui/button';
import type { SpectrumSettings, ModalHistorySettings } from '@/lib/backend/contracts';
import { parseHistorySettings, saveHistoryDefinition } from '@/lib/backend/historyProject';
import { parseSpectrum } from '@/lib/backend/spectrumView';
import { saveSpectrumDefinition } from '@/lib/backend/spectrumProject';
import type { CanonicalAxialSettings } from '@/lib/backend/contracts';
import { parseUnilateralSettings } from '@/lib/backend/unilateralProject';

export function ProjectSpectrumDefinitions({ definitions, onApply, disabled }: { definitions: SpectrumSettings[]; onApply: (value: SpectrumSettings[] | undefined) => void; disabled: boolean }) {
  const [chosen, setChosen] = useState(''), [text, setText] = useState(''), [error, setError] = useState('');
  useEffect(() => {
    const saved = definitions.find(s => s.id === chosen);
    if (saved) setText(JSON.stringify(saved, null, 2));
    else { setChosen(''); setText(''); }
  }, [definitions, chosen]);
  let parsed: SpectrumSettings | null = null, diagnostic = '';
  try { if (text) parsed = parseSpectrum(text); } catch (failure) { diagnostic = failure instanceof Error ? failure.message : 'SPECTRUM_INPUT_INVALID'; }
  function apply() {
    if (!parsed) return;
    try { const next = saveSpectrumDefinition(definitions, parsed); setChosen(parsed.id); onApply(next); setError(''); }
    catch (failure) { setError(failure instanceof Error ? failure.message : 'SPECTRUM_DEFINITION_INVALID'); }
  }
  return <fieldset aria-label="Project spectrum definitions" className="min-w-0 space-y-2 rounded border p-2"><legend>Project spectrum definitions</legend>
    <p>Save spectrum parameters in project JSON and revision metadata. Apply and Remove each use one undo step. They do not submit analysis or store result IDs. Saving changes the revision; an updated modal result must be reviewed before submitting its spectrum.</p>
    <label className="block">Saved project spectrum<select aria-label="Saved project spectrum" className="w-full rounded border bg-background" value={chosen} disabled={disabled} onChange={e => { setChosen(e.target.value); setError(''); }}><option value="">New definition</option>{definitions.map(s => <option key={s.id} value={s.id}>{s.id}</option>)}</select></label>
    <p>Enter SpectrumSettings JSON with explicit damping, directions, scale_m_s2, combinations, coverage and extrapolation. The same parameter format is used in the spectrum request editor.</p>
    <label className="block">Project spectrum JSON<textarea aria-label="Project spectrum JSON" className="h-36 w-full rounded border bg-background p-1 font-mono" maxLength={1048576} value={text} disabled={disabled} onChange={e => { setText(e.target.value); setError(''); }}/></label>
    {(error || diagnostic) && <p role="alert">{error || diagnostic}</p>}
    <div className="flex flex-wrap gap-2"><Button size="sm" disabled={disabled || !parsed} onClick={apply}>Apply project spectrum</Button><Button size="sm" variant="outline" disabled={disabled || !chosen} onClick={() => { const next = definitions.filter(s => s.id !== chosen); onApply(next.length ? next : undefined); }}>Remove project spectrum</Button></div>
  </fieldset>;
}

export function ProjectHistoryDefinitions({ definitions, onApply, disabled, nodes, patterns }: {
  definitions: ModalHistorySettings[]; onApply: (value: ModalHistorySettings[] | undefined) => void;
  disabled: boolean; nodes: string[]; patterns: string[];
}) {
  const [chosen, setChosen] = useState(''), [text, setText] = useState(''), [error, setError] = useState('');
  useEffect(() => {
    const saved = definitions.find(h => h.id === chosen);
    if (saved) setText(JSON.stringify(saved, null, 2));
    else { setChosen(''); setText(''); }
  }, [definitions, chosen]);
  let parsed: ModalHistorySettings | null = null, diagnostic = '';
  try { if (text.trim()) parsed = parseHistorySettings(text, new Set(nodes), new Set(patterns)); }
  catch (failure) { diagnostic = failure instanceof Error ? failure.message : 'HISTORY_INPUT_INVALID'; }
  function apply() {
    if (!parsed) return;
    try {
      const next = saveHistoryDefinition(definitions, parsed, new Set(nodes), new Set(patterns));
      setChosen(parsed.id); onApply(next); setError('');
    } catch (failure) { setError(failure instanceof Error ? failure.message : 'HISTORY_DEFINITION_INVALID'); }
  }
  return <fieldset aria-label="Project history definitions" className="min-w-0 space-y-2 rounded border p-2"><legend>Project linear modal-history definitions</legend>
    <p>Apply and Remove each use one undo step. Definitions travel with project save/import/export and revision metadata. They store parameters, without job/result IDs. After changing a definition, save a revision and review a modal result for that revision.</p>
    <label className="block">Saved project history<select aria-label="Saved project history" className="w-full rounded border bg-background" value={chosen} disabled={disabled} onChange={e => { setChosen(e.target.value); setError(''); }}><option value="">New definition</option>{definitions.map(h => <option key={h.id} value={h.id}>{h.id}</option>)}</select></label>
    <label className="block">Project history JSON<textarea aria-label="Project history JSON" className="h-40 w-full rounded border bg-background p-1 font-mono" maxLength={1048576} value={text} disabled={disabled} onChange={e => { setText(e.target.value); setError(''); }}/></label>
    {(error || diagnostic) && <p role="alert">{error || diagnostic}</p>}
    {parsed && <HistoryRecordPreview settings={parsed}/>}
    <div className="flex flex-wrap gap-2"><Button size="sm" disabled={disabled || !parsed} onClick={apply}>Apply project history</Button><Button size="sm" variant="outline" disabled={disabled || !chosen} onClick={() => { const next = definitions.filter(h => h.id !== chosen); onApply(next.length ? next : undefined); }}>Remove project history</Button></div>
  </fieldset>;
}

export function HistoryRecordPreview({ settings }: { settings: ModalHistorySettings }) {
  return <div aria-label="History record preview" className="space-y-2">
    <p>Integration dt {settings.grid.dt} s · {settings.grid.steps} steps · end {settings.grid.dt * settings.grid.steps} s · output stride {settings.grid.output_stride ?? 1}. Structural modal damping {settings.damping}; linear record interpolation; each direction has explicit zero/reject extrapolation.</p>
    {!(settings.grid.excitations?.length) && <p>No base excitation: response comes only from explicit initial modal coordinates/velocities.</p>}
    {(settings.grid.excitations ?? []).map(e => {
      const points = e.function.points, first = points[0][0], last = points[points.length - 1][0];
      let low = Infinity, high = -Infinity;
      for (const [, amplitude] of points) { low = Math.min(low, amplitude); high = Math.max(high, amplitude); }
      const span = high - low || Math.max(Math.abs(high), 1);
      const stride = Math.max(1, Math.ceil(points.length / 1000));
      const shown = points.filter((_, i) => i % stride === 0 || i === points.length - 1);
      const plot = shown.map(([t, value]) => `${20 + (t - first) / (last - first || 1) * 280},${135 - (value - low) / span * 110}`).join(' ');
      return <figure key={e.direction}><figcaption>{e.direction}: {points.length} record points; {first}–{last} s; dimensionless ordinate × {e.scale_m_s2} m/s²; extrapolation {e.extrapolation}</figcaption>
        <svg viewBox="0 0 320 160" role="img" aria-label={`${e.direction} base acceleration record preview`} className="w-full"><path d="M20 15V135H305" fill="none" stroke="currentColor"/><polyline points={plot} fill="none" stroke="#2563eb" strokeWidth="2"/><text x="20" y="154" fontSize="10">Time (s)</text></svg>
        {stride > 1 && <p>Preview reduces drawing points only; stored input and integration use the full record.</p>}
        {e.extrapolation === 'reject' && (first > 0 || last < settings.grid.dt * settings.grid.steps) && <p role="alert">The integration grid extends outside this record; job review will reject it.</p>}
      </figure>;
    })}
  </div>;
}

export function ProjectUnilateralDefinition({ value, frames, cases, disabled, onApply }: {
  value?: CanonicalAxialSettings; frames: string[]; cases: string[]; disabled: boolean;
  onApply: (value: CanonicalAxialSettings | undefined) => void;
}) {
  const [text, setText] = useState(''), [error, setError] = useState(''), [memberId, setMemberId] = useState('');
  useEffect(() => { setText(value ? JSON.stringify(value, null, 2) : ''); setError(''); }, [value]);
  let parsed: CanonicalAxialSettings | null = null, diagnostic = '';
  try { if (text.trim()) parsed = parseUnilateralSettings(text, new Set(frames), new Set(cases)); }
  catch (failure) { diagnostic = failure instanceof Error ? failure.message : 'UNILATERAL_DEFINITION_INVALID'; }
  const selected = parsed?.assignments.find(a => a.element_id === memberId) ?? parsed?.assignments[0];
  const assigned = new Set(parsed?.assignments.map(a => a.element_id) ?? []);
  const missing = frames.filter(id => !assigned.has(id));
  return <fieldset aria-label="Project axial-only one-way definition" className="min-w-0 space-y-2 rounded border p-2"><legend>Project axial-only one-way analysis</legend>
    <p>This definition explicitly uses source EB geometry and E×A for axial response only. Flexural/torsional properties stay in the source model. Explicit zero RX/RY/RZ restraints are required at every source node; free translations remain in the analysis.</p>
    <p>Global fixed supports and selected nodal-force patterns only. MPCs, releases/end regions/modifiers, member loads, active self-weight and P-Delta coupling are outside this subset. Apply stores parameters and uses one undo step; it does not run analysis.</p>
    <Button size="sm" variant="outline" disabled={disabled || !frames.length || !cases.length} onClick={() => {
      setText(JSON.stringify({ id: value?.id ?? 'axial:analysis', idealization: 'axial_only_from_eb_geometry/1', assignments: frames.map(element_id => ({ element_id, behavior: 'bilateral' })), case_ids: value?.case_ids ?? [cases[0]], max_iterations: 40, force_tolerance_n: 1e-7, extension_tolerance_m: 1e-12, member_load_policy: 'reject_member_loads_and_active_self_weight', mass_policy: 'not_used_in_static_axial_analysis', geometric_policy: 'fixed_geometry_no_pdelta' }, null, 2)); setError('');
    }}>Create complete axial assignment template</Button>
    <label className="block">Axial-only analysis JSON<textarea aria-label="Axial-only analysis JSON" className="h-40 w-full rounded border bg-background p-1 font-mono" maxLength={1048576} value={text} disabled={disabled} onChange={e => { setText(e.target.value); setError(''); }}/></label>
    {(error || diagnostic) && <p role="alert">{error || diagnostic}</p>}
    {parsed && <>
      {!!missing.length && <p role="status">{missing.length} source members still need explicit behavior; numerical execution will refuse incomplete coverage.</p>}
      <label className="block">Axial source member<select aria-label="Axial source member" className="w-full rounded border bg-background" disabled={disabled} value={selected?.element_id ?? ''} onChange={e => setMemberId(e.target.value)}>{parsed.assignments.map(a => <option key={a.element_id} value={a.element_id}>{a.element_id}</option>)}</select></label>
      {selected && <label className="block">Axial member behavior<select aria-label="Axial member behavior" className="w-full rounded border bg-background" disabled={disabled} value={selected.behavior} onChange={e => {
        const behavior = e.target.value as 'bilateral' | 'tension_only' | 'compression_only';
        setText(JSON.stringify({ ...parsed, assignments: parsed!.assignments.map(a => a.element_id === selected.element_id ? { ...a, behavior } : a) }, null, 2)); setError('');
      }}><option value="bilateral">Bilateral axial</option><option value="tension_only">Tension only</option><option value="compression_only">Compression only</option></select></label>}
    </>}
    <div className="flex flex-wrap gap-2"><Button size="sm" disabled={disabled || !parsed || !!missing.length} onClick={() => {
      if (!parsed) return;
      try { onApply(parsed); setError(''); } catch (failure) { setError(failure instanceof Error ? failure.message : 'UNILATERAL_DEFINITION_INVALID'); }
    }}>Apply axial-only definition</Button><Button size="sm" variant="outline" disabled={disabled || !value} onClick={() => onApply(undefined)}>Remove axial-only definition</Button></div>
  </fieldset>;
}
