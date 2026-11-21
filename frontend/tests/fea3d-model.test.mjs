import test from 'node:test';
import assert from 'node:assert/strict';
import { emptyModel, normalizeModel, deleteObjects, checkModel, shellGeometry, nextId } from '../src/features/fea3d/model.ts';
import { parseProject } from '../src/features/fea3d/projectStorage.ts';

const node = (id,x,y,z=0) => ({id,x,y,z,restraints:[]});
const frame = (id,a,b) => ({id,nodes:[a,b],sectionId:'sec-1',rotation:0,releasesI:[],releasesJ:[]});
test('legacy geometry migrates without losing coordinates or connectivity',()=>{
  const model=normalizeModel({points:[node(3,0,0),node(9,4,0),node(12,4,3)],lines:[[3,9]],faces:[[3,9,12]]});
  assert.equal(model.version,2);assert.deepEqual(model.nodes.map(n=>n.id),[3,9,12]);assert.deepEqual(model.frames[0].nodes,[3,9]);assert.deepEqual(model.shells[0].nodes,[3,9,12]);assert.equal(nextId(model.nodes),13);
});
test('invalid IDs, orphan connectivity and corrupt files are rejected',()=>{
  const model=emptyModel();model.nodes=[node(1,0,0),node(2,1,0)];model.frames=[frame(1,1,99)];
  assert.throws(()=>normalizeModel(model),/connectivity/);
  assert.throws(()=>normalizeModel({...emptyModel(),nodes:[node(1,0,0),node(1,1,0)]}),/duplicate/);
  assert.throws(()=>parseProject('{broken'));
  assert.throws(()=>parseProject(JSON.stringify({model:emptyModel(),library:{materials:[{}],sections:[]}})),/material/);
});
test('concave shell triangulates; crossed and nonplanar boundaries fail',()=>{
  const concave=[node(1,0,0),node(2,3,0),node(3,3,3),node(4,1.5,1),node(5,0,3)];
  assert.equal(shellGeometry(concave).triangles.length,3);
  assert.throws(()=>shellGeometry([node(1,0,0),node(2,2,2),node(3,0,2),node(4,2,0)]),/intersect/);
  assert.throws(()=>shellGeometry([node(1,0,0),node(2,2,0),node(3,2,2),node(4,0,2,1)]),/coplanar/);
  assert.throws(()=>shellGeometry([node(1,0,0),node(2,1,0),node(3,2,0)]),/collinear/);
});
test('node deletion cascades through connected objects and keeps named definitions',()=>{
  const model=emptyModel();model.nodes=[node(1,0,0),node(2,3,0),node(3,3,3),node(4,0,3)];
  model.frames=[frame(2,1,2),frame(5,3,4)];model.shells=[{id:1,nodes:[1,2,3],sectionId:''}];
  model.constraints=[{id:1,name:'EQ',type:'Equal',nodes:[1,2],dofs:['UX']}];
  model.groups=[{id:1,name:'G',objects:['node:1','frame:2','frame:5','shell:1']}];
  model.loads=[{id:1,patternId:1,target:'frame:2',values:[0,0,-5,0,0,0]}];
  const next=deleteObjects(model,['node:1']);
  assert.deepEqual(next.frames.map(f=>f.id),[5]);assert.equal(next.shells.length,0);assert.equal(next.loads.length,0);assert.deepEqual(next.groups[0].objects,['frame:5']);assert.deepEqual(next.constraints[0].nodes,[]);
  assert.equal(model.frames.length,2);assert.equal(model.nodes.length,4);assert.doesNotThrow(()=>normalizeModel(next));
});
test('checks report missing properties, coincident nodes, unsupported geometry and self-weight duplication',()=>{
  const model=emptyModel();model.nodes=[node(1,0,0),node(2,0,0),node(3,5,0)];model.frames=[{...frame(1,1,2),sectionId:''}];model.patterns[1].selfWeight=1;
  const issues=checkModel(model,[],[]);
  for(const phrase of ['coincident','zero length','no valid frame section','No ground restraints','not connected','Multiple patterns'])assert.ok(issues.some(i=>i.text.includes(phrase)),phrase);
});
test('full project round-trip preserves IDs, DOFs, definitions and load assignments',()=>{
  const model=emptyModel();model.nodes=[{...node(10,0,0),restraints:['UX','UY','UZ']},node(20,2,0)];model.frames=[frame(8,10,20)];
  model.constraints=[{id:5,name:'EQ-X',type:'Equal',nodes:[10,20],dofs:['UX']}];
  model.loads=[{id:7,patternId:2,target:'node:20',values:[0,0,-10,0,0,0]}];
  assert.deepEqual(parseProject(JSON.stringify({model})).model,model);
});
