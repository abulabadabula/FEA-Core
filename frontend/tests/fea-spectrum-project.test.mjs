import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { normalizeModel } from '../src/features/fea3d/model.ts';
import { parseProject } from '../src/features/fea3d/projectStorage.ts';
import { spectrumDefinitions, saveSpectrumDefinition } from '../src/lib/backend/spectrumProject.ts';

const source = () => JSON.parse(readFileSync(new URL('../../backend/examples/clients/cantilever-fea3d.json', import.meta.url), 'utf8'));
const definition = () => ({ id: 'spectrum:1', excitations: [{ direction: 'UY', function: { id: 'curve:1', kind: 'response_spectrum', damping: .05, points: [[0, 1], [10, 1]] }, scale_m_s2: 2, extrapolation: 'reject' }], modal_combination: 'CQC', direction_combination: 'SRSS', minimum_mass_ratio: .9, insufficient_mass: 'reject' });
test('old geometry projects keep the spectrum field absent', () => {
  const project = source(); delete project.model.spectrumDefinitions;
  assert.equal(normalizeModel(project.model).spectrumDefinitions, undefined);
  assert.equal(parseProject(JSON.stringify(project)).model.spectrumDefinitions, undefined);
});
test('project JSON round-trip preserves SI definitions and property library', () => {
  const project = source(); project.model.spectrumDefinitions = [definition()];
  const saved = parseProject(JSON.stringify(project));
  const restored = parseProject(JSON.stringify(saved));
  assert.deepEqual(restored.model.spectrumDefinitions, spectrumDefinitions([definition()]));
  assert.deepEqual(restored.library, saved.library);
  assert.deepEqual(restored.library.materials, project.library.materials);
  assert.deepEqual(restored.library.sections.map(({ torsion, shear, ...section }) => section), project.library.sections);
  assert.ok(restored.library.sections.every(section => section.torsion.J > 0));
  assert.equal(restored.model.spectrumDefinitions[0].excitations[0].scale_m_s2, 2);
});
test('upsert edits one named definition without mutating project snapshots', () => {
  const before = spectrumDefinitions([definition()]), frozen = structuredClone(before);
  const next = definition(); next.excitations[0].scale_m_s2 = 3;
  const after = saveSpectrumDefinition(before, next);
  assert.deepEqual(before, frozen); assert.equal(after.length, 1);
  assert.equal(after[0].excitations[0].scale_m_s2, 3);
  next.id = 'spectrum:2'; assert.equal(saveSpectrumDefinition(after, next).length, 2);
});
test('project import refuses invalid definitions and stored authority fields', () => {
  for (const change of [s => s.result_id = 'untrusted', s => s.excitations[0].review_hash = 'untrusted', s => s.excitations[0].function.job_id = 'untrusted', s => s.excitations[0].scale_m_s2 = 0, s => delete s.minimum_mass_ratio, s => s.excitations[0].function.points[1][0] = 0]) {
    const project = source(), value = definition(); change(value); project.model.spectrumDefinitions = [value];
    assert.throws(() => parseProject(JSON.stringify(project)), /SPECTRUM/);
  }
});
test('project definition collections reject duplicate IDs, count and byte overflow', () => {
  assert.throws(() => spectrumDefinitions([definition(), definition()]), /DUPLICATE/);
  const values = Array.from({ length: 32 }, (_, i) => ({ ...definition(), id: `spectrum:${i}` }));
  assert.equal(spectrumDefinitions(values).length, 32);
  assert.throws(() => saveSpectrumDefinition(values, { ...definition(), id: 'new' }), /BUDGET/);
  assert.throws(() => spectrumDefinitions([{ ...definition(), extra: 'x'.repeat(1048577) }]), /BUDGET/);
});
