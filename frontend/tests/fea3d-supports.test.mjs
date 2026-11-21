import test from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from 'three';
import { DOFS } from '../src/features/fea3d/model.ts';
import { supportKind, createNodeSupport, SUPPORT_PRESETS } from '../src/features/fea3d/supportSymbols.ts';

test('support symbols distinguish full fixity, pinning, planar/linear sliding and partial restraints',()=>{
  assert.equal(supportKind([]),'free');
  assert.equal(supportKind([...DOFS].reverse()),'fixed');
  assert.equal(supportKind(['UX','UY','UZ']),'pinned');
  for(const dof of ['UX','UY','UZ'])assert.equal(supportKind([dof]),'plane-slide');
  assert.equal(supportKind(['UX','UZ']),'line-slide');
  for(const dofs of [['RZ'],['UX','RX'],['UX','UY','UZ','RX']])assert.equal(supportKind(dofs),'partial');
});

test('planar slide symbols orient their normal toward the restrained global translation',()=>{
  for(const [dof,normal] of [['UX',[1,0,0]],['UY',[0,1,0]],['UZ',[0,0,1]]]){
    const dofs=[dof],symbol=createNodeSupport(dofs);
    assert.deepEqual(symbol.userData.normal,normal);
    const transformed=new THREE.Vector3(0,0,1).applyQuaternion(symbol.quaternion);
    assert.ok(transformed.distanceTo(new THREE.Vector3(...normal))<1e-10);
    assert.equal(symbol.children.filter(c=>c.geometry?.type==='SphereGeometry').length,2);
    symbol.traverse(object=>assert.equal(object.userData.key,undefined));
    assert.deepEqual(dofs,[dof]);
  }
});

test('fixed and free symbols cannot be confused with sliding or pinned geometry',()=>{
  const fixed=createNodeSupport(DOFS),free=createNodeSupport([]),pinned=createNodeSupport(['UX','UY','UZ']);
  assert.equal(free.children.length,0);
  assert.ok(fixed.children.some(c=>c.geometry?.type==='BoxGeometry'));
  assert.equal(pinned.children.filter(c=>c.geometry?.type==='SphereGeometry').length,0);
  for(const symbol of [fixed,pinned]){
    const bounds=new THREE.Box3().setFromObject(symbol);
    assert.ok(!bounds.isEmpty());assert.ok(Number.isFinite(bounds.min.z));assert.ok(bounds.min.z<0);
  }
});

test('slide presets restrain only the normal translation and fixed restrains all six DOFs',()=>{
  for(const [label,dofs] of [['Slide XY',['UZ']],['Slide XZ',['UY']],['Slide YZ',['UX']],['Fixed',DOFS]]){
    assert.deepEqual(SUPPORT_PRESETS.find(p=>p.label===label)?.dofs,dofs);
  }
});
