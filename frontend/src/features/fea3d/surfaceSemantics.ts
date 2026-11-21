import type { Load3D, Node3D } from './model.ts';

type Vector = [number, number, number];
const subtract = (a: Node3D, b: Node3D): Vector => [a.x-b.x,a.y-b.y,a.z-b.z];
const cross = (a: Vector,b: Vector): Vector => [a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];
const unit = (v: Vector): Vector => {
  const length=Math.hypot(...v);
  if (!Number.isFinite(length) || length < 1e-12) throw new Error('Ordered surface axes are undefined for this boundary.');
  return v.map(x=>x/length) as Vector;
};

// Display metadata only; the frozen server compiler remains authoritative for geometry.
export function orderedSurfaceAxes(points: Node3D[]): [Vector, Vector, Vector] {
  if (points.length<3 || points.some(p=>!p)) throw new Error('Surface boundary nodes are missing.');
  const x=unit(subtract(points[1],points[0]));
  const normal=unit(cross(x,subtract(points[points.length-1],points[0])));
  return [x,cross(normal,x),normal];
}

export function validateSurfaceLoad(load: Load3D) {
  if (load.kind !== undefined && !['surface_traction','normal_pressure'].includes(load.kind)) throw new Error('Invalid surface load kind.');
  if (load.coordinateSystem !== undefined && !['global','local'].includes(load.coordinateSystem)) throw new Error('Invalid load coordinate system.');
  if (!load.target.startsWith('shell:')) {
    if (load.kind !== undefined || load.coordinateSystem !== undefined) throw new Error('Surface load options require a shell target.');
    return;
  }
  if (load.values.slice(3).some(v=>v!==0)) throw new Error('Distributed surface moments are unsupported.');
  if (load.kind==='normal_pressure' && (load.coordinateSystem==='global' || load.values.slice(1).some(v=>v!==0))) throw new Error('Normal pressure uses local minus-normal and one scalar value.');
}

export function surfaceLoadVector(load: Load3D, points: Node3D[]): number[] {
  if (load.kind!=='normal_pressure' && load.coordinateSystem!=='local') return load.values;
  const axes=orderedSurfaceAxes(points);
  const local=load.kind==='normal_pressure'?[0,0,-load.values[0]]:load.values.slice(0,3);
  return [0,1,2].map(i=>local.reduce((sum,value,j)=>sum+value*axes[j][i],0)).concat([0,0,0]);
}
