import { useEffect, useState } from 'react';
import { useAppSelector } from '@/app/store/hooks';
import { Button } from '@/components/ui/button';
import { EntityProperties, PropertyField, PropertyNumber, propertyInputStyle } from '@/features/fea/shared/EntityProperties';
import { defaultDefinitions2D } from './definitions';
import { parseModel2D, type Model2D, type Selection2D } from './model';

export function TwoObjectInspector({model,selection,onCommit,onDelete}: {
  model:Model2D;selection:Selection2D[];onCommit:(model:Model2D)=>void;onDelete:()=>void;
}) {
  const library=useAppSelector(s=>s.properties);
  const unit=useAppSelector(s=>s.ui.feaCoordinateUnit),factor=unit==='m'?1:unit==='cm'?100:1000;
  const [draft,setDraft]=useState(()=>structuredClone(model));
  const [message,setMessage]=useState('');
  useEffect(()=>{setDraft(structuredClone(model));setMessage('');},[model,selection]);
  if(selection.length!==1)return <div className="space-y-3 text-xs text-muted-foreground">{selection.length?`${selection.length} objects selected. Use Assign for batch assignments.`:'Select an object to inspect its properties.'}{!!selection.length&&<Button size="sm" variant="outline" onClick={onDelete}>Delete selected</Button>}</div>;
  const {type,id}=selection[0];
  const node=type==='node'?draft.nodes.find(n=>n.id===id):undefined;
  const frame=type==='frame'?draft.frames.find(f=>f.id===id):undefined;
  const area=type==='area'?draft.areas.find(a=>a.id===id):undefined;
  const element=frame??area;
  const update=(action:(next:Model2D)=>void)=>{const next=structuredClone(draft);action(next);setDraft(next);setMessage('');};
  const definitions=draft.definitions??defaultDefinitions2D();
  const loads=(draft.loads??[]).filter(l=>l.target===`${type}:${id}`);
  const coordinates=(ids:number[])=>ids.map(id=>draft.nodes.find(n=>n.id===id)!);
  const pointRows=(ids:number[])=>coordinates(ids).map(n=><p key={n.id} className="text-xs">N{n.id}: ({n.x*factor}, {n.y*factor}) {unit}</p>);
  const length=frame?Math.hypot(...(['x','y'] as const).map(axis=>coordinates(frame.nodes)[1][axis]-coordinates(frame.nodes)[0][axis])):0;
  function apply(){try{
    parseModel2D(JSON.stringify(draft));
    if(node&&draft.nodes.some(n=>n.id!==id&&Math.hypot(n.x-node.x,n.y-node.y)<1e-8))throw new Error('Another node already occupies this position.');
    onCommit(draft);setMessage('Properties updated.');
  }catch(error){setMessage((error as Error).message);}}
  return <EntityProperties title={node?`Node N${id}`:frame?`Frame F${id}`:`Area A${id}`}
    geometry={node?<>{(['x','y'] as const).map(axis=><PropertyNumber key={axis} label={`${axis.toUpperCase()} (${unit})`} value={node[axis]*factor} onChange={value=>update(m=>{m.nodes.find(n=>n.id===id)![axis]=value/factor;})}/>)}</>:element?<>
      <p className="text-xs">Connectivity: {element.nodes.map(id=>`N${id}`).join(' → ')}</p>{pointRows(element.nodes)}
      {frame&&<p className="text-xs">Length: {Number((length*factor).toPrecision(8))} {unit}</p>}
      {area&&<PropertyField label="Behavior"><select aria-label="Area behavior" className={propertyInputStyle} value={area.behavior} onChange={e=>update(m=>{m.areas.find(a=>a.id===id)!.behavior=e.target.value as typeof area.behavior;})}><option value="plane-stress">Plane stress</option><option value="plane-strain">Plane strain</option></select></PropertyField>}
      {area&&<p className="text-xs">{area.nodes.length===3?'CST triangle':'Q4 quadrilateral'} · physical UX/UY only. Area loads are global XY body force in kN/m³, integrated through thickness; they are not face pressure.</p>}
    </>:null}
    constraints={node?<fieldset className="space-y-2"><legend className="text-xs">Restrained DOFs</legend><div className="grid grid-cols-3 gap-2">{(['ux','uy','rz'] as const).map(dof=><label key={dof} className="flex items-center gap-1 text-xs"><input aria-label={`Restrained DOFs ${dof.toUpperCase()}`} type="checkbox" checked={node.restraints[dof]} onChange={e=>update(m=>{m.nodes.find(n=>n.id===id)!.restraints[dof]=e.target.checked;})}/>{dof.toUpperCase()}</label>)}</div><div className="flex flex-wrap gap-1">{['Fixed','Pinned','Roller Y','Roller X','Free'].map(preset=><button key={preset} className="rounded border px-2 py-1 text-xs" onClick={()=>update(m=>{m.nodes.find(n=>n.id===id)!.restraints={ux:['Fixed','Pinned','Roller X'].includes(preset),uy:['Fixed','Pinned','Roller Y'].includes(preset),rz:preset==='Fixed'};})}>{preset}</button>)}</div></fieldset>:element?<div className="space-y-2 text-xs">{coordinates(element.nodes).map(n=><p key={n.id}>N{n.id}: {Object.entries(n.restraints).filter(([,on])=>on).map(([dof])=>dof.toUpperCase()).join(', ')||'Free'}</p>)}{frame&&<fieldset className="space-y-2"><legend>Local end releases</legend>{(['I','J'] as const).map(end=><label key={end} className="flex items-center gap-2"><input type="checkbox" aria-label={`End ${end} local RZ release`} checked={(end==='I'?frame.releasesI:frame.releasesJ)?.includes('RZ')??false} onChange={e=>update(m=>{m.frames.find(f=>f.id===id)![end==='I'?'releasesI':'releasesJ']=e.target.checked?['RZ']:[];})}/>End {end} · RZ</label>)}</fieldset>}</div>:null}
    material={element?<>
      <PropertyField label="Material library"><select aria-label="Copy material properties" className={propertyInputStyle} value="" onChange={e=>{const material=library.materials.find(m=>m.id===e.target.value);if(material)update(m=>{const target=type==='frame'?m.frames.find(f=>f.id===id)!:m.areas.find(a=>a.id===id)!;target.E=material.youngsModulus*1000;target.massDensity=material.density;if('nu' in target)target.nu=material.poissonRatio;});}}><option value="">Use material properties…</option>{library.materials.map(m=><option key={m.id} value={m.id}>{m.name}</option>)}</select></PropertyField>
      <PropertyNumber label="E (kN/m²)" value={element.E} onChange={value=>update(m=>{(type==='frame'?m.frames.find(f=>f.id===id)!:m.areas.find(a=>a.id===id)!).E=value;})}/>
      <PropertyField label="Mass density (kg/m³)"><input type="number" step="any" min="0" aria-label="Mass density (kg/m³)" className={propertyInputStyle} value={element.massDensity??''} placeholder="Required for self-weight" onChange={e=>update(m=>{const target=type==='frame'?m.frames.find(f=>f.id===id)!:m.areas.find(a=>a.id===id)!;if(e.target.value==='')delete target.massDensity;else target.massDensity=Number(e.target.value);})}/></PropertyField>
      {area&&<PropertyNumber label="Poisson ratio" value={area.nu} onChange={value=>update(m=>{m.areas.find(a=>a.id===id)!.nu=value;})}/>}
    </>:null}
    section={frame?<>
      <PropertyField label="Section library"><select aria-label="Copy frame section properties" className={propertyInputStyle} value="" onChange={e=>{const section=library.sections.find(s=>s.id===e.target.value);if(section)update(m=>{const target=m.frames.find(f=>f.id===id)!;target.A=section.area/1e6;target.I=section.Ix/1e12;const material=library.materials.find(mat=>mat.id===section.materialId);if(material){target.E=material.youngsModulus*1000;target.massDensity=material.density;}});}}><option value="">Use section properties…</option>{library.sections.map(s=><option key={s.id} value={s.id}>{s.name}</option>)}</select></PropertyField>
      <PropertyNumber label="Area A (m²)" value={frame.A} onChange={value=>update(m=>{m.frames.find(f=>f.id===id)!.A=value;})}/>
      <PropertyNumber label="Inertia Iz (m⁴)" value={frame.I} onChange={value=>update(m=>{m.frames.find(f=>f.id===id)!.I=value;})}/>
    </>:area?<>
      <PropertyField label="Area section library"><select aria-label="Copy area section properties" className={propertyInputStyle} value="" onChange={e=>{const section=definitions.areaSections.find(s=>String(s.id)===e.target.value);if(section)update(m=>{const target=m.areas.find(a=>a.id===id)!;Object.assign(target,{E:section.E,nu:section.nu,thickness:section.thickness,behavior:section.behavior});});}}><option value="">Use section properties…</option>{definitions.areaSections.map(s=><option key={s.id} value={s.id}>{s.name}</option>)}</select></PropertyField>
      <PropertyNumber label={`Thickness (${unit})`} value={area.thickness*factor} onChange={value=>update(m=>{m.areas.find(a=>a.id===id)!.thickness=value/factor;})}/>
    </>:null}
    loads={<>{!loads.length&&<p className="text-xs text-muted-foreground">None assigned.</p>}{loads.map(load=><div key={load.id} className="space-y-2 rounded border p-2">
      <p className="text-xs font-medium">{definitions.patterns.find(p=>p.id===load.patternId)?.name} · L{load.id}</p>
      {load.values.slice(0,type==='node'?3:2).map((value,index)=><PropertyNumber key={index} label={type==='node'?['FX (kN)','FY (kN)','MZ (kN·m)'][index]:`${['qX','qY','qZ'][index]} (${type==='frame'?'kN/m':'kN/m³'})`} value={value} onChange={value=>update(m=>{m.loads!.find(l=>l.id===load.id)!.values[index]=value;})}/>)}
      <button className="text-xs text-accent" onClick={()=>update(m=>{m.loads=m.loads?.filter(l=>l.id!==load.id);})}>Remove load</button>
    </div>)}</>}
    actions={<div className="space-y-2"><Button size="sm" className="w-full" onClick={apply}>Apply Properties</Button><Button size="sm" className="w-full" variant="outline" onClick={onDelete}>Delete selected</Button></div>} message={message}/>;
}
