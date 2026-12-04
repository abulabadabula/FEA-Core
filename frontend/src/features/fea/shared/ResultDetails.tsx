import { useState } from 'react';
import type { ResultField } from '@/lib/backend/contracts';
import { Button } from '@/components/ui/button';
import { displayNumber, displayUnit, resultEntityLabel, resultFieldLabel } from './resultLabels';
import { ResultSampling } from './ResultSampling';
import { rowIdentity } from './resultGeometry';
import { exactValue } from './StaticResultControls';

/** Compact cards fit the same narrow inspector used by preprocessing. */
export function ResultDetails({ rows, component, probe, onProbe, showField = false }: { rows: ResultField[]; component: string; probe: ResultField | null; onProbe: (row: ResultField) => void; showField?: boolean }) {
  const [page, setPage] = useState(0), [engineering, setEngineering] = useState(true);
  const lastPage = Math.max(0, Math.ceil(rows.length / 20) - 1), visiblePage = Math.min(page, lastPage);
  return <section aria-label="Selected result data" className="space-y-3">
    <label className="flex items-center gap-2"><input type="checkbox" checked={engineering} onChange={e => setEngineering(e.target.checked)}/>Engineering units</label>
    <p role="status">{rows.length} result samples · page {visiblePage + 1} of {lastPage + 1}</p>
    {rows.slice(visiblePage * 20, (visiblePage + 1) * 20).map(row => {
      const unit = displayUnit(row.unit, engineering), selected = !!probe && rowIdentity(probe) === rowIdentity(row);
      return <article key={rowIdentity(row)} aria-label={`Result ${row.entity_id}`} className={`space-y-2 rounded border p-2 ${selected ? 'border-accent bg-editor-active' : ''}`}>
        <h4 className="font-semibold">{showField ? resultFieldLabel(row.field) : resultEntityLabel(row.entity_id)}</h4>
        <p className="text-muted-foreground">{row.case_id}{row.station != null ? ` · station ${displayNumber(row.station)} m` : ''}{row.point_index != null ? ` · point ${row.point_index}` : ''}{row.surface_side ? ` · ${row.surface_side}` : ''} · {row.coordinate_system}</p>
        <dl className="grid grid-cols-2 gap-1">{row.components.map((value, i) => {
          const name = row.component_names?.[i] ?? String(i + 1), available = value !== null && row.availability?.[i] !== false;
          return <div key={name} className={`rounded p-1 ${component === name ? 'bg-editor-active' : 'bg-muted/30'}`}><dt className="text-muted-foreground">{name}</dt><dd className="break-all font-mono">{available ? displayNumber(value, unit.factor) : 'n/a'} <span className="font-sans">{unit.label}</span></dd></div>;
        })}</dl>
        <button type="button" className="rounded border px-2 py-1" onClick={() => onProbe(row)}>Exact values</button>
        <details><summary>Sampling details</summary><ResultSampling row={row}/></details>
      </article>;
    })}
    {!rows.length && <p>No result samples match this selection.</p>}
    {lastPage > 0 && <div className="flex gap-2"><Button size="sm" variant="outline" disabled={!visiblePage} onClick={() => setPage(visiblePage - 1)}>Previous samples</Button><Button size="sm" variant="outline" disabled={visiblePage >= lastPage} onClick={() => setPage(visiblePage + 1)}>Next samples</Button></div>}
    {probe && <section aria-label="Exact result probe" className="space-y-2 rounded border p-2"><h4 className="font-semibold">Exact result probe · {resultEntityLabel(probe.entity_id)}</h4><p>{probe.field} · {probe.case_id}</p>
      {probe.components.map((value, i) => <p key={i} className="break-all font-mono">{probe.component_names?.[i] ?? i + 1}: {value === null || probe.availability?.[i] === false ? 'n/a' : exactValue(value)} {probe.unit}</p>)}
      <p className="text-muted-foreground">Original SI units · full precision</p><ResultSampling row={probe}/>
    </section>}
  </section>;
}
