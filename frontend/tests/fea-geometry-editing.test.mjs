import test from 'node:test';
import assert from 'node:assert/strict';
import { editGeometry,geometricSelection } from '../src/features/fea/shared/geometryEditing.ts';
import { emptyModel2D,ensureNode,addFrame } from '../src/features/fea2d/model.ts';
import { emptyModel } from '../src/features/fea3d/model.ts';

function fixture(dimension,chain=true){
  if(dimension===2){const m=emptyModel2D();[[0,0],[4,0],...(chain?[[8,0]]:[])].forEach(([x,y])=>ensureNode(m,x,y));addFrame(m,1,2);if(chain)addFrame(m,2,3);return m;}
  return {...emptyModel(),nodes:[0,4,...(chain?[8]:[])].map((x,i)=>({id:i+1,x,y:0,z:0,restraints:[]})),frames:[{id:1,nodes:[1,2],sectionId:'sec-1',rotation:0,releasesI:[],releasesJ:[]},...(chain?[{id:2,nodes:[2,3],sectionId:'sec-1',rotation:0,releasesI:[],releasesJ:[]}]:[])]};
}
const uniform=(dimension,id,target,value=-6)=>({id,patternId:1,target,values:dimension===2?[0,value,0]:[0,value,0,0,0,0]});

test('2D split/combine preserves outer releases and mass and rejects an internal hinge',()=>{
  const model=fixture(2,false);Object.assign(model.frames[0],{massDensity:7850,releasesI:['RZ'],releasesJ:['RZ']});
  const split=editGeometry(model,['frame:1'],'split',{parts:2}).model;
  assert.deepEqual(split.frames.map(f=>[f.releasesI,f.releasesJ]),[[['RZ'],[]],[[],['RZ']]]);
  assert.ok(split.frames.every(f=>f.massDensity===7850));
  const combined=editGeometry(split,split.frames.map(f=>`frame:${f.id}`),'combine',{}).model;
  assert.deepEqual(combined.frames[0].releasesI,['RZ']);assert.deepEqual(combined.frames[0].releasesJ,['RZ']);
  const hinged=structuredClone(split);hinged.frames[0].releasesJ=['RZ'];
  assert.throws(()=>editGeometry(hinged,hinged.frames.map(f=>`frame:${f.id}`),'combine',{}),/interior end release/);
  split.frames[1].massDensity=7800;
  assert.throws(()=>editGeometry(split,split.frames.map(f=>`frame:${f.id}`),'combine',{}),/mass densities differ/);
});

test('3D editing preserves explicit beam theories and rejects merging different theories',()=>{
  const model=fixture(3);
  model.frames[0].formulation='timoshenko';
  assert.throws(()=>editGeometry(model,['frame:1','frame:2'],'combine',{}),/properties differ/);
  const split=editGeometry(model,['frame:1'],'split',{parts:2}).model;
  assert.equal(split.frames.filter(f=>f.formulation==='timoshenko').length,2);
  const copied=editGeometry(fixture(3,false),['frame:1'],'multiple',{offset:[0,3,0],count:1}).model;
  assert.equal(copied.frames[1].formulation,undefined);
});

for(const dimension of [2,3]){
  test(`${dimension}D Move translates shared nodes once, preserves references and rejects invalid edits atomically`,()=>{
    const m=fixture(dimension),snapshot=structuredClone(m);
    const next=editGeometry(m,['frame:1','node:2'],'move',{offset:[0,2,0]}).model;
    assert.deepEqual(next.frames.map(f=>f.nodes),m.frames.map(f=>f.nodes));assert.equal(next.nodes[0].y,2);assert.equal(next.nodes[1].y,2);assert.equal(next.nodes[2].y,0);assert.deepEqual(m,snapshot);
    assert.throws(()=>editGeometry(m,['node:1'],'move',{offset:[4,0,0]}),/coincid/);assert.deepEqual(m,snapshot);
    assert.throws(()=>editGeometry(m,['frame:1'],'move',{offset:[0,0,0]}),/nonzero/);
    assert.equal(geometricSelection(m,['load:1']),false);
  });

  test(`${dimension}D Multiple preserves connectivity across copies, reuses coincident nodes and keeps element properties`,()=>{
    const m=fixture(dimension,false),snapshot=structuredClone(m);
    const result=editGeometry(m,['frame:1'],'multiple',{offset:[4,0,0],count:2});
    assert.equal(result.model.nodes.length,4);assert.deepEqual(result.model.frames.map(f=>f.nodes),[[1,2],[2,3],[3,4]]);
    assert.deepEqual(result.selection,['frame:2','frame:3']);assert.deepEqual(m,snapshot);
    const {id,nodes,...properties}=m.frames[0],{id:copyId,nodes:copyNodes,...copied}=result.model.frames[2];assert.deepEqual(copied,properties);
    assert.throws(()=>editGeometry(fixture(dimension),['frame:1'],'multiple',{offset:[4,0,0],count:1}),/duplicate|already/);
  });

  test(`${dimension}D Multiple optionally copies loads/restraints but refuses conflicting reused-node assignments`,()=>{
    const m=fixture(dimension,false);m.nodes[0].restraints=dimension===2?{ux:true,uy:true,rz:true}:['UX','UY','UZ','RX','RY','RZ'];
    m.loads=[uniform(dimension,1,'frame:1'),uniform(dimension,2,'node:1')];
    const result=editGeometry(m,['frame:1'],'multiple',{offset:[0,3,0],count:1,copyAssignments:true}).model;
    assert.deepEqual(result.nodes[2].restraints,m.nodes[0].restraints);assert.equal(result.loads.length,4);
    assert.deepEqual(result.loads.find(l=>l.target==='frame:2').values,m.loads[0].values);
    assert.throws(()=>editGeometry(m,['frame:1'],'multiple',{offset:[4,0,0],count:1,copyAssignments:true}),/restraints conflict/);
    assert.equal((editGeometry(m,['frame:1'],'multiple',{offset:[0,3,0],count:1}).model.loads??[]).length,2);
  });

  test(`${dimension}D Split/Combine round-trip connectivity, properties, uniform intensity and outer releases`,()=>{
    const m=fixture(dimension);m.loads=[uniform(dimension,1,'frame:1')];
    if(dimension===3){m.frames[0].releasesI=['UX'];m.frames[0].releasesJ=['RZ'];m.groups=[{id:1,name:'Beam',objects:['frame:1']}];}
    const split=editGeometry(m,['frame:1'],'split',{parts:3});
    assert.equal(split.model.nodes.length,5);assert.equal(split.selection.length,3);assert.equal(split.model.frames.length,4);
    assert.equal(split.model.loads.length,3);split.model.loads.forEach(l=>assert.deepEqual(l.values,m.loads[0].values));
    if(dimension===3){assert.deepEqual(split.model.frames.find(f=>f.id===1).releasesI,['UX']);assert.deepEqual(split.model.frames.find(f=>f.id===1).releasesJ,[]);assert.equal(split.model.groups[0].objects.length,3);}
    const combined=editGeometry(split.model,split.selection,'combine');
    assert.equal(combined.model.nodes.length,m.nodes.length);assert.equal(combined.model.frames.length,m.frames.length);assert.deepEqual(combined.model.frames.find(f=>f.id===1),m.frames[0]);assert.deepEqual(combined.model.loads,m.loads);
    if(dimension===3)assert.deepEqual(combined.model.groups,m.groups);
  });

  test(`${dimension}D Combine rejects bends, differing properties/loads, nodal loads and supported internal joints`,()=>{
    const bend=fixture(dimension);bend.nodes[2].y=2;assert.throws(()=>editGeometry(bend,['frame:1','frame:2'],'combine'),/collinear/);
    const properties=fixture(dimension);if(dimension===2)properties.frames[1].E*=2;else properties.frames[1].sectionId='other';assert.throws(()=>editGeometry(properties,['frame:1','frame:2'],'combine'),/properties differ/);
    const loads=fixture(dimension);loads.loads=[uniform(dimension,1,'frame:1'),uniform(dimension,2,'frame:2',-3)];assert.throws(()=>editGeometry(loads,['frame:1','frame:2'],'combine'),/Uniform loads differ/);
    const nodal=fixture(dimension);nodal.loads=[uniform(dimension,1,'node:2')];assert.throws(()=>editGeometry(nodal,['frame:1','frame:2'],'combine'),/Interior node/);
    const restrained=fixture(dimension);restrained.nodes[1].restraints=dimension===2?{ux:false,uy:true,rz:false}:['UZ'];assert.throws(()=>editGeometry(restrained,['frame:1','frame:2'],'combine'),/Interior node/);
  });

  test(`${dimension}D Combine rejects branches and disconnected selections and preserves matching uniform intensities`,()=>{
    const m=fixture(dimension);m.loads=[uniform(dimension,1,'frame:1'),uniform(dimension,2,'frame:2')];
    const merged=editGeometry(m,['frame:1','frame:2'],'combine').model;
    assert.equal(merged.loads.length,1);assert.deepEqual(merged.loads[0].values,m.loads[0].values);assert.deepEqual(merged.frames[0].nodes,[1,3]);
    const branch=fixture(dimension);branch.nodes.push({...structuredClone(branch.nodes[0]),id:4,x:4,y:3});branch.frames.push({...structuredClone(branch.frames[0]),id:3,nodes:[2,4]});
    assert.throws(()=>editGeometry(branch,['frame:1','frame:2'],'combine'),/Interior node/);
    assert.throws(()=>editGeometry(branch,['frame:1','frame:2','frame:3'],'combine'),/branches/);
    const disconnected=fixture(dimension);disconnected.nodes.push({...structuredClone(disconnected.nodes[0]),id:4,x:10});disconnected.frames[1].nodes=[3,4];assert.throws(()=>editGeometry(disconnected,['frame:1','frame:2'],'combine'),/chain|disconnected/);
  });
}

test('3D Split preserves existing intermediate supports, and Combine refuses to erase them',()=>{
  const m=fixture(3,false);m.nodes.push({id:3,x:2,y:0,z:0,restraints:['UZ']});const split=editGeometry(m,['frame:1'],'split',{parts:2});
  assert.equal(split.model.nodes.length,3);assert.deepEqual(split.model.frames[0].nodes,[1,3]);assert.throws(()=>editGeometry(split.model,split.selection,'combine'),/Interior node/);
});

test('3D Combine respects end orientation and rejects internal hinges and partial group membership',()=>{
  const m=fixture(3);m.frames[0].releasesI=['UX'];m.frames[1].nodes=[3,2];m.frames[1].releasesI=['RZ'];
  const merged=editGeometry(m,['frame:1','frame:2'],'combine').model.frames[0];assert.deepEqual(merged.releasesI,['UX']);assert.deepEqual(merged.releasesJ,['RZ']);
  m.frames[0].releasesJ=['RZ'];assert.throws(()=>editGeometry(m,['frame:1','frame:2'],'combine'),/interior end release/);
  const groups=fixture(3);groups.groups=[{id:1,name:'Partial',objects:['frame:1']}];assert.throws(()=>editGeometry(groups,['frame:1','frame:2'],'combine'),/Group Partial/);
});

test('3D Move validates shell planarity and named diaphragm levels',()=>{
  const m=emptyModel();m.nodes=[[0,0],[4,0],[4,4],[0,4]].map(([x,y],i)=>({id:i+1,x,y,z:0,restraints:[]}));m.shells=[{id:1,nodes:[1,2,3,4],sectionId:''}];
  assert.throws(()=>editGeometry(m,['node:1'],'move',{offset:[0,0,1]}),/coplanar/);
  m.shells=[];m.constraints=[{id:1,name:'Floor',type:'Diaphragm',nodes:[1,2],dofs:['UX','UY','RZ']}];assert.throws(()=>editGeometry(m,['node:1'],'move',{offset:[0,0,1]}),/diaphragm/);
});
