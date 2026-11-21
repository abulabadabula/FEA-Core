// Run from repository root. Exercise the original parsers, not backend replicas.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { parseModel2D } from '../../frontend/src/features/fea2d/model.ts';
import { parseProject } from '../../frontend/src/features/fea3d/projectStorage.ts';

const read = name => readFileSync(new URL(`../examples/source/${name}`, import.meta.url), 'utf8');
for (const name of ['fea2d-frame.json', 'fea2d-area.json', 'fea2d-geometry.json']) {
  assert.equal(parseModel2D(read(name)).version, 1);
}
for (const name of ['fea3d-frame.json', 'fea3d-frame-missing-j.json',
  'fea3d-missing-library.json', 'fea3d-shell.json', 'fea3d-legacy.json']) {
  assert.equal(parseProject(read(name)).model.version, 2);
}
assert.throws(() => parseModel2D(read('invalid-reference.json')));
console.log('M00: 8 synthetic fixtures accepted and 1 invalid fixture rejected by original frontend parsers.');
