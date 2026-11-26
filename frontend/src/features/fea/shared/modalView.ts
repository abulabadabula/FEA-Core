import type { CanonicalModel, ModalGeometryOverview, ModalViewGeometry, ModalOverview, ModalShapePage, ModalShapeQuery, ModalShapeRow, RevisionDetail } from '../../../lib/backend/contracts';

export type Point3 = [number, number, number];
export type ModalNode = { id: string; origin: Point3; translation: Point3; rows: ModalShapeRow[]; analysisId?: string; sourceId?: string; generatedForMember?: string | null; rigidReferenceNodeId?: string | null };
export type ModalGeometry = { resultId: string; revisionId: string; modeId: string; frequency: number; mappingSource: 'compiled' | 'source'; mappingHash: string | null; elements: {analysisId: string; sourceId: string; inputId: string}[]; nodes: ModalNode[]; edges: [number, number][]; span: number };
export type ModalMotion = { playing: boolean; phase: number; startedAt: number; rate: number; amplitude: number };
export type ModalPageReader = (query: ModalShapeQuery, signal: AbortSignal) => Promise<ModalShapePage>;
const normalization = 'max_translation_one; translation=1,rotation=1/m';
const dofs = ['UX', 'UY', 'UZ', 'RX', 'RY', 'RZ'];
export const MODAL_VIEW_ROWS = 6000, MODAL_VIEW_PAGES = 6, MODAL_VIEW_BYTES = 6 * 1048576;
export function canonical(value: unknown): string {
  if (value === null || typeof value !== 'object') return JSON.stringify(value);
  if (Array.isArray(value)) return '[' + value.map(canonical).join(',') + ']';
  return '{' + Object.entries(value).sort(([a], [b]) => a.localeCompare(b)).map(([k, v]) => JSON.stringify(k) + ':' + canonical(v)).join(',') + '}';
}
export function modalBinding(identity: string, project: string, job: string | null, overview: ModalOverview | null, revision: RevisionDetail | null): string {
  if (!overview || !revision || overview.job_id !== job || overview.revision_id !== revision.metadata.revision_id) return '';
  return canonical([identity, project, job, overview.result_id, overview.revision_id, overview.plan_id, overview.attempt_id, revision.metadata.content_hash, overview.provenance]);
}
async function loadModalRows(read: ModalPageReader, overview: ModalOverview, revision: RevisionDetail, modeId: string, signal: AbortSignal): Promise<ModalShapeRow[]> {
  const summary = overview.provenance.summary;
  if (overview.analysis !== 'modal' || overview.revision_id !== revision.metadata.revision_id || overview.provenance.revision_hash !== revision.metadata.content_hash || overview.provenance.quality.status !== 'passed' || summary.shape_is_physical_displacement !== false || summary.normalization !== normalization) throw new Error('MODAL_VIEW_BINDING_INVALID');
  const mode = summary.modes.find(m => m.mode_id === modeId);
  if (!mode) throw new Error('MODAL_VIEW_MODE_REQUIRED');
  if (!Number.isFinite(mode.frequency_hz) || mode.frequency_hz <= 0) throw new Error('MODAL_VIEW_BINDING_INVALID');
  if (!Number.isInteger(summary.physical_dofs) || summary.physical_dofs < 1 || summary.physical_dofs > MODAL_VIEW_ROWS) throw new Error('MODAL_VIEW_TOO_LARGE');
  const provenance = canonical(overview.provenance), rows: ModalShapeRow[] = [], seen = new Set<string>();
  let bytes = 0;
  for (let pageNumber = 0; pageNumber < MODAL_VIEW_PAGES; pageNumber++) {
    signal.throwIfAborted();
    const page = await read({ mode_id: modeId, offset: rows.length, limit: 1000 }, signal);
    signal.throwIfAborted();
    const size = new TextEncoder().encode(JSON.stringify(page)).length;
    bytes += size;
    if (size > 1048576 || bytes > MODAL_VIEW_BYTES || page.rows.length > 1000) throw new Error('MODAL_VIEW_TOO_LARGE');
    if (page.result_id !== overview.result_id || page.mode_id !== modeId || page.shape_is_physical_displacement !== false || canonical(page.provenance) !== provenance) throw new Error('MODAL_VIEW_BINDING_INVALID');
    for (const row of page.rows) {
      const key = row.node_id + '/' + row.dof;
      if (row.index !== rows.length || !dofs.includes(row.dof) || !Number.isFinite(row.amplitude) || row.unit !== (row.dof.startsWith('U') ? '1' : '1/m') || seen.has(key)) throw new Error('MODAL_VIEW_DOF_INVALID');
      rows.push(row); seen.add(key);
      if (rows.length > summary.physical_dofs) throw new Error('MODAL_VIEW_DOF_INVALID');
    }
    if (page.next_offset === null) {
      if (rows.length !== summary.physical_dofs) throw new Error('MODAL_VIEW_INCOMPLETE');
      return rows;
    }
    if (!page.rows.length || page.next_offset !== rows.length || rows.length >= summary.physical_dofs) throw new Error('MODAL_VIEW_CURSOR_INVALID');
  }
  throw new Error('MODAL_VIEW_TOO_LARGE');
}
export async function modalGeometryChecksum(geometry: ModalViewGeometry): Promise<string> {
  const value = structuredClone(geometry);
  for (const node of value.nodes) {
    const coordinates = node.coordinates.map(number => {
      const bytes = new ArrayBuffer(8); new DataView(bytes).setFloat64(0, number, true);
      return 'f64:' + [...new Uint8Array(bytes)].map(b => b.toString(16).padStart(2, '0')).join('');
    });
    (node as unknown as {coordinates: string[]}).coordinates = coordinates;
  }
  const token = (v: unknown): string => v === null || typeof v !== 'object' ? JSON.stringify(v) : Array.isArray(v) ? '[' + v.map(token).join(',') + ']' : '{' + Object.entries(v).sort(([a], [b]) => a < b ? -1 : a > b ? 1 : 0).map(([k, x]) => JSON.stringify(k) + ':' + token(x)).join(',') + '}';
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(token(value)));
  return 'sha256:' + [...new Uint8Array(digest)].map(b => b.toString(16).padStart(2, '0')).join('');
}
export async function loadModalGeometry(read: ModalPageReader, overview: ModalOverview, revision: RevisionDetail, modeId: string, signal: AbortSignal, readGeometry?: (signal: AbortSignal) => Promise<ModalGeometryOverview>): Promise<ModalGeometry> {
  const [rows, packet] = await Promise.all([loadModalRows(read, overview, revision, modeId, signal), readGeometry ? readGeometry(signal) : null]);
  signal.throwIfAborted();
  if (packet) {
    const p = overview.provenance;
    if (new TextEncoder().encode(JSON.stringify(packet)).length > 1048576) throw new Error('MODAL_VIEW_TOO_LARGE');
    if (packet.result_id !== overview.result_id || packet.job_id !== overview.job_id || packet.revision_id !== overview.revision_id || packet.plan_id !== overview.plan_id || packet.attempt_id !== overview.attempt_id || packet.revision_hash !== p.revision_hash || packet.plan_hash !== p.plan_hash || packet.compiled_hash !== p.compiled_hash || packet.implementation_hash !== p.implementation_hash || packet.raw_checksum !== p.raw_checksum || packet.mesh_hash !== (p.mesh?.mesh_hash ?? null) || packet.shape_is_physical_displacement !== false) throw new Error('MODAL_VIEW_BINDING_INVALID');
    if (packet.geometry) {
      const g = packet.geometry;
      if (g.schema_version !== 'fea-modal-geometry/1' || g.coordinate_system !== 'global' || g.length_unit !== 'm' || g.compiled_hash !== p.compiled_hash || g.mesh_hash !== packet.mesh_hash || !packet.geometry_hash || await modalGeometryChecksum(g) !== packet.geometry_hash) throw new Error('MODAL_VIEW_GEOMETRY_CHECKSUM_INVALID');
      signal.throwIfAborted();
      return modalGeometry(revision.canonical_model, rows, overview.result_id, overview.revision_id, modeId, p.summary.modes.find(m => m.mode_id === modeId)!.frequency_hz, g, packet.geometry_hash);
    }
    if (packet.geometry_hash !== null) throw new Error('MODAL_VIEW_BINDING_INVALID');
  }
  if (overview.provenance.mesh) throw new Error('MODAL_VIEW_MESH_UNAVAILABLE');
  return modalGeometry(revision.canonical_model, rows, overview.result_id, overview.revision_id, modeId, overview.provenance.summary.modes.find(m => m.mode_id === modeId)!.frequency_hz);
}
/** Only published nodal translations; no FE recovery or inferred missing DOFs in JS. */
export function modalGeometry(model: CanonicalModel, rows: ModalShapeRow[], resultId: string, revisionId: string, modeId: string, frequency: number, mapping?: ModalViewGeometry, mappingHash: string | null = null): ModalGeometry {
  const nodeSpecs = mapping ? mapping.nodes.map(n => ({id: n.node_id, coordinates: n.coordinates})) : model.nodes;
  const elementSpecs = mapping ? mapping.elements.map(e => ({...e, kind: ['frame2d','truss2d','frame3d'].includes(e.kind) ? e.kind : 'surface'})) : model.elements;
  if (![2,3].includes(model.dimension) || nodeSpecs.length > 1000 || elementSpecs.length > 2000 || rows.length > MODAL_VIEW_ROWS) throw new Error('MODAL_VIEW_TOO_LARGE');
  if (!mapping && model.elements.some(e => e.kind === 'surface' && e.openings?.length)) throw new Error('MODAL_VIEW_MESH_UNAVAILABLE');
  const byNode = new Map<string, ModalShapeRow[]>();
  for (const row of rows) { const list = byNode.get(row.node_id) ?? []; list.push(row); byNode.set(row.node_id, list); }
  const ids = new Map(nodeSpecs.map(n => [n.id, n]));
  const metadata = new Map(mapping?.nodes.map(n => [n.node_id, n]) ?? []);
  if (ids.size !== nodeSpecs.length || (mapping && (byNode.size !== ids.size || mapping.nodes.some(n => n.dofs.length !== byNode.get(n.node_id)?.length || new Set(n.dofs).size !== n.dofs.length || n.dofs.some(d => !byNode.get(n.node_id)?.some(r => r.dof === d)))))) throw new Error('MODAL_VIEW_DOF_INVALID');
  if ([...byNode.keys()].some(id => !ids.has(id))) throw new Error('MODAL_VIEW_COMPILED_GEOMETRY_UNAVAILABLE');
  const nodes = [...byNode].map(([id, values]): ModalNode => {
    const origin = ids.get(id)!.coordinates as Point3;
    if (origin.length !== 3 || origin.some(v => !Number.isFinite(v) || Math.abs(v) > 1e12)) throw new Error('MODAL_VIEW_DISPLAY_RANGE_INVALID');
    const translation = ['UX', 'UY', 'UZ'].map(dof => model.dimension===2&&dof==='UZ'?0:values.find(r => r.dof === dof)?.amplitude);
    if (translation.some(v => v === undefined || !Number.isFinite(v))) throw new Error('MODAL_VIEW_TRANSLATIONS_UNAVAILABLE');
    const meta = metadata.get(id);
    return { id, origin: [...origin], translation: translation as Point3, rows: values, analysisId: meta?.analysis_id, sourceId: meta?.source_id, generatedForMember: meta?.generated_for_member, rigidReferenceNodeId: meta?.rigid_reference_node_id };
  });
  const index = new Map(nodes.map((n, i) => [n.id, i])), edges: [number, number][] = [];
  if (Math.abs(Math.max(...nodes.flatMap(n => n.translation.map(Math.abs))) - 1) > 1e-10) throw new Error('MODAL_VIEW_NORMALIZATION_INVALID');
  for (const element of elementSpecs) {
    if (!['frame2d','truss2d','frame3d','surface'].includes(element.kind??'')) throw new Error('MODAL_VIEW_GEOMETRY_INVALID');
    const indices = element.node_ids.map(id => index.get(id));
    if (indices.some(i => i === undefined)) throw new Error('MODAL_VIEW_GEOMETRY_INVALID');
    for (let i = 1; i < indices.length; i++) edges.push([indices[i - 1]!, indices[i]!]);
    if (element.kind === 'surface') edges.push([indices[indices.length - 1]!, indices[0]!]);
  }
  for (const [a, b] of mapping?.rigid_links ?? []) {
    const i = index.get(a), j = index.get(b);
    if (i === undefined || j === undefined || i === j) throw new Error('MODAL_VIEW_GEOMETRY_INVALID');
    edges.push([i, j]);
  }
  const span = Math.max(...[0, 1, 2].map(axis => Math.max(...nodes.map(n => n.origin[axis])) - Math.min(...nodes.map(n => n.origin[axis]))));
  if (!nodes.length || !edges.length || !Number.isFinite(span) || span <= 0) throw new Error('MODAL_VIEW_GEOMETRY_INVALID');
  return { resultId, revisionId, modeId, frequency, nodes, edges, span, mappingSource: mapping ? 'compiled' : 'source', mappingHash, elements: mapping?.elements.map(e => ({analysisId: e.analysis_id, inputId: e.input_id, sourceId: e.source_id})) ?? [] };
}
export const TAU = 2 * Math.PI;
export function modalPhase(motion: ModalMotion, now: number): number {
  return (motion.phase + (motion.playing ? (Math.max(0, now - motion.startedAt) / 1000 * motion.rate % 1) * TAU : 0)) % TAU;
}
export function modalPosition(node: ModalNode, span: number, amplitude: number, phase: number): Point3 {
  const scale = span * amplitude / 100 * Math.sin(phase);
  return node.origin.map((v, i) => v + scale * node.translation[i]) as Point3;
}
