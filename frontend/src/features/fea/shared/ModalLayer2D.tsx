import { useEffect, useState } from 'react';
import type { ModalViewer } from './useModalViewer';
import { modalPhase, modalPosition } from './modalView';

export function ModalLayer2D({viewer, project}:{viewer:ModalViewer;project:(x:number,y:number)=>{x:number;y:number}}){
  const [,tick]=useState(0);
  useEffect(()=>{
    if(!viewer.settings.playing)return;
    let frame=0;
    const draw=()=>{tick(n=>n+1);frame=requestAnimationFrame(draw);};
    frame=requestAnimationFrame(draw);return()=>cancelAnimationFrame(frame);
  },[viewer.settings.playing,viewer.geometry]);
  const g=viewer.geometry;if(!g)return null;
  const phase=modalPhase(viewer.motion.current,performance.now());
  const line=(i:number,j:number,deformed:boolean)=>{
    const point=(n:number)=>{const p=deformed?modalPosition(g.nodes[n],g.span,viewer.settings.amplitude,phase):g.nodes[n].origin;return project(p[0],p[1]);};
    const a=point(i),b=point(j);return `M ${a.x} ${a.y} L ${b.x} ${b.y}`;
  };
  return <g aria-label="Frozen modal geometry" data-mode-id={g.modeId} data-result-id={g.resultId} data-normalized="true" pointerEvents="none">
    {g.edges.map(([i,j],k)=><g key={k}><path d={line(i,j,false)} fill="none" stroke="#94a3b8" strokeDasharray="5 3" strokeWidth={1} vectorEffect="non-scaling-stroke"/><path d={line(i,j,true)} fill="none" stroke="#7c3aed" strokeWidth={2} vectorEffect="non-scaling-stroke"/></g>)}
  </g>;
}
