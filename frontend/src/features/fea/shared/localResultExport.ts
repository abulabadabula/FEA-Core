import { resultJSON } from './resultJSON.ts';
import type { ResultField, ResultOverview } from '../../../lib/backend/contracts';
import type { ResultData } from './resultData';

const MAX_EXPORT_BYTES = 32 * 1024 * 1024;
export function exportResultData(data: ResultData, overview: ResultOverview, fields: string[], cases: string[], format: 'csv' | 'json') {
  if (!fields.length || !cases.length) throw new Error('Select at least one table and load case.');
  const rows = data.rows.filter(row => fields.includes(row.field) && cases.includes(row.case_id));
  if (!rows.length) throw new Error('No rows match the selected tables and load cases.');
  let content: string;
  if (format === 'json') {
    content = resultJSON({ format: 'fea-browser-result-export/1', result_id: overview.result_id, revision_id: overview.revision_id, job_id: overview.job_id, source_checksum: data.checksum, quality: overview.quality, quality_report: overview.quality_report, provenance: overview.provenance, selected_fields: fields, selected_cases: cases, units: 'SI', rows });
  } else {
    const cell = (value: unknown) => {
      let text = value == null ? '' : Object.is(value, -0) ? '-0' : String(value);
      // Spreadsheet formula injection protection applies to labels, not numeric values.
      if (typeof value === 'string' && /^[\s]*[=+@-]/.test(text)) text = "'" + text;
      return /[",\r\n]/.test(text) ? '"' + text.replace(/"/g, '""') + '"' : text;
    };
    const lines = ['Result,Revision,Case,Object,Table,Component,Value,Available,Unit,Axes,Location,Station_m,Sampling_metadata_json'];
    let length = lines[0].length;
    for (const row of rows) {
      const { components, component_names, availability, ...metadata } = row;
      components.forEach((value, i) => {
        const available = availability?.[i] !== false && value !== null;
        const line = [overview.result_id, overview.revision_id, row.case_id, row.entity_id, row.field, component_names?.[i] ?? String(i + 1), available ? value : null, available, row.unit, row.coordinate_system, row.location, row.station, resultJSON(metadata)].map(cell).join(',');
        length += new TextEncoder().encode(line).length + 2;
        if (length > MAX_EXPORT_BYTES) throw new Error('Export exceeds the browser file limit. Select fewer tables.');
        lines.push(line);
      });
    }
    content = '\uFEFF' + lines.join('\r\n') + '\r\n';
  }
  if (new TextEncoder().encode(content).length > MAX_EXPORT_BYTES) throw new Error('Export exceeds the browser file limit. Select fewer tables.');
  return { content, rows: rows.length, filename: `fea-results-${overview.result_id}.${format}`, mediaType: format === 'csv' ? 'text/csv;charset=utf-8' : 'application/json;charset=utf-8' };
}
export function tableRowCounts(rows: ResultField[]) {
  return rows.reduce<Record<string, number>>((counts, row) => { counts[row.field] = (counts[row.field] ?? 0) + 1; return counts; }, {});
}
