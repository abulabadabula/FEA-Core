import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { runInThisContext } from 'node:vm';
import ts from 'typescript';

// Load the real reducers without starting the browser application/store.
const cache = new Map();
function loadSlice(name) {
  const path = fileURLToPath(new URL(`../src/app/store/slices/${name}.ts`, import.meta.url));
  if (cache.has(path)) return cache.get(path).exports;
  const module = { exports: {} };
  cache.set(path, module);
  const nativeRequire = createRequire(path);
  const require = id => id.startsWith('.')
    ? loadSlice(resolve(dirname(path), id).split(/[\\/]/).pop())
    : nativeRequire(id);
  const { outputText } = ts.transpileModule(readFileSync(path, 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
  });
  runInThisContext(`(function(require,module,exports){${outputText}\n})`, { filename: path })(require, module, module.exports);
  return module.exports;
}
const { underlaySlice, addUnderlay, setAlignUnderlay, setUnderlayAlignmentLocked } = loadSlice('underlaySlice');
const { storeySlice, addStorey, setBaseElevation, setStoreySimilarTo, effectiveSheetId } = loadSlice('storeySlice');

test('building elevations come from storey heights and the base level', () => {
  let state = storeySlice.reducer(undefined, addStorey({ sheetId: 'plan-a', heightMm: 3000 }));
  state = storeySlice.reducer(state, addStorey({ heightMm: 4000 }));
  state = storeySlice.reducer(state, setBaseElevation(500));
  assert.deepEqual(state.storeys.map(s => s.elevationMm), [3500, 7500]);
  state = storeySlice.reducer(state, setStoreySimilarTo({ id: state.storeys[1].id, masterId: state.storeys[0].id }));
  assert.equal(effectiveSheetId(state.storeys[1], state.storeys), 'plan-a');
  assert.deepEqual(state.storeys.map(s => s.elevationMm), [3500, 7500]);
});

test('sheet alignment stores no duplicate floor elevation and retains locking', () => {
  let state = underlaySlice.reducer(undefined, addUnderlay({ sheetId: 'plan-a', adjust: { dxMm: 20, dyMm: -10, rotationDeg: 15 } }));
  const id = state.underlays[0].id;
  assert.equal(addUnderlay({ sheetId: 'plan-a' }).type, 'underlay/addUnderlay');
  assert.equal(Object.hasOwn(state.underlays[0], 'elevationMm'), false);
  assert.deepEqual(state.underlays[0].adjust, { dxMm: 20, dyMm: -10, rotationDeg: 15 });
  state = underlaySlice.reducer(state, addUnderlay({ sheetId: 'plan-a' }));
  assert.equal(state.underlays.length, 1);
  state = underlaySlice.reducer(state, setAlignUnderlay(id));
  assert.equal(state.alignUnderlayId, id);
  state = underlaySlice.reducer(state, setUnderlayAlignmentLocked({ id, locked: true }));
  assert.equal(state.alignUnderlayId, null);
  state = underlaySlice.reducer(state, setAlignUnderlay(id));
  assert.equal(state.alignUnderlayId, null);
});
