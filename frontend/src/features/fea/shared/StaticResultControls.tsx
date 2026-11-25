import { deformationScaleLabel, displayNumber, displayUnit, resultFieldLabel, resultComponentLabel, resultEntityLabel } from './resultLabels';
import type { ResultOverview } from '@/lib/backend/contracts';
import { Button } from '@/components/ui/button';
import { ResultSampling } from './ResultSampling';
import { viewComponents, viewFields, type ResultViewer } from './useResultViewer';
import type { ViewSettings } from './resultGeometry';

export const exactValue=(value:number)=>Object.is(value,-0)?'-0':value.toPrecision(17);
const input='mt-1 w-full rounded border bg-background p-1';
export function StaticResultControls({viewer:v,overview,oldResult}:{viewer:ResultViewer;overview:ResultOverview;oldResult:boolean}){
  const s=v.settings,working=v.status==='loading'||v.status==='probing';
  const fields=viewFields(overview,s.mode),components=viewComponents(overview,s,v.dimension);
  const unavailable=['AUTH_INVALID','RESOURCE_NOT_FOUND','ACTION_FORBIDDEN'].includes(v.error);
  return <section aria-label="Static result viewer" className="space-y-2 rounded border p-2">
    <h4 className="font-semibold">Result display</h4>
    {oldResult&&<p className="text-amber-800">Viewing the frozen revision, including its original coordinates.</p>}
    <div className={`grid gap-3 ${fields.length>1?'sm:grid-cols-2':'sm:grid-cols-3'}`}>
    <label className="block">Display type<select aria-label="Result view mode" className={input} value={s.mode} onChange={e=>v.configure({mode:e.target.value as ViewSettings['mode']})}>{viewFields(overview,'deformation').length>0&&<option value="deformation">Deflected shape</option>}{viewFields(overview,'diagram').length>0&&<option value="diagram">Member force / response diagram</option>}{viewFields(overview,'samples').length>0&&<option value="samples">Node / support samples</option>}{viewFields(overview,'surface').length>0&&<option value="surface">Area / shell samples</option>}</select></label>
    <label className="block">Case<select aria-label="Result view case" className={input} value={s.caseId} onChange={e=>v.configure({caseId:e.target.value})}>{overview.summary.case_ids.map(id=><option key={id}>{id}</option>)}</select></label>
    {fields.length > 1 && <label className="block">Field<select aria-label="Result view field" className={input} value={s.field} onChange={e=>v.configure({field:e.target.value})}>{fields.map(field=><option key={field} value={field}>{resultFieldLabel(field)}</option>)}</select></label>}
    <label className="block">Component<select aria-label="Result view component" className={input} value={s.component} onChange={e=>v.configure({component:e.target.value})}>{components.map(component=><option key={component} value={component}>{resultComponentLabel(component)}</option>)}</select></label>
    </div>
    <p className="rounded border bg-muted/30 p-3 text-sm">Graphs are drawn on the original model canvas. Choose a result here to update the model canvas.</p>
    {s.mode==='deformation'&&<div className="space-y-2 rounded border p-3">
      <label className="block">Deformation scale<select aria-label="Deformation scale mode" className={input} value={s.scaleMode??'manual'} onChange={e=>v.configure({scaleMode:e.target.value as 'auto'|'manual'})}><option value="auto">Automatic — fit the model size</option><option value="manual">Manual multiplier</option></select></label>
      {s.scaleMode==='auto'?<p className="text-xs text-muted-foreground">Maximum displayed displacement is 12% of the saved model’s bounding-box diagonal. Large displacements are reduced and small displacements magnified. Actual result values do not change.</p>:<label className="block">Displacement multiplier<input aria-label="Result display scale" className={input} type="number" min={0} max={1000000} step="any" value={s.scale} onChange={e=>{const scale=Number(e.target.value);if(Number.isFinite(scale)&&scale>=0&&scale<=1e6)v.configure({scale});}}/></label>}
      <Button size="sm" variant="outline" onClick={()=>v.configure({scaleMode:'manual',scale:1})}>True scale (1:1)</Button>
    </div>}
    {working && <p role="status">Updating the graph from memory…</p>}
    <details className="rounded border p-2"><summary className="cursor-pointer text-xs">Object filter, magnification and local axes</summary>
    <div className="mt-2 grid gap-3 sm:grid-cols-2">
    <label className="block">Object<select aria-label="Result view entity" className={input} value={s.entity} onChange={e=>v.configure({entity:e.target.value})}><option value="">All objects</option>{v.entities.map(id=><option key={id} value={id}>{resultEntityLabel(id)}</option>)}</select></label>
    {s.mode==='diagram'&&<label className="block">Display scale<input aria-label="Result display scale" className={input} type="number" min={0} max={1000000} value={s.scale} onChange={e=>{const scale=Number(e.target.value);if(Number.isFinite(scale)&&scale>=0&&scale<=1e6)v.configure({scale});}}/></label>}
    {s.mode==='diagram'&&<label className="block">Positive diagram ordinate<select aria-label="Result diagram ordinate" className={input} value={s.ordinate} onChange={e=>v.configure({ordinate:e.target.value as 'y'|'z'})}><option value="y">Frozen local y</option><option value="z">Frozen local z</option></select></label>}
    {s.mode==='surface'&&s.field==='shell_surface_stress'&&<label className="block">Surface side<select aria-label="Result surface side" className={input} value={s.side} onChange={e=>v.configure({side:e.target.value as 'top'|'bottom'})}><option>top</option><option>bottom</option></select></label>}
    </div>
    </details>
    <p className="text-xs text-muted-foreground">Selections update immediately from memory; no further result requests are sent.</p>
    <div className="flex flex-wrap gap-2">{!v.scene&&<Button size="sm" disabled={!s.caseId||!fields.length||!s.component} onClick={()=>void v.load()}>Show selected result</Button>}<Button size="sm" variant="outline" disabled={!working} onClick={v.cancel}>Stop display update</Button><Button size="sm" variant="outline" onClick={v.hide}>Hide result view</Button></div>
    <p role="status" aria-label="Result view status">{working ? 'Loading selected data…' : v.status}{v.metrics && ` · ${v.metrics.rows} rows`}</p>
    {v.error&&<p role="alert">{v.error}{unavailable?' · This result is unavailable. Select an authorized job before loading again.':v.error==='RESULT_VIEW_TOO_LARGE'?' · Limit the source entity or choose a smaller result.':''}</p>}
    <details className="text-xs text-muted-foreground"><summary className="cursor-pointer">Display conventions and loading details</summary>
    <p>Scale changes drawing only. Gray wireframe is the frozen source model. Missing components remain n/a. Member segments join returned samples within each FE subsegment; they are not a new continuous recovery.</p>
    <p>Surface colors show raw integration-point values without cross-element or cross-material smoothing. Local axes and top/bottom refer to the frozen element ordering.</p>
    {v.metrics && <p>{v.metrics.pages} pages · {v.metrics.decodedBytes} decoded bytes · {v.metrics.elapsedMs.toFixed(1)} ms</p>}
    </details>
    {v.scene&&<p aria-label="Result legend">{resultComponentLabel(v.scene.settings.component)} · {displayUnit(v.scene.unit).label} · range {v.scene.range?`${displayNumber(v.scene.range[0],displayUnit(v.scene.unit).factor)} to ${displayNumber(v.scene.range[1],displayUnit(v.scene.unit).factor)}`:'n/a'}{s.mode==='diagram'&&` · ordinate ${v.scene.displayFactor.toPrecision(7)} m per ${v.scene.unit}`}{s.mode==='deformation'&&` · ${deformationScaleLabel(v.scene)}`} · {s.component==='vector'?'displacement magnitude':'signed values'} · gray n/a</p>}
    {v.scene&&!v.scene.markers.length&&<p>No samples with frozen coordinates match this view.</p>}
    <details><summary>Frozen result controls</summary><p>Across all frozen result cases. Basis: {overview.summary.extrema_basis}. Member polynomial candidates, sampled values and raw shell integration points have different scopes. No smoothed or design-code extremum is implied.</p>
      {overview.summary.extrema.filter(e=>e.field===s.field&&e.component===s.component).map(e=><div key={e.field+e.component} className="space-y-1 border-t py-1">{(['minimum','maximum'] as const).map(side=><div key={side}>{side} {exactValue(e[side].value)} {e.unit} · {e[side].case_id} · {e[side].entity_id}{e[side].station!=null&&` · ${e[side].station} m`}<Button size="sm" variant="outline" onClick={()=>void v.locate(e,e[side])}>{`Probe ${side} control`}</Button></div>)}</div>)}
    </details>
    {v.probe&&<section aria-label="Exact result probe" className="space-y-1 border-t pt-2"><h4 className="font-semibold">Exact result probe · float64</h4><p>{resultFieldLabel(v.probe.field)} · {v.probe.case_id} · {resultEntityLabel(v.probe.entity_id)}</p><p>Source {v.probe.entity_id} · FE {v.probe.analysis_entity_id??'n/a'} · mesh {v.probe.mesh_cell_id??'n/a'} · subsegment {v.probe.subelement_id??'n/a'} · {v.probe.side??''}</p>
      {v.probe.components.map((value,i)=><div key={i} data-component={v.probe!.component_names?.[i]}><span>{v.probe!.component_names?.[i]??i}: </span><output>{value===null||v.probe!.availability?.[i]===false?'n/a':exactValue(value)}</output> {v.probe!.unit}</div>)}
      {v.probe.coordinates&&<p>Exact XYZ: {v.probe.coordinates.map(exactValue).join(', ')} m</p>}<ResultSampling row={v.probe}/>
    </section>}
  </section>;
}
