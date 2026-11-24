import test from 'node:test';
import assert from 'node:assert/strict';
import { automaticSectionAnalysis, completeSectionAnalysis, rectangularTorsion, AUTOMATIC_SECTION_VERSION } from '../src/core/section/automaticSectionAnalysis.ts';
import { calculateSectionProperties, getSectionDimensionFields } from '../src/core/section/sectionGeometry.ts';
import { emptySectionAnalysis, parseSectionAnalysis, sectionAnalysisDraft, validateSectionAnalysis, withAutomaticSectionDraft } from '../src/core/section/sectionAnalysis.ts';
import { parseProject } from '../src/features/fea3d/projectStorage.ts';
import { emptyModel } from '../src/features/fea3d/model.ts';

const dimensions = type => Object.fromEntries(getSectionDimensionFields(type).map(f => [f.key, f.defaultValue]));
const close = (actual, expected, tolerance = 1e-12) => assert.ok(Math.abs(actual / expected - 1) < tolerance, `${actual} != ${expected}`);

test('solid rectangle torsion agrees with tabulated square and thin-strip limits, not polar inertia', () => {
  close(rectangularTorsion(100, 100), 0.1406 * 100 ** 4, 0.002);
  close(rectangularTorsion(100, 10000), 10000 * 100 ** 3 / 3, 0.007);
  assert.equal(rectangularTorsion(200, 300), rectangularTorsion(300, 200));
  const d = dimensions('Rectangular'), p = automaticSectionAnalysis('Rectangular', d);
  const geometry = calculateSectionProperties('Rectangular', d);
  assert.notEqual(p.torsion.J, geometry.Ix + geometry.Iy);
  assert.equal(p.shear.Ay, 50000);
  assert.equal(p.shear.Az, 50000);
});

test('circle and annulus use exact geometry and material-dependent / thin-wall shear', () => {
  for (const type of ['Circular', 'Circular Tube']) {
    const d = dimensions(type), geometry = calculateSectionProperties(type, d);
    const p = automaticSectionAnalysis(type, d, 0.3);
    close(p.torsion.J, 2 * geometry.Ix);
    if (type === 'Circular') close(p.shear.Ay, 6 * geometry.area / (7 + (0.3 / 1.3) ** 2));
    else close(p.shear.Ay, geometry.area / 2);
    assert.equal(p.shear.Ay, p.shear.Az);
  }
  assert.equal(automaticSectionAnalysis('Circular', { diameter: 100 }).shear, undefined);
  assert.equal(automaticSectionAnalysis('Circular', { diameter: 100 }, 0.5).shear, undefined);
  assert.ok(automaticSectionAnalysis('Circular Tube', { outerDiameter: 100, thickness: 30 }).torsion);
  assert.equal(automaticSectionAnalysis('Circular Tube', { outerDiameter: 100, thickness: 30 }).shear, undefined);
});

test('thin-wall torsion uses median-line closed tube and open-strip formulae with mm units', () => {
  assert.equal(automaticSectionAnalysis('Square Tube', dimensions('Square Tube')).torsion.J, 17915904);
  close(automaticSectionAnalysis('H-Section', dimensions('H-Section')).torsion.J, 260437.33333333334);
  close(automaticSectionAnalysis('PFC', dimensions('PFC')).torsion.J, 62960);
  close(automaticSectionAnalysis('L-Section', dimensions('L-Section')).torsion.J, 190000 / 3);
  const h = automaticSectionAnalysis('H-Section', dimensions('H-Section'));
  assert.ok(h.shear.Ay > h.shear.Az, 'local y shear must use the weak-axis flange area');
  assert.equal(automaticSectionAnalysis('PFC', dimensions('PFC')).shear, undefined, 'no invented weak-axis channel shear area');
});

test('all standard defaults supply sourced J; geometry scaling preserves dimensions', () => {
  for (const type of ['Rectangular', 'Circular', 'Circular Tube', 'Square Tube', 'H-Section', 'PFC', 'L-Section']) {
    const d = dimensions(type), p = automaticSectionAnalysis(type, d, 0.3);
    validateSectionAnalysis(p);
    assert.equal(p.torsion.version, AUTOMATIC_SECTION_VERSION);
    assert.ok(p.torsion.source.includes('https://'));
    const scaled = automaticSectionAnalysis(type, Object.fromEntries(Object.entries(d).map(([key, value]) => [key, value * 10])), 0.3);
    close(scaled.torsion.J, p.torsion.J * 10000);
    if (p.shear) close(scaled.shear.Ay, p.shear.Ay * 100);
  }
});

test('invalid, overflowing, custom and stocky geometry never gets fabricated values', () => {
  for (const [type, d] of [
    ['Rectangular', { width: 0, height: 10 }], ['Rectangular', { width: 1e200, height: 1e200 }],
    ['Circular Tube', { outerDiameter: 10, thickness: 5 }], ['Square Tube', { outsideWidth: 100, thickness: 30 }],
    ['H-Section', { depth: 200, flangeWidth: 100, flangeThickness: 50, webThickness: 30 }],
    ['Custom', dimensions('Custom')],
  ]) assert.equal(automaticSectionAnalysis(type, d).torsion, undefined);
});

test('geometry draft is ready to save without any engineering fields; partial overrides still require provenance', () => {
  const d = dimensions('Rectangular');
  const resolve = draft => withAutomaticSectionDraft(draft, 'Rectangular', d, 0.2);
  const p = parseSectionAnalysis(resolve(emptySectionAnalysis()));
  assert.ok(p.torsion.J > 0 && p.shear.Ay > 0);
  assert.throws(() => parseSectionAnalysis(resolve({ ...emptySectionAnalysis(), J: '100' })), /source/);
  const manual = parseSectionAnalysis(resolve({ ...emptySectionAnalysis(), J: '100', torsionSource: 'manufacturer' }));
  assert.equal(manual.torsion.J, 100);
  assert.equal(manual.torsion.version, 'section-input/1');
  assert.ok(manual.shear);
});

test('generated values refresh with geometry and Poisson ratio; supplied values and provenance survive', () => {
  const initial = { type: 'Rectangular', dimensions: dimensions('Rectangular') };
  const filled = completeSectionAnalysis(initial);
  assert.equal(initial.torsion, undefined, 'do not mutate imported objects');
  const next = completeSectionAnalysis({ ...filled, dimensions: { width: 400, height: 600 } });
  close(next.torsion.J, filled.torsion.J * 16);
  const draft = withAutomaticSectionDraft(sectionAnalysisDraft(filled), 'Rectangular', next.dimensions);
  assert.equal(Number(draft.J), next.torsion.J);
  const explicit = { ...filled, torsion: { J: 123, unit: 'mm4', source: 'manufacturer', version: 'catalog/9' } };
  assert.deepEqual(completeSectionAnalysis(explicit).torsion, explicit.torsion);
  const circle = completeSectionAnalysis({ type: 'Circular', dimensions: { diameter: 100 } }, 0.2);
  assert.notEqual(completeSectionAnalysis(circle, 0.3).shear.Ay, circle.shear.Ay);
  assert.equal(completeSectionAnalysis({ ...filled, type: 'Custom', dimensions: dimensions('Custom') }).torsion, undefined);
});

test('legacy project fills missing J without changing geometry, assignments or supplied properties; JSON round-trip is stable', () => {
  const type = 'Square Tube', d = dimensions(type);
  const section = { id: 'legacy', name: 'old SHS', type, materialId: 'steel', dimensions: d, ...calculateSectionProperties(type, d) };
  const original = { model: emptyModel(), library: { materials: [{ id: 'steel', name: 'Steel', youngsModulus: 206000, poissonRatio: 0.3, density: 7850 }], sections: [section] } };
  const loaded = parseProject(JSON.stringify(original));
  assert.deepEqual(loaded.model, original.model);
  assert.equal(loaded.library.sections[0].torsion.J, 17915904);
  assert.equal(original.library.sections[0].torsion, undefined);
  for (const key of ['dimensions', 'area', 'Ix', 'Iy', 'materialId']) assert.deepEqual(loaded.library.sections[0][key], section[key]);
  assert.deepEqual(parseProject(JSON.stringify(loaded)), loaded);
  const manual = { ...section, torsion: { J: 111, unit: 'mm4', source: 'catalog' } };
  assert.deepEqual(parseProject(JSON.stringify({ ...original, library: { ...original.library, sections: [manual] } })).library.sections[0].torsion, manual.torsion);
});
