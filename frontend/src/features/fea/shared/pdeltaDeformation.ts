import type { PDeltaDeformation, PDeltaStatus } from '../../../lib/backend/contracts';
import { directDisplaySafe, type DirectMotionScene } from './directMotion.ts';
import { canonical } from './modalView.ts';

export type PDeltaDeformationScene = DirectMotionScene & { caseId: string };

export function pDeltaDeformationScene(value: PDeltaDeformation, status: PDeltaStatus, caseId: string, scale: number): PDeltaDeformationScene {
  const geometry = value.geometry;
  if (status.job.kind !== 'p_delta' || status.job.state !== 'succeeded' || !status.output?.geometry
      || value.job_id !== status.job.job_id || value.revision_id !== status.source.revision_id
      || value.compiled_hash !== status.source.compiled_hash || value.artifact_checksum !== status.output.artifact.checksum
      || value.case_id !== caseId || !status.source.settings.case_ids.includes(caseId)
      || canonical(geometry) !== canonical(status.output.geometry)) throw new Error('PDELTA_DEFORMATION_BINDING_INVALID');
  if (!Number.isFinite(scale) || scale < 0 || scale > 1e6) throw new Error('PDELTA_DISPLAY_SCALE_INVALID');
  if (!geometry || geometry.basis !== 'frozen_compiled_nodal_chords' || !Array.isArray(geometry.nodes)
      || !geometry.nodes.length || geometry.nodes.length > 6000 || !Array.isArray(geometry.edges) || geometry.edges.length > 6000
      || !Array.isArray(value.translations) || value.translations.length !== geometry.nodes.length
      || new Set(geometry.nodes.map(n => n.analysis_id)).size !== geometry.nodes.length
      || geometry.nodes.some(n => typeof n.analysis_id !== 'string' || typeof n.source_id !== 'string'
        || !Array.isArray(n.coordinates) || n.coordinates.length !== 3 || n.coordinates.some(v => !Number.isFinite(v))
        || !Array.isArray(n.translation_indices) || n.translation_indices.length !== 3 || n.translation_indices.some(i => !Number.isInteger(i) || i < 0 || i >= 6000))
      || value.translations.some(v => !Array.isArray(v) || v.length !== 3 || v.some(x => !Number.isFinite(x)))
      || geometry.edges.some(e => !Array.isArray(e) || e.length !== 2 || e[0] === e[1] || e.some(i => !Number.isInteger(i) || i < 0 || i >= geometry.nodes.length))) throw new Error('PDELTA_DEFORMATION_INVALID');
  const scene: PDeltaDeformationScene = { jobId: value.job_id, revisionId: value.revision_id, checksum: value.artifact_checksum,
    caseId, geometry, frame: { sample_index: 0, step: 0, time: 0, translations: value.translations }, scale };
  if (!directDisplaySafe(scene)) throw new Error('PDELTA_DISPLAY_RANGE_INVALID');
  return scene;
}
