import { useState, type ReactNode } from 'react';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogTitle, DialogDescription } from '@/components/ui/dialog';
import { nextId, normalizeModel, type Model } from './model';
import { defaultPDeltaParameters } from '@/lib/backend/pdeltaProject';
import { parseFunctionPoints, type MassSource, type DynamicFunction, type LoadCase, type PatternFactor, type Excitation } from './analysisDefinitions';

export type AnalysisCategory = 'massSources' | 'loadCases' | 'spectrum' | 'history';
const style = 'w-full min-w-0 rounded border bg-background px-2 py-1.5 text-sm';
const titles = { massSources: 'Mass Sources', loadCases: 'Load Cases', spectrum: 'Response Spectrum Functions', history: 'Time History Functions' };
function Field({label, children}:{label:string;children:ReactNode}) { return <label className="block space-y-1 text-sm"><span>{label}</span>{children}</label>; }
function Numeric({label,value,onChange}:{label:string;value:number;onChange:(n:number)=>void}) { return <Field label={label}><input aria-label={label} className={style} type="number" step="any" value={Number.isNaN(value)?'':value} onChange={e=>onChange(e.target.value===''?NaN:Number(e.target.value))}/></Field>; }
function Choose({label,value,options,onChange}:{label:string;value:number|string;options:{id:number|string;name:string}[];onChange:(s:string)=>void}) { return <Field label={label}><select aria-label={label} className={style} value={value} onChange={e=>onChange(e.target.value)}><option value="">Choose...</option>{options.map(o=><option key={o.id} value={o.id}>{o.name}</option>)}</select></Field>; }
function Factors({model,value,onChange}:{model:Model;value:PatternFactor[];onChange:(v:PatternFactor[])=>void}) {
  return <fieldset className="space-y-2 rounded border p-3"><legend className="text-sm">Load pattern factors</legend>{value.map((row,i)=><div key={i} className="grid grid-cols-[1fr_100px_auto] items-end gap-2"><Choose label={`Pattern ${i+1}`} value={row.patternId||''} options={model.patterns} onChange={s=>onChange(value.map((r,j)=>j===i?{...r,patternId:Number(s)}:r))}/><Numeric label={`Factor ${i+1}`} value={row.factor} onChange={n=>onChange(value.map((r,j)=>j===i?{...r,factor:n}:r))}/><Button variant="outline" aria-label={`Remove pattern ${i+1}`} onClick={()=>onChange(value.filter((_,j)=>j!==i))}>Remove</Button></div>)}<Button variant="outline" onClick={()=>onChange([...value,{patternId:model.patterns.find(p=>!value.some(r=>r.patternId===p.id))?.id??0,factor:1}])}>Add Load Pattern</Button></fieldset>;
}
function Excitations({model,type,value,onChange,planar=false}:{planar?:boolean;model:Model;type:DynamicFunction['type'];value:Excitation[];onChange:(v:Excitation[])=>void}) {
  return <fieldset className="space-y-3 rounded border p-3"><legend>Ground acceleration inputs</legend>{value.map((row,i)=><div key={i} className="space-y-2 rounded border p-2"><div className="grid grid-cols-2 gap-2"><Choose label={`Direction ${i+1}`} value={row.direction} options={(planar?['UX','UY']:['UX','UY','UZ']).map(s=>({id:s,name:s}))} onChange={s=>onChange(value.map((r,j)=>j===i?{...r,direction:s as Excitation['direction']}:r))}/><Choose label={`Function ${i+1}`} value={row.functionId||''} options={model.functions.filter(f=>f.type===type)} onChange={s=>onChange(value.map((r,j)=>j===i?{...r,functionId:Number(s)}:r))}/></div><Numeric label={`Acceleration scale ${i+1} (m/s²)`} value={row.scale} onChange={n=>onChange(value.map((r,j)=>j===i?{...r,scale:n}:r))}/><Button variant="outline" onClick={()=>onChange(value.filter((_,j)=>j!==i))}>Remove Input {i+1}</Button></div>)}<Button variant="outline" onClick={()=>onChange([...value,{direction:'UX',functionId:model.functions.find(f=>f.type===type)?.id??0,scale:9.80665}])}>Add Acceleration Input</Button><p className="text-xs text-muted-foreground">Function ordinates are dimensionless. Use 9.80665 m/s² for values expressed in g, or 1 for values normalized to m/s².</p></fieldset>;
}

export function AnalysisDefinitionDialog({category,model,onCommit,onClose,planar=false}:{planar?:boolean;category:AnalysisCategory;model:Model;onCommit:(m:Model)=>void;onClose:()=>void}) {
  const key = category==='spectrum'||category==='history'?'functions':category;
  const functionType = category==='spectrum'?'Response Spectrum':'Time History';
  const items = key==='functions'?model.functions.filter(f=>f.type===functionType):model[key];
  const [editingId,setEditingId] = useState(0);
  const [message,setMessage] = useState('');
  const [name,setName] = useState('');
  const [mass,setMass] = useState<MassSource>({id:0,name:'',elementSelfMass:true,fromLoads:false,gravity:9.80665,patterns:[]});
  const defaultCase = (type:LoadCase['type']):LoadCase => {
    const base={id:0,name:''};
    if(type==='Linear Static') return {...base,type,patterns:[]};
    if (type === 'Nonlinear Static') return {...base, type, patterns: [],
      geometricNonlinearity: 'p_delta', pDelta: {...defaultPDeltaParameters} };
    if(type==='Modal') return {...base,type,massSourceId:model.massSources[0]?.id??0,modes:12,method:'Eigen'};
    const common={...base,modalCaseId:model.loadCases.find(c=>c.type==='Modal')?.id??0,damping:0.05,excitations:[]};
    return type==='Response Spectrum'?{...common,type,modalCombination:'CQC',directionCombination:'SRSS'}:{...common,type,timeStep:0.01,steps:1000};
  };
  const [loadCase,setLoadCase] = useState<LoadCase>(()=>defaultCase('Linear Static'));
  const [points,setPoints] = useState('');
  const [damping,setDamping] = useState(0.05);
  const updateCase = (patch:object) => setLoadCase({...loadCase,...patch} as LoadCase);
  function edit(id:number) {
    setEditingId(id);setMessage('');
    const item=items.find(i=>i.id===id);setName(item?.name??'');
    if(item&&'elementSelfMass'in item) setMass(structuredClone(item));
    else if(item&&'points'in item) {setPoints(item.points.map(p=>p.join(', ')).join('\n'));setDamping(item.damping);}
    else if(item&&'type'in item) setLoadCase(structuredClone(item) as LoadCase);
    if(!id) {setMass({id:0,name:'',elementSelfMass:true,fromLoads:false,gravity:9.80665,patterns:[]});setLoadCase(defaultCase('Linear Static'));setPoints('');setDamping(0.05);}
  }
  function save() {
    try {
      const id=editingId||nextId(model[key]);
      const base={id,name:name.trim()};
      const item=key==='massSources'?{...mass,...base}:key==='loadCases'?{...loadCase,...base}:{...base,type:functionType,damping,points:parseFunctionPoints(points)};
      const next={...model,[key]:editingId?model[key].map(i=>i.id===editingId?item:i):[...model[key],item]};
      onCommit(normalizeModel(next));setEditingId(id);setMessage('Definition saved.');
    } catch(error) {setMessage((error as Error).message);}
  }
  function remove() {
    try {onCommit(normalizeModel({...model,[key]:model[key].filter(i=>i.id!==editingId)}));edit(0);setMessage('Definition deleted.');}
    catch {setMessage('This definition is used by another load case. Update its references before deleting.');}
  }
  return <Dialog open onOpenChange={open=>{if(!open)onClose();}}><DialogContent className="max-h-[85vh] max-w-2xl overflow-y-auto"><DialogTitle>{titles[category]}</DialogTitle><DialogDescription>{key === 'loadCases' ? 'Choose a case type and define its loads and analysis settings.' : 'Define inputs for your load cases.'}</DialogDescription>
    <Choose label="Definition" value={editingId||''} options={items} onChange={s=>edit(Number(s))}/><Button variant="outline" onClick={()=>edit(0)}>New Definition</Button>
    <Field label="Name"><input aria-label="Definition name" className={style} value={name} onChange={e=>setName(e.target.value)}/></Field>
    {key==='massSources'&&<><label className="flex gap-2 text-sm"><input type="checkbox" checked={mass.elementSelfMass} onChange={e=>setMass({...mass,elementSelfMass:e.target.checked})}/>Element self mass from material density</label><label className="flex gap-2 text-sm"><input type="checkbox" checked={mass.fromLoads} onChange={e=>setMass({...mass,fromLoads:e.target.checked})}/>Mass from load patterns</label><Numeric label="Gravity conversion (m/s²)" value={mass.gravity} onChange={gravity=>setMass({...mass,gravity})}/>{mass.fromLoads&&<Factors model={model} value={mass.patterns} onChange={patterns=>setMass({...mass,patterns})}/>}<p className="text-xs text-muted-foreground">Mass from loads uses downward global {planar?'Y':'Z'} weight divided by gravity. Avoid double counting element self mass and pattern self-weight. Modal cases select their mass source explicitly.</p>{mass.elementSelfMass&&mass.fromLoads&&mass.patterns.some(r=>r.factor!==0&&model.patterns.some(p=>p.id===r.patternId&&p.selfWeight!==0))&&<p role="status" className="text-sm text-amber-700">Element self mass and selected pattern self-weight may count the same mass twice.</p>}</>}
    {key==='functions'&&<><p className="text-sm">{functionType} · User-defined table</p>{category==='spectrum'&&<Numeric label="Spectrum damping ratio" value={damping} onChange={setDamping}/>}<Field label={category==='spectrum'?'Period (s), normalized spectral acceleration':'Time (s), normalized acceleration'}><textarea aria-label="Function points" className={`${style} min-h-48 font-mono`} value={points} onChange={e=>setPoints(e.target.value)}/></Field><p className="text-xs text-muted-foreground">One pair per line, separated by commas, spaces or tabs. {category==='spectrum'?'Periods':'Times'} must be nonnegative and strictly increasing. Acceleration scale is set in the load case. {category==='spectrum'&&'Code-based spectra are not generated automatically.'}</p></>}
    {key==='loadCases'&&<><Choose label="Case type" value={loadCase.type} options={['Linear Static', ...(!planar ? ['Nonlinear Static'] : []), 'Modal', 'Response Spectrum', 'Linear Modal Time History'].map(s=>({id:s,name:s}))} onChange={s=>{
      if (!s) return;
      const next = defaultCase(s as LoadCase['type']);
      if ('patterns' in next && 'patterns' in loadCase) next.patterns = loadCase.patterns;
      setLoadCase(next);
    }}/>
      {(loadCase.type==='Linear Static'||loadCase.type==='Nonlinear Static')&&<Factors model={model} value={loadCase.patterns} onChange={patterns=>updateCase({patterns})}/>}
      {loadCase.type === 'Nonlinear Static' && <>
        <fieldset className="space-y-2 rounded border p-3">
          <legend>Geometric nonlinearity</legend>
          <label className="flex items-center gap-2"><input type="radio" name="case-geometry" checked={loadCase.geometricNonlinearity === 'none'}
            onChange={() => setLoadCase({id: loadCase.id, name: loadCase.name, type: loadCase.type, patterns: loadCase.patterns, geometricNonlinearity: 'none'})}/>None</label>
          <label className="flex items-center gap-2"><input type="radio" name="case-geometry" checked={loadCase.geometricNonlinearity === 'p_delta'}
            onChange={() => setLoadCase({...loadCase, geometricNonlinearity: 'p_delta', pDelta: {...defaultPDeltaParameters}})}/>P-Delta</label>
          <label className="flex items-center gap-2 text-muted-foreground"><input type="radio" name="case-geometry" disabled/>P-Delta + Large Displacements</label>
          {loadCase.geometricNonlinearity === 'none'
            ? <p className="text-xs text-muted-foreground">This case requires a material nonlinear solver.</p>
            : <p className="text-xs text-muted-foreground">Initial-force analysis for 3D Euler–Bernoulli frames. Loads are applied from zero in equal steps.</p>}
        </fieldset>
        {loadCase.geometricNonlinearity === 'p_delta' && <fieldset className="grid gap-3 rounded border p-3 sm:grid-cols-2">
          <legend>P-Delta solution controls</legend>
          {([
            ['load_steps', 'Load steps'], ['max_iterations', 'Maximum iterations per step'],
            ['displacement_tolerance', 'Relative displacement tolerance'], ['residual_tolerance', 'Relative residual tolerance'],
            ['max_reduced_dofs', 'Maximum reduced DOFs'],
          ] as const).map(([field, label]) => <Numeric key={field} label={label} value={loadCase.pDelta[field]}
            onChange={next => setLoadCase({...loadCase, pDelta: {...loadCase.pDelta, [field]: next}})}/>)}
        </fieldset>}
      </>}
      {loadCase.type==='Modal'&&<><p className="text-sm">Eigenvector modal analysis</p><Choose label="Mass source" value={loadCase.massSourceId||''} options={model.massSources} onChange={s=>updateCase({massSourceId:Number(s)})}/><Numeric label="Number of modes" value={loadCase.modes} onChange={modes=>updateCase({modes})}/></>}
      {(loadCase.type==='Response Spectrum'||loadCase.type==='Linear Modal Time History')&&<><Choose label="Modal case" value={loadCase.modalCaseId||''} options={model.loadCases.filter(c=>c.type==='Modal')} onChange={s=>updateCase({modalCaseId:Number(s)})}/><Numeric label="Modal damping ratio" value={loadCase.damping} onChange={damping=>updateCase({damping})}/><p className="text-xs text-muted-foreground">Uses the mass source selected by the modal case. Define a modal case and compatible functions first.</p>{loadCase.type==='Response Spectrum'?<><Choose label="Modal combination" value={loadCase.modalCombination} options={['CQC','SRSS'].map(s=>({id:s,name:s}))} onChange={modalCombination=>updateCase({modalCombination})}/><Choose label="Directional combination" value={loadCase.directionCombination} options={['SRSS','ABS'].map(s=>({id:s,name:s}))} onChange={directionCombination=>updateCase({directionCombination})}/></>:<><Numeric label="Output time step (s)" value={loadCase.timeStep} onChange={timeStep=>updateCase({timeStep})}/><Numeric label="Number of output steps" value={loadCase.steps} onChange={steps=>updateCase({steps})}/></>}<Excitations planar={planar} model={model} type={loadCase.type==='Response Spectrum'?'Response Spectrum':'Time History'} value={loadCase.excitations} onChange={excitations=>updateCase({excitations})}/></>}
    </>}
    {message&&<p role="status" className="text-sm">{message}</p>}<div className="flex flex-wrap justify-end gap-2"><Button variant="outline" disabled={!editingId} onClick={remove}>Delete Definition</Button><Button variant="outline" onClick={onClose}>Close</Button><Button onClick={save}>{editingId?'Update Definition':'Create Definition'}</Button></div>
  </DialogContent></Dialog>;
}
