import test from 'node:test';
import assert from 'node:assert/strict';
import { validateMaterialStaticDiagnostic } from '../src/lib/backend/materialStaticDiagnostic.ts';

function sample() {
  return {job:{kind:'material_static',state:'failed',error_code:'NONLINEAR_NONCONVERGENCE'},output:null,
    source:{revision_id:'revision',compiled_hash:'compiled',runtime_source_hash:'runtime',definition:{settings:{
      case_id:'case:1',control:'load',targets:[100,400],newton:{max_iterations:2},constitutive:{hinges:[{id:'h'}]}}}},
    diagnostic:{report:{version:'fea-material-static-failure/1',revision_id:'revision',compiled_hash:'compiled',runtime_source_hash:'runtime',
      diagnostic:{error_code:'NONLINEAR_NONCONVERGENCE',case_id:'case:1',phase:'path',target:100,
        failed_step:0,last_committed_step:-1,failed_iteration:1,recorded_iterations:2,hinge_count:1,hinge_ids:['h'],
        state_policy:'uncommitted_trial_discarded',iterations:[0,1].map(iteration=>({step:0,iteration,residual:1,
          control_error:0,displacement_change:iteration===0?null:1,accepted_fraction:1}))}}}};
}
test('bound failure report retains the frozen preload/path schedule and configured hinges',()=>{
  const status=sample();validateMaterialStaticDiagnostic(status);
  Object.assign(status.source.definition.settings,{preload_case_id:'gravity',preload_steps:2});
  const d=status.diagnostic.report.diagnostic;Object.assign(d,{phase:'preload',case_id:'gravity',target:0.5});
  validateMaterialStaticDiagnostic(status);
  Object.assign(d,{phase:'path',case_id:'case:1',target:100,failed_step:2,last_committed_step:1});
  d.iterations.forEach(r=>r.step=2);validateMaterialStaticDiagnostic(status);
});
test('line-search failure has an unaccepted final Newton row',()=>{
  const status=sample(),d=status.diagnostic.report.diagnostic;
  status.job.error_code=d.error_code='NONLINEAR_LINE_SEARCH';
  assert.throws(()=>validateMaterialStaticDiagnostic(status),/INVALID/);
  d.iterations[1].accepted_fraction=null;validateMaterialStaticDiagnostic(status);
});
test('foreign provenance, altered schedule, impossible rows and converged nonconvergence are rejected',()=>{
  for(const change of [s=>s.job.state='succeeded',s=>s.output={},s=>s.diagnostic.report.runtime_source_hash='other',
    s=>s.diagnostic.report.diagnostic.target=400,s=>s.diagnostic.report.diagnostic.case_id='other',
    s=>s.diagnostic.report.diagnostic.phase='preload',s=>s.diagnostic.report.diagnostic.last_committed_step=0,
    s=>s.diagnostic.report.diagnostic.hinge_ids=['other'],s=>s.diagnostic.report.diagnostic.iterations=null,
    s=>s.diagnostic.report.diagnostic.iterations[0].iteration=1,s=>s.diagnostic.report.diagnostic.iterations[0].residual=NaN,
    s=>s.diagnostic.report.diagnostic.iterations[0].accepted_fraction=0.3,
    s=>Object.assign(s.diagnostic.report.diagnostic.iterations[1],{residual:0,control_error:0,displacement_change:0})]) {
    const status=sample();change(status);assert.throws(()=>validateMaterialStaticDiagnostic(status),/MATERIAL_STATIC_DIAGNOSTIC_BINDING_INVALID/);
  }
});
