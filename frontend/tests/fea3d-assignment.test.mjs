import test from 'node:test';
import assert from 'node:assert/strict';
import { assignmentSelection } from '../src/features/fea3d/assignmentSelection.ts';

const model = {
  nodes: [{ id: 1 }, { id: 2 }],
  frames: [{ id: 1 }, { id: 2 }],
  shells: [{ id: 1 }],
};
const options = selection => assignmentSelection(model, selection).options.map(o => o.value);

test('assignments follow the selected object type, including batches', () => {
  assert.deepEqual(options(['node:1', 'node:2']), ['restraints', 'constraint', 'load']);
  assert.deepEqual(options(['frame:1', 'frame:2']), ['frame', 'releases', 'load']);
  assert.deepEqual(options(['shell:1']), ['shell', 'load']);
});

test('mixed selections and tree definitions never silently assign a subset', () => {
  for (const selection of [[], ['node:1', 'frame:1'], ['shell:1', 'frame:1'], ['node:1', 'shell:1'], ['restraint:1'], ['constraint:1'], ['group:1'], ['pattern:1'], ['load:1'], ['node:1', 'load:1'], ['node:999']]) {
    assert.deepEqual(options(selection), [], selection.join(', '));
    assert.deepEqual(assignmentSelection(model, selection).objects, []);
  }
});
