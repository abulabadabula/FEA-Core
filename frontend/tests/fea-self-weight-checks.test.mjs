import test from 'node:test';
import assert from 'node:assert/strict';
import { selfWeightGravityIssue } from '../src/features/fea/shared/gravity.ts';
import { emptyModel, checkModel } from '../src/features/fea3d/model.ts';
import { emptyModel2D, ensureNode, addFrame, addArea, checkModel2D } from '../src/features/fea2d/model.ts';
import { defaultDefinitions2D } from '../src/features/fea2d/definitions.ts';
import { analysisIssueMessage } from '../src/lib/backend/analysisIssues.ts';

test('nonzero self-weight reports missing/zero gravity without assigning a direction', () => {
  const patterns = [{ name: 'DEAD', selfWeight: 1 }, { name: 'UPLIFT', selfWeight: -0.5 }];
  for (const gravity of [undefined, null, [0, 0, 0]]) {
    const text = selfWeightGravityIssue(patterns, gravity);
    assert.match(text, /^GRAVITY_REQUIRED/);
    assert.match(text, /DEAD, UPLIFT/);
    assert.match(text, /m\/s²/);
  }
  for (const gravity of [[0, -9.81, 0], [0, 0, -9.81], [9.81, 0, 0]]) assert.equal(selfWeightGravityIssue(patterns, gravity), undefined);
  assert.equal(selfWeightGravityIssue([{ name: 'DEAD', selfWeight: 0 }], undefined), undefined);
  assert.equal(selfWeightGravityIssue([], undefined), undefined);
});

test('3D model check catches the default DEAD/gravity mismatch before saving and checks assigned material density', () => {
  const model = emptyModel();
  model.nodes = [{ id: 1, x: 0, y: 0, z: 0, restraints: ['UX','UY','UZ','RX','RY','RZ'] }, { id: 2, x: 3, y: 0, z: 0, restraints: [] }];
  model.frames = [{ id: 1, nodes: [1,2], sectionId: 's', rotation: 0, releasesI: [], releasesJ: [] }];
  const sections = [{ id: 's', materialId: 'steel' }], materials = [{ id: 'steel', density: 7850 }];
  const snapshot = structuredClone(model);
  let issues = checkModel(model, sections, materials);
  assert.equal(issues.filter(i => i.text.startsWith('GRAVITY_REQUIRED')).length, 1);
  assert.equal(issues.find(i => i.text.startsWith('GRAVITY_REQUIRED')).severity, 'error');
  assert.deepEqual(model, snapshot);
  model.gravity = [0, 0, -9.81];
  issues = checkModel(model, sections, [{ id: 'steel' }]);
  assert.ok(!issues.some(i => i.text.startsWith('GRAVITY_REQUIRED')));
  assert.deepEqual(issues.find(i => i.text.startsWith('MASS_DENSITY_REQUIRED')).objects, ['frame:1']);
  assert.ok(!checkModel(model, sections, materials).some(i => i.text.startsWith('MASS_DENSITY_REQUIRED')));
  model.patterns.forEach(p => { p.selfWeight = 0; }); delete model.gravity;
  assert.ok(!checkModel(model, sections, [{ id: 'steel' }]).some(i => /^(GRAVITY_REQUIRED|MASS_DENSITY_REQUIRED)/.test(i.text)));
});

test('3D shell density is checked through its assigned material, unused materials do not block', () => {
  const model = emptyModel(); model.gravity = [0, 0, -9.81];
  model.nodes = [{id:1,x:0,y:0,z:0,restraints:[]},{id:2,x:3,y:0,z:0,restraints:[]},{id:3,x:0,y:3,z:0,restraints:[]}];
  model.shellSections = [{id:1,name:'Slab',materialId:'concrete',thickness:0.2,behavior:'Shell-Thin'}];
  model.shells = [{id:1,nodes:[1,2,3],sectionId:'1'}];
  const issues = checkModel(model, [], [{id:'concrete',density:0},{id:'unused'}]);
  assert.deepEqual(issues.filter(i => i.text.startsWith('MASS_DENSITY_REQUIRED')).map(i => i.objects), [['shell:1']]);
});

test('2D checks use the same visible default patterns and require density only with self-weight', () => {
  const model = emptyModel2D();
  for (const [x,y] of [[0,0],[3,0],[0,3]]) ensureNode(model,x,y);
  addFrame(model,1,2);addArea(model,[1,2,3]);
  const snapshot = structuredClone(model);
  assert.ok(checkModel2D(model).some(text => text.startsWith('GRAVITY_REQUIRED')));
  assert.equal(checkModel2D(model).filter(text => text.startsWith('MASS_DENSITY_REQUIRED')).length,2);
  assert.deepEqual(model,snapshot);
  model.gravity=[0,-9.81,0];model.frames[0].massDensity=7850;model.areas[0].massDensity=2400;
  assert.ok(!checkModel2D(model).some(text => /^(GRAVITY_REQUIRED|MASS_DENSITY_REQUIRED)/.test(text)));
  model.definitions=defaultDefinitions2D();model.definitions.patterns.forEach(p=>{p.selfWeight=0;});delete model.gravity;delete model.frames[0].massDensity;delete model.areas[0].massDensity;
  assert.ok(!checkModel2D(model).some(text => /^(GRAVITY_REQUIRED|MASS_DENSITY_REQUIRED)/.test(text)));
});

test('late backend gravity diagnostics explain how to update the saved input', () => {
  const text=analysisIssueMessage({code:'GRAVITY_REQUIRED',pointer:'/load_patterns/0'});
  assert.match(text,/Apply model gravity/);assert.match(text,/Run Analysis again/);assert.match(text,/saved and its plan checked automatically/);
});
