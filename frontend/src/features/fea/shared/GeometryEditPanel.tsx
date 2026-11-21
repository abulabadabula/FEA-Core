import { useEffect, useState } from 'react';
import { Button } from '@/components/ui/button';
import { PropertyField, propertyInputStyle } from './EntityProperties';
import type { GeometryEdit, GeometryEditParameters } from './geometryEditing';

export const EDIT_TITLES:Record<GeometryEdit,string>={move:'Move',multiple:'Multiple',split:'Split Frame',combine:'Combine Frame'};
export function GeometryEditPanel({operation,dimension,unit,selectedCount,onApply,onCancel}: {
  operation:GeometryEdit;dimension:2|3;unit:'m'|'cm'|'mm';selectedCount:number;
  onApply:(parameters:GeometryEditParameters)=>void;onCancel:()=>void;
}) {
  const [offset,setOffset]=useState(['0','0','0']),[count,setCount]=useState('1'),[parts,setParts]=useState('2');
  const [copyAssignments,setCopyAssignments]=useState(false),[error,setError]=useState('');
  useEffect(()=>{
    const cancel=(event:KeyboardEvent)=>{if(event.key!=='Escape'||(event.target as HTMLElement)?.closest('[role="menu"],[role="dialog"]'))return;event.preventDefault();event.stopPropagation();onCancel();};
    window.addEventListener('keydown',cancel,true);return()=>window.removeEventListener('keydown',cancel,true);
  },[onCancel]);
  const translated=operation==='move'||operation==='multiple',factor=unit==='m'?1:unit==='cm'?100:1000;
  function apply(){try{
    if(translated&&offset.slice(0,dimension).some(v=>!v.trim()))throw new Error('Enter each coordinate offset.');
    onApply({offset:offset.map((v,i)=>i<dimension?Number(v)/factor:0) as [number,number,number],count:Number(count),parts:Number(parts),copyAssignments});
  }catch(e){setError((e as Error).message);}}
  return <section className="space-y-3" aria-label="Geometry edit inputs">
    <h3 className="text-sm font-semibold">{EDIT_TITLES[operation]}</h3>
    <p className="text-xs text-muted-foreground">{selectedCount} selected</p>
    {translated&&offset.slice(0,dimension).map((value,i)=><PropertyField key={i} label={`Δ${'XYZ'[i]} (${unit})`}><input aria-label={`Offset ${'XYZ'[i]}`} type="number" step="any" value={value} className={propertyInputStyle} onChange={e=>{setOffset(offset.map((v,index)=>i===index?e.target.value:v));setError('');}}/></PropertyField>)}
    {operation==='move'&&<p className="text-xs text-muted-foreground">Shared nodes move with their connected elements.</p>}
    {operation==='multiple'&&<>
      <PropertyField label="Additional copies (1–100)"><input aria-label="Additional copies" type="number" min="1" max="100" step="1" className={propertyInputStyle} value={count} onChange={e=>setCount(e.target.value)}/></PropertyField>
      <label className="flex items-center gap-2 text-xs"><input type="checkbox" checked={copyAssignments} onChange={e=>setCopyAssignments(e.target.checked)}/>Copy loads and node restraints</label>
      <p className="text-xs text-muted-foreground">Copies use successive multiples of the offset and keep material/section properties. Coincident nodes are reused; groups and named constraints are not copied.</p>
    </>}
    {operation==='split'&&<><PropertyField label="Equal segments (2–100)"><input aria-label="Equal segments" type="number" min="2" max="100" step="1" className={propertyInputStyle} value={parts} onChange={e=>setParts(e.target.value)}/></PropertyField><p className="text-xs text-muted-foreground">Preserves uniform load intensity and original outer-end releases. New interior nodes are free.</p></>}
    {operation==='combine'&&<p className="text-xs text-muted-foreground">Combines one collinear chain with matching properties and uniform loads. Referenced or restrained interior nodes cannot be removed.</p>}
    {error&&<p role="alert" className="text-xs text-red-600">{error}</p>}
    <Button size="sm" className="w-full" onClick={apply}>Apply {EDIT_TITLES[operation]}</Button>
    <Button size="sm" className="w-full" variant="outline" onClick={onCancel}>Cancel</Button>
  </section>;
}
