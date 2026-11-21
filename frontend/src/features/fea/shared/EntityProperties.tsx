import type { ReactNode } from 'react';

export const propertyInputStyle='w-full min-w-0 rounded border bg-background px-2 py-1.5 text-xs';
export function PropertyField({label,children}: {label:string;children:ReactNode}) {
  return <label className="block space-y-1 text-xs"><span className="text-muted-foreground">{label}</span>{children}</label>;
}
export function PropertyNumber({label,value,onChange}: {label:string;value:number;onChange:(value:number)=>void}) {
  return <PropertyField label={label}><input aria-label={label} type="number" step="any" className={propertyInputStyle} value={Number.isNaN(value)?'':value} onChange={e=>onChange(e.target.value===''?NaN:Number(e.target.value))}/></PropertyField>;
}
export function EntityProperties({title,geometry,constraints,material,section,loads,actions,message}: {
  title:string;geometry?:ReactNode;constraints?:ReactNode;material?:ReactNode;section?:ReactNode;loads?:ReactNode;actions?:ReactNode;message?:string;
}) {
  const groups=[['Geometry',geometry],['Constraints',constraints],['Material',material],['Section',section],['Loads',loads]] as const;
  return <section className="space-y-3" aria-label="Selected Object Properties">
    <h3 className="text-sm font-semibold">{title}</h3>
    {groups.map(([label,content])=>content?<section key={label} aria-label={label} className="space-y-3 border-t pt-3"><h4 className="text-xs font-medium">{label}</h4>{content}</section>:null)}
    {actions}
    {message&&<p role="status" className="text-xs">{message}</p>}
  </section>;
}
