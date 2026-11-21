import test from 'node:test';
import assert from 'node:assert/strict';
import { snapToGrid, canvasToModel, modelToCanvas, CANVAS_ORIGIN, GRID_STEP, CANVAS_SCALE } from '../src/features/fea2d/grid.ts';
import { uiSlice } from '../src/app/store/slices/uiSlice.ts';

test('2D snapping uses the same origin and spacing as visible grid intersections',()=>{
  for(const point of [{x:4.21,y:3.14},{x:-1.26,y:-2.7},{x:0,y:0}]){
    const snapped=snapToGrid(point.x,point.y),canvas=modelToCanvas(snapped.x,snapped.y);
    assert.deepEqual(canvasToModel(canvas.x,canvas.y),snapped);
    assert.equal(Math.abs((canvas.x-CANVAS_ORIGIN.x)/(GRID_STEP*CANVAS_SCALE)%1),0);
    assert.equal(Math.abs((canvas.y-CANVAS_ORIGIN.y)/(GRID_STEP*CANVAS_SCALE)%1),0);
    assert.ok(Math.abs(snapped.x-point.x)<=GRID_STEP/2);
    assert.ok(Math.abs(snapped.y-point.y)<=GRID_STEP/2);
  }
});

test('FEA grid snapping is independent of PDF global snapping',()=>{
  let state=uiSlice.getInitialState();const original=state.feaSnapToGrid;
  state=uiSlice.reducer(state,uiSlice.actions.toggleSnap());
  assert.equal(state.feaSnapToGrid,original);
  const pdfSnap=state.snapEnabled;
  state=uiSlice.reducer(state,uiSlice.actions.toggleFeaGridSnap());
  assert.equal(state.feaSnapToGrid,!original);assert.equal(state.snapEnabled,pdfSnap);
});

test('return hides the PDF workspace without requiring document removal and resume restores it',()=>{
  let state=uiSlice.reducer(undefined,uiSlice.actions.showPdfWorkspace());
  assert.equal(state.pdfWorkspaceHidden,false);
  state=uiSlice.reducer(state,uiSlice.actions.setModelingMode('start'));
  assert.equal(state.modelingMode,'start');assert.equal(state.pdfWorkspaceHidden,true);
  state=uiSlice.reducer(state,uiSlice.actions.showPdfWorkspace());
  assert.equal(state.pdfWorkspaceHidden,false);
});
