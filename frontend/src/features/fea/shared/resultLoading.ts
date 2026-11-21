import type { ComponentExtrema, ResultControl, ResultField, ResultOverview, ResultQuery, ResultSlice } from '../../../lib/backend/contracts';
import type { ResultPageMetrics } from '../../../lib/backend/api';
import { componentValue, rowIdentity, type ViewSettings } from './resultGeometry.ts';

export const VIEW_ROW_LIMIT=4000, VIEW_BYTE_LIMIT=2097152, VIEW_PAGE_LIMIT=32;
export interface ViewMetrics { rows:number; pages:number; receivedBytes:number; decodedBytes:number; decodeMs:number; elapsedMs:number; geometryMs:number; }
export type QueryPage=(query:ResultQuery,signal:AbortSignal,observe:(metrics:ResultPageMetrics)=>void)=>Promise<ResultSlice>;

export function validatePage(page:ResultSlice,overview:ResultOverview){
  if(page.result_id!==overview.result_id||page.quality!==overview.quality||
      Object.entries(overview.provenance).some(([key,value])=>page.provenance[key as keyof typeof page.provenance]!==value))
    throw new Error('RESULT_BINDING_INVALID');
}
export async function loadResultView(query:QueryPage,overview:ResultOverview,settings:ViewSettings,signal:AbortSignal,
  progress:(metrics:ViewMetrics)=>void=()=>{},nodeEntityIds?:string[]):Promise<{rows:ResultField[];metrics:ViewMetrics}>{
  const started=performance.now(),metrics:ViewMetrics={rows:0,pages:0,receivedBytes:0,decodedBytes:0,decodeMs:0,elapsedMs:0,geometryMs:0};
  const available=new Set(overview.summary.extrema.map(item=>item.field));
  if(!overview.summary.case_ids.includes(settings.caseId))throw new Error('RESULT_CASE_REQUIRED');
  if(nodeEntityIds&&nodeEntityIds.length>256)throw new Error('RESULT_VIEW_TOO_LARGE');
  const fields=settings.mode==='deformation' ? ['nodal_translation',...(available.has('member_displacement')?['member_displacement']:[])] : [settings.field];
  if(fields.some(field=>!available.has(field)))throw new Error('RESULT_FIELD_UNAVAILABLE');
  const rows:ResultField[]=[],seenRows=new Set<string>();
  for(const field of fields){
    let cursor:string|null=null;
    const cursors=new Set<string>();
    do{
      signal.throwIfAborted();
      if(metrics.pages>=VIEW_PAGE_LIMIT||performance.now()-started>15000)throw new Error('RESULT_VIEW_TOO_LARGE');
      const page=await query({field:field as ResultQuery['field'],case_ids:[settings.caseId],
        entity_ids:settings.entity?(field==='nodal_translation'?nodeEntityIds??[settings.entity]:[settings.entity]):[],limit:200,cursor},signal,value=>{
          metrics.receivedBytes+=value.receivedBytes;metrics.decodedBytes+=value.decodedBytes;metrics.decodeMs+=value.decodeMs;
          if(metrics.decodedBytes>VIEW_BYTE_LIMIT)throw new Error('RESULT_VIEW_TOO_LARGE');
        });
      signal.throwIfAborted();validatePage(page,overview);
      for(const row of page.rows){
        if(row.field!==field||row.case_id!==settings.caseId)throw new Error('RESULT_BINDING_INVALID');
        const key=rowIdentity(row);
        if(seenRows.has(key))throw new Error('RESULT_PAGE_DUPLICATE');
        seenRows.add(key);rows.push(row);
      }
      metrics.pages++;metrics.rows=rows.length;metrics.elapsedMs=performance.now()-started;
      if(rows.length>VIEW_ROW_LIMIT)throw new Error('RESULT_VIEW_TOO_LARGE');
      progress({...metrics});cursor=page.next_cursor??null;
      if(cursor){if(cursors.has(cursor))throw new Error('API_CURSOR_STALLED');cursors.add(cursor);}
    }while(cursor);
  }
  return {rows,metrics:{...metrics,elapsedMs:performance.now()-started}};
}

export async function probeResult(query:QueryPage,overview:ResultOverview,row:ResultField,signal:AbortSignal):Promise<ResultField>{
  let cursor:string|null=null;
  const seen=new Set<string>();
  for(let pageNumber=0;pageNumber<4;pageNumber++){
    signal.throwIfAborted();
    const page=await query({field:row.field,case_ids:[row.case_id],entity_ids:[row.entity_id],
      analysis_entity_ids:row.analysis_entity_id?[row.analysis_entity_id]:[],
      mesh_cell_ids:row.mesh_cell_id?[row.mesh_cell_id]:[],point_indices:row.point_index!=null?[row.point_index]:[],
      ...(row.station!=null?{station_min:row.station,station_max:row.station}:{}),limit:200,cursor},signal,()=>{});
    signal.throwIfAborted();validatePage(page,overview);
    const exact=page.rows.find(value=>rowIdentity(value)===rowIdentity(row));
    if(exact)return exact;
    cursor=page.next_cursor??null;
    if(!cursor)break;
    if(seen.has(cursor))throw new Error('API_CURSOR_STALLED');seen.add(cursor);
  }
  throw new Error('RESULT_PROBE_UNAVAILABLE');
}

export async function probeControl(query:QueryPage,overview:ResultOverview,extrema:ComponentExtrema,control:ResultControl,signal:AbortSignal):Promise<ResultField>{
  let cursor:string|null=null;
  const seen=new Set<string>();
  for(let i=0;i<4;i++){
    signal.throwIfAborted();
    const page=await query({field:extrema.field as ResultQuery['field'],case_ids:[control.case_id],entity_ids:[control.entity_id],
      ...(control.station!=null?{station_min:control.station,station_max:control.station}:{}),
      point_indices:control.point_index!=null?[control.point_index]:[],mesh_cell_ids:control.mesh_cell_id?[control.mesh_cell_id]:[],limit:200,cursor},signal,()=>{});
    signal.throwIfAborted();validatePage(page,overview);
    const exact=page.rows.find(row=>row.field===extrema.field&&row.case_id===control.case_id&&row.entity_id===control.entity_id&&
      ['station','subelement_id','side','point_index','surface_side','mesh_cell_id'].every(key=>{
        const wanted=control[key as keyof ResultControl];return wanted==null||row[key as keyof ResultField]===wanted;
      })&&componentValue(row,extrema.component)===control.value);
    if(exact)return exact;
    cursor=page.next_cursor??null;if(!cursor)break;
    if(seen.has(cursor))throw new Error('API_CURSOR_STALLED');seen.add(cursor);
  }
  throw new Error('RESULT_PROBE_UNAVAILABLE');
}
