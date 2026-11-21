import type { AxialStatus } from './contracts';

export function validateAxialDiagnostic(status: AxialStatus): void {
  if (!status.diagnostic) return;
  const report = status.diagnostic.report, d = report.diagnostic, source = status.source;
  const members = new Set(source.settings.assignments.map(a => a.element_id));
  const unilateral = new Set(source.settings.assignments.filter(a => a.behavior !== 'bilateral').map(a => a.element_id));
  const maximum = source.settings.max_iterations ?? 40;
  const count = (v: number, max: number) => Number.isInteger(v) && v >= 0 && v <= max;
  const excerpt = (ids: string[], total: number) => Array.isArray(ids) && ids.length === Math.min(16, total)
    && new Set(ids).size === ids.length && ids.every(id => unilateral.has(id));
  const codes = ['UNILATERAL_MECHANISM', 'UNILATERAL_STATE_CYCLE', 'UNILATERAL_NONCONVERGENCE'];
  if (status.job.kind !== 'unilateral_axial' || status.job.state !== 'failed' || status.output
      || report.version !== 'fea-axial-failure/1' || d.state_policy !== 'uncommitted_trial_discarded'
      || report.revision_id !== source.revision_id || report.compiled_hash !== source.compiled_hash
      || report.runtime_source_hash !== source.runtime_source_hash || d.error_code !== status.job.error_code
      || !codes.includes(d.error_code) || !source.settings.case_ids.includes(d.case_id)
      || d.member_count !== members.size || !count(d.failed_iteration, maximum - 1)
      || d.completed_iterations !== d.failed_iteration + (d.error_code === 'UNILATERAL_NONCONVERGENCE' ? 1 : 0)
      || (d.error_code === 'UNILATERAL_NONCONVERGENCE' && d.completed_iterations !== maximum)
      || !count(d.active_member_count, d.member_count)
      || (d.completed_iterations === 0 && d.active_member_count !== d.member_count)
      || (d.error_code === 'UNILATERAL_STATE_CYCLE' && d.completed_iterations === 0)
      || !excerpt(d.inactive_member_ids, d.member_count - d.active_member_count)
      || !Array.isArray(d.history) || d.history.length !== Math.min(8, d.completed_iterations)
      || d.history.some((r, i) => r.iteration !== d.completed_iterations - d.history.length + i
        || !Number.isFinite(r.residual_n) || r.residual_n < 0
        || !count(r.trial_active_count, d.member_count) || !count(r.active_count, d.member_count)
        || !count(r.changed_member_count, d.member_count)
        || Math.abs(r.active_count - r.trial_active_count) > r.changed_member_count
        || (r.changed_member_count - Math.abs(r.active_count - r.trial_active_count)) % 2 !== 0
        || (r.iteration === 0 && r.trial_active_count !== d.member_count)
        || (i > 0 && r.trial_active_count !== d.history[i - 1].active_count)
        || !excerpt(r.changed_member_ids, r.changed_member_count))
      || (d.history.length > 0 && d.history[d.history.length - 1].active_count !== d.active_member_count)) {
    throw new Error('UNILATERAL_DIAGNOSTIC_BINDING_INVALID');
  }
}
