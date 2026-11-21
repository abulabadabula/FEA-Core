import test from 'node:test';
import assert from 'node:assert/strict';
import { validateAxialDiagnostic } from '../src/lib/backend/axialDiagnostic.ts';

function sample() {
  const source = { revision_id:'revision', compiled_hash:'compiled', runtime_source_hash:'runtime',
    settings:{ assignments:[{element_id:'e0',behavior:'tension_only'}], case_ids:['case:1'], max_iterations:2 } };
  return { source, job:{kind:'unilateral_axial',state:'failed',error_code:'UNILATERAL_MECHANISM'},output:null,
    diagnostic:{report:{version:'fea-axial-failure/1',revision_id:'revision',compiled_hash:'compiled',runtime_source_hash:'runtime',
      diagnostic:{error_code:'UNILATERAL_MECHANISM',case_id:'case:1',failed_iteration:1,completed_iterations:1,
        member_count:1,active_member_count:0,inactive_member_ids:['e0'],state_policy:'uncommitted_trial_discarded',
        history:[{iteration:0,residual_n:10,trial_active_count:1,active_count:0,changed_member_count:1,changed_member_ids:['e0']}]}}} };
}
test('bound mechanism report and first-iteration empty history are accepted',()=>{
  const status=sample(); validateAxialDiagnostic(status);
  const d=status.diagnostic.report.diagnostic;
  Object.assign(d,{failed_iteration:0,completed_iterations:0,active_member_count:1,inactive_member_ids:[],history:[]});
  validateAxialDiagnostic(status);
});
test('foreign identities, invented scalar metrics and inconsistent summaries are rejected',()=>{
  for(const change of [s=>s.job.state='succeeded',s=>s.output={},s=>s.diagnostic.report.revision_id='other',
    s=>s.diagnostic.report.runtime_source_hash='other',s=>s.job.error_code='other',s=>s.source.settings.assignments[0].behavior='bilateral',
    s=>s.diagnostic.report.diagnostic.case_id='other',s=>s.diagnostic.report.diagnostic.failed_iteration=2,
    s=>s.diagnostic.report.diagnostic.active_member_count=1,s=>s.diagnostic.report.diagnostic.inactive_member_ids=['other'],
    s=>s.diagnostic.report.diagnostic.history[0].residual_n=NaN,s=>s.diagnostic.report.diagnostic.history[0].iteration=1,
    s=>s.diagnostic.report.diagnostic.history[0].changed_member_count=0]){
    const s=sample();change(s);assert.throws(()=>validateAxialDiagnostic(s),/UNILATERAL_DIAGNOSTIC_BINDING_INVALID/);
  }
});
test('nonconvergence requires the frozen iteration budget to be exhausted',()=>{
  const status=sample(),d=status.diagnostic.report.diagnostic;
  status.job.error_code=d.error_code='UNILATERAL_NONCONVERGENCE';
  assert.throws(()=>validateAxialDiagnostic(status),/INVALID/);
  d.failed_iteration=1;d.completed_iterations=2;
  d.history.push({iteration:1,residual_n:0,trial_active_count:0,active_count:0,changed_member_count:0,changed_member_ids:[]});
  validateAxialDiagnostic(status);
});
