import { useMemo, useState } from 'react';
import { Button } from '@/components/ui/button';
import type { ResultField } from '@/lib/backend/contracts';
import type { ResultData } from './resultData';
import { ResultSampling } from './ResultSampling';
import { displayNumber, displayUnit, resultEntityLabel, resultFieldLabel } from './resultLabels';

export function StaticResultTable({ data, onProbe }: { data: ResultData; onProbe: (row: ResultField) => void }) {
  const fields = [...new Set(data.rows.map(row => row.field))];
  const [fieldChoice, setField] = useState<string>(fields[0] ?? ''), [caseId, setCase] = useState(''), [entity, setEntity] = useState('');
  const [engineering, setEngineering] = useState(true), [page, setPage] = useState(0), [pageSize, setPageSize] = useState(50);
  const field = fields.includes(fieldChoice as ResultField['field']) ? fieldChoice : fields[0];
  const candidates = useMemo(() => data.rows.filter(row => row.field === field), [data, field]);
  const cases = [...new Set(candidates.map(row => row.case_id))], entities = [...new Set(candidates.map(row => row.entity_id))];
  const rows = useMemo(() => candidates.filter(row => (!caseId || row.case_id === caseId) && (!entity || row.entity_id === entity)), [candidates, caseId, entity]);
  const components = [...new Set(rows.flatMap(row => row.component_names ?? row.components.map((_, i) => String(i + 1))))];
  const maxPage = Math.max(0, Math.ceil(rows.length / pageSize) - 1), shownPage = Math.min(page, maxPage);
  const input = 'mt-1 w-full rounded border bg-background p-2';
  return <section aria-label="Result data table" className="space-y-3">
    <p className="text-sm text-muted-foreground">All data is already in memory. Select a table or case to see it immediately.</p>
    <div className="grid gap-3 sm:grid-cols-3">
      <label>Table<select aria-label="Result field" className={input} value={field} onChange={e => { setField(e.target.value); setCase(''); setEntity(''); setPage(0); }}>{fields.map(value => <option key={value} value={value}>{resultFieldLabel(value)}</option>)}</select></label>
      <label>Load case<select aria-label="Result case" className={input} value={caseId} onChange={e => { setCase(e.target.value); setPage(0); }}><option value="">All cases</option>{cases.map(id => <option key={id}>{id}</option>)}</select></label>
      <label>Object<select aria-label="Result entity" className={input} value={entity} onChange={e => { setEntity(e.target.value); setPage(0); }}><option value="">All objects</option>{entities.map(id => <option key={id} value={id}>{resultEntityLabel(id)}</option>)}</select></label>
    </div>
    <label className="flex items-center gap-2 text-xs"><input type="checkbox" checked={engineering} onChange={e => setEngineering(e.target.checked)}/>Engineering units (kN, mm, MPa). Source data remains in SI units.</label>
    <div className="overflow-x-auto rounded border"><table aria-label="Frozen result table" className="w-full whitespace-nowrap text-left text-xs"><thead className="bg-muted"><tr><th className="p-2">Object</th><th className="p-2">Case</th><th className="p-2">Position / axes</th>{components.map(name => <th key={name} className="p-2 text-right">{name}</th>)}<th className="p-2">Unit</th><th className="p-2">Details</th></tr></thead><tbody>
      {rows.slice(shownPage * pageSize, (shownPage + 1) * pageSize).map((row, index) => { const unit = displayUnit(row.unit, engineering); return <tr key={index} className="border-t hover:bg-muted/30"><td className="p-2">{resultEntityLabel(row.entity_id)}</td><td className="p-2">{row.case_id}</td><td className="p-2">{row.station != null ? `${displayNumber(row.station)} m · ` : ''}{row.point_index != null ? `Point ${row.point_index} · ` : ''}{row.surface_side ?? row.side ?? row.location} · {row.coordinate_system}</td>{components.map(name => { const i = row.component_names ? row.component_names.indexOf(name) : Number(name) - 1; return <td key={name} className="p-2 text-right font-mono">{i < 0 || row.availability?.[i] === false ? 'n/a' : displayNumber(row.components[i] ?? null, unit.factor)}</td>; })}<td className="p-2">{unit.label}</td><td className="p-2"><button className="rounded border px-2 py-1" onClick={() => onProbe(row)} aria-label={`Probe result row ${index + 1}`}>Exact values</button><details><summary className="cursor-pointer">Sampling</summary><ResultSampling row={row}/></details></td></tr>; })}
    </tbody></table></div>
    {!rows.length && <p>No rows match this selection.</p>}
    <div className="flex flex-wrap items-center justify-between gap-2 text-xs"><span>{rows.length} rows · page {shownPage + 1} of {maxPage + 1} · {resultFieldLabel(field ?? '')}</span><div className="flex items-center gap-2"><label>Rows <select aria-label="Result rows per page" className="rounded border p-1" value={pageSize} onChange={e => { setPageSize(Number(e.target.value)); setPage(0); }}>{[50, 200, 1000].map(n => <option key={n}>{n}</option>)}</select></label><Button size="sm" variant="outline" disabled={!shownPage} onClick={() => setPage(shownPage - 1)}>Previous page</Button><Button size="sm" variant="outline" disabled={shownPage >= maxPage} onClick={() => setPage(shownPage + 1)}>Next page</Button></div></div>
  </section>;
}
