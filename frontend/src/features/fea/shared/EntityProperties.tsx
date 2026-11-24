import { useEffect, useState, type ReactNode } from 'react';
import { useInspectionNavigation } from './InspectionNavigation';
import { useModelReadOnly } from './ModelEditScope';

export const propertyInputStyle='w-full min-w-0 rounded border bg-background px-2 py-1.5 text-xs';
export function PropertyField({label,children}: {label:string;children:ReactNode}) {
  return <label className="block space-y-1 text-xs"><span className="text-muted-foreground">{label}</span>{children}</label>;
}
export function PropertyNumber({label,value,onChange}: {label:string;value:number;onChange:(value:number)=>void}) {
  return <PropertyField label={label}><input aria-label={label} type="number" step="any" className={propertyInputStyle} value={Number.isNaN(value)?'':value} onChange={e=>onChange(e.target.value===''?NaN:Number(e.target.value))}/></PropertyField>;
}
export function EndpointRows({points,unit,onSelect}: {
  points:{id:number;coordinates:number[]}[];unit:string;onSelect?:(id:number)=>void;
}) {
  return <div className="space-y-1 text-xs">
    <p className="text-muted-foreground">Global ({points[0]?.coordinates.length===3?'X, Y, Z':'X, Y'}) · {unit}</p>
    {points.map((point,index)=><div key={point.id} className="flex items-baseline gap-2">
      <span className="shrink-0">{points.length===2?['I start','J end'][index]:index+1}</span>
      <button type="button" className="shrink-0 text-accent underline" disabled={!onSelect} onClick={()=>onSelect?.(point.id)}>N{point.id}</button>
      <span className="ml-auto min-w-0 break-words text-right tabular-nums" title={point.coordinates.join(', ')}>({point.coordinates.map(value=>Number(value.toPrecision(8))).join(', ')})</span>
    </div>)}
  </div>;
}
export function PropertySummary({label,children}: {label:string;children:ReactNode}) {
  return <div className="flex items-baseline gap-2 text-xs"><span className="shrink-0 text-muted-foreground">{label}</span><span className="ml-auto min-w-0 break-words text-right tabular-nums">{children}</span></div>;
}
export function EntityProperties({title,geometry,constraints,material,section,loads,actions,footer,message,summaries,assignmentNames,constraintsLabel='Constraints',onCancel,hasChanges=false,onApply}: {
  title:string;geometry?:ReactNode;constraints?:ReactNode;material?:ReactNode;section?:ReactNode;loads?:ReactNode;actions?:ReactNode;message?:string;
  summaries?:Partial<Record<'Geometry'|'Constraints'|'Material'|'Section'|'Loads',ReactNode>>;constraintsLabel?:string;onCancel?:()=>void;
  hasChanges?:boolean;onApply?:()=>boolean;
  footer?:ReactNode;
  assignmentNames?:Partial<Record<'Material'|'Section',string>>;
}) {
  const [active,setActive]=useState<string|null>(null);
  const readOnly = useModelReadOnly();
  useEffect(() => { if (readOnly) { setActive(null); onCancel?.(); } }, [readOnly]);
  const {register}=useInspectionNavigation();
  useEffect(()=>{
    register(!readOnly&&hasChanges&&onApply?{apply:onApply,discard:()=>onCancel?.()}:null);
    return()=>register(null);
  },[hasChanges,onApply,onCancel,register,readOnly]);
  useEffect(()=>{if(message==='Properties updated.')setActive(null);},[message]);
  const groups=[['Geometry',geometry],['Constraints',constraints],['Material',material],['Section',section],['Loads',loads]] as const;
  return <section className="space-y-2" aria-label="Selected Object Properties">
    <h3 className="text-sm font-semibold">{title}</h3>
    {groups.map(([label,content])=>(content||summaries?.[label])?<section key={label} aria-label={label} className="space-y-1.5 border-t pt-2">
      <div className="flex items-baseline justify-between gap-2"><h4 className="min-w-0 flex-1 text-xs font-medium">
        {label==='Material'||label==='Section'?<span className="flex items-baseline gap-2"><span className="shrink-0 text-muted-foreground">{label}</span><span className="min-w-0 break-words">{assignmentNames?.[label]}</span></span>:label==='Constraints'?constraintsLabel:label==='Loads'?'Direct loads':label}
      </h4>
        {summaries&&content&&active===null&&<button type="button" disabled={readOnly} className="shrink-0 text-xs text-accent disabled:opacity-40" onClick={()=>setActive(label)}>{label==='Material'||label==='Section'?'Change':'Edit'}</button>}
      </div>
      <fieldset disabled={readOnly} className="min-w-0">{summaries&&active!==label?summaries[label]:content}</fieldset>
      {summaries&&active===label&&<div className="flex flex-col gap-2 pt-2">{actions}<button type="button" className="text-xs text-accent" onClick={()=>{onCancel?.();setActive(null);}}>Cancel / return to summary</button></div>}
    </section>:null)}
    {!summaries&&<fieldset disabled={readOnly}>{actions}</fieldset>}
    {message&&<p role="status" className="text-xs">{message}</p>}
    {footer&&<div role="group" aria-label="Object actions" className="border-t pt-3"><fieldset disabled={readOnly}>{footer}</fieldset></div>}
  </section>;
}
