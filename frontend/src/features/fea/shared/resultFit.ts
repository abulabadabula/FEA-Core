/** Aspect-preserving result framing with proportional, rather than metre-sized, margins. */
export function fitResultBounds2D(points: { x: number; y: number }[], aspect: number) {
  if (!points.length || !Number.isFinite(aspect) || aspect <= 0) return null;
  let xmin=Infinity,xmax=-Infinity,ymin=Infinity,ymax=-Infinity;
  for(const point of points){
    if(!Number.isFinite(point.x)||!Number.isFinite(point.y))return null;
    xmin=Math.min(xmin,point.x);xmax=Math.max(xmax,point.x);ymin=Math.min(ymin,point.y);ymax=Math.max(ymax,point.y);
  }
  const dx=xmax-xmin,dy=ymax-ymin,span=Math.max(dx,dy)||1;
  const width=Math.max(dx+span*.24,(dy+span*.24)*aspect),height=width/aspect;
  return {x:xmin+(dx-width)/2,y:ymin+(dy-height)/2,width,height};
}
