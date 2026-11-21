import { previewPoints, type DrawingPoint, type DrawingCandidate } from './drawingFeedback';

/** Can be embedded in a model-space SVG or a screen-space viewport overlay. */
export function DrawingFeedback({ points, pointer, candidate, area, pixelScale=1 }: {
  points: DrawingPoint[]; pointer: DrawingPoint | null; candidate?: DrawingCandidate;
  area: boolean; pixelScale?: number;
}) {
  const boundary=previewPoints(points,candidate??pointer,area);
  return <g pointerEvents="none" aria-hidden="true">
    {boundary.length>1&&<polyline data-testid="drawing-preview" points={boundary.map(p=>`${p.x},${p.y}`).join(' ')} fill={area?'#f9731610':'none'} stroke="#f97316" strokeWidth="2" strokeDasharray="6 4" vectorEffect="non-scaling-stroke"/>}
    {candidate&&<g data-testid="drawing-node-highlight" data-node-id={candidate.id}>
      <circle cx={candidate.x} cy={candidate.y} r={10/pixelScale} fill="#f9731630" stroke="#f97316" strokeWidth="2" vectorEffect="non-scaling-stroke"/>
      <circle cx={candidate.x} cy={candidate.y} r={4/pixelScale} fill="#f97316"/>
    </g>}
  </g>;
}
