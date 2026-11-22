import { useEffect, useState } from 'react';
import { Button } from '@/components/ui/button';
import type { CanonicalAxialSettings, AxialRequest } from '@/lib/backend/contracts';
import type { LocatedIssue } from '@/lib/backend/staticPlan';
import type { FEAAnalysis } from './useFEAAnalysis';
import { parseAxialRequest } from './useAxial';

export function AxialControls({ mode = 'analysis', analysis: a, definition, scopeBlocked, blocked, locateIssue }: {
  mode?: 'analysis' | 'results'; analysis: FEAAnalysis; definition?: CanonicalAxialSettings; scopeBlocked: boolean; blocked: boolean;
  locateIssue: (issue: LocatedIssue) => void;
}) {
  const u = a.axial;
  const failure = u.status?.diagnostic?.report.diagnostic;
  const [text, setText] = useState(''), [localError, setLocalError] = useState('');
  const [jobId, setJobId] = useState(''), [caseId, setCaseId] = useState('');
  useEffect(() => {
    try { const saved = localStorage.getItem(u.scope + ':draft'); setText(saved && saved.length <= 1048576 ? saved : ''); setLocalError(''); }
    catch { setText(''); setLocalError('UNILATERAL_DRAFT_STORAGE_UNAVAILABLE'); }
  }, [u.scope]);
  useEffect(() => { if (u.status) setJobId(u.status.job.job_id); }, [u.status?.job.job_id]);
  const selectedCase = u.status?.source.settings.case_ids.includes(caseId) ? caseId : u.status?.source.settings.case_ids[0] ?? '';
  let parsed: AxialRequest | null = null, diagnostic = '';
  try { if (text.trim()) parsed = parseAxialRequest(text); }
  catch (failure) { diagnostic = failure instanceof Error ? failure.message : 'UNILATERAL_INPUT_INVALID'; }
  function edit(value: string) {
    setText(value); u.invalidate();
    try { localStorage.setItem(u.scope + ':draft', value); setLocalError(''); }
    catch { setLocalError('UNILATERAL_DRAFT_STORAGE_UNAVAILABLE'); }
  }
  return <fieldset aria-label="Axial-only one-way analysis jobs" className="min-w-0 space-y-2 rounded border p-2"><legend>Axial-only one-way analysis jobs</legend>
    {mode === 'analysis' && <>
    <p>Save the project definition and revision, then create an input scope for its saved cases below. This analysis uses axial E×A only and preserves all original source DOFs; source rotations must already be explicitly restrained at zero.</p>
    <Button size="sm" variant="outline" disabled={scopeBlocked || !!u.busy || !definition} onClick={() => { if (definition) void a.reviewAxialCases(definition.case_ids); }}>Create input scope for saved axial cases</Button>
    <Button size="sm" variant="outline" disabled={blocked || !!u.busy || !definition || !a.plan || a.plan.plan.request.kind !== 'linear_static'} onClick={() => {
      const execution = a.plan?.plan.execution;
      if (!definition || !execution || typeof execution.budgets.wall_time_seconds !== 'number' || typeof execution.budgets.memory_mib !== 'number') return;
      edit(JSON.stringify({ settings: definition, wall_time_seconds: Math.min(30, execution.budgets.wall_time_seconds), memory_mib: Math.floor(Math.min(256, execution.budgets.memory_mib)) }, null, 2));
    }}>Load saved axial-only definition</Button>
    <label className="block">Axial-only request JSON<textarea aria-label="Axial-only request JSON" className="h-40 w-full rounded border bg-background p-1 font-mono" maxLength={1048576} disabled={!!u.busy} value={text} onChange={e => edit(e.target.value)}/></label>
    {(localError || diagnostic || u.error) && <p role="alert" className="break-all text-red-700">{localError || diagnostic || u.error}</p>}
    <Button size="sm" variant="outline" disabled={blocked || !!u.busy || !parsed} onClick={() => { if (parsed) void u.reviewInput(parsed, blocked); }}>Review axial-only scope and behaviors</Button>
    {u.review?.issues?.map((issue, i) => <div key={`${issue.code}:${i}`} className="break-all" role="alert"><p>{issue.code}: {issue.message}</p>{!!issue.entity_ids?.length && <Button size="sm" variant="outline" onClick={() => locateIssue(issue)}>Inspect source entity</Button>}</div>)}
    {u.review?.task && <p>Reviewed source revision {u.review.task.revision_id}; {u.review.task.settings.assignments.length} explicit member behaviors; independent cases {u.review.task.settings.case_ids.join(', ')}. No member loads, active self-weight, MPC or P-Delta coupling.</p>}
    <Button size="sm" disabled={blocked || !!u.busy || !u.review?.task || !u.review.review_hash || !!localError} onClick={u.submit}>Submit reviewed axial-only task</Button>
    <Button size="sm" variant="outline" disabled={!!u.busy} onClick={u.recover}>Recover original axial submission</Button>
    </>}
    {mode === 'results' && u.error && <p role="alert" className="break-all text-red-700">{u.error}</p>}
    {mode === 'analysis' && u.status?.job.state === 'succeeded' && <Button size="sm" onClick={a.openResults}>Choose result data</Button>}
    <label className="block">Axial job ID<input aria-label="Axial job ID" className="w-full rounded border bg-background p-1" value={jobId} onChange={e => setJobId(e.target.value)}/></label>
    <Button size="sm" variant="outline" disabled={!!u.busy || !jobId} onClick={() => u.refresh(jobId)}>Refresh axial job</Button>
    {u.status && <div className="break-all"><p>{u.status.job.job_id} · {u.status.job.state}</p><p>Frozen source revision {u.status.source.revision_id}</p>{u.status.job.error_code && <p role="alert">{u.status.job.error_code}. No successful result was published for this failed attempt.</p>}</div>}
    {failure && <details open><summary>Failed axial case {failure.case_id} · iteration {failure.failed_iteration}</summary>
      <p>Iterations start at zero. {failure.completed_iterations} completed transitions; {failure.active_member_count} of {failure.member_count} members active at refusal. Trial responses were discarded.</p>
      <p>Inactive members shown: {failure.inactive_member_ids.length} of {failure.member_count - failure.active_member_count}.</p>
      {failure.inactive_member_ids.map(id => <Button key={id} size="sm" variant="outline" onClick={() => locateIssue({ code: failure.error_code, pointer: '', entity_ids: [id] })}>Inspect {id}</Button>)}
      <p>Showing the last {failure.history.length} of {failure.completed_iterations} completed transition summaries. Changed member lists show at most 16 IDs each. No failed displacement or force vector is available.</p>
      {failure.history.map(row => <details key={row.iteration}><summary>Iteration {row.iteration}: active {row.trial_active_count} → {row.active_count}; residual {row.residual_n.toPrecision(17)} N</summary>
        <p>Changed members shown: {row.changed_member_ids.length} of {row.changed_member_count}.</p>
        {row.changed_member_ids.map(id => <Button key={id} size="sm" variant="outline" onClick={() => locateIssue({ code: failure.error_code, pointer: '', entity_ids: [id] })}>Inspect {id}</Button>)}
      </details>)}
    </details>}
    <Button size="sm" variant="outline" disabled={!!u.busy || !u.status || ['succeeded', 'failed', 'cancelled'].includes(u.status.job.state)} onClick={u.cancel}>Cancel axial job</Button>
    {mode === 'results' && u.status?.job.state === 'succeeded' && <>
      <label className="block">Independent axial case<select aria-label="Independent axial case" className="w-full rounded border bg-background" value={selectedCase} onChange={e => setCaseId(e.target.value)}>{u.status.source.settings.case_ids.map(c => <option key={c} value={c}>{c}</option>)}</select></label>
      <div className="flex flex-wrap gap-2"><Button size="sm" variant="outline" disabled={!!u.busy || !selectedCase} onClick={() => u.load(selectedCase, 'states')}>Load member states</Button><Button size="sm" variant="outline" disabled={!!u.busy || !selectedCase} onClick={() => u.load(selectedCase, 'dofs')}>Load source DOFs</Button><Button size="sm" variant="outline" disabled={!!u.busy || !selectedCase} onClick={() => u.load(selectedCase, 'transitions')}>Load state transitions</Button></div>
      <p>Axial force is tension-positive in N; extension is in m. Inactive state is a solver result, not a rendering visibility change.</p>
      {u.states?.case_id === selectedCase && <><div className="overflow-x-auto"><table aria-label="Axial member states" className="w-full text-left"><thead><tr><th>Source member</th><th>Behavior</th><th>Active</th><th>Extension (m)</th><th>Axial force (N)</th></tr></thead><tbody>{u.states.rows.map(r => <tr key={r.element_id}><td>{r.element_id}</td><td>{r.behavior}</td><td>{r.active ? 'Yes' : 'No'}</td><td>{r.extension_m.toPrecision(17)}</td><td>{r.axial_force_n.toPrecision(17)}</td></tr>)}</tbody></table></div>{u.states.next_offset !== null && <Button size="sm" variant="outline" disabled={!!u.busy} onClick={() => u.load(selectedCase, 'states', u.states!.next_offset!)}>Next axial member page</Button>}</>}
      {u.dofs?.case_id === selectedCase && <><div className="overflow-x-auto"><table aria-label="Axial original source DOFs" className="w-full text-left"><thead><tr><th>Node / DOF</th><th>Displacement</th><th>Support action</th></tr></thead><tbody>{u.dofs.rows.map(r => <tr key={r.index}><td>{r.node_id} / {r.dof}</td><td>{r.displacement.toPrecision(17)} {r.dof.startsWith('U') ? 'm' : 'rad'}</td><td>{r.support_action.toPrecision(17)} {r.dof.startsWith('U') ? 'N' : 'N·m'}</td></tr>)}</tbody></table></div>{u.dofs.next_offset !== null && <Button size="sm" variant="outline" disabled={!!u.busy} onClick={() => u.load(selectedCase, 'dofs', u.dofs!.next_offset!)}>Next source DOF page</Button>}</>}
      {u.transitions?.case_id === selectedCase && <><div className="space-y-2" aria-label="Axial active-set transitions">{u.transitions.rows.map(r => <details key={r.iteration}><summary>Iteration {r.iteration}: active {r.trial_active.length} → {r.active.length}; residual {r.residual_n.toPrecision(12)} N</summary><pre className="max-h-40 overflow-auto">Trial: {r.trial_active.join(', ')}{'\n'}Resulting: {r.active.join(', ')}</pre></details>)}</div>{u.transitions.next_offset !== null && <Button size="sm" variant="outline" disabled={!!u.busy} onClick={() => u.load(selectedCase, 'transitions', u.transitions!.next_offset!)}>Next active-set transition page</Button>}</>}
    </>}
  </fieldset>;
}
