import { componentArrow, componentText, loadComponents, momentArc, LOAD_COLOR } from '@/features/fea/shared/loadDisplay';
import { LoadValueLabel } from '@/features/fea/shared/LoadValueLabel';
import type { Load2D } from './definitions';

export function LoadSymbols({load,anchor,showLabels}: {load:Load2D;anchor:{x:number;y:number};showLabels:boolean}) {
  const kind=load.target.split(':')[0] as 'node'|'frame'|'area';
  const origin={x:anchor.x,y:-anchor.y,z:0};
  return <g pointerEvents="none" aria-label={`Load L${load.id}`}>
    {loadComponents(load.values,2,kind).map(component=>{
      const key=`${component.kind}-${component.axis}`;
      if(component.kind==='moment'){
        const points=momentArc(origin,component.axis,component.value,19);
        return <g key={key} data-testid="load-component" data-axis={component.axis} data-kind="moment">
          <polyline points={points.map(p=>`${p.x},${-p.y}`).join(' ')} fill="none" stroke={LOAD_COLOR} strokeWidth="2" markerEnd="url(#fea2d-load-arrow)"/>
        </g>;
      }
      const {tail,tip}=componentArrow(origin,component.axis,component.value,40);
      return <g key={key} data-testid="load-component" data-axis={component.axis} data-kind="force">
        <line x1={tail.x} y1={-tail.y} x2={tip.x} y2={-tip.y} stroke={LOAD_COLOR} strokeWidth="2" markerEnd="url(#fea2d-load-arrow)"/>
      </g>;
    })}
    {showLabels&&loadComponents(load.values,2,kind).length>0&&<LoadValueLabel source={{id:`L${load.id}`,...anchor,lines:loadComponents(load.values,2,kind).map(c=>`L${load.id} · ${componentText(c)}`)}} position={{x:anchor.x+24,y:anchor.y+12}}/>}
  </g>;
}
