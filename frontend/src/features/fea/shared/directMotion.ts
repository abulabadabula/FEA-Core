import type { DirectGeometry, DirectMotionFrame, DirectMetadata } from '@/lib/backend/contracts';

export type DirectMotionScene = {
  jobId: string; revisionId: string; checksum: string;
  geometry: DirectGeometry; frame: DirectMotionFrame; scale: number;
};

export function directDisplaySafe(scene: DirectMotionScene) {
  return scene.geometry.nodes.length === scene.frame.translations.length && scene.geometry.nodes.every((node, i) =>
    node.coordinates.every((v, axis) => Number.isFinite(v) && Math.abs(v) <= 1e30 && Number.isFinite(v + scene.scale * scene.frame.translations[i][axis]) && Math.abs(v + scene.scale * scene.frame.translations[i][axis]) <= 1e30));
}

export function validateDirectGeometry(metadata: DirectMetadata) {
  const geometry = metadata.geometry;
  if (!geometry) return;
  if (!Array.isArray(geometry.nodes) || !geometry.nodes.length || geometry.nodes.length > 6000 || !Array.isArray(geometry.edges) || geometry.edges.length > 6000 || geometry.basis !== 'frozen_compiled_nodal_chords') throw new Error('DIRECT_GEOMETRY_INVALID');
  if (new Set(geometry.nodes.map(node => node.analysis_id)).size !== geometry.nodes.length || geometry.nodes.some(node =>
    typeof node.analysis_id !== 'string' || typeof node.source_id !== 'string' || !Array.isArray(node.coordinates) || node.coordinates.length !== 3 || node.coordinates.some(v => !Number.isFinite(v)) || !Array.isArray(node.translation_indices) || node.translation_indices.length !== 3 || node.translation_indices.some((index, axis) => !Number.isInteger(index) || index < 0 || index >= metadata.dof_keys.length || metadata.dof_keys[index][1] !== ['UX', 'UY', 'UZ'][axis]))) throw new Error('DIRECT_GEOMETRY_INVALID');
  if (geometry.edges.some(edge => !Array.isArray(edge) || edge.length !== 2 || edge[0] === edge[1] || edge.some(i => !Number.isInteger(i) || i < 0 || i >= geometry.nodes.length))) throw new Error('DIRECT_GEOMETRY_INVALID');
}
