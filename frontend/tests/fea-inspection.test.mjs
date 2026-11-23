import test from 'node:test';
import assert from 'node:assert/strict';
import { assignMaterial, assignFrameSection, assignAreaSection } from '../src/features/fea2d/assignProperties.ts';
import { sameSectionGeometry } from '../src/features/fea/shared/sectionCompatibility.ts';
import { parseModel2D, emptyModel2D, ensureNode, addFrame } from '../src/features/fea2d/model.ts';

test('material and section assignments preserve effective snapshots, density and source through old-project roundtrip',()=>{
  const model=emptyModel2D();ensureNode(model,0,0);ensureNode(model,4,0);addFrame(model,1,2);
  const original=structuredClone(model.frames[0]);
  assert.equal(parseModel2D(JSON.stringify(model)).frames[0].E,original.E);
  const material={id:'m1',name:'Steel',youngsModulus:200000,poissonRatio:0.3,density:7850};
  const section={id:'s1',name:'I section',area:1200,Ix:900000};
  assignFrameSection(model.frames[0],section,material);
  assert.equal(model.frames[0].massDensity,7850);
  assert.equal(model.frames[0].I,9e-7);
  assignMaterial(model.frames[0],{...material,id:'m2',name:'Other',youngsModulus:100000});
  assert.equal(model.frames[0].A,0.0012);
  const restored=parseModel2D(JSON.stringify(model)).frames[0];
  assert.equal(restored.materialSource.name,'Other');
  assert.equal(restored.sectionSource.name,'I section');
  assert.equal(restored.E,100000000);
});
test('area snapshot assignment clears stale density and material source while preserving geometry',()=>{
  const area={nodes:[1,2,3],massDensity:7850,materialSource:{id:'old',name:'Old'}};
  assignAreaSection(area,{id:7,name:'Plane stress',E:30000000,nu:0.2,thickness:0.2,behavior:'plane-stress'});
  assert.equal(area.massDensity,undefined);assert.equal(area.materialSource,undefined);
  assert.deepEqual(area.nodes,[1,2,3]);assert.equal(area.sectionSource.name,'Plane stress');
});
test('compatible section material replacement compares analysis parameters as well as geometry',()=>{
  const a={id:'s1',name:'Steel shell',materialId:'m1',thickness:0.2,behavior:'Shell-Thin'};
  assert.ok(sameSectionGeometry(a,{...a,id:'s2',name:'Concrete shell',materialId:'m2'}));
  assert.ok(!sameSectionGeometry(a,{...a,thickness:0.3}));
  assert.ok(!sameSectionGeometry(a,{...a,behavior:'Membrane'}));
  assert.ok(!sameSectionGeometry({area:1,shear:{Ay:2,Az:3}},{area:1,shear:{Ay:2,Az:4}}));
});
