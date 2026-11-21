import test from 'node:test';
import assert from 'node:assert/strict';
import { emptyModel, normalizeModel } from '../src/features/fea3d/model.ts';
import { parseProject } from '../src/features/fea3d/projectStorage.ts';
import { parseFunctionPoints } from '../src/features/fea3d/analysisDefinitions.ts';

function project() {
  const model=emptyModel();
  model.massSources=[{id:1,name:'Mass',elementSelfMass:false,fromLoads:true,gravity:9.80665,patterns:[{patternId:1,factor:1},{patternId:2,factor:0.3}]}];
  model.functions=[{id:1,name:'Spectrum',type:'Response Spectrum',damping:0.05,points:[[0,0.2],[1,0.5]]},{id:2,name:'Record',type:'Time History',damping:0.05,points:[[0,0],[0.01,-0.2],[0.02,0.3]]}];
  model.loadCases=[{id:1,name:'Static',type:'Linear Static',patterns:[{patternId:1,factor:1}]},{id:2,name:'Modes',type:'Modal',method:'Eigen',massSourceId:1,modes:12},{id:3,name:'RSX',type:'Response Spectrum',modalCaseId:2,damping:0.05,modalCombination:'CQC',directionCombination:'SRSS',excitations:[{direction:'UX',functionId:1,scale:9.80665}]},{id:4,name:'THX',type:'Linear Modal Time History',modalCaseId:2,damping:0.05,timeStep:0.01,steps:1000,excitations:[{direction:'UX',functionId:2,scale:9.80665}]}];
  return model;
}
test('legacy version-2 projects gain empty definitions without losing existing data',()=>{
  const model=emptyModel();delete model.massSources;delete model.functions;delete model.loadCases;
  assert.deepEqual(normalizeModel(model),emptyModel());
});
test('analysis definitions round-trip with references, factors and signed time histories',()=>{
  const model=project();assert.deepEqual(parseProject(JSON.stringify({model})).model,model);
});
test('referenced definitions cannot be removed or changed to incompatible types',()=>{
  for (const mutate of [m=>m.massSources=[],m=>m.functions=[],m=>m.loadCases=m.loadCases.filter(c=>c.id!==2),m=>m.patterns=[],m=>m.functions[0].type='Time History']) {
    const model=project();mutate(model);assert.throws(()=>normalizeModel(model));
  }
});
test('invalid mass, time step, modal counts, damping and function coordinates are rejected',()=>{
  for (const mutate of [m=>m.massSources[0].gravity=0,m=>m.massSources[0].patterns[0].factor=-1,m=>m.loadCases[1].modes=1.5,m=>m.loadCases[3].timeStep=0,m=>m.loadCases[2].damping=1,m=>m.functions[0].points[1][0]=0,m=>m.functions[0].points[1][1]=-1,m=>m.functions[1].points[1][0]=-1,m=>m.loadCases[0].patterns.push({patternId:1,factor:2}),m=>m.functions[1].name=' spectrum ']) {
    const model=project();mutate(model);assert.throws(()=>normalizeModel(model));
  }
});
test('function table accepts common separators and rejects incomplete rows',()=>{
  assert.deepEqual(parseFunctionPoints('0, 0\n0.01\t-0.2\n0.02 0.3'),[[0,0],[0.01,-0.2],[0.02,0.3]]);
  for (const text of ['', '0,0', '0,0\n1', '0,0\n1,2,3', '0,0\n1,no']) assert.throws(()=>parseFunctionPoints(text));
});
