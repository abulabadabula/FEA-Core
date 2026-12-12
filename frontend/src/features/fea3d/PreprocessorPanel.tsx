import type { ModalDefinitionKind } from '@/features/fea/shared/ModalDefinitionDialog';
import { normalizeModel } from './model';
import { useEffect, useState } from 'react';
import { useModelReadOnly } from '@/features/fea/shared/ModelEditScope';
import { PropertyField as Field } from '@/features/fea/shared/EntityProperties';
import { useAppSelector } from '@/app/store/hooks';
import { Button } from '@/components/ui/button';
import { MaterialManagerDialog } from '@/components/editor/MaterialManagerDialog';
import { SectionManagerDialog } from '@/components/editor/SectionManagerDialog';
import { DOFS, hasObject, nextId, shellGeometry, type Model, type Dof, type ObjectKey, type ShellSection, type Constraint3D, type LoadPattern } from './model';
import { SUPPORT_PRESETS } from './supportSymbols';
import { assignmentSelection, type Assignment } from './assignmentSelection';
import { Dialog, DialogContent, DialogTitle, DialogDescription } from '@/components/ui/dialog';
import { AnalysisDefinitionDialog, type AnalysisCategory } from './AnalysisDefinitionDialog';
import { SurfaceLoadOptions } from './SurfaceLoadOptions';
import { SurfaceCatalogSelect } from '@/components/editor/SurfaceCatalogSelect';
import { catalogReference, type CatalogReference } from '@/core/catalog/catalogTypes';
import { surfaceCatalogFamily } from '@/core/catalog/sectionCatalog';

const inputStyle = 'w-full min-w-0 rounded border bg-background px-2 py-1.5 text-xs';
export { PropertyField as Field } from '@/features/fea/shared/EntityProperties';
export function DofPicker({ label, value, onChange, local = false }: { label: string; value: Dof[]; onChange: (value: Dof[]) => void; local?: boolean }) {
  return <fieldset className="space-y-2"><legend className="text-xs font-medium">{label}</legend><div className="grid grid-cols-3 gap-2">{DOFS.map((dof, i) => { const text = local ? ['U1', 'U2', 'U3', 'R1', 'R2', 'R3'][i] : dof; return <label key={dof} className="flex items-center gap-1 text-xs"><input aria-label={`${label} ${text}`} type="checkbox" checked={value.includes(dof)} onChange={e=>onChange(e.target.checked?[...value,dof]:value.filter(d=>d!==dof))}/>{text}</label>; })}</div></fieldset>;
}
export type Workflow = 'Draw' | 'Define' | 'Assign';
export type DrawTool = 'select' | 'node' | 'frame' | 'shell';
export function PreprocessorPanel({ model, selection, workflow, tool, onTool, onCommit, onSelect, command, drawEvent, consumeDrawEvent, onAreaCreated, onModalDefinition }: {
  onModalDefinition?: (kind:ModalDefinitionKind)=>void;
  onAreaCreated?: () => void;
  consumeDrawEvent?: (serial:number)=>boolean;
  command?: { id: string; serial: number }; drawEvent?: { kind: 'finish' | 'cancel'; serial: number };
  model: Model; selection: string[]; workflow: Workflow; tool: DrawTool; onTool: (tool: DrawTool)=>void; onCommit: (model: Model)=>void; onSelect: (keys: string[],multi?:boolean)=>void;
}) {
  const unit=useAppSelector(s=>s.ui.feaCoordinateUnit),unitFactor=unit==='m'?1:unit==='cm'?100:1000;
  const materials = useAppSelector(s=>s.properties.materials);
  const sections = useAppSelector(s=>s.properties.sections);
  const [message,setMessage] = useState('');
  const [xyz,setXyz] = useState(['0','0','0']);
  const [sequence,setSequence] = useState('');
  const [sectionId,setSectionId] = useState('');
  const [shellId,setShellId] = useState('');
  const [requestedAssignment,setAssignment] = useState<Assignment>('restraints');
  const [dofs,setDofs] = useState<Dof[]>(['UX','UY','UZ']);
  const [constraintDofs,setConstraintDofs] = useState<Dof[]>(['UX','UY','UZ']);
  const [releasesI,setReleasesI] = useState<Dof[]>([]);
  const [releasesJ,setReleasesJ] = useState<Dof[]>([]);
  const [constraintId,setConstraintId] = useState('');
  const [patternId,setPatternId] = useState('1');
  const [load,setLoad] = useState(['0','0','0','0','0','0']);
  const [surfaceKind,setSurfaceKind] = useState<'surface_traction'|'normal_pressure'>('surface_traction');
  const [surfaceAxes,setSurfaceAxes] = useState<'global'|'local'>('global');
  const [materialDialog,setMaterialDialog] = useState(false);
  const [sectionDialog,setSectionDialog] = useState(false);
  const [definition,setDefinition] = useState('shell');
  const [definitionOpen,setDefinitionOpen] = useState(false);
  const [shellCatalog, setShellCatalog] = useState<CatalogReference>();
  const shellFamily = surfaceCatalogFamily(shellCatalog);
  const shellMaterials = shellFamily ? materials.filter(material => material.type === shellFamily) : materials;
  const readOnly = useModelReadOnly();
  const [analysisCategory,setAnalysisCategory] = useState<AnalysisCategory | null>(null);
  useEffect(() => { if (readOnly) { setMaterialDialog(false); setSectionDialog(false); setDefinitionOpen(false); setAnalysisCategory(null); } }, [readOnly]);
  const [editingId,setEditingId] = useState('');
  const [name,setName] = useState('');
  const [materialId,setMaterialId] = useState(materials[0]?.id ?? '');
  const [thickness,setThickness] = useState('0.2');
  const [behavior,setBehavior] = useState<ShellSection['behavior']>('Shell-Thin');
  const [referenceNodeId,setReferenceNodeId] = useState('');
  const [constraintType,setConstraintType] = useState<Constraint3D['type']>('Equal');
  const [patternType,setPatternType] = useState<LoadPattern['type']>('Dead');
  const [weight,setWeight] = useState('1');
  const selectedObjects = selection.filter(key=>hasObject(model,key)) as ObjectKey[];
  const nodeIds = selectedObjects.filter(k=>k.startsWith('node:')).map(k=>Number(k.split(':')[1]));
  const assignSelection = assignmentSelection(model, selection);
  const assignment = assignSelection.options.find(option=>option.value===requestedAssignment)?.value ?? assignSelection.options[0]?.value;
  useEffect(()=>{ setSequence(selection.filter(k=>k.startsWith('node:')).map(k=>k.split(':')[1]).join(', ')); setMessage(''); },[selection]);
  useEffect(()=>{ setMessage(''); },[workflow,tool]);
  function run(action:()=>void) { try { action(); setMessage('Changes applied.'); } catch(error) { setMessage((error as Error).message); } }
  function create(sequenceOverride?:string) {
    if (tool === 'node') {
      const [x,y,z] = xyz.map(value=>Number(value)/unitFactor);
      if (xyz.some(v=>!v.trim()) || ![x,y,z].every(Number.isFinite)) throw new Error('Enter valid XYZ coordinates.');
      if (model.nodes.some(n=>Math.hypot(n.x-x,n.y-y,n.z-z)<1e-7)) throw new Error('A node already exists at these coordinates.');
      const id = nextId(model.nodes); onCommit({...model,nodes:[...model.nodes,{id,x,y,z,restraints:[]}]}); onSelect([]); return;
    }
    const ids = (sequenceOverride??sequence).split(/[\s,;]+/).filter(Boolean).map(value=>Number(value.replace(/^N/i,'')));
    if (new Set(ids).size!==ids.length || ids.some(id=>!model.nodes.some(n=>n.id===id))) throw new Error('Use unique existing node IDs.');
    if (tool === 'frame') {
      if (ids.length!==2) throw new Error('Select exactly two end nodes.');
      if (model.frames.some(f=>f.nodes.every(id=>ids.includes(id)))) throw new Error('A frame member already connects these nodes.');
      const [a,b] = ids.map(id=>model.nodes.find(n=>n.id===id)!);
      if (Math.hypot(a.x-b.x,a.y-b.y,a.z-b.z)<1e-7) throw new Error('A frame member must have nonzero length.');
      const id = nextId(model.frames); onCommit({...model,frames:[...model.frames,{id,nodes:ids as [number,number],sectionId,rotation:0,releasesI:[],releasesJ:[]}]}); onSelect([`node:${ids[1]}`]);
    } else if (tool === 'shell') {
      shellGeometry(ids.map(id=>model.nodes.find(n=>n.id===id)!));
      if (model.shells.some(s=>s.nodes.length===ids.length && s.nodes.every(id=>ids.includes(id)))) throw new Error('A shell already uses this boundary.');
      const id = nextId(model.shells); onCommit({...model,shells:[...model.shells,{id,nodes:ids,sectionId:shellId}]}); onSelect([`shell:${id}`]); onAreaCreated?.();
    }
  }
  function assign() {
    if (!assignment || !assignSelection.objects.length) throw new Error('Select only nodes, only frame members, or only shells.');
    if (assignment==='restraints') {
      if (!nodeIds.length) throw new Error('Select nodes to assign ground restraints.');
      onCommit({...model,nodes:model.nodes.map(n=>nodeIds.includes(n.id)?{...n,restraints:[...dofs]}:n)});
    } else if (assignment==='frame') {
      if (sectionId && !sections.some(s=>s.id===sectionId)) throw new Error('Choose a valid frame section.');
      onCommit({...model,frames:model.frames.map(f=>selectedObjects.includes(`frame:${f.id}`)?{...f,sectionId}:f)});
    } else if (assignment==='shell') {
      if (shellId && !model.shellSections.some(s=>String(s.id)===shellId)) throw new Error('Choose a valid shell section.');
      onCommit({...model,shells:model.shells.map(s=>selectedObjects.includes(`shell:${s.id}`)?{...s,sectionId:shellId}:s)});
    } else if (assignment==='releases') {
      onCommit({...model,frames:model.frames.map(f=>selectedObjects.includes(`frame:${f.id}`)?{...f,releasesI:[...releasesI],releasesJ:[...releasesJ]}:f)});
    } else if (assignment==='constraint') {
      const constraint = model.constraints.find(c=>String(c.id)===constraintId);
      if (!constraint) throw new Error('Choose a joint constraint. Define one first if none are available.');
      const ids = [...new Set([...constraint.nodes,...nodeIds])];
      if (ids.length<2) throw new Error('A joint constraint requires at least two nodes in total.');
      if (constraint.type==='Diaphragm' && ids.some(id=>Math.abs(model.nodes.find(n=>n.id===id)!.z-model.nodes.find(n=>n.id===ids[0])!.z)>1e-6)) throw new Error('An XY diaphragm requires all nodes at the same Z elevation.');
      onCommit(normalizeModel({...model,constraints:model.constraints.map(c=>c.id===constraint.id?{...c,nodes:ids}:c)}));
    } else if (assignment==='load') {
      if (new Set(selectedObjects.map(k=>k.split(':')[0])).size!==1) throw new Error('Select only nodes, only frame members, or only shells for one load assignment.');
      const pressure=assignSelection.kind==='shell'&&surfaceKind==='normal_pressure';
      const inputs = load.slice(0, pressure?1:assignSelection.kind==='node' ? 6 : 3);
      const values = inputs.map(Number);
      if (inputs.some(v=>!v.trim()) || !values.every(Number.isFinite)) throw new Error('Enter valid load values.');
      if (!model.patterns.some(p=>String(p.id)===patternId)) throw new Error('Choose a load pattern.');
      while (values.length<6) values.push(0);
      const loads = model.loads.filter(l=>!(l.patternId===Number(patternId)&&selectedObjects.includes(l.target)));
      let id = nextId(model.loads);
      selectedObjects.forEach(target=>loads.push({id:id++,patternId:Number(patternId),target,values:[...values] as [number,number,number,number,number,number],...(assignSelection.kind==='shell'?{kind:surfaceKind,coordinateSystem:surfaceAxes}:{})}));
      onCommit({...model,loads});
    }
  }
  function define() {
    if (!name.trim()) throw new Error('Enter a definition name.');
    const id = Number(editingId);
    const key = definition==='shell'?'shellSections':definition==='constraint'?'constraints':definition==='pattern'?'patterns':'groups';
    const savedId = id || nextId(model[key]);
    if (model[key].some(item=>item.name.toLowerCase()===name.trim().toLowerCase()&&item.id!==id)) throw new Error('A definition with this name already exists.');
    if (definition==='shell') {
      if (!shellMaterials.some(m=>m.id===materialId) || !Number.isFinite(Number(thickness)) || Number(thickness)<=0) throw new Error('Choose a material and a positive shell thickness.');
      const value = {id:savedId,name:name.trim(),materialId,thickness:Number(thickness),behavior,catalog:shellCatalog};
      onCommit({...model,shellSections:id?model.shellSections.map(s=>s.id===id?value:s):[...model.shellSections,value]});
    } else if (definition==='constraint') {
      const nodes = model.constraints.find(c=>c.id===id)?.nodes ?? [];
      if (constraintType==='Equal'&&!constraintDofs.length) throw new Error('Choose at least one constrained DOF.');
      if (constraintType==='Diaphragm'&&nodes.some(n=>Math.abs(model.nodes.find(p=>p.id===n)!.z-model.nodes.find(p=>p.id===nodes[0])!.z)>1e-6)) throw new Error('An XY diaphragm requires equal Z elevations.');
      if(constraintType!=='Equal'&&!referenceNodeId)throw new Error('Choose an explicit physical reference node.');
      const value: Constraint3D = {id:savedId,name:name.trim(),type:constraintType,nodes,dofs:constraintType==='Diaphragm'?['UX','UY']:[...constraintDofs],...(constraintType==='Equal'?{}:{referenceNodeId:Number(referenceNodeId)})};
      onCommit(normalizeModel({...model,constraints:id?model.constraints.map(c=>c.id===id?value:c):[...model.constraints,value]}));
    } else if (definition==='pattern') {
      if (!weight.trim()||!Number.isFinite(Number(weight))) throw new Error('Enter a valid self-weight multiplier.');
      const value = {id:savedId,name:name.trim(),type:patternType,selfWeight:Number(weight)};
      onCommit({...model,patterns:id?model.patterns.map(p=>p.id===id?value:p):[...model.patterns,value]});
    } else {
      const value = {id:savedId,name:name.trim(),objects:[...selectedObjects]};
      onCommit({...model,groups:id?model.groups.map(g=>g.id===id?value:g):[...model.groups,value]});
    }
    setEditingId(String(savedId));
  }
  function editDefinition(id:string) {
    setEditingId(id); setMessage('');
    const item = (definition==='shell'?model.shellSections:definition==='constraint'?model.constraints:definition==='pattern'?model.patterns:model.groups).find(i=>String(i.id)===id);
    setName(item?.name??'');
    setShellCatalog(item && 'thickness' in item ? item.catalog : undefined);
    if (item&&'thickness'in item) { setMaterialId(item.materialId);setThickness(String(item.thickness));setBehavior(item.behavior); }
    if (item&&'dofs'in item) { setConstraintType(item.type);setConstraintDofs(item.dofs);setReferenceNodeId(item.referenceNodeId===undefined?'':String(item.referenceNodeId)); }
    if (item&&'selfWeight'in item) {setPatternType(item.type);setWeight(String(item.selfWeight));}
  }
  useEffect(()=>{
    if(!command)return;
    const id=command.id;
    setMessage('');
    if(id==='define.materials')setMaterialDialog(true);
    if(id==='define.frames')setSectionDialog(true);
    const definitionKey:Record<string,string>={'define.areas':'shell','define.constraints':'constraint','define.patterns':'pattern','define.groups':'group','assign.groups':'group'};
    if(definitionKey[id]){setDefinition(definitionKey[id]);setEditingId('');setName('');setShellCatalog(undefined);setDefinitionOpen(true);}
    const category:Record<string,AnalysisCategory>={'define.cases':'loadCases','define.mass':'massSources','define.spectrum':'spectrum','define.history':'history'};
    if(category[id])setAnalysisCategory(category[id]);
    const assignmentKey:Record<string,Assignment>={'assign.restraints':'restraints','assign.constraints':'constraint','assign.frames':'frame','assign.areas':'shell','assign.releases':'releases','assign.jointLoads':'load','assign.frameLoads':'load','assign.areaLoads':'load'};
    if(assignmentKey[id])setAssignment(assignmentKey[id]);
  },[command]);
  useEffect(()=>{
    if(!drawEvent||consumeDrawEvent&&!consumeDrawEvent(drawEvent.serial))return;
    if(drawEvent.kind==='cancel'){onSelect([]);setSequence('');return;}
    const ids=selection.filter(k=>k.startsWith('node:')).map(k=>k.split(':')[1]);
    if(tool==='shell'&&ids.length<3){setMessage('Select at least three existing boundary nodes before pressing Enter.');return;}
    if((tool==='frame'&&ids.length===2)||(tool==='shell'&&ids.length>=3)){
      try{create(ids.join(','));setMessage('Changes applied.');}
      catch(error){if(tool==='frame')onSelect([`node:${ids[0]}`]);setMessage((error as Error).message);}
    }
  },[drawEvent]);
  const frameSelect = <Field label="Frame section"><select aria-label="Frame section" className={inputStyle} value={sectionId} onChange={e=>setSectionId(e.target.value)}><option value="">Unassigned</option>{sections.map(s=><option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>;
  const shellSelect = <Field label="Shell section"><select aria-label="Shell section" className={inputStyle} value={shellId} onChange={e=>setShellId(e.target.value)}><option value="">Unassigned</option>{model.shellSections.map(s=><option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>;
  const definitionTitles: Record<string,string> = {shell:'Shell Sections',constraint:'Joint Constraints',pattern:'Load Patterns',group:'Groups'};
  return <aside aria-label="3D modeling inputs" className="space-y-3 bg-editor-panel p-3">
    {workflow==='Draw'&&<>
      {tool==='select'?null:<>
        {tool==='node'?xyz.map((value,i)=><Field key={i} label={`${'XYZ'[i]} (${unit})`}><input aria-label={`${'XYZ'[i]} coordinate`} type="number" step="any" className={inputStyle} value={value} onChange={e=>setXyz(xyz.map((v,n)=>n===i?e.target.value:v))}/></Field>):<>
          <Field label={tool==='frame'?'End nodes (I, J)':'Boundary nodes in order'}><input aria-label="Node sequence" placeholder={tool==='frame'?'1, 2':'1, 2, 3, 4'} className={inputStyle} value={sequence} onChange={e=>setSequence(e.target.value)}/></Field>
          {tool==='frame'?frameSelect:shellSelect}
        </>}
        <Button className="w-full" onClick={()=>run(create)}>{tool==='node'?'Add Node':tool==='frame'?'Create Frame Member':'Create Shell'}</Button>
      </>}
    </>}
    {workflow==='Define'&&<>
      <div className="grid gap-2"><Button variant="outline" onClick={()=>setMaterialDialog(true)}>Materials...</Button><Button variant="outline" onClick={()=>setSectionDialog(true)}>Frame Sections...</Button></div>
      <div className="grid gap-2">{['shell','constraint','pattern','group'].map(key=><Button key={key} variant="outline" onClick={()=>{setDefinition(key);setEditingId('');setName('');setShellCatalog(undefined);setMessage('');setDefinitionOpen(true);}}>{definitionTitles[key]}...</Button>)}</div>
      <div className="grid gap-2 border-t pt-4">{([{key:'loadCases',label:'Load Cases'},{key:'massSources',label:'Mass Sources'},{key:'spectrum',label:'Response Spectrum Functions'},{key:'history',label:'Time History Functions'}] as const).map(item=><Button className="h-auto whitespace-normal py-2" key={item.key} variant="outline" onClick={()=>item.key==='massSources'&&onModalDefinition?onModalDefinition('mass'):setAnalysisCategory(item.key)}>{item.label}...</Button>)}</div>
    </>}
    <Dialog open={definitionOpen && !readOnly} onOpenChange={setDefinitionOpen}><DialogContent className="max-h-[85vh] overflow-y-auto"><DialogTitle>{definitionTitles[definition]}</DialogTitle><DialogDescription>Create or edit a named definition, then assign it to model objects.</DialogDescription>
      <Field label="Definition"><select aria-label="Definition" className={inputStyle} value={editingId} onChange={e=>editDefinition(e.target.value)}><option value="">New definition</option>{(definition==='shell'?model.shellSections:definition==='constraint'?model.constraints:definition==='pattern'?model.patterns:model.groups).map(item=><option key={item.id} value={item.id}>{item.name}</option>)}</select></Field>
      {editingId&&<div className="space-y-2 text-xs">{definition==='shell'&&<p>{model.shells.filter(shell=>shell.sectionId===editingId).length} shells in this model use this section. Saving edits updates their shared definition.</p>}<Button type="button" size="sm" variant="outline" onClick={()=>{setEditingId('');setName(name+' copy');}}>Copy as new definition</Button></div>}
      <Field label="Name"><input aria-label="Definition name" className={inputStyle} value={name} onChange={e=>setName(e.target.value)}/></Field>
      {definition==='shell'&&<>
        <SurfaceCatalogSelect key={editingId} onChoose={section => {
          setShellCatalog(catalogReference(section));
          setThickness(String(section.thicknessMm / 1000));
          if (!editingId) setName(section.name);
          if (!materials.some(material => material.id === materialId && material.type === section.family)) setMaterialId('');
        }} />
        <Field label="Material"><select aria-label="Shell material" className={inputStyle} value={materialId} onChange={e=>setMaterialId(e.target.value)}>
          <option value="">Choose a material</option>
          {shellMaterials.map(m=><option key={m.id} value={m.id}>{m.name}</option>)}
        </select></Field>
        {shellMaterials.length === 0 && <p className="text-xs text-muted-foreground">Add a {shellFamily?.toLowerCase()} material under Define → Materials.</p>}
        <Field label="Thickness (m)"><input aria-label="Shell thickness" type="number" step="any" className={inputStyle} value={thickness} onChange={e=>{setThickness(e.target.value);setShellCatalog(undefined);}}/></Field>
        <Field label="Behavior"><select aria-label="Shell behavior" className={inputStyle} value={behavior} onChange={e=>setBehavior(e.target.value as ShellSection['behavior'])}>{['Shell-Thin','Shell-Thick','Membrane','Plate-Thin'].map(type=><option key={type}>{type}</option>)}</select></Field>
      </>}
      {definition==='constraint'&&<>
        <Field label="Constraint type"><select aria-label="Constraint type" className={inputStyle} value={constraintType} onChange={e=>setConstraintType(e.target.value as Constraint3D['type'])}>{['Equal','Diaphragm','Body'].map(type=><option key={type}>{type}</option>)}</select></Field>
        {constraintType!=='Equal'&&<Field label="Physical reference node"><select aria-label="Constraint reference node" className={inputStyle} value={referenceNodeId} onChange={e=>setReferenceNodeId(e.target.value)}><option value="">Choose explicitly</option>{model.nodes.map(n=><option key={n.id} value={n.id}>N{n.id}</option>)}</select></Field>}
        {constraintType==='Diaphragm'?<p>XY diaphragm: constrain slave UX/UY from reference UX/UY/RZ. Slave rotations remain independent; reference RZ must be provided by physical elements.</p>:<DofPicker label="Constrained DOFs" value={constraintDofs} onChange={setConstraintDofs}/>}
        <p>Equal uses coincident physical DOFs. Body uses small-rotation rigid motion for the chosen physical DOFs; neither creates ground restraints.</p>
      </>}
      {definition==='pattern'&&<><Field label="Pattern type"><select aria-label="Pattern type" className={inputStyle} value={patternType} onChange={e=>setPatternType(e.target.value as LoadPattern['type'])}>{['Dead','Live','Wind','Other'].map(type=><option key={type}>{type}</option>)}</select></Field><Field label="Self-weight multiplier"><input aria-label="Self-weight multiplier" type="number" step="any" className={inputStyle} value={weight} onChange={e=>setWeight(e.target.value)}/></Field></>}
      {definition==='group'&&<p className="text-xs text-muted-foreground">Save the current object selection as group membership ({selectedObjects.length} objects). Updating replaces the membership.</p>}
      <Button className="w-full" onClick={()=>run(define)}>{editingId?'Update Definition':'Create Definition'}</Button>
      <p className="text-xs text-muted-foreground">Definitions describe properties. Use Assign to attach them to selected objects. Library section dimensions are in mm and E is in MPa.</p>
      {message&&<p role="status" className="text-xs">{message}</p>}
      <Button variant="outline" onClick={()=>setDefinitionOpen(false)}>Close</Button>
    </DialogContent></Dialog>
    {analysisCategory&&<AnalysisDefinitionDialog key={analysisCategory} category={analysisCategory} model={model} onCommit={onCommit} onClose={()=>setAnalysisCategory(null)}/>}
    {workflow==='Assign'&&<>
      <p className="text-xs">Selected: {selectedObjects.length} objects · {nodeIds.length} nodes</p>
      {!assignment&&<p role="status" className="text-xs text-muted-foreground">{selection.length?'Select only nodes, only frame members, or only shells. Tree definitions and mixed selections cannot receive assignments.':'Select nodes, frame members, or shells to see available assignments.'}</p>}
      {assignment&&<Field label="Assignment"><select aria-label="Assignment" className={inputStyle} value={assignment} onChange={e=>{setAssignment(e.target.value as Assignment);setMessage('');}}>{assignSelection.options.map(option=><option key={option.value} value={option.value}>{option.label}</option>)}</select></Field>}
      {assignment==='restraints'&&<><div className="flex flex-wrap gap-1">{SUPPORT_PRESETS.map(preset=><button key={preset.label} className="rounded border px-2 py-1 text-xs" onClick={()=>setDofs([...preset.dofs])}>{preset.label}</button>)}</div><DofPicker label="Restrained DOFs" value={dofs} onChange={setDofs}/><p className="text-xs text-muted-foreground">Restraints connect nodes to ground in global axes. Applying replaces existing restraints.</p></>}
      {assignment==='frame'&&frameSelect}{assignment==='shell'&&shellSelect}
      {assignment==='releases'&&<><DofPicker local label="I-end releases" value={releasesI} onChange={setReleasesI}/><DofPicker local label="J-end releases" value={releasesJ} onChange={setReleasesJ}/><p className="text-xs text-muted-foreground">Member local axes: 1 follows I → J. Checked DOFs are released. Applying replaces releases at both ends; clear all to restore continuity.</p></>}
      {assignment==='constraint'&&<><Field label="Joint constraint"><select aria-label="Joint constraint" className={inputStyle} value={constraintId} onChange={e=>setConstraintId(e.target.value)}><option value="">Choose constraint</option>{model.constraints.map(c=><option key={c.id} value={c.id}>{c.name} ({c.type})</option>)}</select></Field><p className="text-xs text-muted-foreground">{model.constraints.length?'Add selected nodes to this named constraint. At least two nodes are required in total, including existing members.':'Create a joint constraint in Define first.'}</p></>}
      {assignment==='load'&&<>
        <Field label="Load pattern"><select aria-label="Load pattern" className={inputStyle} value={patternId} onChange={e=>setPatternId(e.target.value)}><option value="">Choose load pattern</option>{model.patterns.map(p=><option key={p.id} value={p.id}>{p.name}</option>)}</select></Field>
        {assignSelection.kind==='shell'&&<SurfaceLoadOptions kind={surfaceKind} coordinateSystem={surfaceAxes} onChange={(kind,axes)=>{if(kind!==surfaceKind)setLoad(['0','0','0','0','0','0']);setSurfaceKind(kind);setSurfaceAxes(axes);}}/>}
        <p className="text-xs text-muted-foreground">{assignSelection.kind==='node'?'Global joint forces (kN) and moments (kN·m).':assignSelection.kind==='frame'?'Global uniform frame loads (kN/m).':'Surface traction/pressure in kN/m².'} Replaces loads for this pattern and selection.</p>
        {load.slice(0,assignSelection.kind==='shell'&&surfaceKind==='normal_pressure'?1:assignSelection.kind==='node'?6:3).map((value,i)=><Field key={i} label={assignSelection.kind==='shell'&&surfaceKind==='normal_pressure'?'Pressure (kN/m²)':assignSelection.kind==='node'?['FX (kN)','FY (kN)','FZ (kN)','MX (kN·m)','MY (kN·m)','MZ (kN·m)'][i]:`${(assignSelection.kind==='shell'&&surfaceAxes==='local'?['qx','qy','qz']:['qX','qY','qZ'])[i]} (${assignSelection.kind==='frame'?'kN/m':'kN/m²'})`}><input aria-label={assignSelection.kind==='shell'&&surfaceKind==='normal_pressure'?'Load pressure':`Load ${assignSelection.kind==='node'?['FX','FY','FZ','MX','MY','MZ'][i]:['qX','qY','qZ'][i]}`} type="number" step="any" className={inputStyle} value={value} onChange={e=>setLoad(load.map((v,n)=>n===i?e.target.value:v))}/></Field>)}
      </>}
      <Button className="w-full" disabled={!assignment} onClick={()=>run(assign)}>Apply to Selection</Button>
    </>}
    {message&&<p role="status" className="text-xs">{message}</p>}
    <MaterialManagerDialog open={materialDialog} onOpenChange={setMaterialDialog}/><SectionManagerDialog open={sectionDialog} onOpenChange={setSectionDialog}/>
  </aside>;
}
