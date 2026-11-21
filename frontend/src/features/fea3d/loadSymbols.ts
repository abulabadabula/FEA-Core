import * as THREE from 'three';
import { componentArrow, componentText, loadComponents, momentArc, LOAD_COLOR, type LoadPoint } from '../fea/shared/loadDisplay.ts';

export function createLoadSymbols(values:readonly number[],target:'node'|'frame'|'shell',anchor:LoadPoint,id:number) {
  const object=new THREE.Group(),labels:{text:string;position:THREE.Vector3}[]=[];
  object.userData.loadId=id;
  const vector=(p:LoadPoint)=>new THREE.Vector3(p.x,p.y,p.z);
  for(const component of loadComponents(values,3,target)){
    const group=new THREE.Group();group.userData={axis:component.axis,kind:component.kind,value:component.value};
    let labelPosition:THREE.Vector3;
    if(component.kind==='force'){
      const arrow=componentArrow(anchor,component.axis,component.value,1);
      group.add(new THREE.ArrowHelper(vector(arrow.direction),vector(arrow.tail),1,LOAD_COLOR,0.2,0.1));
      labelPosition=vector(arrow.tail).add(new THREE.Vector3(0,0,0.12));
    }else{
      const points=momentArc(anchor,component.axis,component.value,0.38).map(vector);
      group.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(points),new THREE.LineBasicMaterial({color:LOAD_COLOR})));
      const end=points[points.length-1],direction=end.clone().sub(points[points.length-2]).normalize();
      group.add(new THREE.ArrowHelper(direction,end.clone().addScaledVector(direction,-0.16),0.16,LOAD_COLOR,0.13,0.075));
      labelPosition=points[0].clone().add(new THREE.Vector3(0,0,0.12));
    }
    labels.push({text:`A${id} · ${componentText(component)}`,position:labelPosition});object.add(group);
  }
  return {object,labels};
}
