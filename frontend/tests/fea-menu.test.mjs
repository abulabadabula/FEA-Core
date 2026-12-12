import test from 'node:test';
import assert from 'node:assert/strict';
import { getFEAMenus, availableEntries } from '../src/features/fea/shared/menuConfig.ts';
import { validateCombinations } from '../src/features/fea/shared/combinations.ts';
import { emptyModel2D, ensureNode, addFrame, deleteSelection, parseModel2D } from '../src/features/fea2d/model.ts';
import { defaultDefinitions2D } from '../src/features/fea2d/definitions.ts';
import { emptyModel, normalizeModel } from '../src/features/fea3d/model.ts';

test('module flag shares menu structure and varies geometry without finish/cancel commands', () => {
  const planar = getFEAMenus('2d'), spatial = getFEAMenus('3d');
  assert.deepEqual(planar.map(m => m.label), ['File','Edit','View','Draw','Define','Assign','Analyze','Display']);
  for (const menus of [planar, spatial]) {
    const view = menus.find(menu => menu.label === 'View').items;
    assert.equal(view.find(item => item.label === 'Snap to Grid').action, 'tools.snap');
    assert.deepEqual(view.find(item => item.label === 'Coordinate Units').children.map(item => item.label), ['m','cm','mm']);
  }
  assert.deepEqual(planar.map(m => m.label), spatial.map(m => m.label));
  assert.deepEqual(planar.find(m => m.label === 'Draw').items.map(i => i.label), ['Node','Frame','Area Element']);
  assert.deepEqual(spatial.find(m => m.label === 'Draw').items.map(i => i.label), ['Node','Frame','Shell']);
  assert.doesNotMatch(JSON.stringify([planar, spatial]), /Finish Drawing|Cancel Drawing/);
  assert.match(JSON.stringify(planar), /Load Combinations/);
  assert.match(JSON.stringify(spatial), /Functions/);
});

test('unsupported capabilities disappear while temporarily disabled commands remain discoverable', () => {
  const assign = getFEAMenus('2d').find(m => m.label === 'Assign').items;
  const result = availableEntries(assign, { 'assign.restraints': { run() {}, disabled: true } });
  assert.deepEqual(result.map(i => i.label), ['Joint']);
  assert.deepEqual(result[0].children.map(i => i.action), ['assign.restraints']);
});

test('load combinations require unique existing cases and valid factors', () => {
  const combination = { id:1, name:'ULS', method:'Linear Add', cases:[{caseId:1,factor:1.2}] };
  validateCombinations([combination], [{id:1}]);
  for (const invalid of [
    {...combination,cases:[]}, {...combination,cases:[{caseId:9,factor:1}]},
    {...combination,cases:[{caseId:1,factor:0}]}, {...combination,cases:[{caseId:1,factor:NaN}]},
    {...combination,cases:[{caseId:1,factor:1},{caseId:1,factor:2}]},
  ]) assert.throws(() => validateCombinations([invalid],[{id:1}]));
});

test('2D definitions and loads round-trip and cascade with geometry deletion', () => {
  const model=emptyModel2D();ensureNode(model,0,0);ensureNode(model,4,0);addFrame(model,1,2);
  model.definitions=defaultDefinitions2D();
  model.definitions.loadCases=[{id:1,name:'Dead static',type:'Linear Static',patterns:[{patternId:1,factor:1}]}];
  model.definitions.combinations=[{id:1,name:'ULS',method:'Linear Add',cases:[{caseId:1,factor:1.2}]}];
  model.loads=[{id:1,target:'frame:1',patternId:1,values:[0,-10,0]}];
  assert.deepEqual(parseModel2D(JSON.stringify(model)),model);
  assert.deepEqual(deleteSelection(model,{type:'node',id:1}).loads,[]);
  const invalid=structuredClone(model);invalid.definitions.loadCases=[];
  assert.throws(()=>parseModel2D(JSON.stringify(invalid)),/combination/);
  invalid.definitions=model.definitions;invalid.loads[0].values[2]=1;
  assert.throws(()=>parseModel2D(JSON.stringify(invalid)),/component/);
});

test('3D combinations are preserved and prevent deleting referenced cases', () => {
  const model=emptyModel();
  model.loadCases=[{id:1,name:'Dead static',type:'Linear Static',patterns:[{patternId:1,factor:1}]}];
  model.combinations=[{id:1,name:'ULS',method:'Linear Add',cases:[{caseId:1,factor:1.2}]}];
  assert.deepEqual(normalizeModel(model),model);
  assert.throws(()=>normalizeModel({...model,loadCases:[]}),/combination/);
  assert.deepEqual(parseModel2D(JSON.stringify(emptyModel2D())),emptyModel2D());
});
