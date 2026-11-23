import { DirectLoadsSummary } from '@/features/fea/shared/DirectLoadsSummary';
import { SelectionSummary } from '@/features/fea/shared/SelectionSummary';
import { sameSectionGeometry } from '@/features/fea/shared/sectionCompatibility';
import { useEffect, useState } from 'react';
import { useAppSelector } from '@/app/store/hooks';
import { Button } from '@/components/ui/button';
import { DofPicker } from './PreprocessorPanel';
import { EndpointRows, PropertySummary, EntityProperties, PropertyField as Field, PropertyNumber, propertyInputStyle } from '@/features/fea/shared/EntityProperties';
import { shellGeometry, normalizeModel, type Model } from './model';
import { SurfaceLoadOptions } from './SurfaceLoadOptions';
import { SurfaceGeometryInfo } from './SurfaceGeometryInfo';
import { RigidEndFields,StiffnessFields } from './ConnectedElementFields';
import type { FrameStiffnessModifiers,SurfaceStiffnessModifiers } from '@/lib/backend/contracts';

const inputStyle = propertyInputStyle;
export function ObjectInspector({ model, selection, onCommit, onSelectNode, onAssignSection, onAssignLoads }: { model: Model; selection: string[]; onCommit: (model: Model)=>void; onSelectNode?:(id:number)=>void;onAssignSection?:()=>void;onAssignLoads?:()=>void }) {
  const {sections,materials} = useAppSelector(s=>s.properties);
  const unit=useAppSelector(s=>s.ui.feaCoordinateUnit),factor=unit==='m'?1:unit==='cm'?100:1000;
  const [draft,setDraft] = useState(()=>structuredClone(model));
  const [message,setMessage] = useState('');
  useEffect(()=>{setDraft(structuredClone(model));setMessage('');},[model,selection]);
  if(selection.length!==1)return selection.length?<SelectionSummary items={selection.map(key=>{const [kind,raw]=key.split(':');const target=kind==='frame'?model.frames.find(v=>v.id===Number(raw)):model.shells.find(v=>v.id===Number(raw));const section=(kind==='frame'?sections:model.shellSections).find(v=>String(v.id)===target?.sectionId);return {kind,section:section?.name,material:materials.find(v=>v.id===section?.materialId)?.name};})} onSection={onAssignSection} onLoads={onAssignLoads}/>:<p className="text-xs text-muted-foreground">Select an object to inspect.</p>;
  const [kind,raw] = selection[0].split(':'); const id = Number(raw);
  const node = kind==='node'?draft.nodes.find(n=>n.id===id):undefined;
  const frame = kind==='frame'?draft.frames.find(f=>f.id===id):undefined;
  const shell = kind==='shell'?draft.shells.find(s=>s.id===id):undefined;
  const constraint = kind==='constraint'?draft.constraints.find(c=>c.id===id):undefined;
  const load = kind==='load'?draft.loads.find(l=>l.id===id):undefined;
  const group = kind==='group'?draft.groups.find(g=>g.id===id):undefined;
  const pattern = kind==='pattern'?draft.patterns.find(p=>p.id===id):undefined;
  const support = kind==='restraint'?draft.nodes.find(n=>n.id===id):undefined;
  const update = (action: (next: Model)=>void) => { const next = structuredClone(draft); action(next); setDraft(next); setMessage(''); };
  function apply() {
    try {
      const next = structuredClone(model);
      if (node) {
        if (![node.x,node.y,node.z].every(Number.isFinite)) throw new Error('Coordinates must be finite numbers.');
        if (model.nodes.some(n=>n.id!==id&&Math.hypot(n.x-node.x,n.y-node.y,n.z-node.z)<1e-7)) throw new Error('Another node already occupies this position.');
        next.nodes = next.nodes.map(n=>n.id===id?node:n);
        next.shells.filter(s=>s.nodes.includes(id)).forEach(s=>shellGeometry(s.nodes.map(id=>next.nodes.find(n=>n.id===id)!)));
        next.constraints.filter(c=>c.type==='Diaphragm'&&c.nodes.includes(id)).forEach(c=> { if(c.nodes.some(n=>Math.abs(next.nodes.find(p=>p.id===n)!.z-node.z)>1e-6)) throw new Error('Moving this node would invalidate its XY diaphragm.'); });
      }
      if (frame) { if (!Number.isFinite(frame.rotation)) throw new Error('Enter a valid local-axis rotation.');
        if (frame.formulation === 'timoshenko' && !sections.find(s=>s.id===frame.sectionId)?.shear) throw new Error('Timoshenko requires sourced effective Ay/Az in the assigned section.');
        next.frames = next.frames.map(f=>f.id===id?frame:f); }
      if (shell) {
        next.shells=next.shells.map(s=>s.id===id?shell:s);

      }
      if (support) next.nodes=next.nodes.map(n=>n.id===id?{...n,restraints:support.restraints}:n);
      if (constraint) next.constraints=next.constraints.map(c=>c.id===id?constraint:c);
      if (load) { if (!load.values.every(Number.isFinite)) throw new Error('Enter finite load values.'); next.loads=next.loads.map(l=>l.id===id?load:l); }
      if(node||frame||shell)next.loads=structuredClone(draft.loads);
      onCommit(normalizeModel(next)); setMessage('Properties updated.');return true;
    } catch(error) {setMessage((error as Error).message);return false;}
  }
  const title = node?`Node N${id}`:frame?`Frame F${id}`:shell?`Shell S${id}`:constraint?constraint.name:support?`Restraint at N${id}`:load?`Load A${id}`:group?group.name:pattern?pattern.name:'Object';
  const assignedSection=frame?sections.find(s=>s.id===frame.sectionId):shell?draft.shellSections.find(s=>String(s.id)===shell.sectionId):undefined;
  const material=materials.find(m=>m.id===assignedSection?.materialId);
  const ids=frame?.nodes??shell?.nodes??[];
  const points=ids.map(id=>draft.nodes.find(n=>n.id===id)!);
  const memberLength=frame?Math.hypot(points[1].x-points[0].x,points[1].y-points[0].y,points[1].z-points[0].z):0;
  const assignedLoads=draft.loads.filter(l=>l.target===`${kind}:${id}`);
  const loadEditor=(entry:Model['loads'][number])=><div key={entry.id} className="space-y-2 rounded border p-2">
    <p className="text-xs font-medium">{draft.patterns.find(p=>p.id===entry.patternId)?.name} · A{entry.id}</p>
    {entry.target.startsWith('shell:')&&<SurfaceLoadOptions kind={entry.kind} coordinateSystem={entry.coordinateSystem} onChange={(kind,coordinateSystem)=>update(next=>{const target=next.loads.find(l=>l.id===entry.id)!;if((target.kind??'surface_traction')!==kind)target.values=[0,0,0,0,0,0];Object.assign(target,{kind,coordinateSystem});})}/>}
    {entry.values.slice(0,entry.kind==='normal_pressure'?1:entry.target.startsWith('node:')?6:3).map((value,i)=><PropertyNumber key={i} label={entry.kind==='normal_pressure'?'Pressure (kN/m²)':entry.target.startsWith('node:')?['FX (kN)','FY (kN)','FZ (kN)','MX (kN·m)','MY (kN·m)','MZ (kN·m)'][i]:`${(entry.coordinateSystem==='local'?['qx','qy','qz']:['qX','qY','qZ'])[i]} (${entry.target.startsWith('frame:')?'kN/m':'kN/m²'})`} value={value} onChange={value=>update(next=>{next.loads.find(l=>l.id===entry.id)!.values[i]=value;})}/>)}
    {!load&&<button className="text-xs text-accent" onClick={()=>update(next=>{next.loads=next.loads.filter(l=>l.id!==entry.id);})}>Remove load</button>}
  </div>;
  const sectionChoices=frame?sections:draft.shellSections;
  const matchingSections=assignedSection?sectionChoices.filter(s=>sameSectionGeometry(s,assignedSection)):[];
  return <EntityProperties hasChanges={JSON.stringify(model)!==JSON.stringify(draft)} onApply={apply} key={selection[0]} onCancel={()=>{setDraft(structuredClone(model));setMessage('');}} constraintsLabel={frame?'End releases · local axes':'Node restraints / constraints'}
    summaries={{
      Geometry: node?<PropertySummary label={'Global · '+unit}>{[node.x,node.y,node.z].map(v=>Number((v*factor).toPrecision(8))).join(', ')}</PropertySummary>:frame||shell?<><EndpointRows unit={unit} onSelect={onSelectNode} points={points.map(n=>({id:n.id,coordinates:[n.x*factor,n.y*factor,n.z*factor]}))}/>{frame&&<PropertySummary label="Length">{Number((memberLength*factor).toPrecision(8))} {unit}</PropertySummary>}<details><summary className="cursor-pointer text-xs">More object settings{((frame??shell)?.stiffnessModifiers||frame?.endGeometry||frame?.rotation)?' · Modified':''}</summary>{shell&&<SurfaceGeometryInfo points={points}/>}<p className="text-xs">{frame&&'Local rotation '+frame.rotation+'° · '+(frame.formulation??'euler_bernoulli')}</p></details></>:group?<p className="text-xs">{group.objects.length} members · {group.objects.join(', ')}</p>:pattern?<p className="text-xs">{pattern.type} · Self-weight {pattern.selfWeight}</p>:null,
      Constraints: frame?<>{(['I','J'] as const).map(end=><PropertySummary key={end} label={end+' end'}>{(end==='I'?frame.releasesI:frame.releasesJ).join(', ')||'No releases'}</PropertySummary>)}</>:node||support?<><PropertySummary label="Global restraints">{(node??support)!.restraints.join(', ')||'Free'}</PropertySummary>{draft.constraints.filter(c=>c.nodes.includes(id)).map(c=><p key={c.id} className="text-xs">{c.name} · {c.type} · {c.dofs.join(', ')}</p>)}</>:constraint?<p className="text-xs">{constraint.type} · {constraint.dofs.join(', ')} · {constraint.nodes.length} nodes</p>:null,
      Material: frame||shell?<><PropertySummary label="Material">{material?.name??'Unassigned'} · follows section</PropertySummary>{material&&<details><summary className="cursor-pointer text-xs">Effective material values</summary><p className="text-xs">E {material.youngsModulus*1000} kN/m² · ν {material.poissonRatio} · ρ {material.density} kg/m³</p></details>}</>:null,
      Section: frame||shell?<><PropertySummary label="Section">{assignedSection?.name??'Unassigned'}</PropertySummary>{assignedSection&&'thickness' in assignedSection&&<PropertySummary label="Thickness / behavior">{assignedSection.thickness*factor} {unit} · {assignedSection.behavior}</PropertySummary>}</>:null,
      Loads: node||frame||shell||load?<DirectLoadsSummary loads={load?[load]:assignedLoads} patterns={model.patterns} dimension={3} onAssign={load?undefined:onAssignLoads}/>:null

    }} title={title}
    geometry={node?<>{(['x','y','z'] as const).map(axis=><PropertyNumber key={axis} label={`${axis.toUpperCase()} (${unit})`} value={node[axis]*factor} onChange={value=>update(next=>{next.nodes.find(n=>n.id===id)![axis]=value/factor;})}/>)}</>:frame||shell?<>
      <EndpointRows unit={unit} points={points.map(n=>({id:n.id,coordinates:[n.x*factor,n.y*factor,n.z*factor]}))}/>
      {shell&&<SurfaceGeometryInfo points={points}/>}
      {(frame||shell)&&<StiffnessFields kind={frame?'frame':'surface'} value={(frame??shell)!.stiffnessModifiers} onChange={value=>update(next=>{if(frame){const target=next.frames.find(f=>f.id===id)!;if(value)target.stiffnessModifiers=value as FrameStiffnessModifiers;else delete target.stiffnessModifiers;}else{const target=next.shells.find(s=>s.id===id)!;if(value)target.stiffnessModifiers=value as SurfaceStiffnessModifiers;else delete target.stiffnessModifiers;}})}/>}
      {frame&&<RigidEndFields value={frame.endGeometry} onChange={value=>update(next=>{const target=next.frames.find(f=>f.id===id)!;if(value)target.endGeometry=value;else delete target.endGeometry;})}/>}
      {frame&&<><p className="text-xs">Length: {Number((memberLength*factor).toPrecision(8))} {unit}</p><PropertyNumber label="Local-axis rotation (degrees)" value={frame.rotation} onChange={value=>update(next=>{next.frames.find(f=>f.id===id)!.rotation=value;})}/></>}
    </>:group?<p className="text-xs">Members: {group.objects.join(', ')||'None'}. Edit membership through Define → Groups.</p>:pattern?<p className="text-xs">{pattern.type} · Self-weight multiplier: {pattern.selfWeight}. Edit through Define → Load Patterns.</p>:null}
    constraints={node||support?<><DofPicker label="Restrained DOFs" value={(node??support)!.restraints} onChange={value=>update(next=>{next.nodes.find(n=>n.id===id)!.restraints=value;})}/>{draft.constraints.filter(c=>c.nodes.includes(id)).map(c=><p key={c.id} className="text-xs">{c.name} · {c.type} · {c.dofs.join(', ')}</p>)}</>:frame?<>
      <DofPicker local label="I-end releases" value={frame.releasesI} onChange={value=>update(next=>{next.frames.find(f=>f.id===id)!.releasesI=value;})}/><DofPicker local label="J-end releases" value={frame.releasesJ} onChange={value=>update(next=>{next.frames.find(f=>f.id===id)!.releasesJ=value;})}/>
    </>:constraint?<><p className="text-xs">{constraint.type} · {constraint.dofs.join(', ')}</p><p className="text-xs">Nodes: {constraint.nodes.map(id=>`N${id}`).join(', ')||'Unassigned'}</p><Button variant="outline" size="sm" onClick={()=>update(next=>{next.constraints.find(c=>c.id===id)!.nodes=[];})}>Remove Node Assignments</Button></>:null}
    material={frame||shell?<><Field label="Section / material combination"><select aria-label="Compatible material section" className={inputStyle} value={(frame??shell)!.sectionId} onChange={e=>update(next=>{if(frame)next.frames.find(f=>f.id===id)!.sectionId=e.target.value;else next.shells.find(s=>s.id===id)!.sectionId=e.target.value;})}><option value={(frame??shell)!.sectionId}>{assignedSection?.name??'Unassigned'} · {material?.name??'Unassigned'}</option>{matchingSections.filter(s=>String(s.id)!==(frame??shell)!.sectionId).map(s=><option key={s.id} value={s.id}>{s.name} · {materials.find(m=>m.id===s.materialId)?.name??'Missing material'}</option>)}</select></Field><p className="text-xs text-muted-foreground">Choose an existing compatible section. To use another material, copy the section in the material and section library, choose its material, then assign the new section here.</p></>:null}
    section={frame?<><Field label="Frame section"><select aria-label="Assigned frame section" className={inputStyle} value={frame.sectionId} onChange={e=>update(next=>{next.frames.find(f=>f.id===id)!.sectionId=e.target.value;})}><option value="">Unassigned</option>{sections.map(s=><option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
      <Field label="Beam theory"><select aria-label="Beam theory" className={inputStyle} value={frame.formulation ?? 'euler_bernoulli'} onChange={e=>update(next=>{next.frames.find(f=>f.id===id)!.formulation=e.target.value as 'euler_bernoulli'|'timoshenko';})}><option value="euler_bernoulli">Euler–Bernoulli</option><option value="timoshenko">Timoshenko</option></select></Field>
      {assignedSection&&'area' in assignedSection&&<div className="space-y-1 text-xs">
        <p>Local Iy = library Ix; local Iz = library Iy. Rotation is about the member local x axis.</p>
        <p>{assignedSection.torsion ? `J: ${assignedSection.torsion.J*1e-12} m⁴ · ${assignedSection.torsion.source}` : ['Circular','Circular Tube'].includes(assignedSection.type) ? 'J: from circular geometry' : 'J missing: edit this section in the material and section library.'}</p>
        {assignedSection.shear ? <p>Ay: {assignedSection.shear.Ay*1e-6} m² · Az: {assignedSection.shear.Az*1e-6} m² · {assignedSection.shear.source} · includes shear correction</p> : <p>Effective Ay/Az: not supplied (required for Timoshenko).</p>}
      </div>}
      {assignedSection&&'area' in assignedSection&&<div className="space-y-2 text-xs"><p>Area A: {assignedSection.area/1e6} m²</p><p>Inertia Ix: {assignedSection.Ix/1e12} m⁴</p><p>Inertia Iy: {assignedSection.Iy/1e12} m⁴</p></div>}
    </>:shell?<><Field label="Shell section"><select aria-label="Assigned shell section" className={inputStyle} value={shell.sectionId} onChange={e=>update(next=>{next.shells.find(s=>s.id===id)!.sectionId=e.target.value;})}><option value="">Unassigned</option>{draft.shellSections.map(s=><option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
      {assignedSection&&'thickness' in assignedSection&&<p className="text-xs">{assignedSection.thickness*factor} {unit} · {assignedSection.behavior} · {material?.name}</p>}
    </>:null}
    loads={node||frame||shell?<> {assignedLoads.length?assignedLoads.map(loadEditor):<p className="text-xs text-muted-foreground">None assigned.</p>}</>:load?loadEditor(load):null}
    actions={(node||frame||shell||support||constraint||load)&&<Button size="sm" className="w-full" onClick={apply}>Apply Properties</Button>} message={message}/>;
}
