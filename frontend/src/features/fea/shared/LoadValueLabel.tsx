import { LOAD_COLOR } from './loadDisplay';
import { labelSize, type LoadLabelSource } from './loadLabelLayout';
export function LoadValueLabel({source,position}: {source:LoadLabelSource;position:{x:number;y:number}}) {
  const size=labelSize(source.lines);
  return <g pointerEvents="none" data-testid="load-value-label" aria-label={`Load ${source.id} components`}>
    <line x1={source.x} y1={source.y} x2={position.x<source.x?position.x+size.width:position.x} y2={position.y+8} stroke={LOAD_COLOR} strokeWidth="1" strokeDasharray="3 3"/>
    <rect x={position.x} y={position.y} width={size.width} height={size.height} rx="3" fill="white" fillOpacity="0.9" stroke="#fecaca" strokeWidth="0.7"/>
    {source.lines.map((line,i)=><text key={i} x={position.x+6} y={position.y+15+i*16} fontSize="11" fill={LOAD_COLOR}>{line}</text>)}
  </g>;
}
