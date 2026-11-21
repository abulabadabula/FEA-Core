import test from 'node:test';
import assert from 'node:assert/strict';
import { emptyModel2D, ensureNode, addFrame, addArea, parseModel2D, deleteSelection, checkModel2D } from '../src/features/fea2d/model.ts';
const square=()=>{const m=emptyModel2D();[[0,0],[4,0],[4,3],[0,3]].forEach(([x,y])=>ensureNode(m,x,y));return m;};
test('2D frames share nodes and reject zero length and duplicate connectivity',()=>{
  const m=square();assert.equal(ensureNode(m,0,0).id,1);assert.equal(m.nodes.length,4);
  addFrame(m,1,2);assert.deepEqual(m.frames[0].nodes,[1,2]);
  assert.throws(()=>addFrame(m,2,1),/already/);assert.throws(()=>addFrame(m,1,1),/distinct/);assert.throws(()=>addFrame(m,1,99),/distinct/);
});
test('area elements accept ordered triangles and quads but reject invalid boundaries',()=>{
  const m=square();addArea(m,[1,2,3]);addArea(m,[1,2,3,4]);
  assert.equal(m.areas[1].behavior,'plane-stress');
  assert.throws(()=>addArea(m,[4,3,2,1]),/already/);
  for(const ids of [[1,1,2],[1,2],[1,2,99],[1,3,2,4]])assert.throws(()=>addArea(m,ids));
  const concave=square();concave.nodes[2].x=1;concave.nodes[2].y=1;assert.throws(()=>addArea(concave,[1,2,3,4]),/convex/);
  const n=ensureNode(m,2,0);assert.throws(()=>addArea(m,[1,n.id,2,3]),/collinear/);
});
test('2D projects round-trip supports and physical properties without PDF objects',()=>{
  const m=square();addFrame(m,1,2);addArea(m,[1,2,3]);m.nodes[0].restraints={ux:true,uy:true,rz:false};m.frames[0].I=0.002;m.areas[0].behavior='plane-strain';
  assert.deepEqual(parseModel2D(JSON.stringify(m)),m);
  for(const mutate of [v=>v.nodes.push(v.nodes[0]),v=>v.frames[0].nodes=[1,99],v=>v.areas[0].thickness=0,v=>v.areas[0].nu=0.5,v=>v.nodes[0].restraints.ux=1,v=>v.frames[0].I=-1]){const n=structuredClone(m);mutate(n);assert.throws(()=>parseModel2D(JSON.stringify(n)));}
});
test('node deletion cascades to its frame and area connectivity, without mutating history',()=>{
  const m=square();addFrame(m,1,2);addArea(m,[1,2,3]);addFrame(m,3,4);
  const next=deleteSelection(m,{type:'node',id:1});assert.equal(next.areas.length,0);assert.deepEqual(next.frames.map(f=>f.nodes),[[3,4]]);assert.equal(m.nodes.length,4);assert.equal(m.frames.length,2);
});
test('basic checks distinguish area translations from frame rotation restraints',()=>{
  const m=square();addArea(m,[1,2,3,4]);m.nodes[0].restraints={ux:true,uy:true,rz:true};
  assert.ok(checkModel2D(m).some(s=>s.includes('RZ')));addFrame(m,1,2);assert.deepEqual(checkModel2D(m),[]);
});
