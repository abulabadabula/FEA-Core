import type { PDeltaMemberPage, PDeltaStatus } from '../../../lib/backend/contracts';
import type { Point3, ResultScene } from './resultGeometry.ts';
import { canonical } from './modalView.ts';

export const pDeltaActionComponents = ['FX', 'FY', 'FZ', 'MX', 'MY', 'MZ'] as const;
export type PDeltaActionComponent = typeof pDeltaActionComponents[number];
export type PDeltaMemberScene = ResultScene & { jobId: string; analysisId: string; sourceId: string };

export function pDeltaMemberScene(page: PDeltaMemberPage, status: PDeltaStatus, component: PDeltaActionComponent, scale: number, ordinate: 'y' | 'z'): PDeltaMemberScene {
  const geometry = status.output?.geometry;
  const saved = status.output?.members?.find(m => m.analysis_id === page.member.analysis_id);
  if (status.job.kind !== 'p_delta' || status.job.state !== 'succeeded' || !geometry || !saved
      || page.job_id !== status.job.job_id || page.revision_id !== status.source.revision_id
      || page.compiled_hash !== status.source.compiled_hash || page.artifact_checksum !== status.output?.artifact.checksum
      || !status.source.settings.case_ids.includes(page.case_id) || canonical(saved) !== canonical(page.member)) throw new Error('PDELTA_MEMBER_BINDING_INVALID');
  const k = pDeltaActionComponents.indexOf(component);
  if (k < 0 || !Number.isFinite(scale) || scale < 0 || scale > 1e6 || !['y', 'z'].includes(ordinate)) throw new Error('PDELTA_MEMBER_DISPLAY_INVALID');
  if (geometry.basis !== 'frozen_compiled_nodal_chords' || geometry.nodes.length > 6000 || geometry.edges.length > 6000
      || geometry.nodes.some(n => n.coordinates.length !== 3 || n.coordinates.some(v => !Number.isFinite(v) || Math.abs(v) > 1e30))
      || geometry.edges.some(e => e.length !== 2 || e[0] === e[1] || e.some(i => !Number.isInteger(i) || i < 0 || i >= geometry.nodes.length))
      || page.member.node_indices.length !== 2 || page.member.node_indices[0] === page.member.node_indices[1]
      || page.member.node_indices.some(i => !Number.isInteger(i) || i < 0 || i >= geometry.nodes.length)
      || page.rows.length !== 12 || page.rows.some((r, i) => r.index !== page.member.response_start + i || !Number.isFinite(r.value)
        || r.channel.field !== 'member_generalized_end_action' || r.channel.analysis_entity_id !== page.member.analysis_id
        || r.channel.entity_id !== page.member.source_id || r.channel.component !== `${i < 6 ? 'I' : 'J'}:${pDeltaActionComponents[i % 6]}`
        || r.channel.unit !== (i % 6 < 3 ? 'N' : 'N*m'))) throw new Error('PDELTA_MEMBER_ROWS_INVALID');
  const axes = page.member.local_axes;
  const dot = (a: number[], b: number[]) => a.reduce((sum, v, i) => sum + v * b[i], 0);
  if (axes.length !== 3 || axes.some(a => a.length !== 3 || a.some(v => !Number.isFinite(v)) || Math.abs(dot(a, a) - 1) > 1e-8)
      || [[0, 1], [0, 2], [1, 2]].some(([a, b]) => Math.abs(dot(axes[a], axes[b])) > 1e-8)) throw new Error('PDELTA_MEMBER_AXES_INVALID');
  const cross = [axes[0][1] * axes[1][2] - axes[0][2] * axes[1][1], axes[0][2] * axes[1][0] - axes[0][0] * axes[1][2], axes[0][0] * axes[1][1] - axes[0][1] * axes[1][0]];
  if (cross.some((v, i) => Math.abs(v - axes[2][i]) > 1e-8)) throw new Error('PDELTA_MEMBER_AXES_INVALID');
  const origin = page.member.node_indices.map(i => geometry.nodes[i].coordinates as Point3);
  const length = Math.hypot(...origin[1].map((v, i) => v - origin[0][i]));
  if (!length || !Number.isFinite(length)) throw new Error('PDELTA_MEMBER_GEOMETRY_INVALID');
  const values = [page.rows[k].value, page.rows[k + 6].value];
  const maximum = Math.max(...values.map(Math.abs));
  const displayFactor = maximum ? scale * length * .25 / maximum : 0;
  if (!Number.isFinite(displayFactor)) throw new Error('PDELTA_MEMBER_DISPLAY_INVALID');
  const axis = axes[ordinate === 'y' ? 1 : 2];
  const tips = origin.map((p, end) => p.map((v, i) => v + axis[i] * values[end] * displayFactor) as Point3);
  if (tips.some(p => p.some(v => !Number.isFinite(v) || Math.abs(v) > 1e30))) throw new Error('PDELTA_MEMBER_DISPLAY_INVALID');
  return { jobId: page.job_id, analysisId: page.member.analysis_id, sourceId: page.member.source_id,
    resultId: page.job_id, revisionId: page.revision_id, quality: 'passed',
    base: geometry.edges.map(([a,b], i) => ({ id: `base:${i}`, points: [geometry.nodes[a].coordinates as Point3, geometry.nodes[b].coordinates as Point3], color: '#94a3b8' })),
    lines: [{ id: 'selected-member', points: origin, color: '#334155' }, ...origin.map((p, i) => ({ id: `end:${i}`, points: [p, tips[i]], color: values[i] < 0 ? '#2563eb' : '#dc2626' }))],
    markers: [], range: [Math.min(...values), Math.max(...values)], unit: k < 3 ? 'N' : 'N*m', displayFactor,
    settings: { mode: 'diagram', caseId: page.case_id, field: 'member_generalized_end_action', component, entity: page.member.source_id, scale, side: 'top', ordinate },
    bounds: [...geometry.nodes.map(n => n.coordinates as Point3), ...tips] };
}
