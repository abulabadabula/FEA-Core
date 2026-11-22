import { useMemo, useState } from 'react';
import type { ResultField } from '@/lib/backend/contracts';
import { ResultLayer } from './ResultLayer';
import type { Point3, ResultScene } from './resultGeometry';
import { displayNumber, displayUnit, resultComponentLabel, resultFieldLabel } from './resultLabels';

export function ResultPreview({ scene, probe, onProbe }: { scene: ResultScene; probe: ResultField | null; onProbe: (row: ResultField) => void }) {
  const spatial = scene.bounds.some(p => p[2] !== scene.bounds[0]?.[2]);
  const [chosen, setProjection] = useState('');
  const orientation = chosen || (spatial ? 'ISO' : 'XY');
  const project = useMemo(() => {
    const planar = (p: Point3): [number, number] => orientation === 'ISO' ? [(p[0] - p[1]) * .8660254, (p[0] + p[1]) * .5 - p[2]] : orientation === 'XZ' ? [p[0], -p[2]] : orientation === 'YZ' ? [p[1], -p[2]] : [p[0], -p[1]];
    const points = scene.bounds.map(planar), lo = [Infinity, Infinity], hi = [-Infinity, -Infinity];
    for (const p of points) for (let i = 0; i < 2; i++) { lo[i] = Math.min(lo[i], p[i]); hi[i] = Math.max(hi[i], p[i]); }
    if (!points.length) { lo.fill(0); hi.fill(1); }
    const width = Math.max(hi[0] - lo[0], 1e-12), height = Math.max(hi[1] - lo[1], 1e-12), scale = Math.min(620 / width, 270 / height);
    return (p: Point3) => { const point = planar(p); return { x: 360 + (point[0] - (lo[0] + hi[0]) / 2) * scale, y: 170 + (point[1] - (lo[1] + hi[1]) / 2) * scale }; };
  }, [scene, orientation]);
  const s = scene.settings, deformation = s.mode === 'deformation', unit = displayUnit(scene.unit);
  const title = deformation ? 'Deflected shape' : s.mode === 'diagram' ? `${resultFieldLabel(s.field)} diagram` : `${resultFieldLabel(s.field)} — sampled values`;
  const vector = deformation && s.component === 'vector';
  const finite = scene.markers.filter(marker => marker.value !== null);
  const minimum = finite.reduce<(typeof finite)[number] | null>((best, value) => !best || value.value! < best.value! ? value : best, null);
  const maximum = finite.reduce<(typeof finite)[number] | null>((best, value) => !best || value.value! > best.value! ? value : best, null);
  return <figure aria-label="Result graph preview" className="space-y-2 overflow-hidden rounded border bg-white p-3 text-slate-900">
    <figcaption className="flex flex-wrap items-start justify-between gap-2"><div><h4 className="font-semibold">{title}</h4><p className="text-xs">{s.caseId} · {resultComponentLabel(s.component)} · values in {unit.label}</p></div><label className="text-xs">Projection <select aria-label="Result preview projection" className="rounded border p-1" value={orientation} onChange={e => setProjection(e.target.value)}>{['XY', 'XZ', 'YZ', 'ISO'].map(view => <option key={view}>{view}</option>)}</select></label></figcaption>
    <div className="flex flex-wrap gap-x-5 gap-y-1 text-xs"><span><span className="mr-1 inline-block w-7 border-t border-dashed border-slate-400"/>Gray dashed: saved original model</span><span><span className="mr-1 inline-block w-7 border-t-2 border-violet-600"/>Purple: {deformation ? 'deflected member samples' : 'result diagram samples'}</span></div>
    <p className="text-xs">{deformation ? `Drawing magnification ${s.scale}× · values are actual displacements in ${unit.label}` : s.mode === 'diagram' ? `Offset along local ${s.ordinate} · red positive / blue negative · values in ${unit.label}` : 'Raw integration-point samples · no smoothing · red positive / blue negative'}</p>
    <svg aria-label={`${title} preview`} viewBox="0 0 720 350" className="h-auto max-h-80 w-full rounded bg-slate-50">
      <ResultLayer scene={scene} project={project} probe={probe} onProbe={onProbe}/>
      {maximum && <g pointerEvents="none"><text x={Math.min(540, Math.max(10, project(maximum.position).x + 9))} y={Math.max(15, project(maximum.position).y - 12)} fontSize="12" fill="#991b1b" stroke="white" strokeWidth="4" paintOrder="stroke">Max {displayNumber(maximum.value, unit.factor)} {unit.label}</text></g>}
      {minimum && minimum.id !== maximum?.id && <text pointerEvents="none" x={Math.min(540, Math.max(10, project(minimum.position).x + 9))} y={Math.min(337, project(minimum.position).y + 20)} fontSize="12" fill="#1e40af" stroke="white" strokeWidth="4" paintOrder="stroke">Min {displayNumber(minimum.value, unit.factor)} {unit.label}</text>}
      <text x="12" y="338" fontSize="11" fill="#475569">{orientation} projection · geometry in metres</text>
    </svg>

    <p className="text-xs">{deformation ? `Deformation is magnified ${s.scale}× to make it visible. The numbers are actual displacements; magnification only changes the drawing.` : s.mode === 'diagram' ? `Diagram offsets follow the frozen member's local ${s.ordinate} axis. Display scale ${s.scale}%; offsets are a drawing convention, not displacement.` : 'Colors represent raw integration-point samples. They are not a smoothed stress contour.'}</p>
    <p className="text-xs">{vector ? 'Color shows displacement magnitude: pale red is smaller, dark red is larger.' : 'Red points are positive; blue points are negative; pale points are near zero.'} Missing values are hollow/gray. Select a point for exact values.</p>
    {!scene.markers.length && <p role="status">This selection has no available samples with coordinates. Choose another component or inspect its data table.</p>}
  </figure>;
}
