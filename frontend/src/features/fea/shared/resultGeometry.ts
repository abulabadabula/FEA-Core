import type { CanonicalModel, ResultField } from '../../../lib/backend/contracts';

export type Point3 = [number, number, number];
export const AUTO_DEFORMATION_RATIO = 0.12;
export type ResultMode = 'deformation' | 'diagram' | 'surface' | 'samples';
export interface ViewSettings {
  mode: ResultMode; caseId: string; field: string; component: string;
  entity: string; scale: number; scaleMode?: 'auto' | 'manual'; side: 'top' | 'bottom'; ordinate: 'y' | 'z';
}
export interface ResultMarker {
  id: string; row: ResultField; origin: Point3; position: Point3;
  value: number | null; color: string;
}
export interface ResultLine { id: string; points: Point3[]; color: string; }
export interface ResultScene {
  resultId?:string; revisionId?:string; quality?:string;
  base: ResultLine[]; lines: ResultLine[]; markers: ResultMarker[];
  range: [number, number] | null; unit: string; displayFactor: number;
  settings: ViewSettings; bounds: Point3[];
  deformationScale?: { mode: 'auto' | 'manual'; referenceLength: number; maximumDisplacement: number; displayedMaximum: number };
}

export function probeAxes(scene:ResultScene,probe:ResultField|null):ResultLine[]{
  if(!probe?.local_axes||!probe.coordinates)return [];
  let span=1;
  for(const line of scene.base)for(const p of line.points)span=Math.max(span,Math.hypot(...p.map((v,i)=>v-probe.coordinates![i])));
  const origin=point(probe.coordinates);
  return probe.local_axes.map((axis,i)=>({id:'probe-axis-'+i,points:[origin,add(origin,point(axis),span*.08)],color:['#dc2626','#16a34a','#2563eb'][i]}));
}

export function rowIdentity(row: ResultField): string {
  return JSON.stringify([row.field,row.case_id,row.entity_id,row.analysis_entity_id,
    row.mesh_cell_id,row.subelement_id,row.station,row.side,row.point_index,
    row.surface_side,row.coordinates,row.building_location]);
}
export function componentValue(row: ResultField, component: string): number | null {
  const index = row.component_names?.indexOf(component) ?? -1;
  const value = row.components[index];
  return index < 0 || row.availability?.[index] === false || value == null || !Number.isFinite(value) ? null : value;
}
const point = (value: readonly number[]): Point3 => [value[0],value[1],value[2]];
const add = (a: Point3,b: Point3,factor: number): Point3 => a.map((v,i)=>v+factor*b[i]) as Point3;

function translation(row: ResultField, model: CanonicalModel, component: string): Point3 | null {
  const dimensions = model.dimension === 2 ? [0,1] : [0,1,2];
  const selected = component === 'vector' ? dimensions : [['UX','UY','UZ'].indexOf(component)];
  if (selected.some(i=>!dimensions.includes(i))) return null;
  const values: Point3 = [0,0,0];
  for (const axis of selected) {
    if (row.coordinate_system === 'global') {
      const value = componentValue(row,['UX','UY','UZ'][axis]);
      if (value === null) return null;
      values[axis] = value;
    } else {
      if (!row.local_axes) return null;
      for (let local=0;local<3;local++) {
        const weight = row.local_axes[local][axis];
        if (weight === 0) continue;
        const value = componentValue(row,['dx','dy','dz'][local]);
        if (value === null) return null;
        values[axis] += weight*value;
      }
    }
  }
  return values;
}
export function resultColor(value: number | null, maximum: number): string {
  if (value === null) return '#64748b';
  const intensity = maximum ? Math.min(1,Math.abs(value)/maximum) : 0;
  const pale = Math.round(238-190*intensity);
  return value < 0 ? `rgb(${pale},${pale},238)` : `rgb(238,${pale},${pale})`;
}

/** Uses frozen SI geometry and raw binary64 samples. No polynomial or FE recovery in JS. */
export function buildResultScene(model: CanonicalModel, rows: readonly ResultField[], settings: ViewSettings): ResultScene {
  if (model.nodes.length > 10000 || model.elements.length > 20000 || rows.length > 4000)
    throw new Error('RESULT_VIEW_TOO_LARGE');
  if (settings.scaleMode !== undefined && !['auto','manual'].includes(settings.scaleMode)) throw new Error('RESULT_SCALE_INVALID');
  if (!Number.isFinite(settings.scale) || settings.scale < 0 || settings.scale > 1e6)
    throw new Error('RESULT_SCALE_INVALID');
  const nodes = new Map(model.nodes.map(n=>[n.id,point(n.coordinates)]));
  const base: ResultLine[] = model.elements.flatMap(element=>{
    const points = element.node_ids.map(id=>nodes.get(id));
    if (points.some(p=>!p)) throw new Error('RESULT_GEOMETRY_INVALID');
    const values = points as Point3[];
    return [{id:element.id,points:element.kind==='surface'?[...values,values[0]]:values,color:'#94a3b8'}];
  });
  const coordinates = [...nodes.values()];
  if(coordinates.some(p=>p.some(value=>!Number.isFinite(value)||Math.abs(value)>1e30)))
    throw new Error('RESULT_DISPLAY_RANGE_INVALID');
  const spans = [0,1,2].map(axis=>{
    let lo=Infinity,hi=-Infinity;
    for(const p of coordinates){lo=Math.min(lo,p[axis]);hi=Math.max(hi,p[axis]);}
    return Number.isFinite(lo)?hi-lo:0;
  });
  const span = Math.max(...spans,1);
  const source = rows.filter(row=>row.case_id===settings.caseId &&
    (settings.mode==='deformation' ? ['nodal_translation','member_displacement'].includes(row.field) : row.field===settings.field) &&
    (row.field!=='shell_surface_stress' || row.surface_side===settings.side));
  const samples = source.flatMap(row=>{
    const origin = row.coordinates ? point(row.coordinates) : nodes.get(row.entity_id);
    if (!origin) return [];
    const displacement = settings.mode==='deformation' ? translation(row,model,settings.component) : null;
    const value = settings.mode==='deformation' ? displacement ?
      settings.component==='vector' ? Math.hypot(...displacement) : displacement[['UX','UY','UZ'].indexOf(settings.component)] : null : componentValue(row,settings.component);
    return [{row,origin,value,displacement}];
  });
  const available = samples.flatMap(s=>s.value===null?[]:[s.value]);
  if(available.some(value=>!Number.isFinite(value)))throw new Error('RESULT_DISPLAY_RANGE_INVALID');
  let lo=Infinity,hi=-Infinity,maximum=0;
  for(const value of available){lo=Math.min(lo,value);hi=Math.max(hi,value);maximum=Math.max(maximum,Math.abs(value));}
  const referenceLength = Math.hypot(...spans) || 1;
  let maximumDisplacement = 0;
  for (const sample of samples) if (sample.displacement) maximumDisplacement = Math.max(maximumDisplacement, Math.hypot(...sample.displacement));
  const automatic = settings.mode === 'deformation' && settings.scaleMode === 'auto';
  const displayedMaximum = automatic ? maximumDisplacement > 0 ? referenceLength * AUTO_DEFORMATION_RATIO : 0 : maximumDisplacement * settings.scale;
  const deformationFactor = automatic ? maximumDisplacement > 0 ? displayedMaximum / maximumDisplacement : 1 : settings.scale;
  const factor = settings.mode==='diagram' ? maximum ? span*0.15/maximum*(settings.scale/100) : 0 : deformationFactor;
  const markers: ResultMarker[] = samples.map(({row,origin,value,displacement})=>{
    let position = origin;
    if (settings.mode==='deformation' && displacement) {
      // Normalize first so extreme finite displacements cannot overflow or underflow
      // during automatic scaling. The original values and rows are never changed.
      position=automatic && maximumDisplacement>0
        ? origin.map((value,i)=>value+(displacement[i]/maximumDisplacement)*displayedMaximum) as Point3
        : add(origin,displacement,factor);
    }
    if (settings.mode==='diagram' && value!==null && row.local_axes)
      position=add(origin,point(row.local_axes[settings.ordinate==='y'?1:2]),value*factor);
    return {id:rowIdentity(row),row,origin,position,value,color:resultColor(value,maximum)};
  });
  if(markers.some(marker=>[...marker.origin,...marker.position].some(v=>!Number.isFinite(v)||Math.abs(v)>1e30)))
    throw new Error('RESULT_SCALE_INVALID');
  const lines: ResultLine[] = [];
  if (settings.mode==='deformation' || settings.mode==='diagram') {
    const groups = new Map<string,ResultMarker[]>();
    for(const marker of markers){
      if(marker.row.location!=='member_station')continue;
      const key=JSON.stringify([marker.row.field,marker.row.case_id,marker.row.entity_id,
        marker.row.analysis_entity_id,marker.row.subelement_id]);
      const group=groups.get(key)??[];group.push(marker);groups.set(key,group);
    }
    for(const [key,group] of groups){
      group.sort((a,b)=>(a.row.station??0)-(b.row.station??0));
      for(let i=1;i<group.length;i++)if(group[i-1].value!==null&&group[i].value!==null)
        lines.push({id:key+':'+i,points:[group[i-1].position,group[i].position],color:'#7c3aed'});
    }
    if(settings.mode==='diagram')for(const marker of markers)if(marker.value!==null)
      lines.push({id:'ordinate:'+marker.id,points:[marker.origin,marker.position],color:marker.color});
  }
  return {base,lines,markers,settings:{...settings},unit:settings.mode==='deformation'?'m':source[0]?.unit??'',
    deformationScale:settings.mode==='deformation'?{mode:automatic?'auto':'manual',referenceLength,maximumDisplacement,displayedMaximum}:undefined,
    range:available.length?[lo,hi]:null,displayFactor:factor,bounds:[...coordinates,...markers.map(m=>m.position)]};
}
