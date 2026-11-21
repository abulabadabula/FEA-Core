import { buildingNodeReferences } from '../../fea3d/connectedInputs.ts';
import type { FrameEndGeometry, FrameStiffnessModifiers, BuildingDefinition } from '../../../lib/backend/contracts';
import { parseModel2D, type Model2D, type Restraints } from '../../fea2d/model.ts';
import { normalizeModel, shellGeometry, type Model, type Dof } from '../../fea3d/model.ts';

export type GeometryEdit = 'move'|'multiple'|'split'|'combine';
export type GeometryEditParameters = {offset?:[number,number,number];count?:number;parts?:number;copyAssignments?:boolean};
type Node = {id:number;x:number;y:number;z?:number;restraints:Restraints|Dof[]};
type Frame = {id:number;nodes:[number,number];E?:number;A?:number;I?:number;massDensity?:number;sectionId?:string;rotation?:number;formulation?:'euler_bernoulli'|'timoshenko';releasesI?:Dof[];releasesJ?:Dof[];endGeometry?:FrameEndGeometry;stiffnessModifiers?:FrameStiffnessModifiers};
type Face = {id:number;nodes:number[]};
type Load = {id:number;target:string;patternId:number;values:number[]};
type Editable = {building?:BuildingDefinition;nodes:Node[];frames:Frame[];areas?:Face[];shells?:Face[];loads?:Load[];groups?:{id:number;name:string;objects:string[]}[];constraints?:{id:number;name:string;type:string;nodes:number[]}[]};
const EPS=1e-8;
const nextId=(items:{id:number}[])=>Math.max(0,...items.map(item=>item.id))+1;
const xyz=(n:Node)=>[n.x,n.y,n.z??0];
const distance=(a:number[],b:number[])=>Math.hypot(...a.map((v,i)=>v-b[i]));
const sameNumbers=(a:number[],b:number[])=>a.length===b.length&&a.every((v,i)=>Math.abs(v-b[i])<=EPS*Math.max(1,Math.abs(v),Math.abs(b[i])));
const hasRestraints=(node:Node)=>Array.isArray(node.restraints)?node.restraints.length>0:Object.values(node.restraints).some(Boolean);
const restraintValues=(node:Node)=>Array.isArray(node.restraints)?[...node.restraints].sort():[node.restraints.ux,node.restraints.uy,node.restraints.rz];
const sameRestraints=(a:Node,b:Node)=>JSON.stringify(restraintValues(a))===JSON.stringify(restraintValues(b));
const freeRestraints=(spatial:boolean):Node['restraints']=>spatial?[]:{ux:false,uy:false,rz:false};

export function geometricSelection(model:Model2D|Model,keys:string[]) {
  const data=model as unknown as Editable;
  return keys.length>0&&keys.every(key=>{
    const [kind,raw]=key.split(':'),id=Number(raw);
    const list=kind==='node'?data.nodes:kind==='frame'?data.frames:kind==='area'?data.areas:kind==='shell'?data.shells:undefined;
    return !!list?.some(item=>item.id===id);
  });
}

function validate<M extends Model2D|Model>(model:M):M {
  if(model.version===1)return parseModel2D(JSON.stringify(model)) as M;
  const checked=normalizeModel(model),nodes=checked.nodes;
  for(let i=0;i<nodes.length;i++)for(let j=0;j<i;j++)if(distance(xyz(nodes[i]),xyz(nodes[j]))<EPS)throw new Error(`Nodes N${nodes[i].id} and N${nodes[j].id} would coincide.`);
  const pairs=new Set<string>();
  for(const frame of checked.frames){
    const [a,b]=frame.nodes.map(id=>nodes.find(n=>n.id===id)!);
    if(distance(xyz(a),xyz(b))<EPS)throw new Error(`Frame F${frame.id} would have zero length.`);
    const key=[...frame.nodes].sort((a,b)=>a-b).join(':');if(pairs.has(key))throw new Error('The edit would duplicate a Frame.');pairs.add(key);
  }
  const faces=new Set<string>();
  for(const shell of checked.shells){
    shellGeometry(shell.nodes.map(id=>nodes.find(n=>n.id===id)!));
    const key=[...shell.nodes].sort((a,b)=>a-b).join(':');if(faces.has(key))throw new Error('The edit would duplicate a Shell.');faces.add(key);
  }
  for(const c of checked.constraints)if(c.type==='Diaphragm'&&c.nodes.length){
    const heights=c.nodes.map(id=>nodes.find(n=>n.id===id)!.z);
    if(heights.some(z=>Math.abs(z-heights[0])>EPS))throw new Error(`The edit would invalidate diaphragm ${c.name}.`);
  }
  return checked as M;
}

/** A successful call returns a new model; errors leave the input and undo history untouched. */
export function editGeometry<M extends Model2D|Model>(model:M,keys:string[],operation:GeometryEdit,parameters:GeometryEditParameters={}) {
  if(!geometricSelection(model,keys))throw new Error('Select only nodes, Frames and Area/Shell elements before opening Edit.');
  const result=structuredClone(model),data=result as unknown as Editable,source=model as unknown as Editable;
  const spatial=model.version===2,faceKind=spatial?'shell':'area',faces=data.shells??data.areas??[],sourceFaces=source.shells??source.areas??[];
  if (spatial && (model as Model).directHistory && operation !== 'move') throw new Error('Remove the direct-history definition before editing topology; hinge/mass references require explicit review.');
  if (spatial && (model as Model).materialStaticPath && operation !== 'move') throw new Error('Remove the material-static definition before editing topology; hinge and control references require explicit review.');
  if (spatial && (model as Model).unilateralAnalysis && operation !== 'move') throw new Error('Remove the axial-only definition before editing topology; explicit member behaviors will not be guessed or remapped.');
  const selected=new Set(keys),selectedFrames=source.frames.filter(f=>selected.has(`frame:${f.id}`));
  const selectedFaces=sourceFaces.filter(f=>selected.has(`${faceKind}:${f.id}`));
  const nodeIds=new Set(source.nodes.filter(n=>selected.has(`node:${n.id}`)).map(n=>n.id));
  [...selectedFrames,...selectedFaces].forEach(f=>f.nodes.forEach(id=>nodeIds.add(id)));
  let selection=[...keys];
  const addLoad=(load:Load,target:string)=>{
    data.loads??=[];const existing=data.loads.find(l=>l.target===target&&l.patternId===load.patternId);
    if(existing){if(!sameNumbers(existing.values,load.values))throw new Error('Copied loads conflict with an existing load at the reused node.');return;}
    data.loads.push({...structuredClone(load),id:nextId(data.loads),target});
  };
  if(operation==='move'||operation==='multiple'){
    const offset=parameters.offset??[0,0,0];
    if(!offset.every(Number.isFinite)||(!spatial&&offset[2]!==0))throw new Error('Enter finite offsets in the module coordinate plane.');
    if(Math.hypot(...offset)<EPS)throw new Error('Enter a nonzero offset.');
    if(operation==='move'){
      data.nodes.forEach(node=>{if(nodeIds.has(node.id)){node.x+=offset[0];node.y+=offset[1];if(spatial)node.z!+=offset[2];}});
    }else{
      const count=parameters.count??1;if(!Number.isSafeInteger(count)||count<1||count>100)throw new Error('Number of copies must be an integer from 1 to 100.');
      selection=[];
      for(let copy=1;copy<=count;copy++){
        const mapping=new Map<string,string>(),nodeMapping=new Map<number,number>();
        for(const node of source.nodes.filter(n=>nodeIds.has(n.id))){
          const point=xyz(node).map((v,i)=>v+offset[i]*copy);
          let target=data.nodes.find(n=>distance(xyz(n),point)<EPS);
          if(target){if(parameters.copyAssignments&&!sameRestraints(node,target))throw new Error(`Copied restraints conflict with existing node N${target.id}. Disable copying loads/restraints or use another offset.`);}
          else{target={...structuredClone(node),id:nextId(data.nodes),x:point[0],y:point[1],...(spatial?{z:point[2]}:{}),restraints:parameters.copyAssignments?structuredClone(node.restraints):freeRestraints(spatial)};data.nodes.push(target);}
          nodeMapping.set(node.id,target.id);mapping.set(`node:${node.id}`,`node:${target.id}`);
        }
        for(const frame of selectedFrames){const next={...structuredClone(frame),id:nextId(data.frames),nodes:frame.nodes.map(id=>nodeMapping.get(id)!) as [number,number]};data.frames.push(next);mapping.set(`frame:${frame.id}`,`frame:${next.id}`);}
        for(const face of selectedFaces){const next={...structuredClone(face),id:nextId(faces),nodes:face.nodes.map(id=>nodeMapping.get(id)!)};faces.push(next);mapping.set(`${faceKind}:${face.id}`,`${faceKind}:${next.id}`);}
        if(parameters.copyAssignments)for(const load of source.loads??[]){const target=mapping.get(load.target);if(target)addLoad(load,target);}
        keys.forEach(key=>selection.push(mapping.get(key)!));
      }
    }
  }else{
    if(spatial&&selectedFrames.some(f=>f.endGeometry))throw new Error('Split/Combine of explicit rigid end geometry requires editing those end definitions first.');
    if(keys.some(key=>!key.startsWith('frame:')))throw new Error('Select only Frames for Split Frame or Combine Frame.');
    if(operation==='split'){
      const parts=parameters.parts??2;if(!Number.isSafeInteger(parts)||parts<2||parts>100)throw new Error('Number of segments must be an integer from 2 to 100.');
      selection=[];
      for(const frame of selectedFrames){
        const [a,b]=frame.nodes.map(id=>source.nodes.find(n=>n.id===id)!),start=xyz(a),end=xyz(b),ids=[a.id];
        for(let i=1;i<parts;i++){
          const point=start.map((v,j)=>v+(end[j]-v)*i/parts);let node=data.nodes.find(n=>distance(xyz(n),point)<EPS);
          if(!node){node={id:nextId(data.nodes),x:point[0],y:point[1],...(spatial?{z:point[2]}:{}),restraints:freeRestraints(spatial)};data.nodes.push(node);}ids.push(node.id);
        }
        ids.push(b.id);
        const segments:Frame[]=[];
        for(let i=0;i<parts;i++){
          const next={...structuredClone(frame),id:i===0?frame.id:nextId(data.frames),nodes:[ids[i],ids[i+1]] as [number,number],...(spatial||frame.releasesI!==undefined||frame.releasesJ!==undefined?{releasesI:i===0?[...(frame.releasesI??[])]:[],releasesJ:i===parts-1?[...(frame.releasesJ??[])]:[]}:{})};
          if(i===0)data.frames[data.frames.findIndex(f=>f.id===frame.id)]=next;else data.frames.push(next);segments.push(next);selection.push(`frame:${next.id}`);
        }
        for(const load of source.loads??[])if(load.target===`frame:${frame.id}`)for(const segment of segments.slice(1))addLoad(load,`frame:${segment.id}`);
        data.groups?.forEach(group=>{if(group.objects.includes(`frame:${frame.id}`))group.objects=[...new Set(group.objects.flatMap(key=>key===`frame:${frame.id}`?segments.map(s=>`frame:${s.id}`):[key]))];});
      }
    }else{
      if(selectedFrames.length<2)throw new Error('Select at least two connected, collinear Frames.');
      const adjacency=new Map<number,Frame[]>();selectedFrames.forEach(f=>f.nodes.forEach(id=>adjacency.set(id,[...(adjacency.get(id)??[]),f])));
      const ends=[...adjacency.keys()].filter(id=>adjacency.get(id)!.length===1);
      if(ends.length!==2||[...adjacency.values()].some(list=>list.length>2))throw new Error('Frames must form one open chain without branches.');
      const path=[ends[0]],ordered:Frame[]=[],visited=new Set<number>();
      while(true){const frame=adjacency.get(path[path.length-1])!.find(f=>!visited.has(f.id));if(!frame)break;visited.add(frame.id);ordered.push(frame);path.push(frame.nodes.find(id=>id!==path[path.length-1])!);}
      if(visited.size!==selectedFrames.length)throw new Error('Selected Frames are disconnected.');
      if(path.indexOf(selectedFrames[0].nodes[0])>path.indexOf(selectedFrames[0].nodes[1])){path.reverse();ordered.reverse();}
      const origin=xyz(source.nodes.find(n=>n.id===path[0])!),finish=xyz(source.nodes.find(n=>n.id===path[path.length-1])!),direction=finish.map((v,i)=>v-origin[i]),length=Math.hypot(...direction);
      if(length<EPS)throw new Error('The combined Frame would have zero length.');
      let previous=-Infinity;
      for(const id of path){const p=xyz(source.nodes.find(n=>n.id===id)!),t=p.reduce((sum,v,i)=>sum+(v-origin[i])*direction[i],0)/(length*length);if(distance(p,origin.map((v,i)=>v+direction[i]*t))>EPS*Math.max(1,length)||t<=previous)throw new Error('Frames must be collinear and must not overlap.');previous=t;}
      const interior=path.slice(1,-1),frameIds=new Set(selectedFrames.map(f=>f.id));
      for(const id of interior){
        const node=source.nodes.find(n=>n.id===id)!;
        if(hasRestraints(node)||(source.loads??[]).some(l=>l.target===`node:${id}`)||source.frames.some(f=>!frameIds.has(f.id)&&f.nodes.includes(id))||sourceFaces.some(f=>f.nodes.includes(id))||source.constraints?.some(c=>c.nodes.includes(id))||source.groups?.some(g=>g.objects.includes(`node:${id}`))||(spatial&&buildingNodeReferences(model as Model).includes(`node:${id}`))||(spatial&&(model as Model).historyDefinitions?.some(h=>h.mass.nodal?.some(m=>m.node_id===`node:${id}`)))||(spatial&&(model as Model).modalAnalysis?.mass.nodal?.some(m=>m.node_id===`node:${id}`)))throw new Error(`Interior node N${id} has restraints, loads or other references; combining would disconnect them.`);
      }
      const signatures=(id:number)=>(source.loads??[]).filter(l=>l.target===`frame:${id}`).sort((a,b)=>a.patternId-b.patternId).map(l=>({patternId:l.patternId,values:l.values}));
      const first=selectedFrames[0],referenceLoads=signatures(first.id),rotation=(frame:Frame,index:number)=>frame.nodes[0]===path[index]?(frame.rotation??0):-(frame.rotation??0);
      const referenceRotation=rotation(ordered[0],0);
      for(let i=0;i<ordered.length;i++){
        const frame=ordered[i],forward=frame.nodes[0]===path[i];
        if(spatial?(frame.sectionId!==first.sectionId||(frame.formulation??'euler_bernoulli')!==(first.formulation??'euler_bernoulli')||Math.abs(rotation(frame,i)-referenceRotation)>EPS):!sameNumbers([frame.E!,frame.A!,frame.I!],[first.E!,first.A!,first.I!]))throw new Error('Frame material, section or local-axis properties differ.');
        if((i>0&&(forward?frame.releasesI:frame.releasesJ)?.length)||(i<ordered.length-1&&(forward?frame.releasesJ:frame.releasesI)?.length))throw new Error('An interior end release cannot be removed by Combine Frame.');
        if(spatial&&JSON.stringify(frame.stiffnessModifiers)!==JSON.stringify(first.stiffnessModifiers))throw new Error('Effective stiffness definitions differ; combining would lose their basis or factors.');
        if(!spatial&&frame.massDensity!==first.massDensity)throw new Error('Frame mass densities differ.');
        const loads=signatures(frame.id);if(loads.length!==referenceLoads.length||loads.some((l,index)=>l.patternId!==referenceLoads[index].patternId||!sameNumbers(l.values,referenceLoads[index].values)))throw new Error('Uniform loads differ along the chain; combining would lose their distribution.');
      }
      for(const group of data.groups??[]){const count=selectedFrames.filter(f=>group.objects.includes(`frame:${f.id}`)).length;if(count&&count!==selectedFrames.length)throw new Error(`Group ${group.name} contains only part of this chain.`);}
      const start=ordered[0],last=ordered[ordered.length-1],merged={...structuredClone(first),nodes:[path[0],path[path.length-1]] as [number,number]};
      if(spatial)merged.rotation=referenceRotation;
      if(spatial||ordered.some(f=>f.releasesI!==undefined||f.releasesJ!==undefined)){merged.releasesI=[...(start.nodes[0]===path[0]?start.releasesI??[]:start.releasesJ??[])];merged.releasesJ=[...(last.nodes[1]===path[path.length-1]?last.releasesJ??[]:last.releasesI??[])];}
      data.frames=data.frames.filter(f=>!frameIds.has(f.id));data.frames.push(merged);data.nodes=data.nodes.filter(n=>!interior.includes(n.id));
      if(data.loads)data.loads=data.loads.filter(l=>!selectedFrames.some(f=>f.id!==first.id&&l.target===`frame:${f.id}`));
      data.groups?.forEach(group=>{group.objects=[...new Set(group.objects.map(key=>selected.has(key)?`frame:${merged.id}`:key))];});
      selection=[`frame:${merged.id}`];
    }
  }
  return {model:validate(result),selection:[...new Set(selection)]};
}
