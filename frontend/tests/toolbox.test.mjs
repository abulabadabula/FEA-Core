import assert from 'node:assert/strict';
import test from 'node:test';
import { solveBeam } from '../src/features/toolbox/tools/beam-fea/beamSolver.ts';
import { solvePortal } from '../src/features/toolbox/tools/portal-frame/portalSolver.ts';
import { computeSection } from '../src/features/toolbox/tools/section-properties/sectionCalc.ts';

const near = (actual, expected, tolerance = 1e-6) =>
  assert.ok(Math.abs(actual - expected) <= tolerance, `Expected ${expected}, received ${actual}`);

test('toolbox section properties agree with a rectangular section with a centred void', () => {
  const result = computeSection([
    { kind: 'rect', sign: 1, x: 0, y: 0, w: 100, h: 200 },
    { kind: 'rect', sign: -1, x: 10, y: 10, w: 80, h: 180 },
  ]);
  assert.equal(result.error, undefined);
  near(result.A, 100 * 200 - 80 * 180);
  near(result.xc, 50);
  near(result.yc, 100);
  near(result.Ix, (100 * 200 ** 3 - 80 * 180 ** 3) / 12);
  near(result.Iy, (200 * 100 ** 3 - 180 * 80 ** 3) / 12);
  near(result.Ixy, 0);
});

test('toolbox beam reproduces the reactions, moment and deflection of a simply supported beam', () => {
  const length = 4;
  const load = 10;
  const result = solveBeam({
    leftCant: 0, rightCant: 0, spans: [length], fixed: [false, false],
    material: 'Steel', sub: 'G350', sectionType: 'Custom A / I / Z', axis: 'x-x',
    customA: 4000, customI: 20, customZ: 200, fyOverride: 350,
    eOverride: 200_000, gammaOverride: 0, selfWeight: false,
    k2: 1, limSpan: 300, limCant: 200,
    points: [{ x: length / 2, p: load, kind: 'Dead' }], dists: [],
    combos: [{ id: 'SLS-G', state: 'SLS', g: 1, q: 0, e: 0, w: 0, s: 0 }],
    selected: 'SLS-G',
  });
  assert.equal(result.error, undefined);
  const combo = result.combos[result.chosen];
  result.reactions.forEach(({ R }) => near(R, load / 2));
  near(combo.equilibrium, 0);
  near(combo.Mmax, load * length / 4);
  near(Math.max(Math.abs(combo.Dmax), Math.abs(combo.Dmin)), load * length ** 3 * 1000 / (48 * result.EI));
});

test('toolbox portal frame balances a symmetric apex load and rejects loads outside a member', () => {
  const load = 24;
  const input = {
    span: 8, h1: 4, h2: 4, xa: 4, ya: 7, fixL: false, fixR: false,
    members: Array.from({ length: 4 }, () => ({ E: 200, A: 5000, I: 50 })),
    points: [{ row: 1, member: 2, caseIdx: 0, dir: 'Grav', a: 5, p: load }],
    dists: [], cases: [{ name: 'Dead', kind: 'Case', factors: [1, 0, 0, 0, 0] }],
    selected: 0, deflScale: 0,
  };
  const result = solvePortal(input);
  assert.equal(result.error, undefined);
  const { reactions, residual } = result.cases[0];
  reactions.forEach(({ ry, m }) => { near(ry, load / 2); near(m, 0); });
  near(reactions[0].rx + reactions[1].rx, 0);
  residual.forEach(value => near(value, 0));
  assert.match(solvePortal({ ...input, points: [{ ...input.points[0], a: 6 }] }).error, /position/);
});
