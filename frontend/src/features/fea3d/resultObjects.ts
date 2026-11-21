import * as THREE from 'three';
import { probeAxes, type ResultScene } from '@/features/fea/shared/resultGeometry';
import type { ResultField } from '@/lib/backend/contracts';

/** GPU buffers are disposable display copies. All probes retain the original JS float64 rows. */
export function addResultObjects(target:THREE.Group,scene:ResultScene,probe:ResultField|null){
  for(const line of [...scene.base,...scene.lines,...probeAxes(scene,probe)]){
    const object=new THREE.Line(new THREE.BufferGeometry().setFromPoints(line.points.map(p=>new THREE.Vector3(...p))),
      new THREE.LineBasicMaterial({color:line.color}));
    target.add(object);
  }
  if(scene.markers.length){
    const positions=new Float32Array(scene.markers.length*3),colors=new Float32Array(scene.markers.length*3);
    scene.markers.forEach((marker,i)=>{positions.set(marker.position,i*3);const color=new THREE.Color(marker.color);colors.set([color.r,color.g,color.b],i*3);});
    const geometry=new THREE.BufferGeometry();geometry.setAttribute('position',new THREE.BufferAttribute(positions,3));geometry.setAttribute('color',new THREE.BufferAttribute(colors,3));
    target.add(new THREE.Points(geometry,new THREE.PointsMaterial({size:9,sizeAttenuation:false,vertexColors:true,depthTest:false})));
  }
}
