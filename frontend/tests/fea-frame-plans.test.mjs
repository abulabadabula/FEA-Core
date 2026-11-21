import test from 'node:test';
import assert from 'node:assert/strict';
import { defaultStaticCase, parseDisplacements, staticPlanChoice } from '../src/lib/backend/planParameters.ts';
import { buildStaticPlan } from '../src/lib/backend/staticPlan.ts';
import { parseModel2D } from '../src/features/fea2d/model.ts';
import { parseGravity } from '../src/features/fea/shared/gravity.ts';
import { emptyModel, normalizeModel } from '../src/features/fea3d/model.ts';

const supported = { dimension: 2, nodes: [{ id: 'node:1' }], materials: [], sections: [], elements: [{ kind: 'frame2d', id: 'frame:1', formulation: 'euler_bernoulli' }], supports: [{ node_id: 'node:1', fixed_dofs: ['UX','UY','RZ'] }] };
const row = { node_id: 'node:1', dof: 'UY', value: '0.002' };
test('frozen static selection restores a requested root combination without effect-time defaults', () => {
  const model={...supported,load_cases:[{id:'case:1',kind:'linear_static'}],load_combinations:[{id:'inner',kind:'linear_add',cases:[{case_id:'case:1',factor:1}]},{id:'outer',kind:'linear_add',cases:[{case_id:'inner',factor:1}]}]};
  assert.equal(defaultStaticCase(undefined),'');
  assert.equal(defaultStaticCase(model),'case:1');
  assert.equal(defaultStaticCase(model,['case:1','inner','outer']),'outer');
});
test('gravity is explicit SI, never filled from an empty or partial input', () => {
  assert.equal(parseGravity(['',''],2),undefined);
  assert.deepEqual(parseGravity(['0','-9.80665'],2),[0,-9.80665,0]);
  assert.deepEqual(parseGravity(['0','0','-9.80665'],3),[0,0,-9.80665]);
  for(const values of [['','-9.80665'],['0','Infinity']]) assert.throws(()=>parseGravity(values,2));
  const model={...emptyModel(),gravity:[0,0,-9.80665]};
  assert.deepEqual(normalizeModel(JSON.parse(JSON.stringify(model))).gravity,model.gravity);
  assert.throws(()=>normalizeModel({...model,gravity:[0,0,null]}));
});
test('plan displacement inputs require explicit existing restraints and finite SI values', () => {
  assert.deepEqual(parseDisplacements([row], supported), { values: [{ node_id: 'node:1', dof: 'UY', value: 0.002 }], error: '' });
  for (const rows of [[{ ...row, value: '' }], [{ ...row, value: 'Infinity' }], [{ ...row, dof: 'UZ' }], [{ ...row, node_id: 'node:missing' }], [row,row]]) assert.ok(parseDisplacements(rows, supported).error);
  assert.equal(parseDisplacements([], null).error, '');
});
test('changing the common support baseline invalidates review and reaches compiler requirements', () => {
  const values = parseDisplacements([row], supported).values;
  assert.notEqual(staticPlanChoice('case:1','',values), staticPlanChoice('case:1','',[]));
  assert.notEqual(staticPlanChoice('case:1','',values), staticPlanChoice('case:1','',[{ ...values[0],value: 0.003 }]));
  const second = { node_id: 'node:1', dof: 'RZ', value: 0.001 };
  assert.equal(staticPlanChoice('case:1','',[...values,second]),staticPlanChoice('case:1','',[second,...values]));
  const request = buildStaticPlan(supported,[{ engine:'native-2d',engine_version:'1',adapter_version:'1',verified_rules:[] }],'combination:1','',values);
  assert.deepEqual(request.settings.compiler.prescribed_displacements,values);
  assert.equal(request.analysis.kind,'linear_static');
  assert.deepEqual(request.analysis.case_ids,['combination:1']);
});
test('2D optional release/density data round-trips; old geometry stays readable', () => {
  const model={version:1,nodes:[{id:1,x:0,y:0,restraints:{ux:true,uy:true,rz:true}},{id:2,x:3,y:0,restraints:{ux:false,uy:false,rz:false}}],frames:[{id:1,nodes:[1,2],E:200e6,A:0.01,I:8e-6,massDensity:7850,releasesI:['RZ'],releasesJ:[]}],areas:[]};
  assert.deepEqual(parseModel2D(JSON.stringify(model)),model);
  for(const fields of [{massDensity:0},{massDensity:-2},{releasesI:['RX']},{releasesJ:['RZ','RZ']}]) assert.throws(()=>parseModel2D(JSON.stringify({...model,frames:[{...model.frames[0],...fields}]})));
  delete model.frames[0].massDensity;delete model.frames[0].releasesI;delete model.frames[0].releasesJ;
  assert.deepEqual(parseModel2D(JSON.stringify(model)),model);
});
