import type { Model } from './model.ts';

export const frameFactors=['axial','torsion','bending_y','bending_z','shear_y','shear_z'] as const;
export const surfaceFactors=['membrane_x','membrane_y','membrane_xy','bending_x','bending_y','bending_xy','shear_xz','shear_yz'] as const;
const finite=(v:unknown):v is number=>typeof v==='number'&&Number.isFinite(v);
const identifier=(v:unknown)=>typeof v==='string'&&!!v.trim()&&v.length<=128;
export function buildingNodeReferences(model:Model):string[]{return model.building?.stories.flatMap(s=>[s.reference_node_id,...s.drift_pairs.flatMap(p=>[p.top_node_id,p.bottom_node_id])])??[];}
export function validateConnectedInputs(model:Model,removed?:Set<string>){
  if(removed){
    const refs=[...buildingNodeReferences(model),...(model.building?.stories.map(s=>s.diaphragm_id)??[]),...(model.building?.piers?.flatMap(p=>p.element_ids)??[]),...model.constraints.flatMap(c=>c.referenceNodeId===undefined?[]:[`node:${c.referenceNodeId}`])];
    if(refs.some(id=>removed.has(id)))throw new Error('This selection is referenced by a spatial constraint or building definition. Edit those explicit references before deleting.');
    return;
  }
  for(const c of model.constraints){
    if(c.referenceNodeId!==undefined&&(!Number.isSafeInteger(c.referenceNodeId)||!model.nodes.some(n=>n.id===c.referenceNodeId)||(c.nodes.length>0&&!c.nodes.includes(c.referenceNodeId))||c.type==='Equal'))throw new Error(`Constraint ${c.name}: choose an existing reference node inside the Body/Diaphragm group.`);
  }
  for(const element of [...model.frames,...model.shells]){
    const m=element.stiffnessModifiers;
    if(m!==undefined){
      if(!m||typeof m.basis!=='string'||!m.basis.trim()||m.basis.length>512)throw new Error('Effective stiffness requires an explicit, nonblank basis.');
      const fields='rotation'in element?frameFactors:surfaceFactors;
      if(Object.keys(m).some(k=>!['kind','basis',...fields].includes(k)))throw new Error('Unknown effective stiffness factor.');
      if(m.kind!==undefined&&m.kind!==('rotation'in element?'frame':'surface'))throw new Error('Effective stiffness kind differs from the element.');
      for(const key of fields){const v=(m as unknown as Record<string,unknown>)[key];if(v!==undefined&&(!finite(v)||v<=0||v>1))throw new Error(`Effective stiffness ${key} must be greater than zero and at most one.`);}
    }
  }
  for(const frame of model.frames){
    const g=frame.endGeometry;if(g===undefined)continue;
    if(!g||Object.keys(g).some(k=>!['offset_i','offset_j','rigid_length_i','rigid_length_j'].includes(k)))throw new Error('Unknown rigid end geometry field.');
    for(const v of [g.offset_i,g.offset_j])if(v!==undefined&&(!Array.isArray(v)||v.length!==3||!v.every(finite)))throw new Error('Rigid offsets require three finite global metres.');
    for(const v of [g.rigid_length_i,g.rigid_length_j])if(v!==undefined&&(!finite(v)||v<0))throw new Error('Rigid end lengths must be finite and nonnegative.');
    const [a,b]=frame.nodes.map(id=>model.nodes.find(n=>n.id===id)!);
    const length=Math.hypot(...(['x','y','z'] as const).map((axis,i)=>b[axis]+(g.offset_j?.[i]??0)-a[axis]-(g.offset_i?.[i]??0)));
    if(length<=(g.rigid_length_i??0)+(g.rigid_length_j??0))throw new Error('Rigid end zones must leave a positive elastic length.');
  }
  const b=model.building;if(b===undefined)return;
  if(!b||!identifier(b.id)||!finite(b.base_elevation)||!Array.isArray(b.stories)||!b.stories.length||b.stories.length>100)throw new Error('Building requires an ID, finite base elevation and one to 100 explicit stories.');
  if(new Set(b.stories.map(s=>s.id)).size!==b.stories.length)throw new Error('Building story IDs must be unique.');
  let previous=b.base_elevation;
  const node=(id:string)=>model.nodes.find(n=>`node:${n.id}`===id);
  for(const s of b.stories){
    if(!identifier(s.id)||!finite(s.elevation)||s.elevation<=previous||!node(s.reference_node_id)||!model.constraints.some(c=>`constraint:${c.id}`===s.diaphragm_id&&c.type==='Diaphragm')||!Array.isArray(s.drift_pairs)||!s.drift_pairs.length||s.drift_pairs.length>256)throw new Error('Each increasing story needs existing physical nodes, an XY diaphragm and explicit drift pairs.');
    if(s.origin_xy!==undefined&&(!Array.isArray(s.origin_xy)||s.origin_xy.length!==2||!s.origin_xy.every(finite)))throw new Error('Story moment origin requires finite global XY metres.');
    if(new Set(s.drift_pairs.map(p=>p.id)).size!==s.drift_pairs.length||s.drift_pairs.some(p=>!identifier(p.id)||!node(p.top_node_id)||!node(p.bottom_node_id)))throw new Error('Drift pairs require unique IDs and existing top/bottom nodes.');
    previous=s.elevation;
  }
  const piers=b.piers??[];
  if(!Array.isArray(piers)||piers.length>2000||new Set(piers.map(p=>p.id)).size!==piers.length)throw new Error('Pier IDs must be unique.');
  const used=new Set<string>();
  for(const p of piers){if(!identifier(p.id)||!b.stories.some(s=>s.id===p.story_id)||!Array.isArray(p.element_ids)||!p.element_ids.length||new Set(p.element_ids).size!==p.element_ids.length||p.element_ids.some(id=>!model.shells.some(s=>`shell:${s.id}`===id)||used.has(id)))throw new Error('Each pier needs an existing story and distinct shell elements.');for(const id of p.element_ids)used.add(id);}
}
