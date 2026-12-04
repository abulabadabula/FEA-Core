import { useEffect, useMemo, useState } from 'react';
import { createPortal } from 'react-dom';
import { TreeRow } from '@/components/structure/StructureTree';
import { Button } from '@/components/ui/button';
import type { FEAAnalysis } from './useFEAAnalysis';
import { ResultBranch as Branch, resultTreeKeys } from './ResultTree';
import type { ResultTargets } from './PostprocessingExplorer';
import { ResultDetails } from './ResultDetails';
import { ResultExportPanel } from './ResultExportPanel';
import { displayNumber, resultComponentLabel, resultEntityLabel, resultFieldLabel } from './resultLabels';
import { indexResultFields, resolveResultSelection, resultModeForField, rowsForResultSelection, type ResultSelection } from './resultExplorer';

const DEFAULT_SELECTION: ResultSelection = { field: 'nodal_translation', component: 'vector', entity: '' };
const EMPTY_ROWS: never[] = [];
export function StaticResultExplorer({ analysis: a, caseId, targets }: {
  analysis: FEAAnalysis; caseId: string; targets: ResultTargets;
}) {
  const [selection, setSelection] = useState<ResultSelection>(DEFAULT_SELECTION);
  const [page, setPage] = useState<'data' | 'export'>('data');
  const [expanded, setExpanded] = useState<Set<string>>(() => new Set(['nodes', 'members', 'surfaces', 'supports', 'connections', 'other']));
  const [query, setQuery] = useState(''), [limits, setLimits] = useState<Record<string, number>>({});
  const v = a.viewer;
  const [dismissedProbe, setDismissedProbe] = useState(v.probe);
  const caseRows = useMemo(() => (a.resultData.data?.rows ?? EMPTY_ROWS).filter(row => row.case_id === caseId), [a.resultData.data, caseId]);
  const groups = useMemo(() => indexResultFields(caseRows), [caseRows]);
  const chosen = resolveResultSelection(groups, selection);
  const probe = v.probe?.case_id === caseId && v.probe !== dismissedProbe ? v.probe : null;
  const entity = probe?.entity_id ?? chosen?.entity ?? '';
  const field = probe?.field ?? chosen?.field ?? '';
  const visibleRows = useMemo(() => rowsForResultSelection(caseRows, field, entity, v.settings.side), [caseRows, field, entity, v.settings.side]);
  const mode = chosen ? resultModeForField(chosen.field) : null;

  useEffect(() => {
    if (!chosen || !mode || !caseId || !a.resultData.data) return;
    if (v.settings.mode !== mode || v.settings.field !== chosen.field || v.settings.component !== chosen.component || v.settings.entity !== chosen.entity || v.settings.caseId !== caseId)
      v.configure({ mode, field: chosen.field, component: chosen.component, entity: chosen.entity, caseId });
  }, [a.overview?.result_id, a.resultData.data, mode, caseId, chosen?.field, chosen?.component, chosen?.entity, v.settings.mode, v.settings.field, v.settings.component, v.settings.entity, v.settings.caseId]);
  const toggle = (id: string) => setExpanded(previous => { const next = new Set(previous); next.has(id) ? next.delete(id) : next.add(id); return next; });
  const opened = (id: string) => !!query.trim() || expanded.has(id);
  const choose = (value: ResultSelection) => { setSelection(value); setDismissedProbe(v.probe); setPage('data'); targets.onSelect?.(); };
  const search = query.trim().toLowerCase();
  const detailKey = JSON.stringify([a.overview?.result_id, field, entity, caseId, v.settings.side]);
  const isExport = page === 'export' && !probe;
  const left = <aside aria-label="Result details" className="space-y-3 p-3 text-xs">
    {a.error && <p role="alert" className="break-words text-destructive">{a.error}</p>}
    {chosen && !isExport && !probe && (chosen.field !== selection.field || chosen.entity !== selection.entity || !!selection.component && chosen.component !== selection.component) && <p role="status">The previous selection is unavailable in this case. Showing {resultFieldLabel(chosen.field)} for {entity ? resultEntityLabel(entity) : 'all objects'}.</p>}
    {a.oldResult && <p role="status" className="rounded border border-amber-400 p-2">Historical result · frozen revision</p>}
    <header className="space-y-1 border-b pb-2">
      <h3 className="text-sm font-semibold">{isExport ? 'Export results' : field ? resultFieldLabel(field) : 'Result output'}</h3>
      <p>{caseId}{!isExport && field && ` · ${entity ? resultEntityLabel(entity) : 'All objects'}`}</p>
      {!isExport && chosen && <p className="text-muted-foreground">Canvas · {resultComponentLabel(chosen.component, chosen.field)}</p>}
    </header>
    {!a.resultData.data ? <section aria-label="Result loading" className="space-y-2"><p role="status">{a.resultData.status === 'error' ? 'The result file could not be loaded or verified.' : 'Loading and verifying saved result data…'}</p>{a.resultData.error && <p role="alert">{a.resultData.error}</p>}<Button size="sm" variant="outline" onClick={() => void a.resultData.load().catch(() => {})}>Retry result download</Button></section> : !isExport && field ? <ResultDetails key={detailKey} rows={visibleRows} component={chosen?.field === field ? chosen.component : ''} probe={probe} onProbe={row => void v.select(row)} showField={!!entity}/> : isExport && a.overview ? <ResultExportPanel overview={a.overview} data={a.resultData.data}/> : null}
    {v.error && <p role="alert">{v.error}</p>}
    <Button size="sm" variant="outline" onClick={a.openTasks}>View task status</Button>
  </aside>;
  const right = <div className="space-y-2">
    <input aria-label="Search result tree" placeholder="Search result or object…" className="w-full rounded border bg-background p-2" value={query} onChange={e => setQuery(e.target.value)}/>
    <div role="tree" aria-label="Analysis results" onKeyDown={resultTreeKeys}>
      {groups.map(group => <Branch key={group.id} label={group.label} open={opened(group.id)} count={new Set(group.fields.flatMap(field => field.entities)).size} onClick={() => toggle(group.id)}>
        {group.fields.filter(field => `${group.label} ${resultFieldLabel(field.field)} ${field.entities.map(resultEntityLabel).join(' ')} ${field.components.join(' ')}`.toLowerCase().includes(search)).map(field => {
          const label = resultFieldLabel(field.field), active = chosen?.field === field.field;
          const objects = field.entities.filter(id => `${label} ${id} ${resultEntityLabel(id)}`.toLowerCase().includes(search));
          return <Branch key={field.field} label={label} depth={1} open={opened(field.field)} count={field.entities.length} onClick={() => { toggle(field.field); choose({ field: field.field, component: active ? chosen.component : '', entity: '' }); }}>
            <TreeRow depth={2} label="All objects" accessibleLabel={`All objects · ${label}`} selected={!isExport && active && !entity} onClick={() => choose({ field: field.field, component: active ? chosen.component : '', entity: '' })}/>
            <Branch label="Components" accessibleLabel={`Components · ${label}`} depth={2} open={opened(`components:${field.field}`)} onClick={() => toggle(`components:${field.field}`)}>
              {field.components.map(component => <TreeRow key={component} depth={3} label={resultComponentLabel(component, field.field)} accessibleLabel={`${resultComponentLabel(component, field.field)} · ${label}`} selected={!isExport && active && chosen.component === component} onClick={() => choose({ field: field.field, component, entity: active ? chosen.entity : '' })}/>)}
            </Branch>
            {objects.slice(0, limits[field.field] ?? 50).map(entity => <TreeRow key={entity} depth={2} label={resultEntityLabel(entity)} accessibleLabel={`${resultEntityLabel(entity)} · ${label}`} selected={!isExport && field.field === (probe?.field ?? chosen?.field) && (probe?.entity_id ?? chosen?.entity) === entity} onClick={() => choose({ field: field.field, component: active ? chosen.component : '', entity })}/>)}
            {objects.length > (limits[field.field] ?? 50) && <button type="button" className="ml-8 rounded border p-1" onClick={() => setLimits(value => ({ ...value, [field.field]: (value[field.field] ?? 50) + 50 }))}>Show 50 more objects · {label}</button>}
          </Branch>;
        })}
      </Branch>)}
      <TreeRow label="Export result tables" selected={isExport} onClick={() => { setDismissedProbe(v.probe); setPage('export'); targets.onSelect?.(); }}/>
    </div>
    {chosen && <details className="space-y-2 rounded border p-2"><summary>Canvas display settings</summary>
      <p>{resultFieldLabel(chosen.field)} · {resultComponentLabel(chosen.component, chosen.field)}</p>
      {mode === 'deformation' && <><label className="block">Deformation scale<select aria-label="Deformation scale mode" className="mt-1 w-full rounded border bg-background p-1" value={v.settings.scaleMode ?? 'auto'} onChange={e => v.configure({ scaleMode: e.target.value as 'auto' | 'manual' })}><option value="auto">Automatic — fit model size</option><option value="manual">Manual multiplier</option></select></label>{v.settings.scaleMode === 'manual' && <label className="block">Multiplier<input aria-label="Result display scale" type="number" min={0} max={1000000} step="any" value={v.settings.scale} onChange={e => { const scale = Number(e.target.value); if (Number.isFinite(scale) && scale >= 0 && scale <= 1e6) v.configure({ scale }); }}/></label>}<Button size="sm" variant="outline" onClick={() => v.configure({ scaleMode: 'manual', scale: 1 })}>True scale (1:1)</Button><p>Automatic scale fits the maximum displacement to 12% of model size; actual values stay unchanged.</p></>}
      {mode === 'diagram' && <><label className="block">Diagram magnification<input aria-label="Result display scale" type="number" min={0} max={1000000} step="any" className="mt-1 w-full rounded border bg-background p-1" value={v.settings.scale} onChange={e=>{const scale=Number(e.target.value);if(Number.isFinite(scale)&&scale>=0&&scale<=1e6)v.configure({scale});}}/></label><label className="block">Positive diagram ordinate<select aria-label="Result diagram ordinate" value={v.settings.ordinate} onChange={e => v.configure({ ordinate: e.target.value as 'y' | 'z' })}><option value="y">Local y</option><option value="z">Local z</option></select></label></>}
      {chosen.field === 'shell_surface_stress' && <label className="block">Surface side<select aria-label="Result surface side" value={v.settings.side} onChange={e => v.configure({ side: e.target.value as 'top' | 'bottom' })}><option value="top">Top</option><option value="bottom">Bottom</option></select></label>}
      <p>{v.status}{v.metrics ? ` · ${displayNumber(v.metrics.rows)} samples` : ''}</p>
      {mode === 'samples' && <p>Colored samples at saved object locations; no displacement or force-arrow interpolation.</p>}
      {v.scene && !v.scene.markers.length && <p role="status">No saved sample coordinates match this selection. Values remain available on the left.</p>}
      <p>Selections use downloaded data in memory. Missing values remain n/a.</p>
    </details>}
  </div>;
  return <>{targets.left && createPortal(left, targets.left)}{targets.right && createPortal(right, targets.right)}</>;
}
