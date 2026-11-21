import test from 'node:test';
import assert from 'node:assert/strict';
import { validatePDeltaDiagnostic } from '../src/lib/backend/pdeltaDiagnostic.ts';

function sample() {
  const source = { revision_id: 'revision', compiled_hash: 'compiled', runtime_source_hash: 'runtime',
    settings: { case_ids: ['case:1'], load_steps: 4, max_iterations: 2 } };
  return { source, job: { kind: 'p_delta', state: 'failed', error_code: 'ADVANCED_INSTABILITY' }, output: null,
    diagnostic: { report: { revision_id: 'revision', compiled_hash: 'compiled', runtime_source_hash: 'runtime',
      diagnostic: { error_code: 'ADVANCED_INSTABILITY', case_id: 'case:1', failed_step: 2,
        last_converged_step: 1, failed_iteration: 1, load_factor: 0.5,
        failure_phase: 'reduced_solve', failed_matrix_metrics: 'unavailable', iterations: [] } } } };
}
const row = i => ({ step: 2, iteration: i, load_factor: 0.5, displacement_change: 0.1,
  residual_relative: 0.01, scaled_stiffness_condition: 2 });

test('instability accepts empty completed history and final-check completed row', () => {
  const status = sample(); validatePDeltaDiagnostic(status);
  const d = status.diagnostic.report.diagnostic;
  d.failure_phase = 'final_stability_check'; d.iterations = [row(1)];
  validatePDeltaDiagnostic(status);
});
test('failed reports refuse foreign provenance, invented metrics and invalid phase/count', () => {
  for (const change of [s => s.job.state = 'succeeded', s => s.output = {},
    s => s.diagnostic.report.runtime_source_hash = 'other', s => s.job.error_code = 'other',
    s => s.diagnostic.report.diagnostic.case_id = 'other',
    s => s.diagnostic.report.diagnostic.failure_phase = 'invented',
    s => s.diagnostic.report.diagnostic.load_factor = 1,
    s => s.diagnostic.report.diagnostic.failed_iteration = 3,
    s => s.diagnostic.report.diagnostic.iterations = [row(1)],
    s => { const d = s.diagnostic.report.diagnostic; d.failed_iteration = 2;
      d.iterations = [{ ...row(1), residual_relative: NaN }]; }]) {
    const status = sample(); change(status);
    assert.throws(() => validatePDeltaDiagnostic(status), /PDELTA_DIAGNOSTIC_BINDING_INVALID/);
  }
});
test('existing nonconvergence report remains accepted only with exhausted unconverged history', () => {
  const status = sample(), d = status.diagnostic.report.diagnostic;
  status.job.error_code = d.error_code = 'PDELTA_NONCONVERGENCE';
  d.iterations = [row(1), row(2)]; validatePDeltaDiagnostic(status);
  d.iterations[1].displacement_change = d.iterations[1].residual_relative = 0;
  assert.throws(() => validatePDeltaDiagnostic(status), /INVALID/);
});
