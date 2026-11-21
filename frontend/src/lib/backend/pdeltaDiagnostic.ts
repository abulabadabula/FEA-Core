import type { PDeltaStatus } from './contracts';

/** Validate failed metadata before displaying it; no engineering values are inferred. */
export function validatePDeltaDiagnostic(status: PDeltaStatus): void {
  if (!status.diagnostic) return;
  const report = status.diagnostic.report, d = report.diagnostic, source = status.source;
  const steps = source.settings.load_steps ?? 4, maximum = source.settings.max_iterations ?? 30;
  const factor = d.failed_step / steps;
  const bad = () => { throw new Error('PDELTA_DIAGNOSTIC_BINDING_INVALID'); };
  if (status.job.kind !== 'p_delta' || status.job.state !== 'failed' || status.output
      || report.revision_id !== source.revision_id || report.compiled_hash !== source.compiled_hash
      || report.runtime_source_hash !== source.runtime_source_hash || d.error_code !== status.job.error_code
      || !source.settings.case_ids.includes(d.case_id) || !Number.isInteger(d.failed_step) || d.failed_step < 1 || d.failed_step > steps
      || d.last_converged_step !== d.failed_step - 1 || !Array.isArray(d.iterations) || d.iterations.length > maximum
      || d.iterations.some((r, i) => r.step !== d.failed_step || r.iteration !== i + 1 || r.load_factor !== factor
        || !Number.isFinite(r.displacement_change) || r.displacement_change < 0 || !Number.isFinite(r.residual_relative) || r.residual_relative < 0
        || !Number.isFinite(r.scaled_stiffness_condition) || r.scaled_stiffness_condition < 1)) bad();
  if (d.error_code === 'ADVANCED_INSTABILITY') {
    if (!Number.isInteger(d.failed_iteration) || d.failed_iteration < 1 || d.failed_iteration > maximum
        || d.load_factor !== factor || d.failed_matrix_metrics !== 'unavailable'
        || !['initial_force_assembly', 'reduced_solve', 'updated_assembly', 'final_stability_check'].includes(d.failure_phase)
        || d.iterations.length !== d.failed_iteration - (d.failure_phase === 'final_stability_check' ? 0 : 1)) bad();
  } else if (d.error_code === 'PDELTA_NONCONVERGENCE') {
    const last = d.iterations[d.iterations.length - 1];
    if (d.iterations.length !== maximum || !last
        || (last.displacement_change <= (source.settings.displacement_tolerance ?? 1e-8)
            && last.residual_relative <= (source.settings.residual_tolerance ?? 1e-8))) bad();
  } else bad();
}
