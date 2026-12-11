import test from 'node:test';
import assert from 'node:assert/strict';
import { exportS2k, importS2k } from '../src/features/fea3d/s2k.ts';
import { getFEAMenus } from '../src/features/fea/shared/menuConfig.ts';

const source = [
  '$ SAP2000 model',
  'TABLE: "PROGRAM CONTROL"',
  '  ProgramName=SAP2000 Version=25.3.1 CurrUnits="N, mm, C"',
  'TABLE: "JOINT COORDINATES"',
  '  Joint="Base A" CoordSys=GLOBAL CoordType=Cartesian XorR=0 Y=0 Z=0',
  '  Joint=B XorR=3000 Y=0 Z=0',
  '  Joint=C XorR=0 Y=2000 Z=0',
  'TABLE: "JOINT RESTRAINT ASSIGNMENTS"',
  '  Joint="Base A" U1=Yes U2=Yes U3=Yes R1=Yes R2=Yes R3=Yes',
  'TABLE: "MATERIAL PROPERTIES 01 - GENERAL"',
  '  Material="User Steel" Type=Steel SymType=Isotropic',
  'TABLE: "MATERIAL PROPERTIES 02 - BASIC MECHANICAL PROPERTIES"',
  '  Material="User Steel" E1=200000 U12=0.3 _',
  '  UnitMass=7.85e-6',
  'TABLE: "FRAME SECTION PROPERTIES 01 - GENERAL"',
  '  SectionName=Beam Material="User Steel" Area=1000 I22=200000 I33=500000 TorsConst=50000 AS2=700 AS3=800',
  'TABLE: "CONNECTIVITY - FRAME"',
  '  Frame=Beam1 JointI="Base A" JointJ=B',
  'TABLE: "FRAME SECTION ASSIGNMENTS"',
  '  Frame=Beam1 AnalSect=Beam',
  'TABLE: "FRAME RELEASE ASSIGNMENTS 1 - GENERAL"',
  '  Frame=Beam1 M3J=Yes',
  'TABLE: "CONNECTIVITY - AREA"',
  '  Area=S1 NumJoints=3 Joint1="Base A" Joint2=B Joint3=C',
  'TABLE: "AREA SECTION PROPERTIES"',
  '  Section=Slab Material="User Steel" Type=Shell-Thin AreaType=Shell Thickness=100 BendThick=100',
  'TABLE: "AREA SECTION ASSIGNMENTS"',
  '  Area=S1 Section=Slab',
  'TABLE: "LOAD PATTERN DEFINITIONS"',
  '  LoadPat="Test Load" DesignType=Live SelfWtMult=0',
  'TABLE: "JOINT LOADS - FORCE"',
  '  Joint=B LoadPat="Test Load" CoordSys=GLOBAL F3=-6000 M2=500000',
  'TABLE: "FRAME LOADS - DISTRIBUTED"',
  '  Frame=Beam1 LoadPat="Test Load" CoordSys=GLOBAL Type=Force Dir=Gravity DistType=RelDist RelDistA=0 RelDistB=1 FOverLA=2 FOverLB=2',
  'TABLE: "AREA LOADS - UNIFORM"',
  '  Area=S1 LoadPat="Test Load" CoordSys=GLOBAL Dir=Z UnifLoad=-0.002',
  'TABLE: "LOAD CASE DEFINITIONS"',
  '  Case=Service Type=LinStatic InitialCond=Zero',
  'TABLE: "CASE - STATIC 1 - LOAD ASSIGNMENTS"',
  '  Case=Service LoadType="Load pattern" LoadName="Test Load" LoadSF=1.5',
  'END TABLE DATA',
].join('\r\n');

test('3D File menu offers S2K alongside JSON; planar File menu keeps JSON', () => {
  const menu = mode => getFEAMenus(mode).find(entry => entry.label === 'File').items;
  assert.equal(menu('3d').find(entry => entry.label === 'Import').children[1].action, 'file.importS2k');
  assert.equal(menu('3d').find(entry => entry.label === 'Export').children[1].action, 'file.exportS2k');
  assert.equal(menu('2d').find(entry => entry.action === 'file.import').label, 'Import JSON');
});

test('imports SAP2000 tables with millimetre units and round-trips the supported model', () => {
  const project = importS2k(source);
  const { model, library } = project;
  assert.deepEqual(project.warnings, []);
  assert.equal(model.nodes[1].x, 3);
  assert.equal(model.nodes[0].restraints.length, 6);
  assert.equal(model.frames[0].rotation, 90);
  assert.deepEqual(model.frames[0].releasesJ, ['RZ']);
  assert.equal(model.frames[0].formulation, 'timoshenko');
  assert.equal(model.shellSections[0].thickness, 0.1);
  assert.equal(library.materials[0].youngsModulus, 200000);
  assert.ok(Math.abs(library.materials[0].density - 7850) < 1e-8);
  assert.equal(library.sections[0].Ix, 200000);
  assert.equal(library.sections[0].Iy, 500000);
  assert.deepEqual(model.loads.map(load => load.values), [[0,0,-6,0,0.5,0], [0,0,-2,0,0,0], [0,0,-2,0,0,0]]);
  assert.deepEqual(model.loadCases[0].patterns, [{ patternId: 1, factor: 1.5 }]);
  const exported = exportS2k(model, library);
  assert.deepEqual(exported.warnings, []);
  assert.match(exported.text, /CurrUnits="KN, m, C"/);
  const restored = importS2k(exported.text);
  assert.deepEqual(restored.model.nodes, model.nodes);
  assert.deepEqual(restored.model.frames, model.frames);
  assert.deepEqual(restored.model.shells, model.shells);
  assert.deepEqual(restored.model.loads, model.loads);
  assert.deepEqual(restored.model.loadCases, model.loadCases);
  assert.ok(Math.abs(restored.library.sections[0].Iy - library.sections[0].Iy) < 1e-7);
});

test('rejects broken references and reports unsupported tables before workspace replacement', () => {
  assert.throws(() => importS2k(source.replace('JointJ=B', 'JointJ=missing')), /Unknown S2K joint missing/);
  assert.throws(() => importS2k(source.replace('N, mm, C', 'unknown, mm, C')), /Unsupported S2K/);
  const withSpring = source.replace('END TABLE DATA', 'TABLE: "JOINT SPRING ASSIGNMENTS 1 - UNCOUPLED"\nJoint=B U1=1\nEND TABLE DATA');
  assert.deepEqual(importS2k(withSpring).warnings, ['JOINT SPRING ASSIGNMENTS 1 - UNCOUPLED']);
});
