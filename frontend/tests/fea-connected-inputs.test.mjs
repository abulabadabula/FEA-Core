import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { normalizeModel,deleteObjects } from '../src/features/fea3d/model.ts';
import { validateConnectedInputs } from '../src/features/fea3d/connectedInputs.ts';
import { editGeometry } from '../src/features/fea/shared/geometryEditing.ts';
const fixture=kind=>JSON.parse(readFileSync(new URL(`../../backend/examples/native-completion/R07/${kind}.json`,import.meta.url),'utf8')).model;
test('spatial and building source definitions roundtrip without inferring reference nodes',()=>{
  for(const kind of ['floor','body','eccentric','modified','columns','building']){
    const m=fixture(kind);assert.deepEqual(normalizeModel(JSON.parse(JSON.stringify(m))),m);
  }
  const m=fixture('floor');m.constraints[0].referenceNodeId=m.nodes.length+1;assert.throws(()=>normalizeModel(m),/reference node/);
});
test('rigid end zones and effective stiffness reject invalid lengths, values and missing basis',()=>{
  for(const value of [0,-.1,1.1,Infinity,true]){const m=fixture('modified');m.frames[0].stiffnessModifiers.axial=value;assert.throws(()=>normalizeModel(m));}
  const m=fixture('modified');m.frames[0].stiffnessModifiers.basis=' ';assert.throws(()=>normalizeModel(m),/basis/);
  const rigid=fixture('eccentric');rigid.frames[0].endGeometry.rigid_length_i=4;assert.throws(()=>normalizeModel(rigid),/elastic length/);
});
test('geometric operations preserve modifiers and protect rigid geometry and explicit building references',()=>{
  const m=fixture('eccentric');assert.throws(()=>editGeometry(m,['frame:1'],'split',{parts:2}),/rigid end geometry/);
  const modified=fixture('modified');const split=editGeometry(modified,['frame:1'],'split',{parts:2}).model;
  assert.deepEqual(split.frames[1].stiffnessModifiers,modified.frames[0].stiffnessModifiers);
  split.frames[1].stiffnessModifiers.bending_y=.2;assert.throws(()=>editGeometry(split,['frame:1','frame:2'],'combine',{}),/Effective stiffness/);
  const building=fixture('building');const node=building.building.stories[0].reference_node_id;
  assert.throws(()=>deleteObjects(building,[node]),/referenced/);
  assert.throws(()=>validateConnectedInputs(building,new Set(['constraint:1'])),/referenced/);
  assert.throws(()=>deleteObjects(building,[building.building.piers[0].element_ids[0]]),/referenced/);
});
test('building references, increasing levels and duplicate pier membership fail atomically',()=>{
  for(const action of [m=>{m.building.stories[1].elevation=0;},m=>{m.building.stories[0].drift_pairs[0].top_node_id='node:999';},m=>{m.building.piers[1].element_ids=[...m.building.piers[0].element_ids];}]){
    const m=fixture('building');action(m);assert.throws(()=>normalizeModel(m));
  }
});
