import { pDeltaActionComponents, type PDeltaActionComponent } from './pdeltaMember';
import { useEffect, useState } from 'react';
import { Button } from '@/components/ui/button';
import type { PDeltaStatus } from '@/lib/backend/contracts';
import type { FEAAnalysis } from './useFEAAnalysis';
export function PDeltaControls({ analysis: a }: { analysis: FEAAnalysis }) {
  const p = a.pdelta;
  const [jobId, setJobId] = useState(''), [caseId, setCaseId] = useState('');
  const [memberId, setMemberId] = useState('');
  useEffect(() => { if (p.status) setJobId(p.status.job.job_id); }, [p.status?.job.job_id]);
  const selectedCase = p.status?.source.settings.case_ids.includes(caseId) ? caseId : p.status?.source.settings.case_ids[0] ?? '';
  const members = p.status?.output?.members ?? [];
  const selectedMember = members.some(m => m.analysis_id === memberId) ? memberId : members[0]?.analysis_id ?? '';
  return <fieldset aria-label="P-Delta result details" className="min-w-0 space-y-2 rounded border p-2">
    <legend>P-Delta result details</legend>
    {p.error && <p role="alert" className="break-all text-red-700">{p.error}</p>}
    <label className="block">P-Delta job ID<input aria-label="P-Delta job ID" className="w-full rounded border bg-background p-1" value={jobId} onChange={e => setJobId(e.target.value)}/></label>
    <Button size="sm" variant="outline" disabled={!!p.busy || !jobId} onClick={() => p.refresh(jobId)}>Refresh P-Delta job</Button>
    {p.status && <div className="break-all"><p>{p.status.job.job_id} · {p.status.job.state}</p><p>Frozen result revision: {p.status.source.revision_id}</p>{p.status.job.error_code && <p role="alert">{p.status.job.error_code}. No successful result was published for this failed attempt.</p>}</div>}
    <PDeltaFailureDetails status={p.status}/>
    <Button size="sm" variant="outline" disabled={!!p.busy || !p.status || ['succeeded', 'failed', 'cancelled'].includes(p.status.job.state)} onClick={p.cancel}>Cancel P-Delta job</Button>
    {p.status?.job.state === 'succeeded' && !p.status.output && <p>This result was removed.</p>}
    {p.status?.job.state === 'succeeded' && p.status.output && <>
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

export function PDeltaFailureDetails({status}: {status?: PDeltaStatus}) {
  if (!status?.diagnostic) return null;
  const {diagnostic} = status.diagnostic.report;
  return <details open><summary>Failed P-Delta step {diagnostic.failed_step} · {diagnostic.case_id}</summary>
      <p>Last converged load step: {diagnostic.last_converged_step}. Failed trial responses were discarded. No successful result was published.</p>
      {diagnostic.error_code === 'ADVANCED_INSTABILITY' && <p>Stability check refused at iteration {diagnostic.failed_iteration}, phase {diagnostic.failure_phase}, load factor {diagnostic.load_factor.toPrecision(17)}. Completed iteration metrics are listed below; metrics for the failed matrix are unavailable.</p>}
      {!diagnostic.iterations.length && <p>No completed iteration metrics exist for this failed step.</p>}
      <p>Attempt {status.diagnostic.attempt_id}; frozen revision {status.diagnostic.report.revision_id}.</p>
      <div className="overflow-x-auto"><table aria-label="P-Delta failed step iterations" className="w-full text-left"><thead><tr><th>Iteration</th><th>Load factor</th><th>Relative displacement change</th><th>Relative residual</th><th>Scaled stiffness condition</th></tr></thead><tbody>
        {diagnostic.iterations.map(row => <tr key={row.iteration}><td>{row.iteration}</td><td>{row.load_factor.toPrecision(17)}</td><td>{row.displacement_change.toPrecision(17)}</td><td>{row.residual_relative.toPrecision(17)}</td><td>{row.scaled_stiffness_condition.toPrecision(17)}</td></tr>)}
      </tbody></table></div>
    </details>;
}
