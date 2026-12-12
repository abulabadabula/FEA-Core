import { useInspectionNavigation } from '@/features/fea/shared/InspectionNavigation';
import { MaterialManagerDialog } from '@/components/editor/MaterialManagerDialog';
import { SectionManagerDialog } from '@/components/editor/SectionManagerDialog';
import { TwoDefinitionDialog } from './TwoDefinitionDialog';
import { DirectLoadsSummary } from '@/features/fea/shared/DirectLoadsSummary';
import { SelectionSummary } from '@/features/fea/shared/SelectionSummary';
import { assignMaterial, assignFrameSection, assignAreaSection } from './assignProperties';
import { useEffect, useState } from 'react';
import { useAppSelector } from '@/app/store/hooks';
import { Button } from '@/components/ui/button';
import { EndpointRows, PropertySummary, EntityProperties, PropertyField, PropertyNumber, propertyInputStyle } from '@/features/fea/shared/EntityProperties';
import { defaultDefinitions2D } from './definitions';
import { parseModel2D, type Model2D, type Selection2D } from './model';

export function TwoObjectInspector({model,selection,onCommit,onDelete,onSelectNode,onAssignSection,onAssignLoads,focusedLoad}: {
  model:Model2D;selection:Selection2D[];onCommit:(model:Model2D)=>void;onDelete:()=>void;onSelectNode?:(id:number)=>void;focusedLoad?:number;onAssignSection?:()=>void;onAssignLoads?:()=>void;
}) {
  const {navigate}=useInspectionNavigation();
  const library=useAppSelector(s=>s.properties);
  const unit=useAppSelector(s=>s.ui.feaCoordinateUnit),factor=unit==='m'?1:unit==='cm'?100:1000;
  const [draft,setDraft]=useState(()=>structuredClone(model));
  const [message,setMessage]=useState('');
  const [createDefinition,setCreateDefinition]=useState<'material'|'section'|null>(null);
  useEffect(()=>{setDraft(structuredClone(model));setMessage('');},[model,selection]);
  if(selection.length!==1)return selection.length?<SelectionSummary items={selection.map(item=>{const element=item.type==='frame'?model.frames.find(v=>v.id===item.id):item.type==='area'?model.areas.find(v=>v.id===item.id):undefined;return {kind:item.type,section:element?.sectionSource?.name??(element?JSON.stringify('A' in element?[element.A,element.I]:[element.thickness,element.behavior]):undefined),material:element?.materialSource?.name??(element?JSON.stringify([element.E,element.massDensity]):undefined)};})} onSection={onAssignSection} onLoads={onAssignLoads}/>:<p className="text-xs text-muted-foreground">Select an object to inspect.</p>;
  const {type,id}=selection[0];
  const node=type==='node'?draft.nodes.find(n=>n.id===id):undefined;
  const frame=type==='frame'?draft.frames.find(f=>f.id===id):undefined;
  const area=type==='area'?draft.areas.find(a=>a.id===id):undefined;
  const element=frame??area;
  const update=(action:(next:Model2D)=>void)=>{const next=structuredClone(draft);action(next);setDraft(next);setMessage('');};
  const definitions=draft.definitions??defaultDefinitions2D();
  const materialId=element?.materialSource?.id??'';
  const sectionId=element?.sectionSource?.id??'';
  const sectionOptions=frame?library.sections:definitions.areaSections;
  const missingMaterial=!!materialId&&!library.materials.some(item=>item.id===materialId);
  const missingSection=!!sectionId&&!sectionOptions.some(item=>String(item.id)===sectionId);
  const loads=(draft.loads??[]).filter(l=>l.target===`${type}:${id}`);
  const coordinates=(ids:number[])=>ids.map(id=>draft.nodes.find(n=>n.id===id)!);
  const length=frame?Math.hypot(...(['x','y'] as const).map(axis=>coordinates(frame.nodes)[1][axis]-coordinates(frame.nodes)[0][axis])):0;
  function apply(){try{
    parseModel2D(JSON.stringify(draft));
    if(node&&draft.nodes.some(n=>n.id!==id&&Math.hypot(n.x-node.x,n.y-node.y)<1e-8))throw new Error('Another node already occupies this position.');
    onCommit(draft);setMessage('Properties updated.');return true;
  }catch(error){setMessage((error as Error).message);return false;}}
  const materialValues=element?<p className="text-xs text-muted-foreground tabular-nums">E {element.E/1e6} GPa{area&&' · ν '+area.nu} · ρ {element.massDensity??'n/a'} kg/m³</p>:null;
  const sectionValues=element?<p className="text-xs text-muted-foreground tabular-nums">{frame?'A '+frame.A+' m² · Iz '+frame.I+' m⁴':'t '+area!.thickness*factor+' '+unit}</p>:null;
  return <><EntityProperties assignmentNames={{Material:element?.materialSource?.name??'Custom (saved values)',Section:element?.sectionSource?.name??'Custom (saved values)'}} hasChanges={JSON.stringify(model)!==JSON.stringify(draft)} onApply={apply} key={type+id} onCancel={()=>{setDraft(structuredClone(model));setMessage('');}} constraintsLabel={frame?'End releases · local axes':'Node restraints'}
    summaries={{
      Geometry: node?<PropertySummary label={'Global · '+unit}>{[node.x,node.y].map(v=>Number((v*factor).toPrecision(8))).join(', ')}</PropertySummary>:element?<><EndpointRows unit={unit} onSelect={onSelectNode} points={coordinates(element.nodes).map(n=>({id:n.id,coordinates:[n.x*factor,n.y*factor]}))}/>{frame&&<PropertySummary label="Length">{Number((length*factor).toPrecision(8))} {unit}</PropertySummary>}{area&&<PropertySummary label="Behavior">{area.behavior}</PropertySummary>}</>:null,
      Constraints: node?<PropertySummary label="Global restraints">{Object.entries(node.restraints).filter(([,on])=>on).map(([dof])=>dof.toUpperCase()).join(', ')||'Free'}</PropertySummary>:frame?<>{(['I','J'] as const).map(end=><PropertySummary key={end} label={end+' end'}>{(end==='I'?frame.releasesI:frame.releasesJ)?.join(', ')||'No releases'}</PropertySummary>)}</>:null,
      Material: materialValues,
      Section: sectionValues,
      Loads: <DirectLoadsSummary focusedLoad={focusedLoad} loads={loads} patterns={definitions.patterns} dimension={2} onAssign={onAssignLoads}/>

    }} title={node?`Node N${id}`:frame?`Frame F${id}`:`Area A${id}`}
    geometry={node?<>{(['x','y'] as const).map(axis=><PropertyNumber key={axis} label={`${axis.toUpperCase()} (${unit})`} value={node[axis]*factor} onChange={value=>update(m=>{m.nodes.find(n=>n.id===id)![axis]=value/factor;})}/>)}</>:null}
    constraints={node?<fieldset className="space-y-2"><legend className="text-xs">Restrained DOFs</legend><div className="grid grid-cols-3 gap-2">{(['ux','uy','rz'] as const).map(dof=><label key={dof} className="flex items-center gap-1 text-xs"><input aria-label={`Restrained DOFs ${dof.toUpperCase()}`} type="checkbox" checked={node.restraints[dof]} onChange={e=>update(m=>{m.nodes.find(n=>n.id===id)!.restraints[dof]=e.target.checked;})}/>{dof.toUpperCase()}</label>)}</div><div className="flex flex-wrap gap-1">{['Fixed','Pinned','Roller Y','Roller X','Free'].map(preset=><button key={preset} className="rounded border px-2 py-1 text-xs" onClick={()=>update(m=>{m.nodes.find(n=>n.id===id)!.restraints={ux:['Fixed','Pinned','Roller X'].includes(preset),uy:['Fixed','Pinned','Roller Y'].includes(preset),rz:preset==='Fixed'};})}>{preset}</button>)}</div></fieldset>:frame?<fieldset className="space-y-2"><legend>Local end releases</legend>{(['I','J'] as const).map(end=><label key={end} className="flex items-center gap-2"><input type="checkbox" aria-label={`End ${end} local RZ release`} checked={(end==='I'?frame.releasesI:frame.releasesJ)?.includes('RZ')??false} onChange={e=>update(m=>{m.frames.find(f=>f.id===id)![end==='I'?'releasesI':'releasesJ']=e.target.checked?['RZ']:[];})}/>End {end} · RZ</label>)}</fieldset>:null}
    material={element?<><PropertyField label="Choose material type">
      <select aria-label="Assigned material" className={propertyInputStyle} value={materialId} onChange={event=>{
        const material=library.materials.find(item=>item.id===event.target.value);
        if(material)update(next=>assignMaterial((type==='frame'?next.frames:next.areas).find(item=>item.id===id)!,material));
      }}>
        <option value="" disabled>Choose material…</option>
        {missingMaterial&&<option value={materialId} disabled>{element.materialSource!.name} (saved values)</option>}
        {library.materials.map(material=><option key={material.id} value={material.id}>{material.name}</option>)}
      </select>
    </PropertyField>{materialValues}{!element.materialSource&&<button className="text-xs text-accent" onClick={()=>setCreateDefinition('material')}>Create material definition from saved values</button>}</>:null}
    section={element?<><PropertyField label="Choose section type">
      <select aria-label="Assigned section" className={propertyInputStyle} value={sectionId} onChange={event=>update(next=>{
        if(frame){
          const section=library.sections.find(item=>item.id===event.target.value);
          const material=library.materials.find(item=>item.id===section?.materialId);
          if(section&&material)assignFrameSection(next.frames.find(item=>item.id===id)!,section,material);
        }else{
          const section=definitions.areaSections.find(item=>String(item.id)===event.target.value);
          if(section)assignAreaSection(next.areas.find(item=>item.id===id)!,section);
        }
      })}>
        <option value="" disabled>Choose section…</option>
        {missingSection&&<option value={sectionId} disabled>{element.sectionSource!.name} (saved values)</option>}
        {sectionOptions.map(section=><option key={section.id} value={section.id}>{section.name}</option>)}
      </select>
    </PropertyField>{sectionValues}{!element.sectionSource&&<button className="text-xs text-accent" onClick={()=>setCreateDefinition('section')}>Create section definition from saved values</button>}</>:null}
    loads={<>{!loads.length&&<p className="text-xs text-muted-foreground">None assigned.</p>}{loads.map(load=><div key={load.id} className="space-y-2 rounded border p-2">
      <p className="text-xs font-medium">{definitions.patterns.find(p=>p.id===load.patternId)?.name} · L{load.id}</p>
      {load.values.slice(0,type==='node'?3:2).map((value,index)=><PropertyNumber key={index} label={type==='node'?['FX (kN)','FY (kN)','MZ (kN·m)'][index]:`${['qX','qY','qZ'][index]} (${type==='frame'?'kN/m':'kN/m³'})`} value={value} onChange={value=>update(m=>{m.loads!.find(l=>l.id===load.id)!.values[index]=value;})}/>)}
      <button className="text-xs text-accent" onClick={()=>update(m=>{m.loads=m.loads?.filter(l=>l.id!==load.id);})}>Remove load</button>
    </div>)}</>}
    actions={<Button size="sm" className="w-full" onClick={apply}>Apply Properties</Button>}
    footer={<Button size="sm" className="w-full" variant="destructive" onClick={()=>navigate(onDelete)}>Delete selected</Button>} message={message}/>
    {createDefinition==='material'&&element&&<MaterialManagerDialog open onOpenChange={open=>{if(!open)setCreateDefinition(null);}} initialSnapshot={{name:(frame?'F':'A')+id+' material',youngsModulus:element.E/1000,poissonRatio:area?.nu,density:element.massDensity}}/>}
    {createDefinition==='section'&&frame&&<SectionManagerDialog open onOpenChange={open=>{if(!open)setCreateDefinition(null);}} initialSnapshot={{name:'F'+id+' section',area:frame.A*1e6,Ix:frame.I*1e12}}/>}
    {createDefinition==='section'&&area&&<TwoDefinitionDialog category="areaSections" model={model} onCommit={onCommit} onClose={()=>setCreateDefinition(null)} initialSection={{name:'A'+id+' section',E:area.E,nu:area.nu,thickness:area.thickness,behavior:area.behavior,massDensity:area.massDensity}}/>}
  </>;
}
