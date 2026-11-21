import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { Dialog,DialogContent,DialogTitle,DialogDescription } from '@/components/ui/dialog';
import { PropertyField,PropertyNumber,propertyInputStyle } from '@/features/fea/shared/EntityProperties';
import type { BuildingDefinition } from '@/lib/backend/contracts';
import { normalizeModel,type Model } from './model';

export function BuildingDefinitionDialog({model,onApply,onClose}: {model:Model;onApply:(model:Model)=>void;onClose:()=>void}){
  const [draft,setDraft]=useState<BuildingDefinition|undefined>(()=>model.building?structuredClone(model.building):undefined);
  const [error,setError]=useState('');
  const update=(action:(b:BuildingDefinition)=>void)=>{const next=structuredClone(draft!);action(next);setDraft(next);setError('');};
  const text=(label:string,value:string,onChange:(v:string)=>void)=><PropertyField label={label}><input aria-label={label} className={propertyInputStyle} value={value} onChange={e=>onChange(e.target.value)}/></PropertyField>;
  const nodeSelect=(label:string,value:string,onChange:(v:string)=>void)=><PropertyField label={label}><select aria-label={label} className={propertyInputStyle} value={value} onChange={e=>onChange(e.target.value)}><option value="">Choose physical node</option>{model.nodes.map(n=><option key={n.id} value={`node:${n.id}`}>N{n.id} · Z {n.z} m</option>)}</select></PropertyField>;
  const apply=()=>{try{onApply(normalizeModel({...model,building:draft}));onClose();}catch(e){setError((e as Error).message);}};
  return <Dialog open onOpenChange={open=>{if(!open)onClose();}}><DialogContent className="max-h-[90vh] max-w-3xl overflow-y-auto"><DialogTitle>Building static definitions</DialogTitle><DialogDescription>Explicit stories, physical drift monitors and mesh-aligned pier groups. This does not create floors, nodes, constraints or design checks.</DialogDescription>
    {!draft?<Button onClick={()=>setDraft({id:'',base_elevation:NaN,stories:[],piers:[]})}>Define building</Button>:<div className="space-y-4">
      {text('Building ID',draft.id,v=>update(b=>{b.id=v;}))}<PropertyNumber label="Base elevation (m)" value={draft.base_elevation} onChange={v=>update(b=>{b.base_elevation=v;})}/>
      {draft.stories.map((story,i)=><fieldset key={i} className="space-y-2 rounded border p-3"><legend>Story {i+1}</legend>
        {text(`Story ${i+1} ID`,story.id,v=>update(b=>{b.stories[i].id=v;}))}<PropertyNumber label={`Story ${i+1} elevation (m)`} value={story.elevation} onChange={v=>update(b=>{b.stories[i].elevation=v;})}/>
        {nodeSelect(`Story ${i+1} reference node`,story.reference_node_id,v=>update(b=>{b.stories[i].reference_node_id=v;}))}
        <PropertyField label={`Story ${i+1} diaphragm`}><select aria-label={`Story ${i+1} diaphragm`} className={propertyInputStyle} value={story.diaphragm_id} onChange={e=>update(b=>{b.stories[i].diaphragm_id=e.target.value;})}><option value="">Choose existing XY diaphragm</option>{model.constraints.filter(c=>c.type==='Diaphragm').map(c=><option key={c.id} value={`constraint:${c.id}`}>{c.name}</option>)}</select></PropertyField>
        {(['X','Y'] as const).map((axis,j)=><PropertyNumber key={axis} label={`Story ${i+1} moment origin ${axis} (m)`} value={story.origin_xy?.[j]??NaN} onChange={v=>update(b=>{const xy=[...(b.stories[i].origin_xy??[NaN,NaN])] as [number,number];xy[j]=v;b.stories[i].origin_xy=xy;})}/>)}
        {story.drift_pairs.map((pair,j)=><div key={j} className="space-y-2 rounded border p-2">
          {text(`Story ${i+1} monitor ${j+1} ID`,pair.id,v=>update(b=>{b.stories[i].drift_pairs[j].id=v;}))}
          {nodeSelect(`Story ${i+1} monitor ${j+1} top`,pair.top_node_id,v=>update(b=>{b.stories[i].drift_pairs[j].top_node_id=v;}))}{nodeSelect(`Story ${i+1} monitor ${j+1} bottom`,pair.bottom_node_id,v=>update(b=>{b.stories[i].drift_pairs[j].bottom_node_id=v;}))}
          <Button variant="outline" onClick={()=>update(b=>{b.stories[i].drift_pairs.splice(j,1);})}>Remove monitor {j+1}</Button>
        </div>)}
        <Button variant="outline" disabled={story.drift_pairs.length>=256} onClick={()=>update(b=>{b.stories[i].drift_pairs.push({id:'',top_node_id:'',bottom_node_id:''});})}>Add monitor to story {i+1}</Button><Button variant="outline" onClick={()=>update(b=>{b.stories.splice(i,1);})}>Remove story {i+1}</Button>
      </fieldset>)}
      <Button variant="outline" disabled={draft.stories.length>=100} onClick={()=>update(b=>{b.stories.push({id:'',elevation:NaN,reference_node_id:'',diaphragm_id:'',origin_xy:[NaN,NaN],drift_pairs:[]});})}>Add story</Button>
      {(draft.piers??[]).map((pier,i)=><fieldset key={i} className="space-y-2 rounded border p-3"><legend>Pier {i+1}</legend>
        {text(`Pier ${i+1} ID`,pier.id,v=>update(b=>{b.piers![i].id=v;}))}
        <PropertyField label={`Pier ${i+1} story`}><select aria-label={`Pier ${i+1} story`} className={propertyInputStyle} value={pier.story_id} onChange={e=>update(b=>{b.piers![i].story_id=e.target.value;})}><option value="">Choose story</option>{draft.stories.filter(s=>s.id).map(s=><option key={s.id}>{s.id}</option>)}</select></PropertyField>
        <fieldset><legend>Explicit shell members</legend>{model.shells.map(s=><label key={s.id} className="mr-3 inline-flex gap-1"><input aria-label={`Pier ${i+1} shell S${s.id}`} type="checkbox" checked={pier.element_ids.includes(`shell:${s.id}`)} onChange={e=>update(b=>{const p=b.piers![i];p.element_ids=e.target.checked?[...p.element_ids,`shell:${s.id}`]:p.element_ids.filter(id=>id!==`shell:${s.id}`);})}/>S{s.id}</label>)}</fieldset>
        <Button variant="outline" onClick={()=>update(b=>{b.piers!.splice(i,1);})}>Remove pier {i+1}</Button>
      </fieldset>)}
      <Button variant="outline" disabled={(draft.piers?.length??0)>=2000} onClick={()=>update(b=>{(b.piers??=[]).push({id:'',story_id:'',element_ids:[]});})}>Add pier</Button>
      <p className="text-xs">The server checks physical reference DOFs, adjacent levels, paired XY positions, aligned cuts and connected wall meshes. No geometry or stiffness is inferred.</p>
      <Button variant="outline" onClick={()=>setDraft(undefined)}>Remove building definition</Button>
    </div>}
    {error&&<p role="alert">{error}</p>}<Button onClick={apply}>Apply building definition</Button>
  </DialogContent></Dialog>;
}
