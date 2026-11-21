import { PropertyField,PropertyNumber,propertyInputStyle } from '@/features/fea/shared/EntityProperties';
import type { FrameEndGeometry,FrameStiffnessModifiers,SurfaceStiffnessModifiers } from '@/lib/backend/contracts';
import { frameFactors,surfaceFactors } from './connectedInputs';

export function RigidEndFields({value,onChange}: {value?:FrameEndGeometry;onChange:(value:FrameEndGeometry|undefined)=>void}){
  return <fieldset className="space-y-2"><legend>Global offsets and fully rigid end zones</legend>
    <label className="flex gap-2"><input aria-label="Explicit rigid end geometry" type="checkbox" checked={!!value} onChange={e=>onChange(e.target.checked?{offset_i:[0,0,0],offset_j:[0,0,0],rigid_length_i:0,rigid_length_j:0}:undefined)}/>Explicit end geometry</label>
    {value&&<><p>Global offsets in metres. End zones are fully rigid in all six DOFs. These are not partial rigid-zone factors; enter explicit lengths.</p>{(['i','j'] as const).map(end=><div key={end} className="space-y-2 rounded border p-2">{(['X','Y','Z'] as const).map((axis,index)=><PropertyNumber key={axis} label={`End ${end.toUpperCase()} offset ${axis} (m)`} value={value[`offset_${end}`]?.[index]??0} onChange={number=>{const offset=[...(value[`offset_${end}`]??[0,0,0])] as [number,number,number];offset[index]=number;onChange({...value,[`offset_${end}`]:offset});}}/>)}<PropertyNumber label={`End ${end.toUpperCase()} rigid length (m)`} value={value[`rigid_length_${end}`]??0} onChange={number=>onChange({...value,[`rigid_length_${end}`]:number})}/></div>)}</>}
  </fieldset>;
}

export function StiffnessFields({kind,value,onChange}: {kind:'frame'|'surface';value?:FrameStiffnessModifiers|SurfaceStiffnessModifiers;onChange:(value:FrameStiffnessModifiers|SurfaceStiffnessModifiers|undefined)=>void}){
  const fields=kind==='frame'?frameFactors:surfaceFactors;
  return <fieldset className="space-y-2"><legend>Element effective stiffness</legend>
    <label className="flex gap-2"><input type="checkbox" aria-label="Explicit stiffness modifiers" checked={!!value} onChange={e=>onChange(e.target.checked?{kind,basis:''}:undefined)}/>Explicit element modifiers</label>
    {value&&<><PropertyField label="Effective stiffness basis"><input aria-label="Effective stiffness basis" className={propertyInputStyle} value={value.basis} onChange={e=>onChange({...value,basis:e.target.value})}/></PropertyField><p>Enter user-supplied factors, 0 &lt; factor ≤ 1. Geometry, thickness and self-weight remain physical. EB has no independent shear flexibility.</p>{fields.map(key=><PropertyNumber key={key} label={`Stiffness ${key}`} value={(value as unknown as Record<string,number>)[key]??1} onChange={number=>onChange({...value,[key]:number})}/>)}</>}
  </fieldset>;
}
