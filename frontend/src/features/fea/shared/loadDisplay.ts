export type LoadAxis = 'X'|'Y'|'Z';
export type LoadComponent = {axis:LoadAxis;kind:'force'|'moment';value:number;label:string;unit:string};
export type LoadPoint = {x:number;y:number;z:number};
const AXES:LoadAxis[]=['X','Y','Z'];
export const LOAD_COLOR='#dc2626';

/** Display components directly; never turn them into a resultant vector or change stored values. */
export function loadComponents(values:readonly number[],dimension:2|3,target:'node'|'frame'|'area'|'shell'):LoadComponent[] {
  const components:LoadComponent[]=[];
  const unit=target==='node'?'kN':target==='frame'?'kN/m':target==='area'?'kN/m³':'kN/m²';
  for(let i=0;i<dimension;i++){
    const value=values[i];
    if(Number.isFinite(value)&&value!==0)components.push({axis:AXES[i],kind:'force',value,label:`${target==='node'?'F':target==='area'?'b':'q'}${AXES[i]}`,unit});
  }
  if(target==='node')for(let i=0;i<(dimension===2?1:3);i++){
    const axis=dimension===2?'Z':AXES[i],value=values[dimension===2?2:i+3];
    if(Number.isFinite(value)&&value!==0)components.push({axis,kind:'moment',value,label:`M${axis}`,unit:'kN·m'});
  }
  return components;
}

export function componentText(component:LoadComponent) {
  return `${component.label} = ${component.value>0?'+':''}${Number(component.value.toPrecision(6))} ${component.unit}`;
}

export function componentArrow(anchor:LoadPoint,axis:LoadAxis,value:number,length:number) {
  const direction={x:0,y:0,z:0};direction[axis.toLowerCase() as 'x'|'y'|'z']=Math.sign(value);
  return {tip:{...anchor},tail:{x:anchor.x-direction.x*length,y:anchor.y-direction.y*length,z:anchor.z-direction.z*length},direction};
}

/** Increasing angles follow the right-hand rule about the requested global axis. */
export function momentArc(anchor:LoadPoint,axis:LoadAxis,value:number,radius:number) {
  const basis=axis==='X'?[[0,1,0],[0,0,1]]:axis==='Y'?[[0,0,1],[1,0,0]]:[[1,0,0],[0,1,0]];
  return Array.from({length:25},(_,i)=>{
    const angle=Math.sign(value)*(-Math.PI/4+i/24*Math.PI*1.5),c=Math.cos(angle)*radius,s=Math.sin(angle)*radius;
    return {x:anchor.x+basis[0][0]*c+basis[1][0]*s,y:anchor.y+basis[0][1]*c+basis[1][1]*s,z:anchor.z+basis[0][2]*c+basis[1][2]*s};
  });
}
