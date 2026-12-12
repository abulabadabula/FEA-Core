import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { CATALOG_REGIONS, MATERIAL_FAMILIES, catalogRegionPreference } from '../src/core/catalog/catalogTypes.ts';
import { MATERIAL_CATALOG, matchesCatalogMaterial } from '../src/core/catalog/materialCatalog.ts';
import { nominalFrames, surfaceCatalogFamily, surfaceSections } from '../src/core/catalog/sectionCatalog.ts';
import { frameDefinition, materialDefinition } from '../src/core/catalog/catalogDefinitions.ts';
import { assignAreaSection, assignFrameSection } from '../src/features/fea2d/assignProperties.ts';
import { emptyModel2D, parseProject2D, serializeModel2D } from '../src/features/fea2d/model.ts';

test('regional catalog coverage and documented source table samples', () => {
  const readTable = name => JSON.parse(readFileSync(new URL(`../src/core/catalog/data/${name}.json`, import.meta.url), 'utf8'));
  const aisc = readTable('aisc-v16');
  const atm = readTable('atm-2013');
  assert.equal(aisc.length, 1660);
  assert.equal(atm.length, 251);
  assert.deepEqual(aisc.find(row => row[1] === 'W12X26').slice(2, 6), [7.65, 204, 17.3, 0.3]);
  assert.deepEqual(atm.find(row => row[1] === '200x100x6 RHS').slice(2, 6), [3330, 16.7, 5.69, 14.2]);
  for (const region of Object.keys(CATALOG_REGIONS)) {
    const materials = MATERIAL_CATALOG[region];
    assert.deepEqual(new Set(materials.map(item => item.type)), new Set(MATERIAL_FAMILIES));
    const entries = [...materials, ...nominalFrames(region), ...surfaceSections(region)];
    assert.equal(new Set(entries.map(entry => entry.id)).size, entries.length);
    assert.ok(entries.every(entry => (entry.region === region || (region !== 'US' && entry.region === 'ANZ')) &&
      entry.source.url.startsWith('https://')));
  }
});

test('national catalogs separate timber and retain joint AS/NZS definitions', () => {
  const timber = region => MATERIAL_CATALOG[region].filter(entry => entry.type === 'Timber');
  assert.deepEqual(timber('AU').map(entry => entry.youngsModulus), [10000, 12700]);
  assert.deepEqual(timber('NZ').map(entry => entry.youngsModulus), [8000, 10000]);
  assert.ok(timber('AU').every(entry => entry.source.standard === 'AS 1720.1'));
  assert.ok(timber('NZ').every(entry => entry.source.standard === 'NZS AS 1720.1'));
  const timberSections = region => nominalFrames(region).filter(entry => entry.family === 'Timber');
  assert.ok(timberSections('AU').every(entry => entry.name.startsWith('AU ')));
  assert.ok(timberSections('NZ').every(entry => entry.name.startsWith('NZ ')));
  assert.deepEqual(MATERIAL_CATALOG.AU.filter(entry => entry.region === 'ANZ'),
    MATERIAL_CATALOG.NZ.filter(entry => entry.region === 'ANZ'));
  assert.equal(surfaceSections('AU').find(entry => entry.family === 'Concrete').source.standard, 'AS 3600');
  assert.equal(surfaceSections('NZ').find(entry => entry.family === 'Concrete').source.standard, 'NZS 3101');
  assert.equal(surfaceSections('AU').find(entry => entry.family === 'Glass').source.standard, 'AS 1288');
  assert.equal(surfaceSections('NZ').find(entry => entry.family === 'Glass').source.standard, 'NZS 4223');
});

test('legacy combined-catalog preference and project material references remain readable', () => {
  assert.equal(catalogRegionPreference('ANZ'), 'AU');
  assert.equal(catalogRegionPreference('NZ'), 'NZ');
  assert.equal(catalogRegionPreference('US'), 'US');
  assert.equal(catalogRegionPreference('constructor'), 'US');
  const entry = MATERIAL_CATALOG.NZ.find(value => value.name === 'NZ SG8 radiata pine');
  const legacy = {
    ...materialDefinition(entry), id: 'mat-legacy', source: 'user',
    catalog: { id: 'anz:material:nz-sg8', region: 'ANZ', standard: 'NZS AS 1720.1', edition: '2022' },
  };
  const project = parseProject2D(serializeModel2D(emptyModel2D(), undefined, { materials: [legacy], sections: [] }));
  assert.deepEqual(project.library.materials[0], legacy);
  assert.ok(matchesCatalogMaterial(legacy.catalog, entry));
  assert.ok(!MATERIAL_CATALOG.AU.some(material => matchesCatalogMaterial(legacy.catalog, material)));
  assert.equal(surfaceCatalogFamily({ id: 'ANZ:glass:19', region: 'ANZ', standard: 'AS 1288 / NZS 4223', edition: 'legacy' }), 'Glass');
});

test('catalog definitions survive a planar project round trip and assignment uses saved units', () => {
  const entry = MATERIAL_CATALOG.US.find(value => value.type === 'Timber');
  const preset = nominalFrames('US').find(value => value.name === '2x4 dry dressed');
  const material = { ...materialDefinition(entry), id: 'material-1', source: 'user' };
  const section = { ...frameDefinition(preset, material, preset.name), id: 'section-1', source: 'user' };
  const library = { materials: [material], sections: [section] };
  const project = parseProject2D(serializeModel2D(emptyModel2D(), undefined, library));
  assert.deepEqual(JSON.parse(JSON.stringify(project.library)), JSON.parse(JSON.stringify(library)));
  const frame = {};
  assignFrameSection(frame, project.library.sections[0], project.library.materials[0]);
  assert.ok(Math.abs(frame.A - 38.1 * 88.9 / 1e6) < 1e-12);
  assert.equal(frame.I, section.Ix / 1e12);
  const area = {};
  assignAreaSection(area, { id: 3, name: 'Glass', E: 72e6, nu: 0.23, thickness: 0.008, massDensity: 2500, behavior: 'plane-stress' });
  assert.equal(area.massDensity, 2500);
  assert.equal(area.thickness, 0.008);
});
