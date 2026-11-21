import test from 'node:test';
import assert from 'node:assert/strict';
import { nearbyNode, previewPoints, NODE_PICK_RADIUS } from '../src/features/fea/shared/drawingFeedback.ts';

test('hover and click use the nearest existing node within a screen-pixel radius', () => {
  const nodes=[{id:1,x:50,y:50},{id:2,x:60,y:50}];
  assert.equal(nearbyNode(nodes,{x:58,y:53})?.id,2);
  assert.equal(nearbyNode(nodes,{x:50-NODE_PICK_RADIUS,y:50})?.id,1);
  assert.equal(nearbyNode(nodes,{x:50-NODE_PICK_RADIUS-0.1,y:50}),undefined);
  assert.equal(nearbyNode([],{x:0,y:0}),undefined);
  assert.deepEqual(nodes,[{id:1,x:50,y:50},{id:2,x:60,y:50}]);
});

test('rubber-band preview follows the pointer and closes area boundaries without changing input', () => {
  const points=[{x:0,y:0},{x:10,y:0}];
  const pointer={x:10,y:10};
  assert.deepEqual(previewPoints(points,pointer,false),[...points,pointer]);
  assert.deepEqual(previewPoints(points,pointer,true),[...points,pointer,points[0]]);
  assert.deepEqual(previewPoints([],pointer,true),[]);
  assert.deepEqual(previewPoints(points,null,false),points);
  assert.equal(points.length,2);
});
