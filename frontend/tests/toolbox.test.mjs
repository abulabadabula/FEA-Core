import assert from 'node:assert/strict';
import test from 'node:test';
import { solveBeam } from '../src/features/toolbox/tools/beam-fea/beamSolver.ts';
import { computeLoads } from '../src/features/toolbox/tools/nzs1170-loads/nzsCalc.ts';
import { buildInput, defaultState as defaultNzsState } from '../src/features/toolbox/tools/nzs1170-loads/nzsState.ts';
import { solvePortal } from '../src/features/toolbox/tools/portal-frame/portalSolver.ts';
import { defaultInput as defaultPlywoodInput } from '../src/features/toolbox/tools/plywood-shear-wall/plywoodFields.ts';
import { solvePlywood } from '../src/features/toolbox/tools/plywood-shear-wall/plywoodCalc.ts';
import { defaultInput as defaultBeamInput } from '../src/features/toolbox/tools/concrete-beam/concreteBeamFields.ts';
import { solveBeam as solveConcreteBeam } from '../src/features/toolbox/tools/concrete-beam/concreteBeamCalc.ts';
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

test('toolbox seismic distribution reproduces the Excel workbook (storey forces, drift, member shears, end loads)', async () => {
  const { readFile } = await import('node:fs/promises');
  const { solveSeismic } = await import('../src/features/toolbox/tools/seismic-distribution/seismicSolver.ts');
  const { defaultLibrary } = await import('../src/features/toolbox/tools/seismic-distribution/seismicLibrary.ts');
  const fx = JSON.parse(await readFile(new URL('./fixtures/seismic-distribution-reference.json', import.meta.url), 'utf8'));
  const i = fx.input;
  const blank = (v) => (v === null || v === undefined ? Number.NaN : Number(v));
  const none = { mu: Number.NaN, sp: Number.NaN, kt: Number.NaN, t1: Number.NaN };
  const result = solveSeismic({
    Z: i.Z, kp: i.kp, siteClass: i.siteClass, ea: i.ea, comb: i.comb, driftLimit: i.driftLimit,
    typeX: i.typeX, typeY: i.typeY, overX: none, overY: none,
    levels: i.levels.filter((l) => l[1] != null).map((l) => ({ name: l[0], h: l[1], G: l[2], Q: l[3], psi: l[4], clad: l[5] })),
    outline: i.outline.filter((p) => p[0] != null).map((p) => [p[0], p[1]]),
    library: defaultLibrary().filter((r) => r.name).map((r) => ({
      name: r.name, family: r.family, k: +r.k, n: +r.n, kt: +r.kt, mu: +r.mu, sp: +r.sp,
    })),
    members: i.members.map((m) => ({
      id: m[0], type: m[1], level: m[2], active: m[3] === 1, x1: blank(m[4]), y1: blank(m[5]),
      x2: blank(m[6]), y2: blank(m[7]), kOverride: blank(m[8]), g: blank(m[9]), gc: blank(m[10]),
    })),
  });
  const rel = (actual, expected) => near(actual / Math.max(1, Math.abs(expected)), expected / Math.max(1, Math.abs(expected)), 1e-9);
  assert.deepEqual(result.warnings, []);
  rel(result.Wt, fx.summary.Wt); rel(result.Cx, fx.summary.Cx); rel(result.Cy, fx.summary.Cy);
  rel(result.X.V, fx.summary.V[0]); rel(result.Y.V, fx.summary.V[1]);
  fx.levels.forEach((ref, k) => {
    const l = result.levels[k];
    for (const [a, b] of [['Fx', 'Fx'], ['Vx', 'Vx'], ['Fy', 'Fy'], ['Vy', 'Vy'], ['xR', 'xR'], ['yR', 'yR'], ['Kt', 'Kt'],
      ['dX', 'dX'], ['dY', 'dY'], ['rot', 'rot'], ['uX', 'uX'], ['uY', 'uY'], ['vertX', 'vX'], ['vertY', 'vY']]) rel(l[a], ref[b]);
    assert.equal(l.check, ref.chk);
  });
  const active = result.members.filter((m) => m.active);
  assert.equal(active.length, fx.members.length);
  active.forEach((m, idx) => {
    const ref = fx.members[idx];
    for (const [a, b] of [['design1', 'an'], ['design2', 'ao'], ['noAcc1', 'ap'], ['noAcc2', 'aq'], ['M', 'M'], ['T', 'T'], ['down', 'down'], ['up', 'up']]) rel(m[a], ref[b]);
  });
});

test('toolbox NZS 1170 loads preserves the source example and recalculates snow-region inputs', () => {
  const state = defaultNzsState();
  const example = computeLoads(buildInput(state));
  assert.equal(example.error, undefined);
  near(example.gravity.roofArea, 240);
  near(example.gravity.wallWeight, 3.6);
  near(example.wind.forceUls, 86.17890996);
  near(example.seismic.vUls, 169.252356);
  near(example.combos.roofDown, 0.615);

  const snowySite = computeLoads(buildInput({ ...state, altitude: '500', snowRegion: 'N3' }));
  assert.equal(snowySite.error, undefined);
  near(snowySite.snow.sUls, 0.91875);
  near(snowySite.combos.roofDown, 1.15875);
});

test('toolbox plywood shear wall reproduces the SED_Plywood_Shear_Wall_Check workbook example', () => {
  const result = solvePlywood(defaultPlywoodInput());
  assert.equal(result.error, undefined);
  const { v } = result;
  near(v.vstar, 10.4166666666667, 1e-9);
  near(v.Mi, 75, 1e-9);
  near(v.Tstar, 33.112582781457, 1e-9);
  near(v.phivn, 12.9066666666667, 1e-9);
  near(v.Vo, 58.08, 1e-9);
  near(v.r, 2.3232, 1e-9);
  near(v.To, 76.9271523178808, 1e-9);
  near(v.Kc, 274.066126455971, 1e-8);
  near(v.Ktheta, 37451794.4850545, 1e-3);
  near(v.theta, 0.00200257426997068, 1e-12);
  near(v.Dtot, 16.295144369345, 1e-9);
  near(v.Htot, 43.9068793988623, 1e-9);
  near(v.Itot, 60, 1e-9);
  near(v.I4, 34.2431206011377, 1e-9);
  near(v.enu, 5.70718676685628, 1e-9);
  near(v.Dcap, 97.7568793988623, 1e-9);
  near(v.mucap, 3.33968893043428, 1e-9);
  near(v.Geq, 24.6857142857143, 1e-9);
  near(v.Eeq, 2860.92715231788, 1e-8);
  const util = [0.807076446280992, 0.666666666666667, 0.864285714285714, 0.706635364472009, 0.31406016198756,
    0.571660070134659, 0.916666666666667, 0.874172185430464, 0.801324503311259, 0.915799432355724,
    0.864285714285714, 0.475598897238023, 0.61376754627356, 0.898287254438961];
  assert.equal(result.summary.length, util.length);
  result.summary.forEach((row, k) => { near(row.util, util[k], 1e-9); assert.equal(row.status, 'OK'); });
  assert.equal(result.overall, 'ALL OK');
  assert.equal(result.step7.at(-1).status, 'OK');
  assert.equal(result.step1[1].sub, '25·1000/2400');
});

test('toolbox plywood shear wall flags failing checks and rejects unusable inputs', () => {
  const weak = solvePlywood({ ...defaultPlywoodInput(), V: 40 });
  assert.equal(weak.error, undefined);
  assert.equal(weak.overall, 'CHECK FAILS');
  assert.equal(weak.summary[0].status, 'NG');
  assert.ok(solvePlywood({ ...defaultPlywoodInput(), V: 0 }).error);
  assert.ok(solvePlywood({ ...defaultPlywoodInput(), ns: 3 }).error);
  const two = solvePlywood({ ...defaultPlywoodInput(), ns: 2 });
  near(two.v.phivn, 2 * 12.9066666666667, 1e-9);
});

test('toolbox concrete beam reproduces the Concrete_Beam_Calc_NZS3101_rev workbook example', () => {
  const result = solveConcreteBeam(defaultBeamInput());
  assert.equal(result.error, undefined);
  const { v } = result;
  near(v.Ec, 25049.148696413955, 1e-9);
  near(v.As, 1884.9555921538758, 1e-9);
  near(v.d, 305, 1e-12);
  near(v.spacing, 82, 1e-12);
  near(v.clear, 62, 1e-12);
  near(v.Mstar, 80.99506986666665, 1e-9);
  near(v.Vstar, 107.21400533333335, 1e-9);
  near(v.phiMn, 214.7285554296781, 1e-9);
  near(v.utilM, 0.3771974794157822, 1e-9);
  near(v.AsReq, 652.1861215803272, 1e-8);
  near(v.Vc, 155.92331291357837, 1e-9);
  near(v.Vs, 239.5464398362217, 1e-9);
  near(v.utilV, 0.36147393351104623, 1e-9);
  near(v.smax, 152.5, 1e-12);
  near(v.legSp, 146.66666666666666, 1e-9);
  near(v.Tthr, 8.91, 1e-9);
  near(v.Tn, 10.72, 1e-9);
  near(v.TnProv, 31.569023027385267, 1e-9);
  near(v.Icr, 832382078.5055748, 1e-3);
  near(v.delta1, 1.266675625940222, 1e-9);
  near(v.dTot, 1.434084488248779, 1e-9);
  near(v.wCr, 0.1956841000536158, 1e-9);
  near(v.Ld, 986.208838138918, 1e-8);
  near(v.Ldh, 268.8, 1e-9);
  const ratios = [0.3771974794157822, 0.36147393351104623, null, 0.21111260432337034, 0.1792605610310974, 0.6522803335120527, 75];
  assert.equal(result.summary.length, ratios.length);
  result.summary.forEach((row, k) => {
    if (ratios[k] === null) assert.equal(row.value, null); else near(row.value, ratios[k], 1e-9);
  });
  assert.deepEqual(result.summary.map((row) => row.check), ['OK', 'OK', 'N/A', 'OK', 'OK', 'OK', 'OK']);
  assert.equal(result.overall, 'ALL OK');
});

test('toolbox concrete beam flags failing checks, switches to a cantilever and rejects unusable inputs', () => {
  const base = defaultBeamInput();
  const weak = solveConcreteBeam({ ...base, P: 600 });
  assert.equal(weak.error, undefined);
  assert.equal(weak.overall, 'NOT OK');
  assert.equal(weak.summary[0].check, 'NOT OK');

  const thin = solveConcreteBeam({ ...base, c: 50 });
  assert.equal(thin.summary[6].check, 'NOT OK');

  const torsion = solveConcreteBeam({ ...base, Tstar: 20 });
  assert.equal(torsion.error, undefined);
  assert.notEqual(torsion.summary[2].check, 'N/A');
  assert.ok(Number.isFinite(torsion.summary[2].value));

  // A second bar layer moves the centroid of the tension steel up the section.
  const layered = solveConcreteBeam({ ...base, nb2: 3, db2: 16 });
  assert.equal(layered.error, undefined);
  near(layered.v.ybar, (6 * Math.PI * 400 / 4 * 95 + 3 * Math.PI * 256 / 4 * (75 + 10 + 20 + 25 + 8)) / (6 * Math.PI * 400 / 4 + 3 * Math.PI * 256 / 4), 1e-9);

  // The cantilever carries tension in the top bars.
  const cantilever = solveConcreteBeam({ ...base, beamType: 'Cantilever beam', L: 1.2, aPos: 1.0 });
  assert.equal(cantilever.error, undefined);
  assert.equal(cantilever.geom.simple, false);
  near(cantilever.geom.tens.d1, 16, 1e-12);
  near(cantilever.v.d, 400 - (75 + 10 + 8), 1e-12);
  near(cantilever.v.Vstar, 19.90056 * 1.2 + 125, 1e-9);

  assert.ok(solveConcreteBeam({ ...base, B: 0 }).error);
  assert.ok(solveConcreteBeam({ ...base, nlegs: 1 }).error);
  assert.ok(solveConcreteBeam({ ...base, nb1: 0 }).error);
  assert.ok(solveConcreteBeam({ ...base, kP: 2 }).error);
  assert.ok(solveConcreteBeam({ ...base, beamType: 'Frame' }).error);
});

test('toolbox concrete column reproduces the reference N-M curves (GB parameters, no displaced-concrete deduction)', async () => {
  const { readFile } = await import('node:fs/promises');
  const { buildBars, computeUniaxial } = await import('../src/features/toolbox/tools/concrete-column/concreteColumnCalc.ts');
  const fx = JSON.parse(await readFile(new URL('./fixtures/concrete-column-reference.json', import.meta.url), 'utf8'));
  const bars = buildBars(400, 600, 30, 8, 20, 2, 18, 2, 18);
  assert.equal(bars.length, fx.bars);
  const sec = {
    b: 400, h: 600, bars, fc: fx.concrete.fc, alpha1: fx.concrete.alpha1, beta1: fx.concrete.beta1,
    ecu: fx.concrete.epsCu, fy: fx.fy, Es: fx.Es,
  };
  const rel = (actual, expected) => near(actual / Math.max(1, Math.abs(expected)), expected / Math.max(1, Math.abs(expected)), 1e-9);
  for (const axis of ['x', 'y']) {
    const ref = fx[axis];
    const u = computeUniaxial(sec, axis, false);
    assert.equal(u.points.length, ref.n);
    rel(u.N0, ref.N0);
    rel(u.balanced.xn, ref.bal.xn); rel(u.balanced.N, ref.bal.N); rel(u.balanced.M, ref.bal.M);
    rel(u.pureBending.M, ref.pure); rel(u.maxMoment.M, ref.maxM);
    [0, 40, 80].forEach((idx, k) => { rel(u.points[idx].N, ref.samples[k].N); rel(u.points[idx].M, ref.samples[k].M); });
  }
});

test('toolbox concrete column default example is self-consistent and checks the design action', async () => {
  const { solveColumn } = await import('../src/features/toolbox/tools/concrete-column/concreteColumnCalc.ts');
  const { defaultInput } = await import('../src/features/toolbox/tools/concrete-column/concreteColumnFields.ts');
  const input = defaultInput();
  const r = solveColumn(input);
  assert.equal(r.error, undefined);
  const Ast = 4 * Math.PI * 20 ** 2 / 4 + 8 * Math.PI * 16 ** 2 / 4;
  near(r.v.Ast, Ast, 1e-6);
  near(r.v.N0 * 1000, 0.85 * 30 * (400 * 600 - Ast) + 500 * Ast, 1e-3);
  near(r.v.Nt * 1000, -500 * Ast, 1e-6);
  near(r.v.phiNnMax, 0.85 * 0.85 * r.v.N0, 1e-6);
  // The curves end at N0, and the design surface stops at the axial cap.
  near(r.nominalX.at(-1).N, r.v.N0, 1e-6);
  near(r.designX.at(-1).N, r.v.phiNnMax, 1e-6);
  // The extreme tension bar yields exactly at the balanced point (εy = fy/Es).
  assert.ok(r.v.NbX > 0 && r.v.MbX > 0 && r.v.NbY > 0 && r.v.MbY > 0);
  assert.ok(r.v.M0X > 0 && r.v.M0X < r.v.MbX * 1.05);
  // A demand on the surface passes; scaling the moments well past capacity fails.
  assert.equal(r.allOk, true);
  assert.ok(r.design.ratio < 1);
  const over = solveColumn({ ...input, Mxstar: input.Mxstar * 4, Mystar: input.Mystar * 4 });
  assert.equal(over.allOk, false);
  assert.ok(over.design.ratio > 1);
  assert.equal(solveColumn({ ...input, Nstar: r.v.phiNnMax + 1 }).allOk, false);
  assert.match(solveColumn({ ...input, b: 50 }).error, /too small/);
});
