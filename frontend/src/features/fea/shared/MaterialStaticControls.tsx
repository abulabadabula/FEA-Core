import { useEffect, useState } from 'react';
import { Button } from '@/components/ui/button';
import type { HingePathDefinition, LayeredPathDefinition, MaterialStaticRequest } from '@/lib/backend/contracts';
import { parseMaterialStaticDefinition, validateLayeredTargets, type LayerShellTarget } from '@/lib/backend/materialStaticProject';
import type { FEAAnalysis } from './useFEAAnalysis';
import { parseMaterialStaticRequest } from './useMaterialStatic';
import type { LocatedIssue } from '@/lib/backend/staticPlan';
import { materialPathPoints, type MaterialPathMonitor } from '@/lib/backend/materialPath';

export function ProjectMaterialStaticDefinition({ value, onApply, frames, nodes, cases, shells, disabled }: {
  value?: HingePathDefinition | LayeredPathDefinition; onApply: (value: HingePathDefinition | LayeredPathDefinition | undefined) => void;
  frames: string[]; nodes: string[]; cases: string[]; shells: LayerShellTarget[]; disabled: boolean;
}) {
  const [text, setText] = useState('');
  useEffect(() => { setText(value ? JSON.stringify(value, null, 2) : ''); }, [value]);
  let parsed: HingePathDefinition | LayeredPathDefinition | undefined, error = '';
  try { if (text.trim()) { parsed = parseMaterialStaticDefinition(text, new Set(frames), new Set(nodes), new Set(cases)); validateLayeredTargets(parsed, shells); } }
  catch (failure) { error = failure instanceof Error ? failure.message : 'MATERIAL_STATIC_DEFINITION_INVALID'; }
  return <fieldset className="min-w-0 space-y-2 rounded border p-2"><legend>Project material static path definition</legend>
    <p>Explicit series hinges: source frame, end I/J, local RY/RZ; stiffness in NÂ·m/rad, yield moment in NÂ·m, hardening ratio. Include stiffness_basis, yield_basis and hardening_basis for every hinge. Values must come from engineering sources. Fixed geometry; no P-Delta coupling.</p>
    <p>Definition JSON: material_policy = fixed_geometry_bilinear_hinges; settings contains id, constitutive.hinges, case_id, control (load/displacement), targets, optional preload_case_id, and control_node/control_dof for displacement control. hinge_sources binds each hinge_id to its three sources.</p>
    <p>For metal layers use material_policy = fixed_geometry_j2_mitc4_layers, mass_policy = not_used_in_static_material_path, transverse_shear = elastic_layer_integrated_5_over_6. settings.constitutive.shells contains element_id and ordered layers: thickness (m), E/yield_stress/hardening_pa (Pa), nu, points (2 or 3). Layer order runs from negative to positive shell-local z. layer_sources binds element_id/layer_index to thickness_basis, elastic_basis, yield_basis, hardening_basis and integration_basis. No concrete damage or transverse shear yielding.</p>
    {parsed?.material_policy === 'fixed_geometry_j2_mitc4_layers' && <ul aria-label="Layer thickness totals">{parsed.settings.constitutive.shells?.map(assignment => <li key={assignment.element_id}>{assignment.element_id}: sum {assignment.layers.reduce((sum, layer) => sum + layer.thickness, 0).toPrecision(12)} m / physical {shells.find(shell => shell.id === assignment.element_id)?.thickness.toPrecision(12)} m</li>)}</ul>}
    <textarea aria-label="Project hinge static path JSON" className="h-48 w-full rounded border bg-background p-1 font-mono" maxLength={1048576} disabled={disabled} value={text} onChange={e => setText(e.target.value)}/>
    {error && <p role="alert">{error}</p>}
    <Button size="sm" disabled={disabled || !parsed || !!error} onClick={() => { if (parsed) onApply(parsed); }}>Apply material path to project</Button>
    <Button size="sm" variant="outline" disabled={disabled || !value} onClick={() => onApply(undefined)}>Remove material path definition</Button>
  </fieldset>;
}

export function MaterialStaticControls({ mode = 'analysis', analysis: a, definition, blocked, locateIssue }: {
  mode?: 'analysis' | 'results'; analysis: FEAAnalysis; definition?: HingePathDefinition | LayeredPathDefinition; blocked: boolean; locateIssue: (issue: LocatedIssue) => void;
}) {
  const u = a.materialStatic;
  const failure = u.status?.diagnostic?.report.diagnostic;
  const configuredHinges = u.status?.source.definition.settings.constitutive.hinges ?? [];
  const canInspectFailure = !a.dirty && a.revision?.metadata.revision_id === u.status?.source.revision_id;
  const [text, setText] = useState(''), [localError, setLocalError] = useState(''), [jobId, setJobId] = useState('');
  const [step, setStep] = useState(0), [shellId, setShellId] = useState('');
  const [axis, setAxis] = useState<0 | 1 | 2>(0);
  const [useMonitor, setUseMonitor] = useState(false), [monitorNode, setMonitorNode] = useState('');
  const [monitorDof, setMonitorDof] = useState<MaterialPathMonitor['dof']>('UY');
  useEffect(() => {
    try { const saved = localStorage.getItem(u.scope + ':draft'); setText(saved && saved.length <= 1048576 ? saved : ''); setLocalError(''); }
    catch { setText(''); setLocalError('MATERIAL_STATIC_DRAFT_STORAGE_UNAVAILABLE'); }
  }, [u.scope]);
  useEffect(() => { if (u.status) { setJobId(u.status.job.job_id); setStep(0); } }, [u.status?.job.job_id]);
  let parsed: MaterialStaticRequest | null = null, diagnostic = '';
  try { if (text.trim()) parsed = parseMaterialStaticRequest(text); }
  catch (failure) { diagnostic = failure instanceof Error ? failure.message : 'MATERIAL_STATIC_INPUT_INVALID'; }
  function edit(value: string) {
    setText(value); u.invalidate();
    try { localStorage.setItem(u.scope + ':draft', value); setLocalError(''); }
    catch { setLocalError('MATERIAL_STATIC_DRAFT_STORAGE_UNAVAILABLE'); }
  }
  const shellAssignments = u.status?.source.definition.settings.constitutive.shells ?? [];
  const selectedShell = shellAssignments.some(shell => shell.element_id === shellId) ? shellId : shellAssignments[0]?.element_id ?? '';
  const scene = u.path ? materialPathPoints(u.path) : null;
  const points = scene?.points.map(row => [row[0], row[axis + 1]]) ?? [];
  const xs = points.map(p => p[0]), ys = points.map(p => p[1]);
  const xmin = Math.min(...xs), xmax = Math.max(...xs), ymin = Math.min(...ys), ymax = Math.max(...ys), dx = xmax - xmin || 1, dy = ymax - ymin || 1;
  const polyline = points.map(([x, y]) => `${20 + 280 * (x - xmin) / dx},${150 - 130 * (y - ymin) / dy}`).join(' ');
  return <fieldset className="min-w-0 space-y-2 rounded border p-2"><legend>Material static path jobs</legend>
    {mode === 'analysis' && <>
    <p>Small-strain fixed-geometry EB frames with bilinear series hinges, or original Q4 MITC4 metal J2 layers. Layer transverse shear remains elastic. Every task starts with fresh material state. Result quality replays committed states and equilibrium using shared native constitutive helpers; qualification remains pending.</p>
    <Button size="sm" variant="outline" disabled={a.busy || a.dirty || !definition} onClick={() => { if (definition) void a.reviewMaterialScope(definition.settings.case_id, definition.settings.preload_case_id); }}>Create main and preload input scope</Button>
    <Button size="sm" variant="outline" disabled={blocked || !!u.busy || !definition} onClick={() => {
      const execution = a.plan?.plan.execution;
      if (definition && execution && typeof execution.budgets.wall_time_seconds === 'number' && typeof execution.budgets.memory_mib === 'number') edit(JSON.stringify({ definition, wall_time_seconds: Math.min(30, execution.budgets.wall_time_seconds), memory_mib: Math.floor(Math.min(256, execution.budgets.memory_mib)) }, null, 2));
    }}>Load saved hinge path</Button>
    <label className="block">Material static request JSON<textarea className="h-40 w-full rounded border bg-background p-1 font-mono" maxLength={1048576} disabled={!!u.busy} value={text} onChange={e => edit(e.target.value)}/></label>
    {(localError || diagnostic || u.error) && <p role="alert" className="break-all">{localError || diagnostic || u.error}</p>}
    <Button size="sm" variant="outline" disabled={blocked || !!u.busy || !parsed} onClick={() => { if (parsed) void u.reviewInput(parsed, blocked); }}>Review material static task</Button>
    {u.review?.issues?.map((issue, i) => <div key={`${issue.code}:${i}`} role="alert"><p>{issue.code}: {issue.message}</p>{!!issue.entity_ids?.length && <Button size="sm" variant="outline" onClick={() => locateIssue(issue)}>Inspect source entity</Button>}</div>)}
    <Button size="sm" disabled={blocked || !!u.busy || !u.review?.task || !u.review.review_hash || !!localError} onClick={u.submit}>Submit reviewed material path</Button>
    <Button size="sm" variant="outline" disabled={!!u.busy} onClick={u.recover}>Recover original material submission</Button>
    </>}
    {mode === 'results' && u.error && <p role="alert" className="break-all text-red-700">{u.error}</p>}
    {mode === 'analysis' && u.status?.job.state === 'succeeded' && <Button size="sm" onClick={a.openResults}>Choose result data</Button>}
    <label className="block">Material job ID<input className="w-full rounded border bg-background p-1" value={jobId} onChange={e => setJobId(e.target.value)}/></label>
    <Button size="sm" variant="outline" disabled={!!u.busy || !jobId} onClick={() => u.refresh(jobId)}>Refresh material job</Button>
    {u.status && <p className="break-all">{u.status.job.job_id} Â· {u.status.job.state} Â· frozen revision {u.status.source.revision_id} {u.status.job.error_code}</p>}
    {failure && <details open><summary>Failed material step {failure.failed_step} · {failure.phase} · {failure.case_id}</summary>
      <p>Steps and iterations start at zero. Frozen target {failure.target.toPrecision(17)}; failed iteration {failure.failed_iteration}; last committed step {failure.last_committed_step}. Failed trial responses were discarded.</p>
      <p>Configured hinges shown: {failure.hinge_ids.length} of {failure.hinge_count}.</p>
      {!canInspectFailure && <p>Source inspection requires the unchanged frozen revision shown above.</p>}
      {configuredHinges.filter(h => failure.hinge_ids.includes(h.id)).map(h => <Button key={h.id} size="sm" variant="outline" disabled={!canInspectFailure} onClick={() => locateIssue({ code: failure.error_code, pointer: '', entity_ids: [h.element_id] })}>Inspect {h.id} / {h.element_id} / {h.end} / {h.axis}</Button>)}
      <p>Showing the last {failure.iterations.length} of {failure.recorded_iterations} recorded Newton rows. Rows describe trials; step completion requires dual convergence. No successful partial path is published.</p>
      <div className="overflow-x-auto"><table aria-label="Failed material step iterations" className="w-full text-left"><thead><tr><th>Iteration</th><th>Relative residual</th><th>Control error</th><th>Relative displacement change</th><th>Accepted fraction</th></tr></thead><tbody>
        {failure.iterations.map(row => <tr key={row.iteration}><td>{row.iteration}</td><td>{row.residual.toPrecision(17)}</td><td>{row.control_error.toPrecision(17)}</td><td>{row.displacement_change?.toPrecision(17) ?? 'unavailable'}</td><td>{row.accepted_fraction?.toPrecision(17) ?? 'none'}</td></tr>)}
      </tbody></table></div>
    </details>}
    <Button size="sm" variant="outline" disabled={!!u.busy || !u.status || ['succeeded', 'failed', 'cancelled'].includes(u.status.job.state)} onClick={u.cancel}>Cancel material job</Button>
    {mode === 'results' && u.status?.job.state === 'succeeded' && <>
      <label className="flex gap-2"><input type="checkbox" aria-label="Plot monitored displacement" checked={useMonitor} disabled={!!u.busy} onChange={e => setUseMonitor(e.target.checked)}/>Plot an explicit source displacement</label>
      {useMonitor && <><label className="block">Monitor source node ID<input aria-label="Material path monitor node" maxLength={128} className="w-full rounded border bg-background p-1" value={monitorNode} disabled={!!u.busy} onChange={e => setMonitorNode(e.target.value)}/></label>
        <label className="block">Monitor translation<select aria-label="Material path monitor DOF" value={monitorDof} disabled={!!u.busy} onChange={e => setMonitorDof(e.target.value as MaterialPathMonitor['dof'])}>{(['UX', 'UY', 'UZ'] as const).map(dof => <option key={dof} value={dof}>{dof} (m)</option>)}</select></label></>}
      <Button size="sm" variant="outline" disabled={!!u.busy || (useMonitor && !monitorNode.trim())} onClick={() => u.loadPath(0, useMonitor ? { node_id: monitorNode.trim(), dof: monitorDof } : undefined)}>Load path curve and values</Button>
      <label className="block">Base force axis<select value={axis} onChange={e => setAxis(Number(e.target.value) as 0 | 1 | 2)}>{['X', 'Y', 'Z'].map((label, i) => <option key={label} value={i}>{label} (N)</option>)}</select></label>
      {!!points.length && <><svg viewBox="0 0 320 180" role="img" aria-label={`Stored material path page: signed base force versus ${scene?.label}`}><path d="M20 20V150H310" fill="none" stroke="currentColor"/><polyline points={polyline} fill="none" stroke="#2563eb" strokeWidth="2"/></svg><p>Current page in recorded order; x = {scene?.label}; y = signed base support force (N). Range x {xmin.toPrecision(8)} to {xmax.toPrecision(8)}, y {ymin.toPrecision(8)} to {ymax.toPrecision(8)}.</p></>}
      {u.path && <><div className="overflow-x-auto"><table className="w-full text-left"><thead><tr><th>Step / phase</th><th>Load factor</th><th>Control / monitor (m)</th><th>Base force (N)</th><th>Residual</th></tr></thead><tbody>{u.path.rows.map(r => <tr key={r.step}><td>{r.step} / {r.phase}</td><td>{r.load_factor.toPrecision(17)}</td><td>{(u.path?.monitor_node ? r.monitor_displacement : r.control_displacement)?.toPrecision(17) ?? 'â€”'}</td><td>{r.base_wrench_global_origin[axis].toPrecision(17)}</td><td>{r.residual.toPrecision(17)}</td></tr>)}</tbody></table></div>{u.path.next_offset !== null && <Button size="sm" variant="outline" disabled={!!u.busy} onClick={() => u.loadPath(u.path!.next_offset!, u.path!.monitor_node && u.path!.monitor_dof ? { node_id: u.path!.monitor_node, dof: u.path!.monitor_dof } : undefined)}>Next path page</Button>}</>}
      <label className="block">Committed step (zero based)<input type="number" min={0} max={2099} step={1} value={step} onChange={e => setStep(Number(e.target.value))}/></label>
      {!!shellAssignments.length && <><label className="block">Frozen layered source shell<select value={selectedShell} onChange={e => setShellId(e.target.value)}>{shellAssignments.map(shell => <option key={shell.element_id} value={shell.element_id}>{shell.element_id}</option>)}</select></label><Button size="sm" variant="outline" disabled={!!u.busy || !Number.isInteger(step) || step < 0 || !selectedShell} onClick={() => u.loadLayers(step, selectedShell)}>Load J2 layer states</Button></>}
      {u.layers?.step === step && u.layers.element_id === selectedShell && <><p>Shell-local xx, yy, xy stress in Pa; z in metres. Plastic strain includes zz and engineering xy/yz/xz; transverse shear is elastic.</p><div className="overflow-x-auto"><table aria-label="J2 shell layer states" className="w-full text-left"><thead><tr><th>In-plane / layer / thickness point</th><th>z (m)</th><th>Stress xx / yy / xy (Pa)</th><th>Equivalent plastic strain</th></tr></thead><tbody>{u.layers.rows.map(row => <tr key={row.id}><td>{row.in_plane_point} / {row.layer_index} / {row.thickness_point}</td><td>{row.z.toPrecision(17)}</td><td>{row.stress.map(v => v.toPrecision(17)).join(' / ')}</td><td>{row.equivalent_plastic_strain.toPrecision(17)}</td></tr>)}</tbody></table></div><details><summary>Full strain and plastic state values</summary><pre className="max-h-64 overflow-auto">{JSON.stringify(u.layers.rows, null, 2)}</pre></details>{u.layers.next_offset !== null && <Button size="sm" variant="outline" disabled={!!u.busy} onClick={() => u.loadLayers(step, selectedShell, u.layers!.next_offset!)}>Next layer state page</Button>}</>}
      {(['hinges', 'dofs', 'iterations'] as const).map(kind => <Button key={kind} size="sm" variant="outline" disabled={!!u.busy || !Number.isInteger(step) || step < 0} onClick={() => u.loadState(step, kind)}>Load {kind}</Button>)}
      {u.hinges?.step === step && <><div className="overflow-x-auto"><table className="w-full text-left"><thead><tr><th>Hinge / member / axis</th><th>Rotation (rad)</th><th>Moment (NÂ·m)</th><th>Plastic rotation (rad)</th><th>Backstress (NÂ·m)</th></tr></thead><tbody>{u.hinges.rows.map(r => <tr key={r.id}><td>{r.id} / {r.element_id} / {r.end} / {r.axis}</td><td>{r.rotation.toPrecision(17)}</td><td>{r.moment.toPrecision(17)}</td><td>{r.plastic_rotation.toPrecision(17)}</td><td>{r.backstress.toPrecision(17)}</td></tr>)}</tbody></table></div>{u.hinges.next_offset !== null && <Button size="sm" variant="outline" disabled={!!u.busy} onClick={() => u.loadState(step, 'hinges', u.hinges!.next_offset!)}>Next hinge page</Button>}</>}
      {(['dofs', 'iterations'] as const).map(kind => { const page = u[kind]; return page?.step === step ? <div key={kind}><details><summary>{kind} Â· step {step} Â· full precision values</summary><pre className="max-h-64 overflow-auto">{JSON.stringify(page.rows, null, 2)}</pre></details>{page.next_offset !== null && <Button size="sm" variant="outline" disabled={!!u.busy} onClick={() => u.loadState(step, kind, page.next_offset!)}>Next {kind} page</Button>}</div> : null; })}
    </>}
  </fieldset>;
}
