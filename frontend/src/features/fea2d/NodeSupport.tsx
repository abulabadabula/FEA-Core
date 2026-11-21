import type { Restraints } from './model';

export function NodeSupport({x,y,restraints:r}: {x:number;y:number;restraints:Restraints}) {
  if(!r.ux&&!r.uy&&!r.rz)return null;
  const roller=r.ux!==r.uy;
  return <g pointerEvents="none" data-testid="node-support" data-slide-axis={roller?(r.uy?'X':'Y'):undefined}>
    {(r.ux||r.uy)&&<g transform={`translate(${x} ${y}) rotate(${r.ux&&!r.uy?-90:0})`}>
      <path d="M 0 6 L -9 19 L 9 19 Z" fill={r.rz?'#16a34a':'white'} stroke="#16a34a" strokeWidth="2"/>
      {roller&&<><circle cx="-5" cy="23" r="2.5" fill="white" stroke="#16a34a" strokeWidth="1.5"/><circle cx="5" cy="23" r="2.5" fill="white" stroke="#16a34a" strokeWidth="1.5"/></>}
      <path d={`M -13 ${roller?28:22} H 13`} stroke="#16a34a" strokeWidth="1.5"/>
    </g>}
    {r.rz&&!r.ux&&!r.uy&&<rect x={x-8} y={y-8} width="16" height="16" fill="none" stroke="#16a34a"/>}
  </g>;
}
