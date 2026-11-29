import { pDeltaActionComponents, type PDeltaActionComponent } from './pdeltaMember';
import { useEffect, useState } from 'react';
import { Button } from '@/components/ui/button';
import type { FEAAnalysis } from './useFEAAnalysis';
import type { LocatedIssue } from '@/lib/backend/staticPlan';
import type { PDeltaRequest, PDeltaSettings } from '@/lib/backend/contracts';
import { parsePDeltaRequest } from './usePDelta';

export function PDeltaControls({ mode = 'analysis', analysis: a, definition, scopeBlocked, blocked, locateIssue }: {
  mode?: 'analysis' | 'results'; analysis: FEAAnalysis; definition?: PDeltaSettings; scopeBlocked: boolean; blocked: boolean; locateIssue: (issue: LocatedIssue) => void;
}) {
  const p = a.pdelta;
  const cloud = a.profile === 'cloud';
  const [text, setText] = useState(''), [localError, setLocalError] = useState('');
  const [jobId, setJobId] = useState(''), [caseId, setCaseId] = useState('');
  const [memberId, setMemberId] = useState('');
  useEffect(() => {
    try { const saved = localStorage.getItem(p.scope + ':draft'); setText(saved && saved.length <= 65536 ? saved : ''); setLocalError(''); }
    catch { setText(''); setLocalError('PDELTA_DRAFT_STORAGE_UNAVAILABLE'); }
  }, [p.scope]);
  useEffect(() => { if (p.status) setJobId(p.status.job.job_id); }, [p.status?.job.job_id]);
  const selectedCase = p.status?.source.settings.case_ids.includes(caseId) ? caseId : p.status?.source.settings.case_ids[0] ?? '';
  const members = p.status?.output?.members ?? [];
  const selectedMember = members.some(m => m.analysis_id === memberId) ? memberId : members[0]?.analysis_id ?? '';
  let parsed: PDeltaRequest | null = null, diagnostic = '';
  try {
    if (text.trim()) {
      const value = parsePDeltaRequest(text);
      if (cloud && (value.settings.case_ids.length !== 1 || (value.settings.max_reduced_dofs ?? 600) > 600 ||
          (value.settings.load_steps ?? 4) * (value.settings.max_iterations ?? 30) > 1200 ||
          value.wall_time_seconds > 30 || value.memory_mib > 512)) {
        throw new Error('Online P-Delta requires one case, at most 600 reduced DOFs and 1200 step-iterations, within 30 seconds and 512 MiB.');
      }
      parsed = value;
    }
  }
  catch (failure) { diagnostic = failure instanceof Error ? failure.message : 'PDELTA_INPUT_INVALID'; }
  function edit(value: string) {
    setText(value); p.invalidate();
    try { localStorage.setItem(p.scope + ':draft', value); setLocalError(''); }
    catch { setLocalError('PDELTA_DRAFT_STORAGE_UNAVAILABLE'); }
  }
  return <fieldset aria-label="EB initial-force second-order analysis" className="min-w-0 space-y-2 rounded border p-2"><legend>EB initial-force second-order analysis</legend>
    {mode === 'analysis' && <>
    <p>Small-displacement Ke + Kg iteration with explicit load steps and dual convergence. Each selected case/combination starts independently. This task publishes distinct second-order results. Nonconvergence or instability never falls back to linear analysis.</p>
    <p>Create an EB second-order input scope above, then review these parameters. Shells, Timoshenko members, nonzero prescribed movements, material plasticity and large rotations are outside this profile.</p>
    <Button size="sm" variant="outline" disabled={scopeBlocked || !!p.busy || !definition || cloud && definition.case_ids.length !== 1} onClick={() => { if (definition) void a.reviewPDeltaCases(definition.case_ids); }}>Create input scope for saved P-Delta cases</Button>
    <Button size="sm" variant="outline" disabled={blocked || !!p.busy || !definition} onClick={() => {
      const budgets = a.plan?.plan.execution?.budgets;
      if (!definition || typeof budgets?.wall_time_seconds !== 'number' || typeof budgets.memory_mib !== 'number') return;
      edit(JSON.stringify({ settings: definition, wall_time_seconds: Math.min(30, budgets.wall_time_seconds), memory_mib: Math.floor(Math.min(cloud ? 512 : 256, budgets.memory_mib)) }, null, 2));
    }}>Load saved P-Delta settings</Button>
    <Button size="sm" variant="outline" disabled={blocked || !a.plan || a.plan.plan.request.kind !== 'linear_static' || !!p.busy} onClick={() => {
      const plan = a.plan; if (!plan?.plan.execution || typeof plan.plan.execution.budgets.wall_time_seconds !== 'number' || typeof plan.plan.execution.budgets.memory_mib !== 'number') return;
      edit(JSON.stringify({ settings: { case_ids: plan.plan.request.case_ids, formulation: 'iterated_initial_force_eb/1', load_steps: 4, max_iterations: 30, displacement_tolerance: 1e-8, residual_tolerance: 1e-8, max_reduced_dofs: 600 }, wall_time_seconds: Math.min(30, plan.plan.execution.budgets.wall_time_seconds), memory_mib: Math.floor(Math.min(cloud ? 512 : 256, plan.plan.execution.budgets.memory_mib)) }, null, 2));
    }}>Load input-scope cases and default iteration controls</Button>
    <label className="block">P-Delta request JSON<textarea aria-label="P-Delta request JSON" className="h-40 w-full rounded border bg-background p-1 font-mono" maxLength={65536} value={text} disabled={!!p.busy} onChange={e => edit(e.target.value)}/></label>
    <p>Defaults shown above match the numerical settings contract and require review. Apply project settings above to include them in project import/export and undo history. This per-job request draft also holds resource limits and requires its own review.</p>
    {(localError || diagnostic || p.error) && <p role="alert" className="break-all text-red-700">{localError || diagnostic || p.error}</p>}
    <Button size="sm" variant="outline" disabled={blocked || !!p.busy || !parsed} onClick={() => { if (parsed) void p.reviewInput(parsed, blocked); }}>Review EB second-order parameters</Button>
    {p.review?.issues?.map((issue, i) => <div key={`${issue.code}:${i}`} role="alert" className="break-all"><p>{issue.code}: {issue.message}</p>{issue.code === 'PDELTA_ELEMENT_UNSUPPORTED' && <Button size="sm" variant="outline" onClick={() => locateIssue(issue)}>Inspect unsupported element</Button>}</div>)}
    {p.review?.task && <p>Reviewed frozen revision {p.review.task.revision_id}; independent cases {p.review.task.settings.case_ids.join(', ')}; {p.review.task.settings.load_steps} load steps; maximum {p.review.task.settings.max_iterations} iterations per step.</p>}
    <Button size="sm" disabled={blocked || !!p.busy || !p.review?.task || !p.review.review_hash || !!localError} onClick={p.submit}>Submit reviewed EB second-order task</Button>
    <Button size="sm" variant="outline" disabled={!!p.busy} onClick={p.recover}>Recover original P-Delta submission</Button>
    </>}
    {mode === 'results' && p.error && <p role="alert" className="break-all text-red-700">{p.error}</p>}
    {mode === 'analysis' && p.status?.output && <Button size="sm" onClick={a.openResults}>Choose result data</Button>}
    <label className="block">P-Delta job ID<input aria-label="P-Delta job ID" className="w-full rounded border bg-background p-1" value={jobId} onChange={e => setJobId(e.target.value)}/></label>
    <Button size="sm" variant="outline" disabled={!!p.busy || !jobId} onClick={() => p.refresh(jobId)}>Refresh P-Delta job</Button>
    {p.status && <div className="break-all"><p>{p.status.job.job_id} · {p.status.job.state}</p><p>Frozen result revision: {p.status.source.revision_id}</p>{p.status.job.error_code && <p role="alert">{p.status.job.error_code}. No successful result was published for this failed attempt.</p>}</div>}
    {p.status?.diagnostic && <details open><summary>Failed P-Delta step {p.status.diagnostic.report.diagnostic.failed_step} · {p.status.diagnostic.report.diagnostic.case_id}</summary>
      <p>Last converged load step: {p.status.diagnostic.report.diagnostic.last_converged_step}. Failed trial responses were discarded. No successful result was published.</p>
      {p.status.diagnostic.report.diagnostic.error_code === 'ADVANCED_INSTABILITY' && <p>Stability check refused at iteration {p.status.diagnostic.report.diagnostic.failed_iteration}, phase {p.status.diagnostic.report.diagnostic.failure_phase}, load factor {p.status.diagnostic.report.diagnostic.load_factor.toPrecision(17)}. Completed iteration metrics are listed below; metrics for the failed matrix are unavailable.</p>}
      {!p.status.diagnostic.report.diagnostic.iterations.length && <p>No completed iteration metrics exist for this failed step.</p>}
      <p>Attempt {p.status.diagnostic.attempt_id}; frozen revision {p.status.diagnostic.report.revision_id}.</p>
      <div className="overflow-x-auto"><table aria-label="P-Delta failed step iterations" className="w-full text-left"><thead><tr><th>Iteration</th><th>Load factor</th><th>Relative displacement change</th><th>Relative residual</th><th>Scaled stiffness condition</th></tr></thead><tbody>
        {p.status.diagnostic.report.diagnostic.iterations.map(row => <tr key={row.iteration}><td>{row.iteration}</td><td>{row.load_factor.toPrecision(17)}</td><td>{row.displacement_change.toPrecision(17)}</td><td>{row.residual_relative.toPrecision(17)}</td><td>{row.scaled_stiffness_condition.toPrecision(17)}</td></tr>)}
      </tbody></table></div>
    </details>}
    <Button size="sm" variant="outline" disabled={!!p.busy || !p.status || ['succeeded', 'failed', 'cancelled'].includes(p.status.job.state)} onClick={p.cancel}>Cancel P-Delta job</Button>
    {p.status?.job.state === 'succeeded' && !p.status.output && <p>This result was removed.</p>}
    {mode === 'results' && p.status?.job.state === 'succeeded' && p.status.output && <>
      <p>Forces and moments are generalized equilibrium actions of the frozen EB initial-force model, with its actual MPC/end-region mapping. They do not represent a finite-rotation formulation.</p>
      <label className="block">Independently solved case<select aria-label="P-Delta result case" className="w-full rounded border bg-background" value={selectedCase} onChange={e => { setCaseId(e.target.value); p.hideDeformation(); }}>{p.status.source.settings.case_ids.map(c => <option key={c} value={c}>{c}</option>)}</select></label>
      <Button size="sm" variant="outline" disabled={!!p.busy || !selectedCase || !p.status.output?.geometry} onClick={() => p.loadDeformation(selectedCase)}>Show frozen P-Delta deformation</Button>
      {!p.status.output?.geometry && <p>This archived result has no frozen display geometry; signed tables remain available.</p>}
      <label className="block">Deformation display scale<input aria-label="P-Delta deformation display scale" className="w-full rounded border bg-background p-1" type="number" min={0} max={1e6} value={p.displayScale} onChange={e => p.setDisplayScale(Number(e.target.value))}/></label>
      <Button size="sm" variant="outline" disabled={!p.deformationScene} onClick={p.hideDeformation}>Hide P-Delta deformation</Button>
      <p>Grey: frozen original geometry. Blue: displaced node chords; display scale changes only the drawing. Member curvature and force diagrams are not interpolated.</p>
      <fieldset className="space-y-2 rounded border p-2"><legend>Compiled member end actions</legend>
        <label className="block">Source frame / compiled member<select aria-label="P-Delta member" className="w-full rounded border bg-background" value={selectedMember} onChange={e => { setMemberId(e.target.value); p.hideDeformation(); }}>{members.map(m => <option key={m.analysis_id} value={m.analysis_id}>{m.source_id} · {m.analysis_id}</option>)}</select></label>
        <Button size="sm" variant="outline" disabled={!!p.busy || !selectedCase || !selectedMember} onClick={() => p.loadMember(selectedCase, selectedMember)}>Show exact member end actions</Button>
        {!members.length && <p>This archived result has no compiled member mapping; signed response pages remain available.</p>}
        <label className="block">Local action component<select aria-label="P-Delta member component" value={p.memberSettings.component} onChange={e => p.setMemberSettings({ component: e.target.value as PDeltaActionComponent })}>{pDeltaActionComponents.map(c => <option key={c} value={c}>{c}</option>)}</select></label>
        <label className="block">Positive display ordinate<select aria-label="P-Delta member ordinate" value={p.memberSettings.ordinate} onChange={e => p.setMemberSettings({ ordinate: e.target.value as 'y' | 'z' })}><option value="y">Local y</option><option value="z">Local z</option></select></label>
        <label className="block">End-ordinate display scale<input aria-label="P-Delta member display scale" className="w-full rounded border bg-background p-1" type="number" min={0} max={1e6} step="any" value={p.memberSettings.scale} onChange={e => p.setMemberSettings({ scale: Number(e.target.value) })}/></label>
        <Button size="sm" variant="outline" disabled={!p.memberScene} onClick={p.hideDeformation}>Hide member end actions</Button>
        <p>Signed local generalized equilibrium actions at I and J. Red positive; blue negative. Separate end ordinates use the selected local axis; no values between ends are inferred.</p>
        {p.member?.case_id === selectedCase && p.member.member.analysis_id === selectedMember && <div className="overflow-x-auto"><table aria-label="P-Delta member end actions" className="w-full text-left"><thead><tr><th>Local end / component</th><th>Float64 value</th><th>Unit</th></tr></thead><tbody>{p.member.rows.map(row => <tr key={row.index}><td>{row.channel.component}</td><td>{row.value.toPrecision(17)}</td><td>{row.channel.unit}</td></tr>)}</tbody></table></div>}
      </fieldset>
      <div className="flex flex-wrap gap-2"><Button size="sm" variant="outline" disabled={!!p.busy || !selectedCase} onClick={() => p.load(selectedCase)}>Load exact signed responses</Button><Button size="sm" variant="outline" disabled={!!p.busy || !selectedCase} onClick={() => p.load(selectedCase, 0, true)}>Load convergence history</Button></div>
      {p.responses?.case_id === selectedCase && <><div className="overflow-x-auto"><table aria-label="P-Delta signed response values" className="w-full text-left"><thead><tr><th>Entity</th><th>Field / component</th><th>Float64 value</th><th>Unit</th></tr></thead><tbody>{p.responses.rows.map(r => <tr key={r.index}><td>{r.channel.entity_id}</td><td>{r.channel.field} / {r.channel.component}</td><td>{r.value.toPrecision(17)}</td><td>{r.channel.unit}</td></tr>)}</tbody></table></div>{p.responses.next_offset !== null && <Button size="sm" variant="outline" disabled={!!p.busy} onClick={() => p.load(selectedCase, p.responses!.next_offset!)}>Next P-Delta response page</Button>}</>}
      {p.iterations?.case_id === selectedCase && <><div className="overflow-x-auto"><table aria-label="P-Delta convergence iterations" className="w-full text-left"><thead><tr><th>Step / iteration</th><th>Load factor</th><th>Displacement change</th><th>Residual</th><th>Scaled stiffness condition</th></tr></thead><tbody>{p.iterations.rows.map(r => <tr key={`${r.step}:${r.iteration}`}><td>{r.step} / {r.iteration}</td><td>{r.load_factor}</td><td>{r.displacement_change.toPrecision(12)}</td><td>{r.residual_relative.toPrecision(12)}</td><td>{r.scaled_stiffness_condition.toPrecision(12)}</td></tr>)}</tbody></table></div>{p.iterations.next_offset !== null && <Button size="sm" variant="outline" disabled={!!p.busy} onClick={() => p.load(selectedCase, p.iterations!.next_offset!, true)}>Next convergence page</Button>}</>}
    </>}
  </fieldset>;
}
