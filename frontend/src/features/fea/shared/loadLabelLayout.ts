export type LoadLabelSource={id:string;x:number;y:number;lines:string[]};
export function labelSize(lines:string[]) {return {width:Math.max(...lines.map(line=>line.length),1)*6.2+12,height:lines.length*16+8};}
export function layoutLoadLabels(sources:LoadLabelSource[],width:number,height:number) {
  const placed:{x:number;y:number;width:number;height:number}[]=[];
  return sources.map(source=>{
    const size=labelSize(source.lines);
    const candidates=[{x:source.x+24,y:source.y+12},{x:source.x-size.width-24,y:source.y+12},{x:source.x+24,y:source.y-size.height-12},{x:source.x-size.width/2,y:source.y-size.height-24}];
    for(let i=1;i<=sources.length;i++)candidates.push({x:source.x+24,y:source.y+12+i*(size.height+8)});
    const boxes=candidates.map(p=>({...size,x:Math.max(4,Math.min(p.x,width-size.width-4)),y:Math.max(4,Math.min(p.y,height-size.height-4))}));
    const overlaps=(a:typeof boxes[number],b:typeof boxes[number])=>a.x<b.x+b.width+6&&a.x+a.width+6>b.x&&a.y<b.y+b.height+6&&a.y+a.height+6>b.y;
    const box=boxes.find(a=>!placed.some(b=>overlaps(a,b)))??boxes[0];placed.push(box);
    return {...source,box};
  });
}
