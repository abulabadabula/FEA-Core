import { deformationScaleLabel, displayNumber, displayUnit, resultFieldLabel, resultComponentLabel } from './resultLabels';
import type { ResultField } from '@/lib/backend/contracts';
import { probeAxes, rowIdentity, type Point3, type ResultMarker, type ResultScene } from './resultGeometry';

export function ResultSample({marker,position,selected,onProbe,pixelsPerUnit=1}:{pixelsPerUnit?:number;marker:ResultMarker;position:{x:number;y:number};selected:boolean;onProbe:(row:ResultField)=>void}){
  const row=marker.row;
  const scalar=(value:number)=>Object.is(value,-0)?'-0':String(value);
  const select=()=>onProbe(row);
  return <circle role="button" tabIndex={0} aria-label={`Probe ${row.entity_id} ${row.field} ${row.point_index??row.station??''} ${row.surface_side??''} ${row.side??''}`} aria-pressed={selected}
    data-result-sample="true" data-entity={row.entity_id} data-field={row.field} data-case={row.case_id}
    data-value={marker.value===null?'n/a':scalar(marker.value)} data-origin={marker.origin.map(scalar).join(',')} data-position={marker.position.map(scalar).join(',')}
    data-analysis-entity={row.analysis_entity_id} data-mesh-cell={row.mesh_cell_id} data-surface={row.surface_side} data-point={row.point_index}
    data-station={row.station??undefined} data-side={row.side??undefined} data-subsegment={row.subelement_id??undefined}
    cx={position.x} cy={position.y} r={(selected?7:5)/pixelsPerUnit} fill={marker.value===null?'white':marker.color} stroke={selected?'#111827':marker.color} strokeWidth={selected?2:1.2} vectorEffect="non-scaling-stroke"
    style={{pointerEvents:'all',cursor:'crosshair'}} onClick={e=>{e.stopPropagation();select();}} onKeyDown={e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();e.stopPropagation();select();}}}>
    <title>{`${row.entity_id} · ${row.field} · ${row.case_id} · ${marker.value??'n/a'} ${row.unit}`}</title>
  </circle>;
}
export function ResultLayer({scene,project,onProbe,probe,pixelsPerUnit=1}:{pixelsPerUnit?:number;scene:ResultScene;project:(point:Point3)=>{x:number;y:number};onProbe:(row:ResultField)=>void;probe:ResultField|null}){
  const path=(points:Point3[])=>points.map((p,i)=>{const s=project(p);return `${i?'L':'M'}${s.x} ${s.y}`;}).join(' ');
  const selected=probe?rowIdentity(probe):null;
  return <g aria-label="Frozen result geometry" data-result-id={scene.resultId} data-revision-id={scene.revisionId} data-result-mode={scene.settings.mode} data-result-field={scene.settings.field} data-scale-mode={scene.deformationScale?.mode??'manual'} data-display-factor={scene.displayFactor} onClick={e=>e.stopPropagation()}>
    {scene.base.map(line=><path key={'base'+line.id} d={path(line.points)} fill="none" stroke={line.color} strokeWidth={1} strokeDasharray="5 3" vectorEffect="non-scaling-stroke" pointerEvents="none"/>)}
    {[...scene.lines,...probeAxes(scene,probe)].map(line=><path key={line.id} d={path(line.points)} fill="none" stroke={line.color} strokeWidth={2} vectorEffect="non-scaling-stroke" pointerEvents="none"/>)}
    {scene.markers.map(marker=><ResultSample key={marker.id} marker={marker} position={project(marker.position)} selected={marker.id===selected} onProbe={onProbe} pixelsPerUnit={pixelsPerUnit}/>)}
  </g>;
}
export function ResultCaption({scene,oldResult}:{scene:ResultScene;oldResult:boolean}){
  const deformation=scene.settings.mode==='deformation',unit=displayUnit(scene.unit);
  return <div aria-label="Frozen view legend" className="pointer-events-none absolute bottom-3 left-3 max-w-[90%] rounded border bg-white/95 p-2 text-xs text-slate-800">
    <p className="font-medium">{deformation?'Deflected shape':resultFieldLabel(scene.settings.field)}{oldResult?' · older revision':''} · {scene.settings.caseId}</p>
    <p>{resultComponentLabel(scene.settings.component, scene.settings.field)} · actual values in {unit.label}{scene.range&&` · ${displayNumber(scene.range[0],unit.factor)} to ${displayNumber(scene.range[1],unit.factor)}`}</p>
    {scene.settings.entity&&<p>Source selection: {scene.settings.entity}</p>}
    <p aria-label="Canvas display scale">{deformation?deformationScaleLabel(scene):scene.settings.mode==='diagram'?`Positive ordinate: local ${scene.settings.ordinate} · ${scene.displayFactor.toPrecision(5)} m/${scene.unit}`:scene.settings.mode==='samples'?'Raw values at saved object locations':`${scene.settings.field==='shell_surface_stress'?scene.settings.side+' · ':''}raw integration points · no smoothing`}</p>
    <p>Gray = saved original model · colored points = result samples{deformation?' · drawing scale does not change result values':''}</p>
    <p>{deformation&&scene.settings.component==='vector'?'Pale to dark red = increasing displacement magnitude':'Red positive · blue negative'} · gray / hollow = n/a · select a sample for exact values</p>
  </div>;
}
