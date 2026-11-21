import test from 'node:test';
import assert from 'node:assert/strict';
import { emptySectionAnalysis, parseSectionAnalysis, sectionAnalysisDraft, validateSectionAnalysis } from '../src/core/section/sectionAnalysis.ts';
import { sectionCompilerSettings } from '../src/lib/backend/sectionPolicy.ts';
import { parseProject } from '../src/features/fea3d/projectStorage.ts';
import { emptyModel } from '../src/features/fea3d/model.ts';
import { mergeProjectLibrary } from '../src/features/fea3d/projectHistory.ts';

test('sourced section fields round-trip without inferring missing engineering values', () => {
  assert.deepEqual(parseSectionAnalysis(emptySectionAnalysis()), { torsion: undefined, shear: undefined });
  const draft = { J: '100000000', torsionSource: 'supplied torsion', Ay: '10000', Az: '12000', shearSource: 'supplied corrected areas' };
  const values = parseSectionAnalysis(draft);
  assert.deepEqual(sectionAnalysisDraft(values), draft);
  const library = { materials: [], sections: [{ id: 's', name: 'test', materialId: 'm', area: 60000, Ix: 450000000, Iy: 200000000, dimensions: { width: 200, height: 300 }, ...values }] };
  const project = { model: emptyModel(), library };
  assert.deepEqual(parseProject(JSON.stringify(project)), project);
  assert.deepEqual(mergeProjectLibrary(library, { materials: [], sections: [{ ...library.sections[0], name: 'edited' }] }).sections[0].torsion, values.torsion);
});
test('invalid J, shear areas, source and basis fail before storage', () => {
  for (const J of [0, -1, NaN, Infinity, true]) assert.throws(() => validateSectionAnalysis({ torsion: { J, unit: 'mm4', source: 'provided' } }), /Torsion/);
  assert.throws(() => parseSectionAnalysis({ ...emptySectionAnalysis(), J: '1' }), /source/);
  assert.throws(() => parseSectionAnalysis({ ...emptySectionAnalysis(), Ay: '1', shearSource: 'provided' }), /Ay/);
  assert.throws(() => validateSectionAnalysis({ shear: { Ay: 1, Az: 2, unit: 'mm2', source: 'provided' } }), /basis/);
});
test('editing an imported section preserves declared provenance versions', () => {
  const values = parseSectionAnalysis({ J: '1', torsionSource: 'catalog', Ay: '2', Az: '3', shearSource: 'catalog', torsionVersion: 'catalog-input/7', shearVersion: 'area-input/2' });
  assert.deepEqual(parseSectionAnalysis(sectionAnalysisDraft(values)), values);
});
test('only explicit Timoshenko requests select the connected compiler; EB remains EB', () => {
  const source = theory => JSON.stringify({ model: { frames: [{ formulation: theory }] } });
  assert.equal(sectionCompilerSettings(source('euler_bernoulli'), 'frontend-fea3d-workspace-v1'), undefined);
  assert.deepEqual(sectionCompilerSettings(source('timoshenko'), 'frontend-fea3d-workspace-v1'), { constraint_policy: 'spatial_rigid_3d' });
  assert.equal(sectionCompilerSettings(source('timoshenko'), 'frontend-fea2d-v1'), undefined);
});
