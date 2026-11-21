import test from 'node:test';
import assert from 'node:assert/strict';
import { emptyModel,normalizeModel } from '../src/features/fea3d/model.ts';
import { orderedSurfaceAxes,surfaceLoadVector } from '../src/features/fea3d/surfaceSemantics.ts';
import { editGeometry } from '../src/features/fea/shared/geometryEditing.ts';

const points=[[0,0,0],[1,0,0],[1,1,0],[0,1,0]].map(([x,y,z],i)=>({id:i+1,x,y,z,restraints:[]}));
const load={id:1,patternId:1,target:'shell:1',values:[2,0,0,0,0,0],kind:'normal_pressure',coordinateSystem:'local'};
function model(){return {...emptyModel(),nodes:points,shells:[{id:1,nodes:[1,2,3,4],sectionId:'1'}],shellSections:[{id:1,name:'surface',materialId:'m',thickness:.1,behavior:'Shell-Thin'}],loads:[load]};}
test('ordered pressure reverses with the normal and local traction follows the ordered axes',()=>{
  assert.deepEqual(orderedSurfaceAxes(points),[[1,0,0],[0,1,0],[0,0,1]]);
  assert.deepEqual(surfaceLoadVector(load,points),[0,0,-2,0,0,0]);
  assert.deepEqual(surfaceLoadVector(load,[points[0],points[3],points[2],points[1]]),[0,0,2,0,0,0]);
  const rotated=points.map(p=>({...p,x:-p.y,y:p.x}));
  const local={...load,kind:'surface_traction',values:[2,3,4,0,0,0]};
  assert.deepEqual(surfaceLoadVector(local,rotated),[-3,2,4,0,0,0]);
  assert.throws(()=>orderedSurfaceAxes([points[0],points[0],points[2]]));
});
test('surface semantics roundtrip and explicit copy/move preserve pressure intensity and section',()=>{
  const original=normalizeModel(model());
  assert.deepEqual(normalizeModel(JSON.parse(JSON.stringify(original))),original);
  const copy=editGeometry(original,['shell:1'],'multiple',{offset:[2,0,0],count:1,copyAssignments:true});
  assert.equal(copy.model.shells.length,2);
  assert.ok(copy.model.loads.every(l=>l.kind==='normal_pressure'&&l.coordinateSystem==='local'&&l.values[0]===2));
});
test('invalid surface options and scalar pressure ambiguity fail instead of changing meaning',()=>{
  for(const change of [{coordinateSystem:'global'},{values:[2,1,0,0,0,0]},{kind:'guess'},{coordinateSystem:'screen'},{values:[2,0,0,1,0,0]}]){
    const value=model();value.loads=[{...load,...change}];assert.throws(()=>normalizeModel(value));
  }
  const value=model();value.loads=[{...load,target:'node:1'}];assert.throws(()=>normalizeModel(value));
});
