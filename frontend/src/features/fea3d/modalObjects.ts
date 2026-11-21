import * as THREE from 'three';
import { modalPosition, type ModalGeometry } from '../fea/shared/modalView.ts';

/** Mutable float32 GPU buffers are display copies; the modal data stays float64. */
export function addModalObjects(target: THREE.Group, data: ModalGeometry) {
  const base = new Float32Array(data.edges.length * 6), deformed = new Float32Array(base.length), points = new Float32Array(data.nodes.length * 3);
  data.edges.forEach(([a, b], i) => { base.set(data.nodes[a].origin, i * 6); base.set(data.nodes[b].origin, i * 6 + 3); });
  const baseGeometry = new THREE.BufferGeometry(); baseGeometry.setAttribute('position', new THREE.BufferAttribute(base, 3));
  target.add(new THREE.LineSegments(baseGeometry, new THREE.LineBasicMaterial({ color: '#94a3b8', transparent: true, opacity: .6 })));
  const lineGeometry = new THREE.BufferGeometry(), pointGeometry = new THREE.BufferGeometry();
  const lineAttribute = new THREE.BufferAttribute(deformed, 3).setUsage(THREE.DynamicDrawUsage), pointAttribute = new THREE.BufferAttribute(points, 3).setUsage(THREE.DynamicDrawUsage);
  lineGeometry.setAttribute('position', lineAttribute); pointGeometry.setAttribute('position', pointAttribute);
  const lines = new THREE.LineSegments(lineGeometry, new THREE.LineBasicMaterial({ color: '#7c3aed' })); lines.frustumCulled = false;
  const dots = new THREE.Points(pointGeometry, new THREE.PointsMaterial({ color: '#7c3aed', size: 8, sizeAttenuation: false, depthTest: false })); dots.frustumCulled = false;
  target.add(lines, dots);
  let previous = '';
  return (amplitude: number, phase: number) => {
    const signature = amplitude + '/' + phase;
    if (signature === previous) return;
    previous = signature;
    const positions = data.nodes.map(n => modalPosition(n, data.span, amplitude, phase));
    positions.forEach((p, i) => points.set(p, i * 3));
    data.edges.forEach(([a, b], i) => { deformed.set(positions[a], i * 6); deformed.set(positions[b], i * 6 + 3); });
    lineAttribute.needsUpdate = true; pointAttribute.needsUpdate = true;
  };
}
