import type { StaticResultData } from './useStaticResultData';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { APIError } from '@/lib/backend/api';
import type { ComponentExtrema, ResultControl, ResultField, ResultOverview, RevisionDetail } from '@/lib/backend/contracts';
import { buildResultScene, rowIdentity, type ResultScene, type ViewSettings } from './resultGeometry';
import { loadResultView, probeControl, probeResult, type ViewMetrics } from './resultLoading';

const defaults:ViewSettings={mode:'deformation',caseId:'',field:'nodal_translation',component:'vector',entity:'',scale:100,scaleMode:'auto',side:'top',ordinate:'y'};
export function viewFields(overview:ResultOverview|null,mode:ViewSettings['mode']):string[]{
  const values=[...new Set(overview?.summary.extrema.map(e=>e.field)??[])];
  const order=['member_force','member_moment','member_displacement','member_rotation','member_axial_stress'];
  if(mode==='samples')return values.filter(f=>!f.startsWith('member_')&&!f.startsWith('shell_')&&!f.startsWith('plane_')&&f!=='nodal_translation');
  return mode==='deformation'?values.filter(f=>f==='nodal_translation'):values.filter(f=>mode==='diagram'?f.startsWith('member_'):f.startsWith('shell_')||f.startsWith('plane_')).sort((a,b)=>mode==='diagram'?order.indexOf(a)-order.indexOf(b):a.localeCompare(b));
}
export function viewComponents(overview:ResultOverview|null,settings:ViewSettings,dimension=3):string[]{
  if(settings.mode==='deformation')return dimension===2?['vector','UX','UY']:['vector','UX','UY','UZ'];
  const extrema=overview?.summary.extrema.filter(e=>e.field===settings.field)??[];
  const magnitude=(component:string)=>Math.max(0,...extrema.filter(e=>e.component===component).flatMap(e=>[Math.abs(e.minimum.value),Math.abs(e.maximum.value)]));
  return [...new Set(extrema.map(e=>e.component))].sort((a,b)=>magnitude(b)-magnitude(a));
}
export function useResultViewer(project:string,identityKey:string,jobId:string|null,overview:ResultOverview|null,revision:RevisionDetail|null,onFailure:()=>void,cache:StaticResultData,autoDisplay=false){
  const [settings,setSettings]=useState<ViewSettings>(defaults);
  const [data,setData]=useState<{binding:string;rows:ResultField[];settings:ViewSettings;initialScene:ResultScene}|null>(null);
  const [probe,setProbe]=useState<{binding:string;row:ResultField}|null>(null);
  const [status,setStatus]=useState<'idle'|'loading'|'ready'|'probing'|'cancelled'|'error'>('idle');
  const [error,setError]=useState('');
  const [metrics,setMetrics]=useState<ViewMetrics|null>(null);
  const request=useRef<AbortController|null>(null),generation=useRef(0);
  const valid=!!overview&&overview.job_id===jobId&&overview.revision_id===revision?.metadata.revision_id;
  const binding=valid&&overview&&revision?JSON.stringify([identityKey,project,jobId,overview.result_id,revision.metadata.content_hash]):'';
  const currentBinding=useRef(binding);currentBinding.current=binding;
  const hide=useCallback(()=>{
    onFailure();
    generation.current++;request.current?.abort();setData(null);setProbe(null);setMetrics(null);setError('');setStatus('idle');
  },[onFailure]);
  const firstCase=overview?.summary.case_ids[0]??'';
  useEffect(()=>{hide();setSettings({...defaults,caseId:firstCase});return()=>{generation.current++;request.current?.abort();};},[binding,hide,firstCase]);
  const configure=(patch:Partial<ViewSettings>)=>{
    if(Object.keys(patch).some(key=>key!=='scale'&&key!=='scaleMode'&&key!=='ordinate'))hide();
    setSettings(previous=>{
      const next={...previous,...patch};
      if(patch.mode && patch.field===undefined)next.field=viewFields(overview,next.mode)[0]??'';
      if((patch.mode || patch.field) && patch.component===undefined)next.component=viewComponents(overview,next,revision?.canonical_model.dimension)[0]??'';
      return next;
    });
  };
  const cancel=()=>{generation.current++;request.current?.abort();setData(null);setProbe(null);setError('');setStatus('cancelled');};
  const fail=(failure:unknown)=>{
    onFailure();
    setData(null);setProbe(null);setStatus('error');
    setError(failure instanceof APIError?failure.code:failure instanceof Error&&failure.name==='TimeoutError'?'RESULT_VIEW_TIMEOUT':failure instanceof Error&&/^[A-Z_]+$/.test(failure.message)?failure.message:'RESULT_VIEW_FAILED');
  };
  async function execute(work:(controller:AbortController,epoch:number)=>Promise<void>){
    request.current?.abort();const controller=new AbortController(),epoch=++generation.current;request.current=controller;
    const active=binding,timer=setTimeout(()=>controller.abort(new DOMException('Result view timed out','TimeoutError')),20000);
    try{await work(controller,epoch);}catch(failure){
      if(epoch===generation.current&&currentBinding.current===active){
        if(controller.signal.aborted){
          if(controller.signal.reason?.name==='TimeoutError')fail(new Error('RESULT_VIEW_TIMEOUT'));
          else{setData(null);setProbe(null);setStatus('cancelled');}
        }
        else fail(failure);
      }
    }finally{clearTimeout(timer);if(request.current===controller)request.current=null;}
  }
  const load=useCallback(async()=>{
    if(!valid||!overview||!revision)return;
    onFailure();
    const active=binding,chosen={...settings};setData(null);setProbe(null);setError('');setMetrics(null);setStatus('loading');
    await execute(async(controller,epoch)=>{
      const result=await loadResultView(cache.query,overview,chosen,controller.signal,
        progress=>{if(epoch===generation.current&&currentBinding.current===active)setMetrics(progress);},
        chosen.entity?revision.canonical_model.elements.find(element=>element.id===chosen.entity)?.node_ids??[chosen.entity]:undefined);
      controller.signal.throwIfAborted();
      const geometryStarted=performance.now();
      const initialScene=buildResultScene(revision.canonical_model,result.rows,chosen);
      result.metrics.geometryMs=performance.now()-geometryStarted;result.metrics.elapsedMs+=result.metrics.geometryMs;
      if(epoch===generation.current&&currentBinding.current===active){setData({binding:active,rows:result.rows,settings:chosen,initialScene});setMetrics(result.metrics);setStatus('ready');}
    });
  },[valid,overview,revision,onFailure,binding,settings,cache.query]);
  const automaticSelection=useRef<typeof load|null>(null);
  useEffect(()=>{
    if(autoDisplay&&cache.status==='ready'&&status!=='probing'&&!probe&&automaticSelection.current!==load){
      automaticSelection.current=load;void load();
    }
  },[autoDisplay,cache.status,load,status,probe]);
  const select=async(row:ResultField)=>{
    if(!valid||!overview)return;
    if(data&&!data.initialScene.markers.some(marker=>marker.id===rowIdentity(row)))setData(null);
    const active=binding;setProbe(null);setError('');setStatus('probing');
    await execute(async(controller,epoch)=>{
      const exact=await probeResult(cache.query,overview,row,controller.signal);
      controller.signal.throwIfAborted();
      if(epoch===generation.current&&currentBinding.current===active){setProbe({binding:active,row:exact});setStatus('ready');}
    });
  };
  const locate=async(extrema:ComponentExtrema,control:ResultControl)=>{
    if(!valid||!overview)return;
    const active=binding;setData(null);setProbe(null);setError('');setStatus('probing');
    await execute(async(controller,epoch)=>{
      const exact=await probeControl(cache.query,overview,extrema,control,controller.signal);
      controller.signal.throwIfAborted();
      if(epoch===generation.current&&currentBinding.current===active){setProbe({binding:active,row:exact});setStatus('ready');}
    });
  };
  const scene=useMemo(()=>{
    if(!binding||data?.binding!==binding||!revision)return null;
    try{
      const geometry=settings.scale===data.settings.scale&&settings.scaleMode===data.settings.scaleMode&&settings.ordinate===data.settings.ordinate?data.initialScene:
        buildResultScene(revision.canonical_model,data.rows,{...data.settings,scale:settings.scale,scaleMode:settings.scaleMode,ordinate:settings.ordinate});
      return {...geometry,resultId:overview?.result_id,revisionId:revision.metadata.revision_id,quality:overview?.quality};
    }
    catch{return null;}
  },[binding,data,revision,settings.scale,settings.scaleMode,settings.ordinate,overview?.result_id,overview?.quality]);
  return {dimension:revision?.canonical_model.dimension??3,entities:[...new Set(cache.data?.rows.map(row=>row.entity_id)??[])],settings,configure,load,cancel,hide,select,locate,scene,probe:probe?.binding===binding?probe.row:null,
    status:binding?status:'idle',error:binding?error:'',metrics:binding?metrics:null};
}
export type ResultViewer=ReturnType<typeof useResultViewer>;
