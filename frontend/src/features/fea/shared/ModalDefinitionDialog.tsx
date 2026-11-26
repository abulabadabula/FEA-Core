import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import type { ModalInput } from '@/lib/backend/contracts';
import { modalDraft, parseModalDraft, validateModalInput } from '@/lib/backend/modalPlan';
import { freeModalIssue } from '@/lib/backend/freeModal';

export type ModalDefinitionKind = 'mass' | 'modes';
type Props = {
  kind: ModalDefinitionKind; value?: ModalInput; nodes: string[]; patterns: {id:string;name:string}[];
  dimension: 2 | 3; freeCloud: boolean; disabled: boolean; staticCases: string[];
  onApply: (value: ModalInput) => void; onClose: () => void; onMass: () => void;
};
const style='w-full rounded border bg-background px-3 py-2 text-sm';

export function ModalDefinitionDialog({kind,value,nodes,patterns,dimension,freeCloud,disabled,staticCases,onApply,onClose,onMass}:Props){
  const [draft,setDraft]=useState(()=>modalDraft(value));
  const [nodeMasses,setNodeMasses]=useState(()=>(value?.mass.nodal??[]).map(row=>({node:row.node_id,value:String(row.mass_kg)})));
  const [loadMasses,setLoadMasses]=useState(()=>(value?.mass.load_patterns??[]).map(row=>({pattern:row.pattern_id,value:String(row.factor)})));
  const [fromLoads,setFromLoads]=useState(!!value?.mass.load_patterns?.length);
  const [residual,setResidual]=useState(String(value?.settings.residual_tolerance??1e-8));
  const [orthogonality,setOrthogonality]=useState(String(value?.settings.orthogonality_tolerance??1e-8));
  const [message,setMessage]=useState('');
  const maximum=freeCloud?6:256;
  const title=kind==='mass'?'Mass Sources':'Modal Modes';
  const projectionOptions=[['0, -1, 0','Downward global Y'],['0, 1, 0','Upward global Y'],['1, 0, 0','Positive global X'],['-1, 0, 0','Negative global X'],...(dimension===3?[['0, 0, -1','Downward global Z'],['0, 0, 1','Upward global Z']]:[])];
  function save(){
    if(disabled)return;
    try{
      let next:ModalInput;
      if(kind==='mass'){
        const parsed=parseModalDraft({...draft,
          nodal:nodeMasses.map(r=>`${r.node}, ${r.value}`).join('\n'),
          patterns:fromLoads?loadMasses.map(r=>`${r.pattern}, ${r.value}`).join('\n'):'',
          projection:fromLoads?draft.projection:'',gravity:fromLoads?draft.gravity:'',
        },value);
        if(!parsed.input)throw new Error(parsed.error);
        // Editing mass preserves the case's existing solver settings/coverage.
        next={...parsed.input,mass:{...parsed.input.mass,...(value?.mass.model?{model:value.mass.model}:{})}};
      }else{
        if(!value)throw new Error('Define the model mass source in Define > Mass Sources first.');
        const count=Number(draft.modes);
        if(!Number.isInteger(count)||count<1||count>maximum)throw new Error(`Enter an integer mode count from 1 to ${maximum}.`);
        const parsed=parseModalDraft(draft,value);
        if(!parsed.input)throw new Error(parsed.error);
        next={...parsed.input,mass:value.mass,settings:{...parsed.input.settings,
          method:parsed.input.settings.method??'reciprocal_symmetric_dense/1',
          verification:parsed.input.settings.verification??'dense_spectral/1',
          residual_tolerance:Number(residual),orthogonality_tolerance:Number(orthogonality)}};
      }
      validateModalInput(next,new Set(nodes),new Set(patterns.map(p=>p.id)));
      if(staticCases.includes(next.case_id))throw new Error('Use a modal case name distinct from static cases and combinations.');
      if(freeCloud){const issue=freeModalIssue(next);if(issue)throw new Error(issue);}
      onApply(next);onClose();
    }catch(error){setMessage((error as Error).message);}
  }
  return <Dialog open onOpenChange={open=>{if(!open)onClose();}}><DialogContent className="flex max-h-[90dvh] max-w-2xl flex-col overflow-hidden">
    <DialogHeader><DialogTitle>{title}</DialogTitle><DialogDescription>{kind==='mass'?'Define the active mass source used by this model’s modal case. Values are saved with the model.':'Define the modal case before selecting it in Run Analysis.'}</DialogDescription></DialogHeader>
    <div className="min-h-0 space-y-4 overflow-y-auto pr-1 text-sm">
      {disabled&&<p role="status">Model is read-only. Unlock it before changing analysis definitions.</p>}
      <fieldset disabled={disabled} className="space-y-4">
        {kind==='mass'?<>
          <label className="block space-y-1"><span>Mass source</span><input aria-label="Mass source name" className={style} value="Model mass source" readOnly/></label>
          <p className="text-xs text-muted-foreground">One active modal mass source per model. Element, node and load contributions below are added together.</p>
          <label className="flex gap-2"><input aria-label="Element self mass" type="checkbox" checked={draft.selfMass} onChange={e=>setDraft({...draft,selfMass:e.target.checked})}/>Element self mass from material density</label>
          <p className="text-xs text-muted-foreground">Self mass requires positive material density. No mass is inferred from static loads.</p>
          <fieldset className="space-y-2 rounded border p-3"><legend>Concentrated node masses</legend>
            {nodeMasses.map((row,i)=><div key={i} className="grid grid-cols-[1fr_130px_auto] gap-2">
              <label>Node<select aria-label={`Mass node ${i+1}`} className={style} value={row.node} onChange={e=>setNodeMasses(nodeMasses.map((r,j)=>j===i?{...r,node:e.target.value}:r))}><option value="">Choose node</option>{nodes.map(id=><option key={id}>{id}</option>)}</select></label>
              <label>Mass (kg)<input aria-label={`Node mass ${i+1} (kg)`} className={style} type="number" min={0} step="any" value={row.value} onChange={e=>setNodeMasses(nodeMasses.map((r,j)=>j===i?{...r,value:e.target.value}:r))}/></label>
              <Button className="self-end" variant="outline" aria-label={`Remove node mass ${i+1}`} onClick={()=>setNodeMasses(nodeMasses.filter((_,j)=>j!==i))}>Remove</Button>
            </div>)}
            <Button variant="outline" disabled={nodeMasses.length>=nodes.length} onClick={()=>setNodeMasses([...nodeMasses,{node:nodes.find(id=>!nodeMasses.some(r=>r.node===id))??'',value:''}])}>Add Node Mass</Button>
          </fieldset>
          <label className="flex gap-2"><input aria-label="Mass from load patterns" type="checkbox" checked={fromLoads} onChange={e=>setFromLoads(e.target.checked)}/>Mass from load patterns</label>
          {fromLoads&&<fieldset className="space-y-3 rounded border p-3"><legend>Load-derived mass</legend>
            {loadMasses.map((row,i)=><div key={i} className="grid grid-cols-[1fr_100px_auto] gap-2">
              <label>Pattern<select aria-label={`Mass pattern ${i+1}`} className={style} value={row.pattern} onChange={e=>setLoadMasses(loadMasses.map((r,j)=>j===i?{...r,pattern:e.target.value}:r))}><option value="">Choose pattern</option>{patterns.map(p=><option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
              <label>Factor<input aria-label={`Mass factor ${i+1}`} className={style} type="number" min={0} step="any" value={row.value} onChange={e=>setLoadMasses(loadMasses.map((r,j)=>j===i?{...r,value:e.target.value}:r))}/></label>
              <Button className="self-end" variant="outline" onClick={()=>setLoadMasses(loadMasses.filter((_,j)=>j!==i))}>Remove</Button>
            </div>)}
            <Button variant="outline" disabled={loadMasses.length>=Math.min(patterns.length,32)} onClick={()=>setLoadMasses([...loadMasses,{pattern:patterns.find(p=>!loadMasses.some(r=>r.pattern===p.id))?.id??'',value:'1'}])}>Add Mass Pattern</Button>
            <label className="block">Weight direction<select aria-label="Mass weight direction" className={style} value={draft.projection} onChange={e=>setDraft({...draft,projection:e.target.value})}><option value="">Choose global direction</option>{projectionOptions.map(([id,label])=><option key={id} value={id}>{label}</option>)}{draft.projection&&!projectionOptions.some(([id])=>id===draft.projection)&&<option value={draft.projection}>Saved global direction ({draft.projection})</option>}</select></label>
            <label className="block">Gravity (m/s²)<input aria-label="Mass gravity (m/s2)" className={style} type="number" min={0} step="any" value={draft.gravity} onChange={e=>setDraft({...draft,gravity:e.target.value})}/></label>
            <p className="text-xs text-muted-foreground">Select positive load factors, the weight direction and gravity explicitly. Avoid counting self-weight both here and as element self mass.</p>
          </fieldset>}
        </>:<>
          <fieldset className="space-y-3 rounded border p-4"><legend>General</legend>
            <label className="block">Modal case name<input aria-label="Modal case name" className={style} value={draft.caseId} onChange={e=>setDraft({...draft,caseId:e.target.value})}/></label>
            <label className="block">Method<select aria-label="Modal method" className={style} value="eigen" onChange={()=>{}}><option value="eigen">Eigen</option><option value="ritz" disabled>Ritz (not supported)</option></select></label>
            <label className="block">Mass source<select aria-label="Modal mass source" className={style} value={value?'model':''} onChange={()=>{}}><option value="" disabled>Not defined</option>{value&&<option value="model">Model mass source</option>}</select></label>
            <Button variant="outline" onClick={onMass}>Modify Mass Source…</Button>
            <label className="block">Analysis model<input className={style} value="Initial elastic stiffness" readOnly/></label>
          </fieldset>
          <fieldset className="space-y-3 rounded border p-4"><legend>Modes</legend>
            <label className="block">Number of modes<input aria-label="Number of modes" className={style} type="number" min={1} max={maximum} step={1} value={draft.modes} onChange={e=>setDraft({...draft,modes:e.target.value})}/></label>
            <div className="grid grid-cols-2 gap-3"><label>Minimum modes (fixed)<input aria-label="Minimum modes (fixed)" className={style} value={draft.modes} readOnly/></label><label>Maximum modes (fixed)<input aria-label="Maximum modes (fixed)" className={style} value={draft.modes} readOnly/></label></div>
            <p className="text-xs text-muted-foreground">The current backend solves an exact mode count. Independent minimum/maximum ranges and Ritz vectors are unavailable.</p>
            {freeCloud&&<p>Free cloud: up to 6 modes, 600 reduced DOFs, 30 seconds / 512 MiB / 1 MiB. Existing quotas apply.</p>}
            {!value&&<p role="status">Define the model mass source in Define &gt; Mass Sources first.</p>}
          </fieldset>
          <details className="space-y-3 rounded border p-4"><summary>Advanced Eigen settings</summary>
            <label className="block">Reduced DOF budget<input aria-label="Modal reduced DOF budget" className={style} type="number" min={1} max={freeCloud?600:1200} step={1} value={draft.budget} onChange={e=>setDraft({...draft,budget:e.target.value})}/></label>
            <label className="block">Eigen solver<select aria-label="Eigen solver" className={style} value={draft.method||'reciprocal_symmetric_dense/1'} onChange={e=>setDraft({...draft,method:e.target.value})}><option value="reciprocal_symmetric_dense/1">Dense reciprocal / version 1</option><option value="reciprocal_sparse_coordinate/1" disabled={freeCloud}>Sparse coordinate-mass / version 1 (local only)</option></select></label>
            <label className="block">Independent verification<select aria-label="Eigen verification" className={style} value={draft.verification||'dense_spectral/1'} onChange={e=>setDraft({...draft,verification:e.target.value})}><option value="dense_spectral/1">Dense spectral / version 1</option><option value="sparse_inertia/1" disabled={freeCloud||draft.method!=='reciprocal_sparse_coordinate/1'}>Sparse inertia / version 1 (local only)</option></select></label>
            <label className="block">Residual tolerance<input aria-label="Modal residual tolerance" className={style} type="number" min={1e-12} max={1e-5} step="any" value={residual} onChange={e=>setResidual(e.target.value)}/></label>
            <label className="block">Orthogonality tolerance<input aria-label="Modal orthogonality tolerance" className={style} type="number" min={1e-12} max={1e-5} step="any" value={orthogonality} onChange={e=>setOrthogonality(e.target.value)}/></label>
            <label className="flex gap-2"><input aria-label="Require modal mass coverage" type="checkbox" checked={draft.coverageEnabled} onChange={e=>setDraft({...draft,coverageEnabled:e.target.checked})}/>Require a modal mass coverage criterion</label>
            {draft.coverageEnabled&&<>
              <label className="block">Global directions (UX, UY, UZ)<input aria-label="Modal coverage directions" className={style} value={draft.coverageDirections} onChange={e=>setDraft({...draft,coverageDirections:e.target.value})}/></label>
              <label className="block">Minimum captured / accessible mass ratio<input aria-label="Modal minimum mass ratio" className={style} type="number" min={0} max={1} step="any" value={draft.coverageRatio} onChange={e=>setDraft({...draft,coverageRatio:e.target.value})}/></label>
              <label className="block">Insufficient or unavailable direction<select aria-label="Modal insufficient mass action" className={style} value={draft.coverageAction} onChange={e=>setDraft({...draft,coverageAction:e.target.value})}><option value="">Choose warn or reject</option><option value="warn">Publish with a warning</option><option value="reject">Reject publication</option></select></label>
            </>}
            <p className="text-xs text-muted-foreground">Complete repeated-root groups are required. Failed solving never switches algorithms. Shape normalization uses maximum global translation +1; rotations are in 1/m. Unavailable excitation directions cannot satisfy a coverage criterion.</p>
          </details>
        </>}
      </fieldset>
      {message&&<p role="alert" className="text-red-700">{message}</p>}
    </div>
    <footer className="flex justify-end gap-2 border-t pt-3"><Button variant="outline" onClick={onClose}>Cancel</Button><Button disabled={disabled||kind==='modes'&&!value} onClick={save}>{kind==='mass'?'Save Mass Source':'Save Modal Modes'}</Button></footer>
  </DialogContent></Dialog>;
}
