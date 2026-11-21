import { ModalMassControls } from './ModalMassControls';
import { useEffect, useRef, useState } from 'react';
import type { HistorySliceQuery } from '@/lib/backend/contracts';
import { SpectrumControls } from './SpectrumControls';
import { HistoryRecordPreview } from './ProjectSpectrumDefinitions';
import { parseHistorySettings } from '@/lib/backend/historyProject';
import type { ModalInput, SpectrumSettings, ModalHistorySettings } from '@/lib/backend/contracts';
import { ModalViewControls } from './ModalViewControls';
import { Button } from '@/components/ui/button';
import type { FEAAnalysis } from './useFEAAnalysis';

const number = (value: number | null | undefined, precision = 12) => value == null ? 'n/a' : value.toPrecision(precision);
export function ModalResultTable({ analysis: a, modalInput, spectrumDefinitions, historyDefinitions }: { analysis: FEAAnalysis; modalInput?: ModalInput; spectrumDefinitions?: SpectrumSettings[]; historyDefinitions?: ModalHistorySettings[] }) {
  const overview = a.modalOverview;
  if (!overview) return null;
  const summary = overview.provenance.summary, page = a.modalPage;
  const diagnostics = summary.solver_diagnostics;
  return <div className="space-y-2" aria-label="Modal results">
    <h3 className="font-semibold">Modal results · {overview.quality}</h3>
    <p aria-label="Frozen result modal method">Frozen result modal method: {summary.settings.method ?? 'reciprocal_symmetric_dense/1 (legacy default)'} · Reduced DOF budget {summary.settings.max_reduced_dofs ?? 600}</p>
    <p aria-label="Frozen result modal verification">Frozen result modal verification: {overview.provenance.quality.reference_version ?? 'dense_spectral/1 (legacy default)'}</p>
    {overview.provenance.quality.sparse_reference && <details><summary>Sparse verification diagnostics</summary><p>Input entries {overview.provenance.quality.sparse_reference.matrix_nnz} · Maximum factor entries {overview.provenance.quality.sparse_reference.max_factor_nnz} · Factorizations {overview.provenance.quality.sparse_reference.factorizations}</p><p>Accessible mass error bounds kg: {overview.provenance.quality.sparse_reference.accessible_error_bound_kg.map(v => number(v)).join(' / ')}</p><ul>{overview.provenance.quality.sparse_reference.brackets.map(([low, high, below, above], i) => <li key={i}>Mode {i + 1}: {number(low)}–{number(high)} rad²/s² · inertia counts {below}/{above}</li>)}</ul></details>}
    {diagnostics && <details aria-label="Selected sparse solver diagnostics"><summary>Sparse solver diagnostics</summary>
      <p className="break-all">{diagnostics.version} · Solver observations; independent quality is reported separately.</p>
      <p>Reduced / finite / massless DOFs: {diagnostics.reduced_dofs} / {diagnostics.finite_modes} / {diagnostics.massless_dofs}</p>
      <p>Matrix entries {diagnostics.matrix_nnz} · Pair factor entries {diagnostics.pair_factor_nnz} · Mass factor {diagnostics.mass_factor_columns} columns / {diagnostics.mass_factor_nnz} entries</p>
      <p>Inverse applications (not iteration counts): {diagnostics.inverse_applications} total · ARPACK {diagnostics.arpack_inverse_applications} · Refinement {diagnostics.refinement_inverse_applications}</p>
      <p>Refinement steps {diagnostics.refinement_steps} · Projected modes {diagnostics.projected_modes} · ARPACK update limit {diagnostics.arpack_iteration_limit}</p>
      <p>Pair routine tolerance {number(diagnostics.eigenpair_tolerance)} · Elapsed seconds {number(diagnostics.eigenpair_elapsed_seconds)} (excludes admission, range solve and independent verification)</p>
      <p>Normalized stiffness bounds: {number(diagnostics.stiffness.lower)} / {number(diagnostics.stiffness.upper)} · Admission factor entries {diagnostics.stiffness.factor_nnz} · Reconstruction error {number(diagnostics.stiffness.reconstruction_error)}</p>
      <p>Normalized active mass bounds: {number(diagnostics.active_mass.lower)} / {number(diagnostics.active_mass.upper)} · Admission factor entries {diagnostics.active_mass.factor_nnz} · Reconstruction error {number(diagnostics.active_mass.reconstruction_error)}</p>
      <p>Reciprocal range bounds: {number(diagnostics.reciprocal_lower)} / {number(diagnostics.reciprocal_upper)}</p>
      <div className="overflow-x-auto"><table aria-label="Sparse mass range diagnostics" className="w-full text-left"><thead><tr><th scope="col" className="pr-2">Direction</th><th scope="col" className="pr-2">LSMR iterations</th><th scope="col" className="pr-2">Residual</th><th scope="col">Condition estimate</th></tr></thead><tbody>{diagnostics.range_iterations_xyz.map((count, i) => <tr key={i}><td className="pr-2">{['UX', 'UY', 'UZ'][i]}</td><td className="pr-2">{count}</td><td className="pr-2 whitespace-nowrap">{number(diagnostics.range_residuals_xyz[i], 6)}</td><td className="whitespace-nowrap">{number(diagnostics.range_condition_estimates_xyz[i], 6)}</td></tr>)}</tbody></table></div>
      <p>Range iteration limit {diagnostics.range_iteration_limit}. Zero-excitation directions record zero range iterations. ARPACK iteration counts are unavailable.</p>
    </details>}
    {!diagnostics && summary.settings.method === 'reciprocal_sparse_coordinate/1' && <p>Solver diagnostics are unavailable for this historical result.</p>}
    <p>Normalized shapes are not physical displacements. Global translations have unit 1; rotations have unit 1/m. The maximum translation is normalized to +1.</p>
    <p className="break-all">Frozen revision {overview.revision_id} · Plan {overview.plan_id}</p>
    {a.oldResult && <p role="status" className="text-amber-800">Current model differs. These results belong to the frozen revision.</p>}
    <p>{a.manifest?.engine} {a.manifest?.engine_version} · {summary.case_id}</p>
    <p>Physical DOFs {summary.physical_dofs} · Reduced DOFs {summary.reduced_dofs} · Resolved finite modes {summary.resolved_finite_modes}</p>
    <p>Mass sources: self {summary.mass_definition.element_self_mass ? 'on' : 'off'}, concentrated {summary.mass_definition.nodal?.length ?? 0}, patterns {summary.mass_definition.load_patterns?.length ?? 0}</p>
    <details><summary>Independent residual and orthogonality checks</summary><ul>{overview.provenance.quality.metrics.map((metric, i) => <li key={i}>{metric.name}{metric.mode_index ? ` · mode ${metric.mode_index}` : ''}: {number(metric.error)} ≤ {number(metric.limit)}</li>)}</ul></details>
    <div className="overflow-x-auto"><table aria-label="Modal frequencies and participation" className="w-full text-left"><thead><tr><th>Mode</th><th>Hz / period s</th><th>Γ X/Y/Z</th><th>Effective mass X/Y/Z (kg)</th><th>Relative residual</th></tr></thead><tbody>{summary.modes.map(mode => <tr key={mode.mode_id} className="border-t"><td><Button size="sm" variant="outline" disabled={a.busy} aria-label={`Load modal shape ${mode.mode_id}`} onClick={() => a.queryModalShape(mode.mode_id)}>{mode.mode_id}</Button></td><td>{number(mode.frequency_hz)}<br/>{number(mode.period_s)}</td><td>{mode.participation_xyz.map(v => number(v)).join(' / ')}</td><td>{mode.effective_mass_xyz_kg.map(v => number(v)).join(' / ')}</td><td>{number(mode.residual_relative)}</td></tr>)}</tbody></table></div>
    <div className="overflow-x-auto"><table aria-label="Modal mass coverage" className="w-full text-left"><thead><tr><th>Direction</th><th>Represented kg</th><th>Accessible kg</th><th>Captured kg</th><th>Accessible ratio</th></tr></thead><tbody>{summary.direction_mass.map(m => <tr key={m.direction} className="border-t"><td>{m.direction}</td><td>{number(m.represented_mass_kg)}</td><td>{number(m.accessible_mass_kg)}</td><td>{number(m.captured_mass_kg)}</td><td>{number(m.accessible_ratio)}</td></tr>)}</tbody></table></div>
    <ModalMassControls analysis={a} input={modalInput}/>
    <ModalViewControls analysis={a}/>
    <SpectrumControls key={overview.result_id} analysis={a} input={modalInput} definitions={spectrumDefinitions}/>
    <HistoryControls key={a.modalHistory.scope} analysis={a} input={modalInput} definitions={historyDefinitions}/>
    {page && <><p>{page.mode_id} · Global normalized amplitudes, float64 values</p><table aria-label="Modal shape amplitudes" className="w-full text-left"><thead><tr><th>Node / DOF</th><th>Amplitude</th><th>Unit</th></tr></thead><tbody>{page.rows.map(row => <tr key={row.index} className="border-t"><td>{row.node_id} / {row.dof}</td><td>{number(row.amplitude, 17)}</td><td>{row.unit}</td></tr>)}</tbody></table>{page.next_offset !== null && <Button size="sm" variant="outline" disabled={a.busy} onClick={() => a.queryModalShape(page.mode_id, true)}>Next modal shape page</Button>}</>}
  </div>;
}

function HistoryControls({ analysis: a, input, definitions }: { analysis: FEAAnalysis; input?: ModalInput; definitions?: ModalHistorySettings[] }) {
  const h = a.modalHistory;
  const [text, setText] = useState(''), [draftError, setDraftError] = useState('');
  const [definitionId, setDefinitionId] = useState('');
  const [wall, setWall] = useState('30'), [memory, setMemory] = useState('256');
  const [jobId, setJobId] = useState(''), [entity, setEntity] = useState('0');
  const [field, setField] = useState<HistorySliceQuery['field']>('signed_responses');
  const [timeIndex, setTimeIndex] = useState('0');
  const [playing, setPlaying] = useState(false);
  const historyLoader = useRef(h.loadSamples);
  historyLoader.current = h.loadSamples;
  useEffect(() => {
    try { const saved = localStorage.getItem(h.scope + ':draft'); if (saved && saved.length <= 1048576) setText(saved); }
    catch { setDraftError('HISTORY_DRAFT_STORAGE_UNAVAILABLE'); }
  }, [h.scope]);
  useEffect(() => { if (h.status) setJobId(h.status.job.job_id); }, [h.status?.job.job_id]);
  const blocked = !!h.busy || a.dirty || a.oldResult || !input;
  const index = Number(entity), start = Number(timeIndex);
  const validQuery = Number.isSafeInteger(index) && index >= 0 && Number.isSafeInteger(start) && start >= 0 && start <= 50000;
  const playbackNext = h.page?.next_time_index ?? null;
  useEffect(() => {
    if (!playing) return;
    if (h.error || h.status?.job.state !== 'succeeded' || !validQuery) { setPlaying(false); return; }
    if (h.busy) return;
    const next = playbackNext;
    if (next == null) { setPlaying(false); return; }
    const timer = setTimeout(() => { void historyLoader.current({ field, entity_indices: [index], first_time_index: next, limit: 64 }); }, 500);
    return () => clearTimeout(timer);
  }, [playing, h.busy, h.error, h.status?.job.state, playbackNext, field, index, validQuery]);
  function query(first: number) {
    setPlaying(false);
    if (validQuery) void h.loadSamples({ field, entity_indices: [index], first_time_index: first, limit: 64 });
  }
  let preview: ModalHistorySettings | null = null, diagnostic = '';
  try { if (text.trim()) preview = parseHistorySettings(text); }
  catch (failure) { diagnostic = failure instanceof Error ? failure.message : 'HISTORY_INPUT_INVALID'; }
  return <section aria-label="Linear modal time history" className="space-y-2 rounded border p-2">
    <h4 className="font-semibold">Linear modal time history</h4>
    <p>Base acceleration only. Enter SI time-record settings with explicit scale, damping, time step, output stride and initial modal coordinates. Mass and modes must match the selected frozen modal result.</p>
    <label className="block">Project history definition<select aria-label="Result project history definition" className="w-full rounded border bg-background" value={definitions?.some(d => d.id === definitionId) ? definitionId : ''} onChange={e => setDefinitionId(e.target.value)}><option value="">Choose a saved definition</option>{definitions?.map(d => <option key={d.id} value={d.id}>{d.id}</option>)}</select></label>
    <Button size="sm" variant="outline" disabled={!!h.busy || !definitions?.some(d => d.id === definitionId)} onClick={() => {
      const definition = definitions?.find(d => d.id === definitionId); if (!definition) return;
      const next = JSON.stringify(definition, null, 2); setText(next); h.invalidate();
      try { localStorage.setItem(h.scope + ':draft', next); setDraftError(''); } catch { setDraftError('HISTORY_DRAFT_STORAGE_UNAVAILABLE'); }
    }}>Load project history into request</Button>
    <label className="block">History settings JSON<textarea aria-label="History settings JSON" className="w-full rounded border bg-background p-1" rows={7} value={text} maxLength={1048576} onChange={event => {
      const value = event.target.value; setText(value); h.invalidate();
      try { localStorage.setItem(h.scope + ':draft', value); setDraftError(''); }
      catch { setDraftError('HISTORY_DRAFT_STORAGE_UNAVAILABLE'); }
    }}/></label>
    <p>Request edits stay local until explicitly applied in Project linear modal-history definitions above. Saved project definitions participate in project save/import/export and undo/redo.</p>
    {preview && <HistoryRecordPreview settings={preview}/>}
    {diagnostic && <p role="alert">{diagnostic}</p>}
    {(draftError || h.error) && <p role="alert" className="break-all text-red-700">{draftError || h.error}</p>}
    <Button size="sm" variant="outline" disabled={blocked || !preview || !!diagnostic} onClick={() => h.reviewInput(text, input, a.dirty || a.oldResult)}>Review history and modal dependency</Button>
    {h.review && <div><p>Frozen mass and modes reviewed. Integration dt {h.review.query.settings.grid.dt} s; steps {h.review.query.settings.grid.steps}; output stride {h.review.query.settings.grid.output_stride}.</p>{h.review.warnings.map(w => <p key={w}>{w}</p>)}</div>}
    <label className="block">Wall limit (s)<input aria-label="History wall limit" className="w-full rounded border p-1" type="number" min={1} max={120} value={wall} onChange={e => setWall(e.target.value)}/></label>
    <label className="block">Memory limit (MiB)<input aria-label="History memory limit" className="w-full rounded border p-1" type="number" min={32} max={2048} value={memory} onChange={e => setMemory(e.target.value)}/></label>
    <Button size="sm" disabled={blocked || !h.review || !!draftError} onClick={() => h.submit(Number(wall), Number(memory))}>Submit reviewed history</Button>
    <Button size="sm" variant="outline" disabled={!!h.busy} onClick={h.recover}>Recover original submission</Button>
    <label className="block">History job ID<input aria-label="History job ID" className="w-full rounded border p-1" value={jobId} onChange={e => setJobId(e.target.value)}/></label>
    <Button size="sm" variant="outline" disabled={!!h.busy || !jobId} onClick={() => h.refresh(jobId)}>Refresh history job</Button>
    {h.status && <p className="break-all">{h.status.job.job_id} · {h.status.job.state} · {h.status.job.error_code ?? ''}</p>}
    <Button size="sm" variant="outline" disabled={!!h.busy || !h.status || ['succeeded', 'failed', 'cancelled'].includes(h.status.job.state)} onClick={h.cancel}>Cancel history job</Button>
    {h.status?.job.state === 'succeeded' && <>
      <p>Signed samples use original integration indices and seconds. Skipped output steps are not interpolated. Support actions represent retained-modal restoring force.</p>
      <label className="block">Response field<select aria-label="History response field" className="w-full rounded border p-1" value={field} onChange={e => { h.clearSamples(); setField(e.target.value as HistorySliceQuery['field']); }}><option value="signed_responses">Signed recovered channel</option><option value="relative_accelerations">Relative acceleration</option><option value="absolute_accelerations">Absolute acceleration</option></select></label>
      <label className="block">{field === 'signed_responses' ? 'Channel index' : 'Physical DOF index'}<input aria-label="History entity index" className="w-full rounded border p-1" type="number" min={0} value={entity} onChange={e => { h.clearSamples(); setEntity(e.target.value); }}/></label>
      <label className="block">First integration index<input aria-label="History first integration index" className="w-full rounded border p-1" type="number" min={0} max={h.metadata?.settings.grid.steps ?? 50000} value={timeIndex} onChange={e => { h.clearSamples(); setTimeIndex(e.target.value); }}/></label>
      <Button size="sm" variant="outline" disabled={!!h.busy || !validQuery} onClick={() => query(start)}>Load signed time samples</Button>
      <Button size="sm" variant="outline" disabled={!playing && (!!h.busy || !h.page?.chunk || !validQuery)} onClick={() => setPlaying(value => !value)}>{playing ? 'Pause stored blocks' : 'Play stored blocks'}</Button>
      <p>Block playback advances stored samples only; it does not change integration, output stride, or exact peaks.</p>
      {h.metadata && <details><summary>Frozen channel and DOF mapping; exact internal-step peaks</summary><pre className="max-h-64 overflow-auto">{JSON.stringify({ channels: h.metadata.channels, dof_keys: h.metadata.dof_keys, minima: h.metadata.minima, maxima: h.metadata.maxima, minimum_internal_steps: h.metadata.minimum_internal_steps, maximum_internal_steps: h.metadata.maximum_internal_steps }, null, 2)}</pre></details>}
      {h.page?.chunk && <>
        <HistoryBlockCurve samples={h.page.chunk.samples} field={h.page.chunk.field}/>
        <table className="w-full text-left" aria-label="History signed samples"><thead><tr><th>Integration index</th><th>Time (s)</th><th>Float64 value</th></tr></thead><tbody>{h.page.chunk.samples.map(s => <tr key={s.time_index}><td>{s.time_index}</td><td>{number(s.time_s, 17)}</td><td>{s.values.map(v => number(v, 17)).join(' / ')}</td></tr>)}</tbody></table>
      </>}
      {h.page?.next_time_index != null && <Button size="sm" variant="outline" disabled={!!h.busy} onClick={() => query(h.page!.next_time_index!)}>Next stored time block</Button>}
    </>}
  </section>;
}

function HistoryBlockCurve({ samples, field }: { samples: Array<{ time_s: number; values: number[] }>; field: string }) {
  if (!samples.length) return null;
  const first = samples[0].time_s, last = samples[samples.length - 1].time_s;
  const values = samples.map(s => s.values[0]);
  const low = Math.min(...values), high = Math.max(...values);
  const span = high - low || Math.max(Math.abs(high), 1);
  const points = samples.map((s, i) => `${20 + (s.time_s - first) / (last - first || 1) * 280},${135 - (values[i] - low) / span * 110}`).join(' ');
  return <figure><figcaption>{field}: current stored block · {number(first)}–{number(last)} s</figcaption>
    <svg viewBox="0 0 320 160" role="img" aria-label="Signed history block curve" className="w-full"><path d="M20 15V135H305" fill="none" stroke="currentColor"/><polyline points={points} fill="none" stroke="#2563eb" strokeWidth="2"/><text x="20" y="154" fontSize="10">Time (s)</text><text x="24" y="12" fontSize="10">{number(high, 5)}</text></svg>
    <p>Lines join stored samples for display; exact values remain in the table.</p>
  </figure>;
}
