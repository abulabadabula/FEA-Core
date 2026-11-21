import * as THREE from 'three';
import type { DirectGeometry, DirectMotionFrame } from '@/lib/backend/contracts';

/** Float32 buffers are display copies; indexed response values stay binary64. */
export function addDirectObjects(target: THREE.Group, data: DirectGeometry) {
  const base = new Float32Array(data.edges.length * 6);
  const deformed = new Float32Array(base.length), nodes = new Float32Array(data.nodes.length * 3);
  data.edges.forEach(([a, b], i) => { base.set(data.nodes[a].coordinates, i * 6); base.set(data.nodes[b].coordinates, i * 6 + 3); });
  const original = new THREE.BufferGeometry(); original.setAttribute('position', new THREE.BufferAttribute(base, 3));
  target.add(new THREE.LineSegments(original, new THREE.LineBasicMaterial({ color: '#94a3b8', transparent: true, opacity: .6 })));
  const lines = new THREE.BufferGeometry(), dots = new THREE.BufferGeometry();
  const lineAttribute = new THREE.BufferAttribute(deformed, 3).setUsage(THREE.DynamicDrawUsage);
  const nodeAttribute = new THREE.BufferAttribute(nodes, 3).setUsage(THREE.DynamicDrawUsage);
  lines.setAttribute('position', lineAttribute); dots.setAttribute('position', nodeAttribute);
  const wire = new THREE.LineSegments(lines, new THREE.LineBasicMaterial({ color: '#2563eb' })); wire.frustumCulled = false;
  const points = new THREE.Points(dots, new THREE.PointsMaterial({ color: '#2563eb', size: 7, sizeAttenuation: false })); points.frustumCulled = false;
  target.add(wire, points);
  let previous: DirectMotionFrame | null = null, previousScale = NaN;
  return (frame: DirectMotionFrame, scale: number) => {
    if (frame === previous && scale === previousScale) return;
    previous = frame; previousScale = scale;
    const positions = data.nodes.map((node, i) => node.coordinates.map((v, axis) => v + scale * frame.translations[i][axis]));
    positions.forEach((position, i) => nodes.set(position, i * 3));
    data.edges.forEach(([a, b], i) => { deformed.set(positions[a], i * 6); deformed.set(positions[b], i * 6 + 3); });
    lineAttribute.needsUpdate = true; nodeAttribute.needsUpdate = true;
    lines.computeBoundingSphere(); dots.computeBoundingSphere();
  };
}
