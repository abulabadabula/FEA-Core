import type { ResultField, ResultManifest, ResultOverview, ResultQuery, ResultSlice } from '../../../lib/backend/contracts';
import { decodeResultBlock } from '../../../lib/backend/binaryResults.ts';
import { rowIdentity } from './resultGeometry.ts';

export const RESULT_DATA_BYTES = 4 * 1024 * 1024;
export const RESULT_DATA_ROWS = 20000;
const text = new TextDecoder('utf-8', { fatal: true });
const fail = (code = 'RESULT_BINDING_INVALID'): never => { throw new Error(code); };
const hash = async (bytes: Uint8Array) => 'sha256:' + Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', bytes as Uint8Array<ArrayBuffer>)), n => n.toString(16).padStart(2, '0')).join('');
export interface ResultData { rows: ResultField[]; byteLength: number; checksum: string; meshHash: string | null; }

/** Decode the existing immutable fields artifact. No solver, recovery, or network requests. */
export async function decodeResultData(buffer: ArrayBuffer, overview: ResultOverview, manifest: ResultManifest, signal: AbortSignal): Promise<ResultData> {
  signal.throwIfAborted();
  const reference = manifest.artifacts[0]; // PublishedResult contract: normalized fields, then raw output.
  if (!reference || manifest.artifacts.length !== 2 || reference.checksum === manifest.raw_checksum ||
      !['result_id', 'revision_id', 'plan_id', 'attempt_id'].every(key => manifest[key as keyof ResultManifest] === overview[key as keyof ResultOverview]) ||
      manifest.raw_checksum !== overview.provenance.raw_checksum || manifest.postprocessor_version !== overview.provenance.version) fail();
  if (buffer.byteLength > RESULT_DATA_BYTES || overview.summary.field_rows > RESULT_DATA_ROWS) fail('RESULT_DATA_TOO_LARGE');
  const bytes = new Uint8Array(buffer);
  if (bytes.length !== reference.byte_length || await hash(bytes) !== reference.checksum) fail();
  let rows: ResultField[] = [], meshHash: string | null = null;
  if ([70, 69, 65, 78, 80, 89, 0, 1].every((n, i) => bytes[i] === n)) {
    if (bytes.length < 64) fail();
    const view = new DataView(buffer), offset = Number(view.getBigUint64(8, true)), length = Number(view.getBigUint64(16, true)), count = Number(view.getBigUint64(24, true));
    if (![offset, length, count].every(Number.isSafeInteger) || offset < 64 || length < 1 || offset + length !== bytes.length || count > RESULT_DATA_ROWS) fail();
    const directory = bytes.subarray(offset), checksum = 'sha256:' + Array.from(bytes.subarray(32, 64), n => n.toString(16).padStart(2, '0')).join('');
    if (await hash(directory) !== checksum) fail();
    const index = JSON.parse(text.decode(directory));
    if (index.version !== 'fea-indexed-npy/1' || index.dtype !== '<f8' || index.compression !== 'none' || index.axis !== 'static_case' || index.availability !== 'explicit-row-metadata' ||
        index.row_count !== count || index.compiled_hash !== overview.provenance.compiled_hash || !Array.isArray(index.blocks) || index.blocks.length > 1024 ||
        !['result_id', 'revision_id', 'plan_id', 'attempt_id'].every(key => index[key] === manifest[key as keyof ResultManifest])) fail();
    meshHash = index.mesh_hash ?? null;
    let end = 64;
    for (const block of index.blocks) {
      signal.throwIfAborted();
      if (![block.offset, block.byte_length, block.row_start, block.row_count].every(Number.isSafeInteger) || block.offset !== end || block.row_start !== rows.length || block.row_count < 1 || block.row_count > 128 || block.byte_length < 1 || block.byte_length > 262144 || end + block.byte_length > offset) fail();
      const part = bytes.subarray(end, end + block.byte_length);
      if (await hash(part) !== block.checksum) fail();
      const decoded = decodeResultBlock(part.slice().buffer);
      if (decoded.page !== null || decoded.rows.length !== block.row_count) fail();
      rows.push(...decoded.rows); end += block.byte_length;
    }
    if (end !== offset || rows.length !== count) fail();
  } else {
    const content = text.decode(bytes);
    if (content && !content.endsWith('\n')) fail();
    const lines = content ? content.slice(0, -1).split('\n') : [];
    if (lines.length > RESULT_DATA_ROWS) fail('RESULT_DATA_TOO_LARGE');
    rows = lines.map(line => { if (!line || line.length > 65536) fail(); return JSON.parse(line) as ResultField; });
  }
  signal.throwIfAborted();
  const cases = new Set(overview.summary.case_ids), seen = new Set<string>();
  if (rows.length !== overview.summary.field_rows) fail();
  if (new TextEncoder().encode(JSON.stringify(rows)).length > 16 * 1024 * 1024) fail('RESULT_DATA_TOO_LARGE');
  for (const row of rows) {
    if (!row || typeof row.field !== 'string' || typeof row.entity_id !== 'string' || !cases.has(row.case_id) ||
        !['m','rad','N','N*m','Pa','1','N/m','N*m/m'].includes(row.unit) || !['global','local'].includes(row.coordinate_system) ||
        !['node','support','member_station','integration_point','story','section_cut'].includes(row.location) ||
        !Array.isArray(row.components) || row.components.length > 6 || row.components.some(value => value !== null && (typeof value !== 'number' || !Number.isFinite(value))) ||
        (row.component_names && (row.component_names.length !== row.components.length || row.component_names.some(name => typeof name !== 'string'))) ||
        (row.availability && (row.availability.length !== row.components.length || row.availability.some((available, i) => typeof available !== 'boolean' || (!available && row.components[i] !== null)))) ||
        (row.coordinates && (row.coordinates.length !== 3 || row.coordinates.some(n => !Number.isFinite(n)))) ||
        (row.local_axes && (row.local_axes.length !== 3 || row.local_axes.some(axis => axis.length !== 3 || axis.some(n => !Number.isFinite(n))))) ||
        (row.station != null && !Number.isFinite(row.station))) fail();
    const key = rowIdentity(row); if (seen.has(key)) fail('RESULT_PAGE_DUPLICATE'); seen.add(key);
  }
  return { rows, byteLength: bytes.length, checksum: reference.checksum, meshHash };
}

export function filterResultRows(rows: readonly ResultField[], query: ResultQuery): ResultField[] {
  return rows.filter(row => row.field === query.field &&
    (!query.case_ids?.length || query.case_ids.includes(row.case_id)) && (!query.entity_ids?.length || query.entity_ids.includes(row.entity_id)) &&
    (!query.analysis_entity_ids?.length || !!row.analysis_entity_id && query.analysis_entity_ids.includes(row.analysis_entity_id)) &&
    (!query.mesh_cell_ids?.length || !!row.mesh_cell_id && query.mesh_cell_ids.includes(row.mesh_cell_id)) &&
    (!query.point_indices?.length || row.point_index != null && query.point_indices.includes(row.point_index)) &&
    (query.station_min == null || row.station != null && row.station >= query.station_min) && (query.station_max == null || row.station != null && row.station <= query.station_max) &&
    (!query.coordinate_min || !!row.coordinates && row.coordinates.every((n, i) => n >= query.coordinate_min![i])) &&
    (!query.coordinate_max || !!row.coordinates && row.coordinates.every((n, i) => n <= query.coordinate_max![i]))).map(row => {
      if (!query.components?.length) return row;
      const indices = query.components.map(name => row.component_names?.indexOf(name) ?? -1);
      if (indices.some(i => i < 0)) fail('QUERY_COMPONENT_INVALID');
      return { ...row, component_names: query.components, components: indices.map(i => row.components[i]), availability: indices.map(i => row.availability?.[i] ?? row.components[i] !== null) };
    });
}

/** Local cursors cannot be reused across filters or result bindings. */
export function queryResultData(data: ResultData, overview: ResultOverview, query: ResultQuery): ResultSlice {
  if (query.mesh_hash && query.mesh_hash !== data.meshHash) fail();
  const { cursor, limit = 200, ...filter } = query;
  if (!Number.isInteger(limit) || limit < 1 || limit > 1000) fail('QUERY_LIMIT_INVALID');
  const scope = JSON.stringify([overview.result_id, overview.provenance, Object.entries(filter).sort(([a],[b]) => a.localeCompare(b))]);
  let offset = 0;
  if (cursor) {
    try { const value = JSON.parse(cursor); if (value.scope !== scope || !Number.isSafeInteger(value.offset) || value.offset < 0) fail(); offset = value.offset; } catch { fail('API_CURSOR_INVALID'); }
  }
  const rows = filterResultRows(data.rows, query);
  if (offset > rows.length) fail('API_CURSOR_INVALID');
  return { result_id: overview.result_id, quality: overview.quality, provenance: overview.provenance, rows: rows.slice(offset, offset + limit), scanned_rows: Math.min(limit, rows.length - offset), next_cursor: offset + limit < rows.length ? JSON.stringify({ scope, offset: offset + limit }) : null };
}
