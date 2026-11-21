// All values here are canonical model metres, independent of display units.
export const GRID_STEP = 0.5;
export const CANVAS_SCALE = 50;
export const CANVAS_ORIGIN = {x:40,y:600};
export function snapToGrid(x:number,y:number) {
  return {x:Math.round(x/GRID_STEP)*GRID_STEP,y:Math.round(y/GRID_STEP)*GRID_STEP};
}
export function canvasToModel(x:number,y:number) {
  return {x:(x-CANVAS_ORIGIN.x)/CANVAS_SCALE,y:(CANVAS_ORIGIN.y-y)/CANVAS_SCALE};
}
export function modelToCanvas(x:number,y:number) {
  return {x:CANVAS_ORIGIN.x+x*CANVAS_SCALE,y:CANVAS_ORIGIN.y-y*CANVAS_SCALE};
}
