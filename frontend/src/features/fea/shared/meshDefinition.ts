import type { AnalysisMesh, MeshSettings, RectangularOpening } from '../../../lib/backend/contracts.ts';

export type MeshRegion = { id: number; openings?: RectangularOpening[] };
export type MeshEditable = { meshSettings?: MeshSettings; areas?: MeshRegion[]; shells?: MeshRegion[] };

export function validateOpenings(rows: RectangularOpening[] | undefined) {
  if (rows === undefined) return;
  if (!Array.isArray(rows) || rows.length > 32 || new Set(rows.map(r => r.id)).size !== rows.length || rows.some(r =>
    typeof r.id !== 'string' || !r.id.trim() || r.id.length > 128 ||
    ![r.u_min_m,r.u_max_m,r.v_min_m,r.v_max_m].every(Number.isFinite) ||
    r.u_min_m < 0 || r.v_min_m < 0 || r.u_max_m <= r.u_min_m || r.v_max_m <= r.v_min_m)) throw new Error('Invalid rectangular opening bounds or IDs.');
}

export function validateMeshDefinition(model: MeshEditable) {
  const s=model.meshSettings;
  if (s && (s.generator !== 'generate' || s.generator_version !== 'structured-cartesian/1' ||
    !Number.isFinite(s.target_size_m) || (s.target_size_m ?? 0) <= 0 ||
    !Number.isSafeInteger(s.seed ?? 0) || (s.seed ?? 0) < 0 || (s.seed ?? 0) > 2147483647 ||
    (s.generation?.output_topology ?? 'plane4') !== 'plane4')) throw new Error('Use a positive Cartesian mesh size and an integer seed.');
  for (const region of [...(model.areas ?? []),...(model.shells ?? [])]) validateOpenings(region.openings);
}

export function editMeshDefinition<T extends MeshEditable>(model: T, settings: MeshSettings, entity: number | undefined, openings: RectangularOpening[]): T {
  const next=structuredClone(model);
  next.meshSettings=structuredClone(settings);
  if (entity !== undefined) {
    const region=(next.areas ?? next.shells ?? []).find(r=>r.id===entity);
    if (!region) throw new Error('Select an existing area or shell.');
    if (openings.length) region.openings=structuredClone(openings); else delete region.openings;
  }
  validateMeshDefinition(next);
  return next;
}

export function meshPreviewLines(mesh: AnalysisMesh) {
  const nodes=new Map(mesh.nodes.map(n=>[n.analysis_id,n.coordinates]));
  const original=new Map(mesh.generation?.element_sources.map(e=>[e.generated_id,e.source_id]) ?? mesh.elements.map(e=>[e.source_id,e.source_id]));
  const parents=new Map(mesh.elements.map(e=>[e.analysis_id,original.get(e.source_id) ?? e.source_id]));
  return mesh.edges.map(edge=>{
    const a=nodes.get(edge.node_ids[0]),b=nodes.get(edge.node_ids[1]);
    if(!a||!b)throw new Error('Invalid frozen mesh edge mapping.');
    return { id:edge.edge_id,a,b,analysisIds:[...(edge.plane_element_ids??[]),...(edge.member_element_ids??[])],sourceIds:[...new Set([...(edge.plane_element_ids??[]),...(edge.member_element_ids??[])].map(id=>parents.get(id) ?? id))] };
  });
}

// Source display only. These loops never become analysis elements.
export function cartesianOpeningLoops(points: number[][], openings: RectangularOpening[] = []) {
  if(!openings.length)return [];
  validateOpenings(openings);
  if(points.length!==4)throw new Error('Openings require four ordered Cartesian corners.');
  const [p0,p1,p2,p3]=points;
  const u=p1.map((x,k)=>x-p0[k]),v=p3.map((x,k)=>x-p0[k]);
  const ua=u.flatMap((x,k)=>x!==0?[k]:[]),va=v.flatMap((x,k)=>x!==0?[k]:[]);
  if(ua.length!==1||va.length!==1||ua[0]===va[0]||p2.some((x,k)=>x!==(k===ua[0]?p1[k]:p3[k])))throw new Error('Only Cartesian rectangular openings can be displayed.');
  const width=Math.abs(u[ua[0]]),height=Math.abs(v[va[0]]);
  return openings.map((h,index)=>{
    if(h.u_min_m<=0||h.v_min_m<=0||h.u_max_m>=width||h.v_max_m>=height)throw new Error('Opening must be strictly inside its rectangle.');
    if(openings.slice(0,index).some(other=>!(h.u_max_m<other.u_min_m||h.u_min_m>other.u_max_m||h.v_max_m<other.v_min_m||h.v_min_m>other.v_max_m)))throw new Error('Openings must be separated.');
    return [[h.u_min_m,h.v_min_m],[h.u_max_m,h.v_min_m],[h.u_max_m,h.v_max_m],[h.u_min_m,h.v_max_m]].map(([x,y])=>p0.map((p,k)=>p+u[k]*x/width+v[k]*y/height));
  });
}

export function sourceAreaPath(points: number[][], openings: RectangularOpening[] | undefined, project:(p:number[])=>{x:number;y:number}) {
  const outer=points.map(project);
  const path=(loop:{x:number;y:number}[])=>loop.map((p,i)=>`${i?'L':'M'}${p.x},${p.y}`).join(' ')+' Z';
  try{return {path:[outer,...cartesianOpeningLoops(points,openings).map(loop=>loop.map(project))].map(path).join(' '),valid:true};}
  catch{return {path:path(outer),valid:false};}
}
