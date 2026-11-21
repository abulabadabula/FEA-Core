import type { Node3D } from './model';
import { orderedSurfaceAxes } from './surfaceSemantics';

export function SurfaceGeometryInfo({points}: {points: Node3D[]}) {
  try {
    const axes=orderedSurfaceAxes(points);
    return <div aria-label="Ordered surface axes" className="space-y-1 text-xs">
      {axes.map((axis,i)=><p key={i}>{['Local x','Local y','Ordered normal'][i]}: ({axis.map(v=>Number(v.toPrecision(6))).join(', ')})</p>)}
      <p>Analysis supports explicit matching Cartesian-plane meshes. Adini thin behavior requires rectangles; a rendered surface does not establish analysis support.</p>
    </div>;
  } catch(error) {
    return <p role="status">{(error as Error).message}</p>;
  }
}
