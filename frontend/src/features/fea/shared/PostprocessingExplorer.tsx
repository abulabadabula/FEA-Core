import { RunResultLinks } from './RunResultLinks';
import { AnalysisTimings } from './AnalysisTimings';
import { useEffect, useMemo, useState } from 'react';
import type { ReactNode, KeyboardEvent } from 'react';
import { createPortal } from 'react-dom';
import { TreeRow } from '@/components/structure/StructureTree';
import { Button } from '@/components/ui/button';
import type { FEAAnalysis } from './useFEAAnalysis';
import { CaseResultsControls } from './CaseResultsControls';
import { ResultDetails } from './ResultDetails';
import { ResultExportPanel } from './ResultExportPanel';
import { displayNumber, resultComponentLabel, resultEntityLabel, resultFieldLabel } from './resultLabels';
import { indexResultFields, resolveResultSelection, resultModeForField, type ResultSelection } from './resultExplorer';

const DEFAULT_SELECTION: ResultSelection = { field: 'nodal_translation', component: 'vector', entity: '' };
const EMPTY_ROWS: never[] = [];
type Targets = { left: HTMLElement | null; right: HTMLElement | null; onSelect?: () => void };

function Branch({ label, accessibleLabel, depth = 0, open, count, onClick, children }: { label: string; accessibleLabel?: string; depth?: number; open: boolean; count?: number; onClick: () => void; children: ReactNode }) {
  return <div><TreeRow label={label} accessibleLabel={accessibleLabel} depth={depth} expanded={open} count={count} onClick={onClick}/>{open && <div role="group">{children}</div>}</div>;
}

function treeKeys(event: KeyboardEvent<HTMLDivElement>) {
  if (!['ArrowDown', 'ArrowUp', 'ArrowRight', 'ArrowLeft', 'Home', 'End'].includes(event.key)) return;
  const items = [...event.currentTarget.querySelectorAll<HTMLElement>('[role="treeitem"]')];
  const current = items.indexOf(document.activeElement as HTMLElement);
  if (current < 0) return;
  event.preventDefault();
  if (event.key === 'ArrowRight' && items[current].getAttribute('aria-expanded') === 'false' || event.key === 'ArrowLeft' && items[current].getAttribute('aria-expanded') === 'true') items[current].click();
  else if (event.key === 'Home') items[0]?.focus();
  else if (event.key === 'End') items[items.length - 1]?.focus();
  else if (event.key === 'ArrowDown' || event.key === 'ArrowRight') items[Math.min(items.length - 1, current + 1)]?.focus();
  else items[Math.max(0, current - 1)]?.focus();
}

/** One selection drives the right tree, left values and original model canvas. */
export function PostprocessingExplorer({ analysis: a, targets }: { analysis: FEAAnalysis; targets: Targets }) {
  const [selection, setSelection] = useState<ResultSelection>(DEFAULT_SELECTION);
  const [page, setPage] = useState<'overview' | 'data' | 'export'>('overview');
  const [expanded, setExpanded] = useState<Set<string>>(() => new Set(['cases', 'nodes', 'members', 'surfaces', 'supports', 'connections', 'other']));
  const [query, setQuery] = useState(''), [limits, setLimits] = useState<Record<string, number>>({});
  const rows = a.resultData.data?.rows ?? EMPTY_ROWS;
  const groups = useMemo(() => indexResultFields(rows), [rows]);
  const chosen = resolveResultSelection(groups, selection);
  const caseId = a.overview?.summary.case_ids.includes(a.viewer.settings.caseId) ? a.viewer.settings.caseId : a.overview?.summary.case_ids[0] ?? '';
  const visibleRows = useMemo(() => rows.filter(row => row.field === chosen?.field && row.case_id === caseId && (!chosen.entity || row.entity_id === chosen.entity) && (row.field !== 'shell_surface_stress' || row.surface_side === a.viewer.settings.side)), [rows, chosen?.field, chosen?.entity, caseId, a.viewer.settings.side]);
  const mode = chosen ? resultModeForField(chosen.field) : null;
  const v = a.viewer;
  // A cached case switch resets the viewer. Reapply the same field/object/component
  // after its new metadata arrives; configuration and plots stay entirely local.
  useEffect(() => {
    if (!chosen || !mode || !caseId || !a.resultData.data) return;
    if (v.settings.mode !== mode || v.settings.field !== chosen.field || v.settings.component !== chosen.component || v.settings.entity !== chosen.entity || v.settings.caseId !== caseId)
      v.configure({ mode, field: chosen.field, component: chosen.component, entity: chosen.entity, caseId });
  }, [a.overview?.result_id, a.resultData.data, mode, caseId, chosen?.field, chosen?.component, chosen?.entity, v.settings.mode, v.settings.field, v.settings.component, v.settings.entity, v.settings.caseId]);
  const toggle = (id: string) => setExpanded(previous => { const next = new Set(previous); next.has(id) ? next.delete(id) : next.add(id); return next; });
  const opened = (id: string) => !!query || expanded.has(id);
  const choose = (value: ResultSelection) => { setSelection(value); setPage('data'); targets.onSelect?.(); };
  const search = query.trim().toLowerCase();
  const model = a.jobRevision?.canonical_model;
  const detailKey = JSON.stringify([a.overview?.result_id, chosen?.field, chosen?.entity, caseId, v.settings.side]);
  const left = <aside aria-label="Result details" className="space-y-3 p-3 text-xs">
    {a.error && <p role="alert" className="break-words text-destructive">{a.error}</p>}
    {chosen && page === 'data' && (chosen.field !== selection.field || chosen.entity !== selection.entity || !!selection.component && chosen.component !== selection.component) && <p role="status">The previous selection is unavailable in this case. Showing {resultFieldLabel(chosen.field)} for {chosen.entity || 'all objects'}.</p>}
    {a.oldResult && <p role="status" className="rounded border border-amber-400 p-2">Historical result. Values and graphics use the saved analysis model.</p>}
    <header className="space-y-1 border-b pb-2"><h3 className="text-sm font-semibold">{page === 'overview' ? 'Analysis overview' : page === 'export' ? 'Export results' : resultFieldLabel(chosen?.field ?? '')}</h3><p>{caseId}{page === 'data' && chosen ? ` · ${chosen.entity ? resultEntityLabel(chosen.entity) : 'All objects'}` : ''}</p>{page === 'data' && chosen && <p className="text-muted-foreground">Canvas: {resultComponentLabel(chosen.component, chosen.field)}</p>}</header>
    {page === 'overview' && <>
      <p>Choose a category, object or component in the result tree. Values appear here and the model canvas updates with the same selection.</p>
      {model && <dl className="grid grid-cols-2 gap-2 rounded border p-2">{[['Dimension', `${model.dimension}D`], ['Nodes', model.nodes.length], ['Members', model.elements.filter(e => e.kind !== 'surface').length], ['Areas / shells', model.elements.filter(e => e.kind === 'surface').length], ['Supports', (model.supports?.length ?? 0)], ['Loaded cases', a.caseResults.entries.length]].map(([label, value]) => <div key={label}><dt className="text-muted-foreground">{label}</dt><dd className="font-semibold">{value}</dd></div>)}</dl>}
      <p>Result quality: {a.overview?.quality}</p>
      <AnalysisTimings analysis={a}/>
      <details><summary>Saved result source</summary><p className="break-all">Revision {a.overview?.revision_id}</p><p className="break-all">Task {a.overview?.job_id}</p><p>{a.manifest?.engine} {a.manifest?.engine_version}</p></details>
      {v.probe && <ResultDetails rows={[v.probe]} component={chosen?.component ?? ''} probe={v.probe} onProbe={row => void v.select(row)}/>}
    </>}
    {!a.resultData.data ? <section aria-label="Result loading" className="space-y-2"><p role="status">{a.resultData.status === 'error' ? 'The result file could not be loaded or verified.' : 'Loading and verifying saved result data…'}</p>{a.resultData.error && <p role="alert">{a.resultData.error}</p>}<Button size="sm" variant="outline" onClick={() => void a.resultData.load().catch(() => {})}>Retry result download</Button></section> : page === 'data' && chosen ? <ResultDetails key={detailKey} rows={visibleRows} component={chosen.component} probe={v.probe} onProbe={row => void v.select(row)}/> : page === 'export' && a.overview ? <ResultExportPanel overview={a.overview} data={a.resultData.data}/> : null}
    {v.error && <p role="alert">{v.error}</p>}
    <Button size="sm" variant="outline" onClick={a.openTasks}>View task status</Button>
  </aside>;
  const right = <aside aria-label="Result directory" className="space-y-3 p-3 text-xs">
    <h3 className="text-sm font-semibold">Result explorer</h3>
    <RunResultLinks analysis={a}/><CaseResultsControls analysis={a} showSelector={false}/>
    <input aria-label="Search result tree" placeholder="Search result or object…" className="w-full rounded border bg-background p-2" value={query} onChange={e => setQuery(e.target.value)}/>
    <div role="tree" aria-label="Analysis results" onKeyDown={treeKeys}>
      <TreeRow label="Overview" selected={page === 'overview'} onClick={() => { setPage('overview'); setSelection(DEFAULT_SELECTION); targets.onSelect?.(); }}/>
      <Branch label="Load cases" open={opened('cases')} count={a.caseResults.entries.length} onClick={() => toggle('cases')}>
        {a.caseResults.entries.map(entry => <TreeRow key={`${entry.jobId}:${entry.caseId}`} depth={1} label={entry.caseId} selected={entry.jobId === a.overview?.job_id && entry.caseId === caseId} onClick={() => { a.selectCaseResult(entry.jobId, entry.caseId); targets.onSelect?.(); }}/>)}
      </Branch>
      {groups.map(group => <Branch key={group.id} label={group.label} open={opened(group.id)} count={new Set(group.fields.flatMap(field => field.entities)).size} onClick={() => toggle(group.id)}>
        {group.fields.filter(field => `${group.label} ${resultFieldLabel(field.field)} ${field.entities.map(resultEntityLabel).join(' ')} ${field.components.join(' ')}`.toLowerCase().includes(search)).map(field => {
          const label = resultFieldLabel(field.field), active = chosen?.field === field.field;
          const objects = field.entities.filter(id => `${label} ${id} ${resultEntityLabel(id)}`.toLowerCase().includes(search));
          return <Branch key={field.field} label={label} depth={1} open={opened(field.field)} count={field.entities.length} onClick={() => { toggle(field.field); choose({ field: field.field, component: active ? chosen.component : '', entity: '' }); }}>
            <TreeRow depth={2} label="All objects" accessibleLabel={`All objects · ${label}`} selected={page === 'data' && active && !chosen.entity} onClick={() => choose({ field: field.field, component: active ? chosen.component : '', entity: '' })}/>
            <Branch label="Components" accessibleLabel={`Components · ${label}`} depth={2} open={opened(`components:${field.field}`)} onClick={() => toggle(`components:${field.field}`)}>
              {field.components.map(component => <TreeRow key={component} depth={3} label={resultComponentLabel(component, field.field)} accessibleLabel={`${resultComponentLabel(component, field.field)} · ${label}`} selected={page === 'data' && active && chosen.component === component} onClick={() => choose({ field: field.field, component, entity: active ? chosen.entity : '' })}/>)}
            </Branch>
            {objects.slice(0, limits[field.field] ?? 50).map(entity => <TreeRow key={entity} depth={2} label={resultEntityLabel(entity)} accessibleLabel={`${resultEntityLabel(entity)} · ${label}`} selected={page === 'data' && active && chosen.entity === entity} onClick={() => choose({ field: field.field, component: active ? chosen.component : '', entity })}/>)}
            {objects.length > (limits[field.field] ?? 50) && <button type="button" className="ml-8 rounded border p-1" onClick={() => setLimits(value => ({ ...value, [field.field]: (value[field.field] ?? 50) + 50 }))}>Show 50 more objects · {label}</button>}
          </Branch>;
        })}
      </Branch>)}
      <TreeRow label="Export result tables" selected={page === 'export'} onClick={() => { setPage('export'); targets.onSelect?.(); }}/>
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
  </aside>;
  return <>{targets.left && createPortal(left, targets.left)}{targets.right && createPortal(right, targets.right)}</>;
}
