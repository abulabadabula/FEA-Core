import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { buildModalPlan, modalChoice, modalDraft, parseModalDraft, validateModalInput } from '../src/lib/backend/modalPlan.ts';
import { normalizeModel, deleteObjects } from '../src/features/fea3d/model.ts';
import { editGeometry } from '../src/features/fea/shared/geometryEditing.ts';
import { loadAnalysisResult } from '../src/lib/backend/analysisResult.ts';

const input = () => ({ case_id: 'modal:1', mass: { nodal: [{ node_id: 'node:2', mass_kg: 1000 }] }, settings: { modes: 3 } });
const source = () => JSON.parse(readFileSync(new URL('../../backend/examples/clients/cantilever-fea3d.json', import.meta.url), 'utf8')).model;
const model = { dimension: 3, nodes: [{ id: 'node:1' }, { id: 'node:2' }], elements: [{ id: 'frame:1', kind: 'frame3d' }], load_cases: [{ id: 'case:1', kind: 'linear_static' }], load_patterns: [{ id: 'pattern:1' }] };
const caps = [{ engine: 'native-modal-3d', engine_version: '1', adapter_version: '1', verified_rules: [{ analysis: 'modal' }] }];

test('verification is explicit, versioned, preserved and part of reviewed identity', () => {
  const v = input(); v.settings.method = 'reciprocal_sparse_coordinate/1';
  const choices = new Set([modalChoice(v)]);
  for (const verification of ['dense_spectral/1', 'sparse_inertia/1']) {
    const value = structuredClone(v); value.settings.verification = verification;
    const parsed = parseModalDraft(modalDraft(value), value).input;
    assert.equal(parsed.settings.verification, verification);
    assert.equal(buildModalPlan(model, caps, parsed).settings.modal.settings.verification, verification);
    const m = source(); m.modalAnalysis = parsed;
    assert.equal(normalizeModel(JSON.parse(JSON.stringify(m))).modalAnalysis.settings.verification, verification);
    choices.add(modalChoice(value));
    const draft = modalDraft(value); draft.verification = '';
    assert.equal(Object.hasOwn(parseModalDraft(draft, value).input.settings, 'verification'), false);
  }
  assert.equal(choices.size, 3);
  for (const change of [i => i.settings.verification = 'sparse_inertia/2', i => i.settings.method = undefined, i => i.settings.modes = 33]) {
    const value = structuredClone(v); value.settings.verification = 'sparse_inertia/1'; change(value);
    assert.throws(() => validateModalInput(value), /verification/);
  }
});

test('versioned modal methods survive draft/source/plan and change request identity', () => {
  const legacy = input(); assert.equal(modalDraft(legacy).method, '');
  assert.equal(Object.hasOwn(parseModalDraft(modalDraft(legacy), legacy).input.settings, 'method'), false);
  const choices = new Set([modalChoice(legacy)]);
  for (const method of ['reciprocal_symmetric_dense/1', 'reciprocal_sparse_coordinate/1']) {
    const v = input(); v.settings.method = method; validateModalInput(v);
    assert.equal(parseModalDraft(modalDraft(v), v).input.settings.method, method);
    assert.equal(buildModalPlan(model, caps, v).settings.modal.settings.method, method);
    const src = source(); src.modalAnalysis = v;
    assert.equal(normalizeModel(JSON.parse(JSON.stringify(src))).modalAnalysis.settings.method, method);
    choices.add(modalChoice(v));
    const draft = modalDraft(v); draft.method = '';
    assert.equal(Object.hasOwn(parseModalDraft(draft, v).input.settings, 'method'), false);
  }
  assert.equal(choices.size, 3);
  for (const method of ['auto', 'reciprocal_sparse_coordinate/2', ['reciprocal_sparse_coordinate/1'], 1]) {
    const v = input(); v.settings.method = method;
    assert.throws(() => validateModalInput(v), /method and version/);
  }
});

test('modal draft never guesses physical mass or gravity; preserves explicit SI and tolerances', () => {
  assert.match(parseModalDraft(modalDraft()).error, /explicit mass source/);
  const value = input(); value.settings.residual_tolerance = 1e-9;
  const parsed = parseModalDraft(modalDraft(value), value);
  assert.equal(parsed.error, ''); assert.equal(parsed.input.mass.nodal[0].mass_kg, 1000);
  assert.equal(parsed.input.settings.residual_tolerance, 1e-9);
  assert.equal(parsed.input.mass.gravity_m_s2, undefined);
  assert.equal(modalChoice(value), modalChoice(parsed.input));
});
test('modal mass references, duplicate sources, projection, budgets and unknown fields reject', () => {
  for (const change of [v => v.mass.nodal[0].mass_kg = -1, v => v.mass.nodal.push(v.mass.nodal[0]), v => v.settings.modes = 257, v => v.settings.max_reduced_dofs = 1201, v => v.mass.hidden = true, v => v.mass.nodal[0].node_id = 'missing']) {
    const value = input(); change(value); assert.throws(() => validateModalInput(value, new Set(['node:2'])));
  }
  const value = input(); value.mass = { load_patterns: [{ pattern_id: 'pattern:1', factor: 1 }] };
  assert.throws(() => validateModalInput(value), /gravity/);
  value.mass.gravity_m_s2 = 9.81; value.mass.projection = [0, 0, -1]; validateModalInput(value);
  value.mass.projection = [0, 0, -2]; assert.throws(() => validateModalInput(value), /unit projection/);
});
test('modal plans select verified modal engines explicitly without mutating or filtering the model', () => {
  const before = JSON.stringify(model), request = buildModalPlan(model, caps, input(), 'native-modal-3d@1/1');
  assert.equal(request.analysis.kind, 'modal'); assert.equal(request.solver.mode, 'explicit');
  assert.deepEqual(request.analysis.output_fields, ['modal_summary', 'modal_shape']);
  assert.equal(request.settings.compiler.constraint_policy, 'spatial_rigid_3d');
  assert.equal(JSON.stringify(model), before);
  assert.throws(() => buildModalPlan(model, [], input()), /NO_DEPLOYED_MODAL_ENGINE/);
  assert.throws(() => buildModalPlan(model, caps, input(), 'native-3d@1/1'), /UNAVAILABLE/);
  assert.throws(() => buildModalPlan(model, caps, { ...input(), case_id: 'case:1' }), /CONFLICT/);
});
test('modal source survives serialization and geometry edits, and protects orphan node references', () => {
  const m = source(); m.modalAnalysis = input();
  const normalized = normalizeModel(JSON.parse(JSON.stringify(m)));
  assert.deepEqual(normalized.modalAnalysis, input());
  assert.throws(() => deleteObjects(normalized, ['node:2']), /modal mass/);
  const split = editGeometry(normalized, ['frame:1'], 'split', { parts: 2 }).model;
  assert.deepEqual(split.modalAnalysis, input());
  split.modalAnalysis.mass.nodal[0].node_id = 'node:999'; assert.throws(() => normalizeModel(split), /existing node/);
});

const job = { job_id: 'job', revision_id: 'rev', plan_id: 'plan', plan_hash: 'ph' };
const revision = { metadata: { revision_id: 'rev', content_hash: 'rh' } };
function protocol(kind = 'modal') {
  const descriptor = { ...job, result_id: 'result', attempt_id: 'attempt', analysis: kind };
  const overview = { ...descriptor, ...(kind === 'linear_static' ? { summary: {} } : {}), provenance: { plan_hash: 'ph', revision_hash: 'rh', summary: { shape_is_physical_displacement: false } } };
  const calls = [];
  const api = { resultDescriptor: async () => descriptor, manifest: async () => descriptor, modalSummary: async () => { calls.push('modal'); return overview; }, summary: async () => { calls.push('static'); return overview; } };
  return { api, descriptor, overview, calls };
}
test('restored results use authorized published type rather than editor state', async () => {
  for (const kind of ['modal', 'linear_static']) {
    const p = protocol(kind); const result = await loadAnalysisResult(p.api, 'project', job, revision, new AbortController().signal);
    assert.equal(result.kind, kind); assert.deepEqual(p.calls, [kind === 'modal' ? 'modal' : 'static']);
  }
});
test('result routing rejects cross-job lineage, physical shapes, unknown type and denied reads', async () => {
  for (const change of [p => p.descriptor.job_id = 'other', p => p.overview.provenance.revision_hash = 'other', p => p.overview.provenance.summary.shape_is_physical_displacement = true, p => p.descriptor.analysis = 'other']) {
    const p = protocol(); change(p); await assert.rejects(loadAnalysisResult(p.api, 'project', job, revision, new AbortController().signal), /RESULT_BINDING_INVALID/);
  }
  const p = protocol(); p.api.modalSummary = async () => { throw new Error('FORBIDDEN'); };
  await assert.rejects(loadAnalysisResult(p.api, 'project', job, revision, new AbortController().signal), /FORBIDDEN/);
});
