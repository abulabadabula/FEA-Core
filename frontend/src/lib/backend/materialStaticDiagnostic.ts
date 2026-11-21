import type { MaterialStaticStatus } from './contracts';

export function validateMaterialStaticDiagnostic(status: MaterialStaticStatus): void {
  if (!status.diagnostic) return;
  const report = status.diagnostic.report, d = report.diagnostic, source = status.source, s = source.definition.settings;
  const preload = s.preload_case_id ? s.preload_steps ?? 5 : 0, maximum = s.newton?.max_iterations ?? 30;
  const phase = d.failed_step < preload ? 'preload' : 'path';
  const target = phase === 'preload' ? (d.failed_step + 1) / preload : s.targets[d.failed_step - preload];
  const hinges = s.constitutive.hinges ?? [], ids = hinges.slice(0, 16).map(h => h.id);
  const fractions = new Set(Array.from({ length: s.line_search_reductions ?? 8 }, (_, i) => 0.5 ** i));
  const nonconverged = d.error_code === 'NONLINEAR_NONCONVERGENCE';
  const last = Array.isArray(d.iterations) ? d.iterations[d.iterations.length - 1] : undefined;
  if (status.job.kind !== 'material_static' || status.job.state !== 'failed' || status.output
      || report.version !== 'fea-material-static-failure/1' || d.state_policy !== 'uncommitted_trial_discarded'
      || report.revision_id !== source.revision_id || report.compiled_hash !== source.compiled_hash || report.runtime_source_hash !== source.runtime_source_hash
      || d.error_code !== status.job.error_code || !['NONLINEAR_LINE_SEARCH', 'NONLINEAR_SINGULAR_TANGENT', 'NONLINEAR_NONCONVERGENCE'].includes(d.error_code)
      || !Number.isInteger(d.failed_step) || d.failed_step < 0 || d.failed_step >= preload + s.targets.length
      || d.phase !== phase || d.target !== target || d.case_id !== (phase === 'preload' ? s.preload_case_id : s.case_id)
      || d.last_committed_step !== d.failed_step - 1 || !Number.isInteger(d.failed_iteration) || d.failed_iteration < 0 || d.failed_iteration >= maximum
      || d.recorded_iterations !== d.failed_iteration + 1 || d.hinge_count !== hinges.length
      || !Array.isArray(d.hinge_ids) || d.hinge_ids.length !== ids.length || d.hinge_ids.some((id, i) => id !== ids[i])
      || !Array.isArray(d.iterations) || d.iterations.length !== Math.min(8, d.recorded_iterations) || !last
      || d.iterations.some((r, i) => r.step !== d.failed_step || r.iteration !== d.recorded_iterations - d.iterations.length + i
        || !Number.isFinite(r.residual) || r.residual < 0 || !Number.isFinite(r.control_error)
        || (r.iteration === 0) !== (r.displacement_change === null)
        || (r.displacement_change !== null && (!Number.isFinite(r.displacement_change) || r.displacement_change < 0))
        || (r.accepted_fraction !== null && !fractions.has(r.accepted_fraction))
        || (i < d.iterations.length - 1 && r.accepted_fraction === null))
      || nonconverged !== (last.accepted_fraction !== null)
      || (nonconverged && (d.recorded_iterations !== maximum || (last.residual <= (s.newton?.force_tolerance ?? 1e-8)
        && last.displacement_change !== null && last.displacement_change <= (s.newton?.displacement_tolerance ?? 1e-9)
        && Math.abs(last.control_error) <= (s.newton?.displacement_tolerance ?? 1e-9) * Math.max(Math.abs(d.target), 1))))) {
    throw new Error('MATERIAL_STATIC_DIAGNOSTIC_BINDING_INVALID');
  }
}
