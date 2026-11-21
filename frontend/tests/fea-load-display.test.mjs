import test from 'node:test';
import assert from 'node:assert/strict';
import { loadComponents,componentText,componentArrow,momentArc } from '../src/features/fea/shared/loadDisplay.ts';
import { createLoadSymbols } from '../src/features/fea3d/loadSymbols.ts';
import { layoutLoadLabels } from '../src/features/fea/shared/loadLabelLayout.ts';

test('planar forces and nodal MZ are decomposed with their signed values and actual units',()=>{
  const values=[12,-8,5],components=loadComponents(values,2,'node');
  assert.deepEqual(components.map(c=>[c.label,c.value,c.unit]),[['FX',12,'kN'],['FY',-8,'kN'],['MZ',5,'kN·m']]);
  assert.equal(componentText(components[1]),'FY = -8 kN');
  assert.equal(componentText(components[0]),'FX = +12 kN');
  assert.deepEqual(values,[12,-8,5]);
  assert.deepEqual(loadComponents([0,0,0],2,'node'),[]);
  assert.equal(loadComponents([1,-2,0],2,'area')[0].unit,'kN/m³');
});

test('force arrows remain parallel to the requested axis with positive and negative directions',()=>{
  const anchor={x:2,y:3,z:4};
  for(const axis of ['X','Y','Z'])for(const value of [-20,10]){
    const {tip,tail,direction}=componentArrow(anchor,axis,value,1);
    assert.deepEqual(tip,anchor);
    for(const coordinate of ['x','y','z']){
      assert.equal(direction[coordinate],coordinate===axis.toLowerCase()?Math.sign(value):0);
      assert.equal(tip[coordinate]-tail[coordinate],direction[coordinate]);
    }
  }
});

test('spatial forces and all three nodal moments have separate glyphs and labels',()=>{
  const values=[12,-8,4,2,-3,5],copy=[...values];
  const glyphs=createLoadSymbols(values,'node',{x:0,y:0,z:0},7);
  assert.equal(glyphs.object.children.length,6);assert.equal(glyphs.labels.length,6);
  assert.deepEqual(glyphs.object.children.map(g=>[g.userData.kind,g.userData.axis]),[['force','X'],['force','Y'],['force','Z'],['moment','X'],['moment','Y'],['moment','Z']]);
  assert.match(glyphs.labels[4].text,/MY = -3 kN·m/);
  assert.deepEqual(values,copy);
  assert.equal(loadComponents([0,3,-4,0,0,0],3,'frame')[0].unit,'kN/m');
  assert.equal(loadComponents([0,0,-4,0,0,0],3,'shell')[0].unit,'kN/m²');
  glyphs.object.traverse(object=>assert.equal(object.userData.key,undefined));
});

test('moment curves lie in the axis-normal plane and follow signed right-hand rotation',()=>{
  const origin={x:0,y:0,z:0};
  for(const axis of ['X','Y','Z'])for(const sign of [-1,1]){
    const points=momentArc(origin,axis,sign,2);
    for(const p of points){assert.equal(p[axis.toLowerCase()],0);assert.ok(Math.abs(Math.hypot(p.x,p.y,p.z)-2)<1e-10);}
    const [a,b]=points,cross={X:a.y*b.z-a.z*b.y,Y:a.z*b.x-a.x*b.z,Z:a.x*b.y-a.y*b.x};
    assert.equal(Math.sign(cross[axis]),sign);
  }
});

test('nearby 3D load value groups are kept within the viewport without overlapping',()=>{
  const sources=[1,2,3].map(id=>({id:String(id),x:300+id*10,y:250,lines:['FX = +12 kN','FY = -8 kN','FZ = +4 kN']}));
  const labels=layoutLoadLabels(sources,1000,700);
  for(let i=0;i<labels.length;i++){
    const a=labels[i].box;assert.ok(a.x>=0&&a.y>=0&&a.x+a.width<=1000&&a.y+a.height<=700);
    for(let j=0;j<i;j++){const b=labels[j].box;assert.ok(a.x>=b.x+b.width||b.x>=a.x+a.width||a.y>=b.y+b.height||b.y>=a.y+a.height);}
    assert.equal(labels[i].x,sources[i].x);assert.deepEqual(labels[i].lines,sources[i].lines);
  }
});
