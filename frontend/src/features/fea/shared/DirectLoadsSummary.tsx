import { useEffect, useRef, useState } from 'react';

type Assignment = {
  id:number;patternId:number;target:string;values:number[];
  kind?:string;coordinateSystem?:string;
};
export function DirectLoadsSummary({loads,patterns,dimension,onAssign,focusedLoad}: {
  loads:Assignment[];patterns:{id:number;name:string}[];dimension:2|3;onAssign?:()=>void;
  focusedLoad?:number;
}) {
  const [expanded,setExpanded]=useState(false);
  const host=useRef<HTMLDivElement>(null);
  useEffect(()=>{host.current?.querySelector('[data-focused-load="true"]')?.scrollIntoView({block:'nearest'});},[focusedLoad]);
  const visible=expanded||focusedLoad!==undefined?loads:loads.slice(0,3);
  return <div ref={host} className="space-y-1 text-xs">
    {onAssign&&<button type="button" className="text-accent" onClick={onAssign}>Assign load</button>}
    {!loads.length&&<p className="text-muted-foreground">None assigned</p>}
    {visible.map(load=>{
      const node=load.target.startsWith('node:');
      const frame=load.target.startsWith('frame:');
      const pressure=load.kind==='normal_pressure';
      const labels=node?(dimension===2?['FX','FY','MZ']:['FX','FY','FZ','MX','MY','MZ'])
        :pressure?['Pressure']:dimension===2&&!frame?['bX','bY']
        :load.coordinateSystem==='local'?['qx','qy','qz']:['qX','qY','qZ'];
      const components=load.values.slice(0,pressure?1:dimension===2?(node?3:2):node?6:3);
      const unit=(index:number)=>node?(index>=(dimension===2?2:3)?'kN·m':'kN'):frame?'kN/m':dimension===2?'kN/m³':'kN/m²';
      return <div key={load.id} data-focused-load={load.id===focusedLoad} className={load.id===focusedLoad?'border-l-2 border-accent bg-editor-active pl-2':'border-l pl-2'}>
        <p>{patterns.find(pattern=>pattern.id===load.patternId)?.name??'Missing pattern'} · L{load.id} · {pressure?'ordered normal':load.coordinateSystem??'global'}</p>
        <p className="break-words tabular-nums">{components.map((value,index)=>value?labels[index]+' '+value+' '+unit(index):'').filter(Boolean).join(' · ')||'Zero components'}</p>
      </div>;
    })}
    {loads.length>3&&<button type="button" className="text-accent" onClick={()=>setExpanded(value=>!value)}>{expanded?'Show fewer':'View all ('+loads.length+')'}</button>}
  </div>;
}
