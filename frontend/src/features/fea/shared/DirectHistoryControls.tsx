import { useEffect, useState } from 'react';
import { Button } from '@/components/ui/button';
import type { DirectHistoryDefinition, DirectRequest, DirectChannelQuery, DirectPeakQuery } from '@/lib/backend/contracts';
import { parseDirectDefinition, parseDirectRequest } from '@/lib/backend/directProject';
import type { LocatedIssue } from '@/lib/backend/staticPlan';
import type { FEAAnalysis } from './useFEAAnalysis';

export function ProjectDirectDefinition({ value, onApply, frames, nodes, patterns, disabled }: {
  value?: DirectHistoryDefinition; onApply: (value: DirectHistoryDefinition | undefined) => void;
  frames: string[]; nodes: string[]; patterns: string[]; disabled: boolean;
}) {
  const [text, setText] = useState('');
  useEffect(() => { setText(value ? JSON.stringify(value, null, 2) : ''); }, [value]);
  let parsed: DirectHistoryDefinition | undefined, error = '';
  try { if (text.trim()) parsed = parseDirectDefinition(text, new Set(frames), new Set(nodes), new Set(patterns)); }
  catch (failure) { error = failure instanceof Error ? failure.message : 'DIRECT_HISTORY_DEFINITION_INVALID'; }
  return <fieldset className="min-w-0 space-y-2 rounded border p-2"><legend>Project direct nonlinear history</legend>
    <p>Fixed-geometry EB hinge dynamics, separate from linear modal history. Define explicit mass, grid dt/steps/output_stride/excitations, mass-proportional damping (1/s), Newton settings, hinges and their engineering sources. Zero displacement/velocity and unstrained initial state; no gravity preload or automatic time-step adjustment.</p>
    <p>Required policies: material_policy = fixed_geometry_bilinear_hinge_dynamics; initial_state = zero_displacement_zero_velocity_unstrained; line_search = armijo_20_halvings_fixed_time_step. Excitations use global UX/UY/UZ, time_history functions and explicit scale_m_s2; record damping is not structural damping. Dynamic J2 layers await qualification.</p>
    <label className="block">Direct history definition JSON<textarea className="h-48 w-full rounded border bg-background p-1 font-mono" maxLength={1048576} disabled={disabled} value={text} onChange={e => setText(e.target.value)}/></label>
    {error && <p role="alert">{error}</p>}
    <Button size="sm" disabled={disabled || !parsed || !!error} onClick={() => { if (parsed) onApply(parsed); }}>Apply direct history to project</Button>
    <Button size="sm" variant="outline" disabled={disabled || !value} onClick={() => onApply(undefined)}>Remove direct history definition</Button>
  </fieldset>;
}

const fields: DirectChannelQuery['field'][] = ['displacements', 'velocities', 'relative_accelerations', 'absolute_accelerations', 'support_actions', 'constraint_actions'];
export function DirectHistoryControls({ mode = 'analysis', analysis: a, definition, scopeCase, blocked, locateIssue }: {
  mode?: 'analysis' | 'results'; analysis: FEAAnalysis; definition?: DirectHistoryDefinition; scopeCase: string; blocked: boolean;
  locateIssue: (issue: LocatedIssue) => void;
}) {
  const u = a.directHistory;
  const [text, setText] = useState(''), [localError, setLocalError] = useState(''), [jobId, setJobId] = useState('');
  const [entity, setEntity] = useState(''), [field, setField] = useState<DirectChannelQuery['field']>('displacements');
  const [cursor, setCursor] = useState(0), [playing, setPlaying] = useState(false);
  const [motionPlaying, setMotionPlaying] = useState(false);
  useEffect(() => {
    try { const saved = localStorage.getItem(u.scope + ':draft'); setText(saved && saved.length <= 1048576 ? saved : ''); setLocalError(''); }
    catch { setText(''); setLocalError('DIRECT_HISTORY_DRAFT_STORAGE_UNAVAILABLE'); }
  }, [u.scope]);
  useEffect(() => { if (u.status) setJobId(u.status.job.job_id); }, [u.status?.job.job_id]);
  useEffect(() => { setCursor(0); setPlaying(false); }, [u.channel]);
  useEffect(() => {
    if (!playing || !u.channel?.rows.length) return;
    const timer = setTimeout(() => {
      if (cursor + 1 >= u.channel!.rows.length) setPlaying(false);
      else setCursor(value => value + 1);
    }, 250);
    return () => clearTimeout(timer);
  }, [playing, cursor, u.channel]);
  useEffect(() => { setMotionPlaying(false); }, [u.status?.job.job_id, u.motion]);
  useEffect(() => {
    if (!motionPlaying || !u.motionVisible || u.busy || !u.motion?.frames.length) return;
    const timer = setTimeout(() => {
      const next = (u.motionIndex ?? 0) + 1;
      if (next >= u.motion!.frames.length) setMotionPlaying(false);
      else u.selectMotion(next);
    }, 250);
    return () => clearTimeout(timer);
  }, [motionPlaying, u.motion, u.motionIndex, u.motionVisible, u.busy]);
  const keys = u.metadata?.dof_keys ?? [];
  const index = Number(entity);
  const selected = Number.isInteger(index) && index >= 0 && index < keys.length ? index : 0;
  const key = keys[selected];
  const channelMatches = !!u.channel && !!key && u.channel.node_id === key[0] && u.channel.dof === key[1] && u.channel.field === field;
  const rows = channelMatches ? u.channel!.rows : [];
  const row = rows[cursor];
  let parsed: DirectRequest | null = null, diagnostic = '';
  try { if (text.trim()) parsed = parseDirectRequest(text); }
  catch (failure) { diagnostic = failure instanceof Error ? failure.message : 'DIRECT_HISTORY_INPUT_INVALID'; }
  function edit(value: string) {
    setText(value); u.invalidate();
    try { localStorage.setItem(u.scope + ':draft', value); setLocalError(''); }
    catch { setLocalError('DIRECT_HISTORY_DRAFT_STORAGE_UNAVAILABLE'); }
  }
  function channel(offset = 0) { if (key) void u.loadChannel({ node_id: key[0], dof: key[1], field, offset, limit: 16 }); }
  const peakAllowed = field !== 'support_actions' && field !== 'constraint_actions';
  const unit = field.endsWith('actions') ? (key?.[1].startsWith('U') ? 'N' : 'N m') : (key?.[1].startsWith('U') ? 'm' : 'rad') + (field === 'velocities' ? '/s' : field.endsWith('accelerations') ? '/s2' : '');
  const xmin = rows[0]?.time ?? 0, xmax = rows[rows.length - 1]?.time ?? 0;
  const ymin = Math.min(...rows.map(r => r.value)), ymax = Math.max(...rows.map(r => r.value));
  const polyline = rows.map(r => `${20 + 280 * (r.time - xmin) / (xmax - xmin || 1)},${150 - 130 * (r.value - ymin) / (ymax - ymin || 1)}`).join(' ');
  return <fieldset className="min-w-0 space-y-2 rounded border p-2"><legend>Direct nonlinear history jobs</legend>
    {mode === 'analysis' && <>
    <p>Fixed internal time step; output stride changes stored samples. Dynamic actions include inertia and mass-proportional damping. Current generation is unqualified pending deferred checks.</p>
    <Button size="sm" variant="outline" disabled={a.busy || a.dirty || !scopeCase} onClick={() => a.reviewPDeltaScope(scopeCase)}>Create EB source input scope</Button>
    <Button size="sm" variant="outline" disabled={blocked || !!u.busy || !definition} onClick={() => { const execution = a.plan?.plan.execution; if (execution && definition && typeof execution.budgets.wall_time_seconds === 'number' && typeof execution.budgets.memory_mib === 'number') edit(JSON.stringify({ definition, wall_time_seconds: Math.min(30, execution.budgets.wall_time_seconds), memory_mib: Math.floor(Math.min(256, execution.budgets.memory_mib)) }, null, 2)); }}>Load saved direct definition</Button>
    <label className="block">Direct history request JSON<textarea className="h-40 w-full rounded border bg-background p-1 font-mono" maxLength={1048576} disabled={!!u.busy} value={text} onChange={e => edit(e.target.value)}/></label>
    {(localError || diagnostic || u.error) && <p role="alert" className="break-all">{localError || diagnostic || u.error}</p>}
    <Button size="sm" variant="outline" disabled={blocked || !!u.busy || !parsed} onClick={() => { if (parsed) void u.reviewInput(parsed, blocked); }}>Review direct history</Button>
    {u.review?.issues?.map((issue, i) => <div key={`${issue.code}:${i}`} role="alert"><p>{issue.code}: {issue.message}</p>{!!issue.entity_ids?.length && <Button size="sm" variant="outline" onClick={() => locateIssue(issue)}>Inspect source entity</Button>}</div>)}
    <Button size="sm" disabled={blocked || !!u.busy || !u.review?.task || !u.review.review_hash || !!localError} onClick={u.submit}>Submit reviewed direct history</Button>
    <Button size="sm" variant="outline" disabled={!!u.busy} onClick={u.recover}>Recover original direct submission</Button>
    </>}
    {mode === 'results' && u.error && <p role="alert" className="break-all text-red-700">{u.error}</p>}
    {mode === 'analysis' && u.status?.job.state === 'succeeded' && <Button size="sm" onClick={a.openResults}>Choose result data</Button>}
    <label className="block">Direct history job ID<input className="w-full rounded border bg-background p-1" value={jobId} onChange={e => setJobId(e.target.value)}/></label>
    <Button size="sm" variant="outline" disabled={!!u.busy || !jobId} onClick={() => u.refresh(jobId)}>Refresh direct job</Button>
    {u.status && <p className="break-all">{u.status.job.job_id} / {u.status.job.state} / revision {u.status.source.revision_id} / {u.status.job.error_code}</p>}
    {u.status?.diagnostic && <details open><summary>Failed internal step {u.status.diagnostic.report.diagnostic.failed_step} at {u.status.diagnostic.report.diagnostic.failed_time.toPrecision(17)} s</summary><p>Last committed internal step {u.status.diagnostic.report.diagnostic.last_committed_step}. Rejected trial state was discarded; no successful response artifact was published.</p><div className="overflow-x-auto"><table aria-label="Direct failed step iteration trace" className="w-full text-left"><thead><tr><th>Iteration</th><th>Normalized residual</th><th>Relative change</th><th>Accepted fraction</th></tr></thead><tbody>{u.status.diagnostic.report.diagnostic.iterations.map(row => <tr key={row.iteration}><td>{row.iteration}</td><td>{row.residual?.toPrecision(17) ?? 'Unavailable'}</td><td>{row.displacement_change?.toPrecision(17) ?? 'Unavailable'}</td><td>{row.accepted_fraction?.toPrecision(17) ?? 'No accepted trial'}</td></tr>)}</tbody></table></div></details>}
    <Button size="sm" variant="outline" disabled={!!u.busy || !u.status || ['succeeded', 'failed', 'cancelled'].includes(u.status.job.state)} onClick={u.cancel}>Cancel direct job</Button>
    {mode === 'results' && u.status?.job.state === 'succeeded' && <>
      <Button size="sm" variant="outline" disabled={!!u.busy} onClick={u.loadMetadata}>Load direct timeline metadata</Button>
      {u.metadata && <><p>{u.metadata.sample_count} stored samples; {u.metadata.quality.committed_steps} committed internal states. dt {u.metadata.source.definition.settings.grid.dt} s; output stride {u.metadata.source.definition.settings.grid.output_stride ?? 1}.</p>
        <label className="block">Source node / DOF<select value={selected} onChange={e => { setEntity(e.target.value); setPlaying(false); }}>{keys.map(([node, dof], i) => <option key={`${node}/${dof}`} value={i}>{node} / {dof}</option>)}</select></label>
        <label className="block">Physical response<select value={field} onChange={e => { setField(e.target.value as DirectChannelQuery['field']); setPlaying(false); }}>{fields.map(value => <option key={value} value={value}>{value}</option>)}</select></label>
        <Button size="sm" variant="outline" disabled={!!u.busy || !key} onClick={() => channel()}>Load first time page</Button>
        <Button size="sm" variant="outline" disabled={!!u.busy || !key || !peakAllowed} onClick={() => { if (key && peakAllowed) void u.loadPeak({ node_id: key[0], dof: key[1], field: field as DirectPeakQuery['field'] }); }}>Query exact internal-step extrema</Button>
        {u.peak && key && u.peak.query.node_id === key[0] && u.peak.query.dof === key[1] && u.peak.query.field === field && <p>All internal steps: min {u.peak.minimum.toPrecision(17)} {unit} at step {u.peak.minimum_step}, {u.peak.minimum_time.toPrecision(17)} s; max {u.peak.maximum.toPrecision(17)} at step {u.peak.maximum_step}, {u.peak.maximum_time.toPrecision(17)} s. A peak state may fall between stored samples.</p>}
      </>}
      {u.metadata && <fieldset className="space-y-2 rounded border p-2"><legend>Frozen structural timeline</legend>
        <p>Relative nodal translations on saved compiled geometry. Displayed members are straight nodal chords; this view does not interpolate beam curvature or hinge rotations. Grey is the frozen original geometry, blue is the displayed deformed geometry.</p>
        <Button size="sm" variant="outline" disabled={!!u.busy || !u.metadata.geometry} onClick={() => u.loadMotion()}>Load first structural time page</Button>
        {!u.metadata.geometry && <p>This historical artifact has no frozen motion geometry.</p>}
        {u.motionDisplayError && <p role="alert">{u.motionDisplayError}</p>}
        {u.motion && <><label className="block">Displacement display scale<input type="number" min={0} max={1000000} value={u.motionScale ?? 1} onChange={e => u.setMotionScale(Number(e.target.value))}/></label>
          <label className="block">Structural stored-sample cursor<input type="range" min={0} max={Math.max(0, u.motion.frames.length - 1)} value={u.motionIndex ?? 0} onChange={e => { setMotionPlaying(false); u.selectMotion(Number(e.target.value)); }}/></label>
          <Button size="sm" variant="outline" disabled={!u.motion.frames.length || !!u.busy} onClick={() => { if (!motionPlaying && (u.motionIndex ?? 0) >= u.motion!.frames.length - 1) u.selectMotion(0); setMotionPlaying(value => !value); }}>{motionPlaying ? 'Pause structural playback' : 'Play structural page (4 samples/s)'}</Button>
          {u.motion.frames[u.motionIndex ?? 0] && <p>Sample {u.motion.frames[u.motionIndex ?? 0].sample_index}; internal step {u.motion.frames[u.motionIndex ?? 0].step}; time {u.motion.frames[u.motionIndex ?? 0].time.toPrecision(17)} s.</p>}
          {u.motion.next_offset !== null && <Button size="sm" variant="outline" disabled={!!u.busy} onClick={() => { setMotionPlaying(false); void u.loadMotion(u.motion!.next_offset!); }}>Next structural time page</Button>}
          <Button size="sm" variant="outline" onClick={() => { setMotionPlaying(false); u.hideMotion(); }}>Hide structural history</Button>
        </>}
      </fieldset>}
      {!!rows.length && <><svg viewBox="0 0 320 180" role="img" aria-label="Direct response versus actual stored time"><path d="M20 20V150H310" fill="none" stroke="currentColor"/><polyline points={polyline} fill="none" stroke="#2563eb" strokeWidth="2"/></svg><p>Current page: {xmin.toPrecision(8)} to {xmax.toPrecision(8)} s; {ymin.toPrecision(8)} to {ymax.toPrecision(8)} {unit}.</p>
        <label className="block">Stored sample cursor<input type="range" min={0} max={rows.length - 1} value={Math.min(cursor, rows.length - 1)} onChange={e => { setPlaying(false); setCursor(Number(e.target.value)); }}/></label>
        <Button size="sm" variant="outline" onClick={() => { if (!playing && cursor >= rows.length - 1) setCursor(0); setPlaying(value => !value); }}>{playing ? 'Pause' : 'Play stored samples (4/s)'}</Button>
        {row && <p>Internal step {row.step}, actual time {row.time.toPrecision(17)} s: {row.value.toPrecision(17)} {unit}. Newton iterations {row.step ? u.metadata?.step_iterations[row.step - 1] : 0}.</p>}
        {row && <Button size="sm" variant="outline" disabled={!!u.busy} onClick={() => { const sampleIndex = row.step === u.status!.source.definition.settings.grid.steps ? u.metadata!.sample_count - 1 : row.step / (u.status!.source.definition.settings.grid.output_stride ?? 1); void u.loadHinges(sampleIndex); }}>Load hinges at cursor</Button>}
        <div className="overflow-x-auto"><table className="w-full text-left"><thead><tr><th>Internal step</th><th>Time (s)</th><th>Value ({unit})</th></tr></thead><tbody>{rows.map(r => <tr key={r.step}><td>{r.step}</td><td>{r.time.toPrecision(17)}</td><td>{r.value.toPrecision(17)}</td></tr>)}</tbody></table></div>
        {u.channel?.next_offset !== null && u.channel?.next_offset !== undefined && <Button size="sm" variant="outline" disabled={!!u.busy} onClick={() => channel(u.channel!.next_offset!)}>Next time page</Button>}
      </>}
      {u.hinges && <details><summary>Hinges: internal step {u.hinges.step}, time {u.hinges.time} s</summary><pre className="max-h-64 overflow-auto">{JSON.stringify(u.hinges.rows, null, 2)}</pre>{u.hinges.next_offset !== null && <Button size="sm" variant="outline" disabled={!!u.busy} onClick={() => u.loadHinges(u.hinges!.sample_index, u.hinges!.next_offset!)}>Next hinge page</Button>}</details>}
    </>}
  </fieldset>;
}
