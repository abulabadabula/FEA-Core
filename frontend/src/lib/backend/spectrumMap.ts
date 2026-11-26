import type { FEAApi } from './api';
import type { ModalOverview, ModalViewGeometry, SpectrumPeakRow, SpectrumStatus } from './contracts';
import { canonical, modalGeometryChecksum, type Point3 } from '../../features/fea/shared/modalView.ts';
import { checkSpectrumPage } from './spectrumView.ts';
import { checkSpectrumStatus } from './spectrumHistory.ts';

export type SpectrumComponent = 'UX' | 'UY' | 'UZ';
export type SpectrumMap = {
  jobId: string; resultId: string; revisionId: string; checksum: string; geometryHash: string;
  component: SpectrumComponent; maximum: number; span: number;
  nodes: { id: string; analysisId: string; sourceId: string; position: Point3; row: SpectrumPeakRow | null }[];
  edges: [number, number][]; settings: SpectrumStatus['source']['query']['settings'];
  massRatios: number[]; warnings: string[];
};
type Reader = Pick<FEAApi, 'modalGeometry' | 'spectrumStatus' | 'spectrumPeaks'>;
export const SPECTRUM_MAP_ROWS = 6000, SPECTRUM_MAP_BYTES = 6 * 1048576;

export function sameSpectrum(current: SpectrumStatus, expected: SpectrumStatus): void {
  if ((['job_id', 'project_id', 'revision_id', 'plan_id', 'plan_hash', 'kind'] as const).some(k => current.job[k] !== expected.job[k]) || current.job.state !== 'succeeded' || canonical(current.source) !== canonical(expected.source) || canonical(current.output) !== canonical(expected.output)) throw new Error('SPECTRUM_MAP_BINDING_INVALID');
}

export async function loadSpectrumMap(api: Reader, project: string, expected: SpectrumStatus, modal: ModalOverview, component: SpectrumComponent, signal: AbortSignal): Promise<SpectrumMap> {
  if (!['UX', 'UY', 'UZ'].includes(component)) throw new Error('SPECTRUM_MAP_COMPONENT_INVALID');
  checkSpectrumStatus(expected, project, modal.result_id, expected.job.job_id);
  const p = modal.provenance, ref = expected.source.query.modal;
  if (modal.analysis !== 'modal' || modal.quality !== 'passed' || modal.revision_id !== expected.job.revision_id || modal.plan_id !== expected.job.plan_id || p.plan_hash !== expected.job.plan_hash || p.raw_checksum !== expected.source.source_raw_checksum || ref.revision_id !== modal.revision_id || ref.compiled_hash !== p.compiled_hash || ref.implementation_hash !== p.implementation_hash || ref.input_hash !== p.quality.input_hash || ref.mesh_hash !== (p.mesh?.mesh_hash ?? null)) throw new Error('SPECTRUM_MAP_PARENT_INVALID');
  const [status, packet] = await Promise.all([api.spectrumStatus(project, expected.job.job_id, signal), api.modalGeometry(project, modal.result_id, signal)]);
  signal.throwIfAborted(); sameSpectrum(status, expected);
  if (new TextEncoder().encode(JSON.stringify(packet)).length > 1048576 || packet.result_id !== modal.result_id || packet.job_id !== modal.job_id || packet.revision_id !== modal.revision_id || packet.plan_id !== modal.plan_id || packet.attempt_id !== modal.attempt_id || packet.revision_hash !== p.revision_hash || packet.plan_hash !== p.plan_hash || packet.compiled_hash !== p.compiled_hash || packet.raw_checksum !== p.raw_checksum || packet.implementation_hash !== p.implementation_hash || packet.mesh_hash !== ref.mesh_hash || packet.shape_is_physical_displacement !== false) throw new Error('SPECTRUM_MAP_GEOMETRY_BINDING_INVALID');
  const g = packet.geometry;
  if (!g || !packet.geometry_hash) throw new Error('SPECTRUM_MAP_FROZEN_GEOMETRY_REQUIRED');
  if (g.schema_version !== 'fea-modal-geometry/1' || g.coordinate_system !== 'global' || g.length_unit !== 'm' || g.compiled_hash !== p.compiled_hash || g.mesh_hash !== packet.mesh_hash || await modalGeometryChecksum(g) !== packet.geometry_hash) throw new Error('SPECTRUM_MAP_GEOMETRY_CHECKSUM_INVALID');
  signal.throwIfAborted();
  const rows: SpectrumPeakRow[] = []; let bytes = 0, coverage: string | null = null;
  let massRatios: number[] = [], warnings: string[] = [];
  for (let pageNumber = 0; pageNumber < 60; pageNumber++) {
    const offset = rows.length;
    const page = await api.spectrumPeaks(project, expected.job.job_id, { offset, limit: 100 }, signal);
    signal.throwIfAborted(); checkSpectrumPage(page, expected, offset);
    bytes += new TextEncoder().encode(JSON.stringify(page)).length;
    if (bytes > SPECTRUM_MAP_BYTES || rows.length + page.rows.length > SPECTRUM_MAP_ROWS) throw new Error('SPECTRUM_MAP_TOO_LARGE');
    const nextCoverage = canonical([page.direction_mass_ratios, page.warnings]);
    if (coverage !== null && coverage !== nextCoverage) throw new Error('SPECTRUM_MAP_COVERAGE_INVALID');
    coverage = nextCoverage; massRatios = page.direction_mass_ratios; warnings = page.warnings;
    rows.push(...page.rows);
    if (page.next_offset === null) {
      const map = buildSpectrumMap(g, rows, expected, component, packet.geometry_hash);
      sameSpectrum(await api.spectrumStatus(project, expected.job.job_id, signal), expected);
      signal.throwIfAborted(); return { ...map, massRatios, warnings };
    }
  }
  throw new Error('SPECTRUM_MAP_TOO_LARGE');
}

export function buildSpectrumMap(g: ModalViewGeometry, rows: SpectrumPeakRow[], status: SpectrumStatus, component: SpectrumComponent, geometryHash: string): SpectrumMap {
  if (!g.nodes.length || g.nodes.length > 1000 || g.elements.length > 2000 || (g.rigid_links ?? []).length > 6000 || rows.length > SPECTRUM_MAP_ROWS) throw new Error('SPECTRUM_MAP_TOO_LARGE');
  const nodes = g.nodes.map(n => ({ id: n.node_id, analysisId: n.analysis_id, sourceId: n.source_id, position: [...n.coordinates] as Point3, row: null as SpectrumPeakRow | null }));
  const index = new Map(nodes.map((n, i) => [n.id, i]));
  if (index.size !== nodes.length || new Set(nodes.map(n => n.analysisId)).size !== nodes.length || nodes.some(n => n.position.length !== 3 || !n.position.every(Number.isFinite))) throw new Error('SPECTRUM_MAP_TOPOLOGY_INVALID');
  for (const row of rows) {
    if (row.channel.field !== 'nodal_displacement' || row.channel.component !== component) continue;
    const i = index.get(row.channel.entity_id);
    if (i === undefined || nodes[i].row || row.channel.unit !== 'm' || !Number.isFinite(row.peak) || row.peak < 0 || !g.nodes[i].dofs.includes(component) || (row.channel.analysis_entity_id != null && row.channel.analysis_entity_id !== nodes[i].analysisId)) throw new Error('SPECTRUM_MAP_CHANNEL_INVALID');
    nodes[i].row = row;
  }
  if (!nodes.some(n => n.row)) throw new Error('SPECTRUM_MAP_COMPONENT_UNAVAILABLE');
  const edges: [number, number][] = [];
  const link = (a: string, b: string) => {
    const i = index.get(a), j = index.get(b);
    if (i === undefined || j === undefined || i === j) throw new Error('SPECTRUM_MAP_TOPOLOGY_INVALID');
    edges.push([i, j]);
  };
  if (new Set(g.elements.map(e => e.analysis_id)).size !== g.elements.length) throw new Error('SPECTRUM_MAP_TOPOLOGY_INVALID');
  for (const e of g.elements) {
    if ((e.kind !== 'frame3d' && e.kind !== 'shell3' && e.kind !== 'shell4') || e.node_ids.length !== ({ frame3d: 2, shell3: 3, shell4: 4 }[e.kind]) || new Set(e.node_ids).size !== e.node_ids.length) throw new Error('SPECTRUM_MAP_TOPOLOGY_INVALID');
    for (let i = 1; i < e.node_ids.length; i++) link(e.node_ids[i - 1], e.node_ids[i]);
    if (e.kind !== 'frame3d') link(e.node_ids[e.node_ids.length - 1], e.node_ids[0]);
  }
  (g.rigid_links ?? []).forEach(([a, b]) => link(a, b));
  const span = Math.max(...[0, 1, 2].map(axis => Math.max(...nodes.map(n => n.position[axis])) - Math.min(...nodes.map(n => n.position[axis]))));
  if (!edges.length || !Number.isFinite(span) || span <= 0) throw new Error('SPECTRUM_MAP_TOPOLOGY_INVALID');
  return { jobId: status.job.job_id, resultId: status.source.source_result_id, revisionId: status.job.revision_id, checksum: status.output!.artifact.checksum, geometryHash, component, maximum: Math.max(...nodes.map(n => n.row?.peak ?? 0)), nodes, edges, span, settings: status.source.query.settings, massRatios: [], warnings: [] };
}

export function spectrumPeakColor(value: number | null, maximum: number): string {
  if (value === null) return '#94a3b8';
  const t = maximum > 0 ? Math.max(0, Math.min(1, value / maximum)) : 0;
  return `rgb(${Math.round(37 + 212 * t)},${Math.round(99 + 16 * t)},${Math.round(235 - 213 * t)})`;
}
