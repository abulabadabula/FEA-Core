import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { parseProject } from '../src/features/fea3d/projectStorage.ts';
import { defaultPDeltaParameters, parsePDeltaSettings, pDeltaCaseIds, pDeltaSettingsForCase } from '../src/lib/backend/pdeltaProject.ts';
import { buildStaticPlan } from '../src/lib/backend/staticPlan.ts';

const source = () => JSON.parse(readFileSync(new URL('../../backend/examples/clients/cantilever-fea3d.json', import.meta.url), 'utf8'));
const settings = value => parsePDeltaSettings(JSON.stringify(value));

test('legacy project-wide P-Delta settings become independent nonlinear static cases', () => {
  const original = parseProject(JSON.stringify(source()));
  assert.equal(original.model.pDeltaAnalysis, undefined);
  const ids = [...pDeltaCaseIds(original.model)];
  assert.ok(ids.length);
  const next = { ...original, model: { ...original.model, pDeltaAnalysis: settings({ case_ids: ids, load_steps: 7 }) } };
  const restored = parseProject(JSON.stringify(next));
  assert.equal(restored.model.pDeltaAnalysis, undefined);
  assert.deepEqual(restored.library, original.library);
  assert.deepEqual(restored.model.loadCases.slice(0, original.model.loadCases.length), original.model.loadCases);
  const nonlinear = restored.model.loadCases.find(item => item.type === 'Nonlinear Static');
  assert.equal(nonlinear.geometricNonlinearity, 'p_delta');
  assert.deepEqual(nonlinear.patterns, original.model.loadCases[0].patterns);
  assert.deepEqual(nonlinear.pDelta, {...defaultPDeltaParameters, load_steps: 7});
  assert.deepEqual(parseProject(JSON.stringify(restored)).model, restored.model);
  assert.deepEqual(next.model.pDeltaAnalysis.case_ids, ids);
  assert.equal(original.model.pDeltaAnalysis, undefined);
  assert.equal(parseProject(JSON.stringify(original)).model.pDeltaAnalysis, undefined);
});

test('saved nonlinear cases bind their own controls and cannot enter linear combinations', () => {
  const fixture = source();
  const pattern = fixture.model.patterns[0].id;
  fixture.model.loadCases.push({ id: 20, name: 'Wind P-Delta', type: 'Nonlinear Static',
    patterns: [{patternId: pattern, factor: 1.2}], geometricNonlinearity: 'p_delta',
    pDelta: {...defaultPDeltaParameters, load_steps: 9} });
  const result = parseProject(JSON.stringify(fixture));
  const selected = result.model.loadCases.find(item => item.id === 20);
  assert.equal(pDeltaSettingsForCase('case:20', selected.pDelta).load_steps, 9);
  assert.equal(pDeltaCaseIds(result.model).has('case:20'), false);
  fixture.model.combinations = [{ id: 8, name: 'Invalid', method: 'Linear Add', cases: [{caseId: 20, factor: 1}] }];
  assert.throws(() => parseProject(JSON.stringify(fixture)), /load combination/);
  fixture.model.combinations = [];
  fixture.model.loadCases.find(item => item.id === 20).pDelta.load_steps = 0;
  assert.throws(() => parseProject(JSON.stringify(fixture)), /PDELTA/);
});

test('case choices exclude modal cases, envelopes and combinations containing modal cases', () => {
  const model = { loadCases: [{ id: 1, type: 'Linear Static' }, { id: 2, type: 'Modal' }], combinations: [
    { id: 1, method: 'Linear Add', cases: [{ caseId: 1 }] },
    { id: 2, method: 'Envelope', cases: [{ caseId: 1 }] },
    { id: 3, method: 'Linear Add', cases: [{ caseId: 2 }] },
  ] };
  assert.deepEqual([...pDeltaCaseIds(model)], ['case:1', 'combination:1']);
  for (const id of ['case:2', 'case:999', 'combination:2', 'combination:3']) {
    assert.throws(() => parsePDeltaSettings(JSON.stringify({ case_ids: [id] }), pDeltaCaseIds(model)), /PDELTA/);
  }
});

test('project import rejects missing cases, unknown fields and invalid numerical/resource bounds', () => {
  for (const value of [null, [], {}, { case_ids: [] }, { case_ids: ['case:1', 'case:1'] },
    { case_ids: ['case:999'] }, { case_ids: ['case:1'], review_hash: 'untrusted' },
    ...[0, 101, null, '4', 1.5].map(load_steps => ({ case_ids: ['case:1'], load_steps })),
    { case_ids: ['case:1'], max_iterations: 1 }, { case_ids: ['case:1'], residual_tolerance: 1e-13 },
    { case_ids: ['case:1'], displacement_tolerance: 1e-4 }, { case_ids: ['case:1'], max_reduced_dofs: 1201 },
  ]) {
    const project = source(); project.model.pDeltaAnalysis = value;
    assert.throws(() => parseProject(JSON.stringify(project)), /PDELTA/);
  }
  assert.throws(() => settings({ case_ids: Array.from({ length: 11 }, (_, i) => `case:${i}`), load_steps: 100, max_iterations: 100 }), /PDELTA/);
  assert.throws(() => parsePDeltaSettings(' '.repeat(65537)), /BUDGET/);
});

test('frozen multi-case input scope retains each selection and requests the spatial compiler', () => {
  const capabilities = [{ engine: 'native-spatial-3d', engine_version: '1', adapter_version: '1', verified_rules: [] }];
  const model = { dimension: 3, materials: [], elements: [{ id: 'frame:1', kind: 'frame3d' }], constraints: [] };
  const request = buildStaticPlan(model, capabilities, 'case:1', '', [], true, ['combination:1', 'case:2', 'case:1']);
  assert.deepEqual(request.analysis.case_ids, ['case:1', 'combination:1', 'case:2']);
  assert.equal(request.settings.compiler.constraint_policy, 'spatial_rigid_3d');
  assert.deepEqual(buildStaticPlan(model, capabilities, 'case:1').analysis.case_ids, ['case:1']);
});
