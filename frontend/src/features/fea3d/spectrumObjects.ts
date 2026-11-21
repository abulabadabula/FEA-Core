import * as THREE from 'three';
import { spectrumPeakColor, type SpectrumMap } from '../../lib/backend/spectrumMap.ts';

/** Display buffers only: engineering values and positions remain float64 in the scene. */
export function addSpectrumObjects(target: THREE.Group, data: SpectrumMap) {
  const edges = new Float32Array(data.edges.length * 6);
  data.edges.forEach(([a, b], i) => { edges.set(data.nodes[a].position, i * 6); edges.set(data.nodes[b].position, i * 6 + 3); });
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.BufferAttribute(edges, 3));
  target.add(new THREE.LineSegments(geometry, new THREE.LineBasicMaterial({ color: '#64748b' })));
  const positions = new Float32Array(data.nodes.length * 3), colors = new Float32Array(data.nodes.length * 3);
  data.nodes.forEach((node, i) => {
    positions.set(node.position, i * 3);
    new THREE.Color(spectrumPeakColor(node.row?.peak ?? null, data.maximum)).toArray(colors, i * 3);
  });
  const points = new THREE.BufferGeometry();
  points.setAttribute('position', new THREE.BufferAttribute(positions, 3));
  points.setAttribute('color', new THREE.BufferAttribute(colors, 3));
  target.add(new THREE.Points(points, new THREE.PointsMaterial({ vertexColors: true, size: 9, sizeAttenuation: false })));
}
