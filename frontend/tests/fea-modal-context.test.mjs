import test from 'node:test';
import assert from 'node:assert/strict';
import { modalChoice, modalDraft, parseModalDraft, validateModalInput } from '../src/lib/backend/modalPlan.ts';
import { checkModalContext, checkContributionPage, checkModalReference } from '../src/lib/backend/modalContext.ts';

const input = () => ({ case_id: 'modal:1', mass: { nodal: [{ node_id: 'node:2', mass_kg: 1000 }] }, settings: { modes: 1 }, coverage: { directions: ['UX', 'UZ'], minimum_ratio: .9, insufficient: 'warn' } });
function data() {
  const i = input();
  const overview = { result_id: 'result', job_id: 'job', revision_id: 'revision', plan_id: 'plan', attempt_id: 'attempt', quality: 'passed', analysis: 'modal', provenance: { revision_hash: 'rh', plan_hash: 'ph', compiled_hash: 'ch', implementation_hash: 'ih', raw_checksum: 'raw', quality: { input_hash: 'input', status: 'passed' }, summary: { case_id: i.case_id, mass_definition: i.mass, settings: i.settings, shape_is_physical_displacement: false } } };
  const context = { ...structuredClone(overview), mass: { input_hash: 'input', mass_hash: 'mh', dependency_hash: 'dh', contribution_count: 1, coverage: { policy: structuredClone(i.coverage), status: 'insufficient', directions: [] } } };
  const revision = { metadata: { revision_id: 'revision', content_hash: 'rh' } };
  const page = { context: structuredClone(context), rows: [{ index: 0, origin: 'nodal', source_id: 'node:2', target_id: 'node:2', original_source_id: null, mass_kg: 1000, distribution: 'nodal_translation' }], next_offset: null };
  return { i, overview, context, revision, page };
}
test('coverage has no inferred threshold or action and round-trips explicit policy', () => {
  const d = modalDraft(); d.selfMass = true; d.coverageEnabled = true;
  assert.match(parseModalDraft(d).error, /Coverage/);
  const i = input(); assert.deepEqual(parseModalDraft(modalDraft(i), i).input.coverage, i.coverage);
  for (const change of [c => c.directions = [], c => c.directions.push('UX'), c => c.minimum_ratio = 0, c => c.minimum_ratio = NaN, c => c.minimum_ratio = 1.1, c => c.insufficient = 'auto']) { const v = input(); change(v.coverage); assert.throws(() => validateModalInput(v), /Coverage/); }
});
test('coverage edits invalidate review while reordering directions preserves the choice', () => {
  const i = input(), j = structuredClone(i); j.coverage.directions.reverse(); assert.equal(modalChoice(i), modalChoice(j));
  j.coverage.minimum_ratio = .8; assert.notEqual(modalChoice(i), modalChoice(j));
  j.coverage.minimum_ratio = .9; j.coverage.insufficient = 'reject'; assert.notEqual(modalChoice(i), modalChoice(j));
  const draft = modalDraft(i); draft.coverageEnabled = false; assert.equal(parseModalDraft(draft, i).input.coverage, undefined);
});
test('context must match all result identities and frozen provenance', () => {
  const d = data(); checkModalContext(d.context, d.overview);
  for (const change of [c => c.attempt_id = 'other', c => c.provenance.compiled_hash = 'other', c => c.provenance.implementation_hash = 'other', c => c.provenance.raw_checksum = 'other']) { const c = structuredClone(d.context); change(c); assert.throws(() => checkModalContext(c, d.overview), /BINDING/); }
});
test('contribution pages reject reordered, nonfinite, truncated and mixed-context data', () => {
  const d = data(); checkContributionPage(d.page, d.context, 0);
  for (const change of [p => p.rows[0].index = 1, p => p.rows[0].mass_kg = NaN, p => p.rows = [], p => p.context.mass.dependency_hash = 'other', p => p.next_offset = 1]) { const p = structuredClone(d.page); change(p); assert.throws(() => checkContributionPage(p, d.context, 0), /BINDING|CURSOR/); }
});
test('fresh reference verification requires current revision, unchanged inputs and available hashes', () => {
  const d = data(); checkModalReference(d.context, d.revision, d.i, false);
  for (const change of [x => x.revision.metadata.revision_id = 'other', x => x.revision.metadata.content_hash = 'other', x => x.i.mass.nodal[0].mass_kg++, x => x.i.coverage.minimum_ratio = .8, x => x.context.mass = null]) { const x = data(); change(x); assert.throws(() => checkModalReference(x.context, x.revision, x.i, false), /REVISION|PARAMETERS/); }
  assert.throws(() => checkModalReference(d.context, d.revision, d.i, true), /REVISION/);
});

test('changing modal method invalidates a verified frozen reference', () => {
  const d = data(); d.i.settings.method = 'reciprocal_sparse_coordinate/1';
  assert.throws(() => checkModalReference(d.context, d.revision, d.i, false), /PARAMETERS/);
  d.context.provenance.summary.settings.method = d.i.settings.method;
  checkModalReference(d.context, d.revision, d.i, false);
});

test('changing verification invalidates a frozen modal reference independently of solver method', () => {
  const d = data(); d.context.provenance.summary.settings.method = d.i.settings.method = 'reciprocal_sparse_coordinate/1';
  d.i.settings.verification = 'sparse_inertia/1';
  assert.throws(() => checkModalReference(d.context, d.revision, d.i, false), /PARAMETERS/);
  d.context.provenance.summary.settings.verification = 'sparse_inertia/1';
  checkModalReference(d.context, d.revision, d.i, false);
});
