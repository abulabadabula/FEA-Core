import test from 'node:test';
import assert from 'node:assert/strict';
import { pickExistingNode } from '../src/features/fea/shared/drawingEvents.ts';
import { emptyModel2D, ensureNode, addFrame } from '../src/features/fea2d/model.ts';

test('frame and area picks ignore empty canvas and nonexistent node IDs', () => {
  for (const kind of ['frame','area']) {
    const pending=[1];
    assert.deepEqual(pickExistingNode(kind,pending,undefined,[1,2]),{pending,ignored:true});
    assert.deepEqual(pickExistingNode(kind,pending,99,[1,2]),{pending,ignored:true});
  }
});

test('frame chaining reuses each end node without generating extra nodes', () => {
  const model=emptyModel2D();[[0,0],[4,0],[4,3]].forEach(([x,y])=>ensureNode(model,x,y));
  let pending=[];
  for (const id of [1,2,3]) {
    const next=pickExistingNode('frame',pending,id,model.nodes.map(n=>n.id));
    if(next.segment)addFrame(model,...next.segment);
    pending=next.pending;
  }
  assert.deepEqual(model.frames.map(f=>f.nodes),[[1,2],[2,3]]);
  assert.equal(model.nodes.length,3);
  assert.deepEqual(pending,[3]);
  assert.equal(pickExistingNode('frame',pending,3,[1,2,3]).ignored,true);
});

test('area picking preserves ordered existing nodes and closes without duplicating its first node', () => {
  let pending=[];
  for(const id of [1,2,3,4])pending=pickExistingNode('area',pending,id,[1,2,3,4,5],4).pending;
  assert.deepEqual(pending,[1,2,3,4]);
  assert.equal(pickExistingNode('area',pending,5,[1,2,3,4,5],4).ignored,true);
  assert.equal(pickExistingNode('area',pending,1,[1,2,3,4,5],4).closeArea,true);
  assert.deepEqual(pickExistingNode('area',pending,2,[1,2,3,4,5],4).pending,pending);
});
