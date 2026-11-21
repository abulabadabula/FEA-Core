import * as THREE from 'three';
import { DOFS, type Dof } from './model.ts';

const TRANSLATIONS=['UX','UY','UZ'] as const;
const ROTATIONS=['RX','RY','RZ'] as const;
const axes=[new THREE.Vector3(1,0,0),new THREE.Vector3(0,1,0),new THREE.Vector3(0,0,1)];
const color='#16a34a';

export const SUPPORT_PRESETS: {label:string;dofs:Dof[]}[] = [
  {label:'Fixed',dofs:[...DOFS]}, {label:'Pinned',dofs:[...TRANSLATIONS]},
  {label:'Slide XY',dofs:['UZ']}, {label:'Slide XZ',dofs:['UY']}, {label:'Slide YZ',dofs:['UX']},
  {label:'Free',dofs:[]},
];

export function supportKind(dofs:readonly Dof[]) {
  if(!dofs.length)return 'free';
  if(DOFS.every(dof=>dofs.includes(dof)))return 'fixed';
  const translations=TRANSLATIONS.filter(dof=>dofs.includes(dof));
  if(!ROTATIONS.some(dof=>dofs.includes(dof))){
    if(translations.length===3)return 'pinned';
    if(translations.length===1)return 'plane-slide';
    if(translations.length===2)return 'line-slide';
  }
  return 'partial';
}

/** Symbol geometry is annotation only; it has no selectable entity key. Local +Z is the support normal. */
export function createNodeSupport(dofs:readonly Dof[]) {
  const group=new THREE.Group(),kind=supportKind(dofs);
  group.userData.supportType=kind;
  if(kind==='free')return group;
  const lines=(points:THREE.Vector3[])=>new THREE.Line(new THREE.BufferGeometry().setFromPoints(points),new THREE.LineBasicMaterial({color}));
  const wire=(geometry:THREE.BufferGeometry)=>{const edges=new THREE.EdgesGeometry(geometry);geometry.dispose();return new THREE.LineSegments(edges,new THREE.LineBasicMaterial({color}));};
  const box=(x:number,y:number,z:number,depth:number,fill=false)=>{
    const geometry=new THREE.BoxGeometry(x,y,z);
    const object=fill?new THREE.Mesh(geometry,new THREE.MeshBasicMaterial({color,transparent:true,opacity:0.35,depthWrite:false})):wire(geometry);
    object.position.z=depth;group.add(object);
  };
  if(kind==='fixed'){
    box(0.14,0.14,0.26,-0.13,true);
    box(0.7,0.6,0.28,-0.4,true);box(0.7,0.6,0.28,-0.4);
    for(let i=0;i<6;i++){
      const x=-0.35+i*0.14;
      group.add(lines([new THREE.Vector3(x,-0.3,-0.55),new THREE.Vector3(x-0.12,-0.3,-0.7)]));
    }
    return group;
  }
  if(kind==='partial'){
    TRANSLATIONS.forEach((dof,index)=>{
      if(dofs.includes(dof))group.add(lines([axes[index].clone().multiplyScalar(-0.4),axes[index].clone().multiplyScalar(0.4)]));
    });
    ROTATIONS.forEach((dof,index)=>{
      if(!dofs.includes(dof))return;
      const ring=new THREE.Mesh(new THREE.TorusGeometry(0.26,0.018,6,24),new THREE.MeshBasicMaterial({color}));
      ring.quaternion.setFromUnitVectors(axes[2],axes[index]);group.add(ring);
    });
    return group;
  }
  const constrained=TRANSLATIONS.map((dof,index)=>dofs.includes(dof)?index:-1).filter(index=>index>=0);
  const normal=kind==='pinned'?axes[2]:axes[constrained[0]];
  if(kind==='line-slide'){
    const free=axes[TRANSLATIONS.findIndex(dof=>!dofs.includes(dof))];
    const tangent=new THREE.Vector3().crossVectors(normal,free);
    group.quaternion.setFromRotationMatrix(new THREE.Matrix4().makeBasis(free,tangent,normal));
  }else group.quaternion.setFromUnitVectors(axes[2],normal);
  group.userData.normal=normal.toArray();
  const pyramid=wire(new THREE.ConeGeometry(0.3,0.4,4));pyramid.rotation.x=Math.PI/2;pyramid.position.z=-0.3;group.add(pyramid);
  group.add(lines([new THREE.Vector3(),new THREE.Vector3(0,0,-0.1)]));
  if(kind!=='pinned'){
    for(const x of [-0.17,0.17]){
      const geometry=kind==='plane-slide'?new THREE.SphereGeometry(0.09,10,6):new THREE.CylinderGeometry(0.09,0.09,0.26,10);
      const wheel=new THREE.Mesh(geometry,new THREE.MeshBasicMaterial({color,wireframe:true}));
      wheel.position.set(x,0,-0.59);group.add(wheel);
    }
  }
  box(0.85,0.65,0.04,kind==='pinned'?-0.53:-0.72);
  return group;
}
