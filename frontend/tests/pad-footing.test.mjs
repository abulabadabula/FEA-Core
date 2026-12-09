import assert from 'node:assert/strict';
import test from 'node:test';
import { defaultInput, defaultValues, defaultHeader, buildInput } from '../src/features/toolbox/tools/pad-footing/padFootingFields.ts';
import { solvePad, isPadError } from '../src/features/toolbox/tools/pad-footing/padFootingCalc.ts';

const near = (actual, expected, tolerance = 1e-6, label = '') =>
  assert.ok(Math.abs(actual - expected) <= tolerance, `${label} expected ${expected}, received ${actual}`);

const solve = (input = defaultInput()) => {
  const out = solvePad(input);
  assert.ok(!isPadError(out), isPadError(out) ? out.error : '');
  return out;
};

// Reference values are the cached results of Pad_Footing_NZ_B1_Design_Revised.xlsm with its default inputs.
test('pad footing: design actions, contact pressure and bearing agree with the workbook', () => {
  const r = solve();
  const V = [1977.885, 2639.52, 1913.16, 2073.16, 1238.59, 1398.59, 1791.38, 1491.38, 2052.7];
  V.forEach((v, i) => near(r.V[i], v, 1e-3, `V${i + 1}`));
  near(r.Myb[1], 338.25, 1e-9, 'My,b comb 2');
  near(r.Mxb[1], 229.5, 1e-9, 'Mx,b comb 2');
  near(r.pmax[8], 323.4513512436224, 1e-6, 'SLS pmax');
  near(r.kern[6], 0.8384647191391155, 1e-9, 'kern comb 7');
  near(r.qu[0], 1371.1713, 1e-3, 'qu comb 1');
  near(r.qu[1], 1347.1545, 1e-3, 'qu comb 2');
  near(r.qdbs[1], 673.5772392316472, 1e-6, 'qdbs comb 2');
  near(r.qd[1], 341.44351048111787, 1e-6, 'qd comb 2');
  near(Math.max(...r.uBear), 0.5069107009473837, 1e-9, 'bearing utilisation');
  near(Math.max(...r.uEcc), 0.39582363180080876, 1e-9, 'eccentricity utilisation');
  near(Math.max(...r.uSlide), 0.1558508779883397, 1e-9, 'sliding utilisation');
  near(r.S[1], 1523.9276, 1e-3, 'S comb 2');
});

test('pad footing: flexure, anchorage, shear and punching agree with the workbook', () => {
  const r = solve();
  near(r.dX, 667, 1e-9); near(r.dY, 651, 1e-9);
  near(r.fx.AsProv, 1340.412865531645, 1e-9, 'As,prov');
  near(r.fx.Mn, 438.2203, 1e-3, 'Mn');
  near(r.fx.maxmstar, 256.8834829330445, 1e-6, 'm*x');
  near(r.fy.maxmstar, 194.56678206997086, 1e-6, 'm*y');
  near(r.fx.maxuM, 0.6896436763575693, 1e-9, 'flexure util X');
  near(r.fy.maxuM, 0.5354472554889975, 1e-9, 'flexure util Y');
  near(r.fx.maxAsReq, 1050, 1e-6, 'As,req (minimum governs)');
  near(r.fx.maxuAs, 0.7833407355304223, 1e-9, 'steel util');
  near(r.fx.Ld, 572.0711880836012, 1e-6, 'Ld X');
  near(r.fx.uAnch, 0.4486832847714519, 1e-9, 'anchorage X');
  near(r.fy.uAnch, 0.5085077227409789, 1e-9, 'anchorage Y');
  near(r.sx.maxV, 548.2894950714111, 1e-6, 'V*x');
  near(r.sx.maxUtil, 0.9013934983682411, 1e-9, 'shear util X');
  near(r.sy.maxUtil, 0.7042739246390861, 1e-9, 'shear util Y');
  near(r.pun.maxV, 0.8046163908818543, 1e-9, 'v*');
  near(r.pun.maxUtil, 0.5876087298991809, 1e-9, 'punching util');
  assert.equal(r.plotIndex, 1);
  near(r.uStructAll, 0.9013934983682411, 1e-9, 'structural utilisation');
});

test('pad footing: report caps, settlement and the overall result agree with the workbook', () => {
  const r = solve();
  near(r.uSls, 3.2345135124362243, 1e-9, 'SLS pressure ratio');
  near(r.uOverall, 3.2345135124362243, 1e-9, 'overall utilisation');
  near(r.uReport, 2.2762900698741193, 1e-9, 'report cap utilisation');
  assert.equal(r.reportOk, 'FAIL');
  assert.equal(r.overall, 'CHECK FAILS - REVISE');
  assert.equal(r.settle.valid, true);
  near(r.settle.total, 18.076149668754795, 1e-6, 'settlement');
  near(r.settle.peakTotal, 26.81841978207337, 1e-6, 'peak sensitivity');
  near(r.settle.recon, 0, 1e-12);
  assert.equal(r.settle.totalCheck, 'LIMIT REQUIRED');
  assert.equal(r.settle.diffCheck, 'ADJACENT DATA');
  assert.equal(r.settle.coverage, 'BELOW REPORT');
  assert.equal(r.settle.status, 'REVIEW REQUIRED');
});

test('pad footing: a larger pad with the report limits met passes, and the settlement review still gates the result', () => {
  const values = defaultValues();
  Object.assign(values, { B: '4.2', L: '3.8', h: '0.9', qsls: '250', qUltReport: '600' });
  const r = solve(buildInput(values, defaultHeader()));
  assert.ok(r.uGeo < 1, `geo ${r.uGeo}`);
  assert.equal(r.reportOk, 'OK');
  assert.notEqual(r.overall, 'CHECK FAILS - REVISE');
  assert.equal(r.overall, 'SETTLEMENT REVIEW REQUIRED');
});

test('pad footing: undrained analysis and a hand check of the bearing factors', () => {
  const values = defaultValues();
  values.drained = 'Undrained';
  const r = solve(buildInput(values, defaultHeader()));
  near(r.Nc, 5.14, 1e-12);
  assert.ok(r.qu[1] > 0);
  const d = solve();
  near(d.Nq, 18.401, 1e-3, 'Nq at 30 deg');
  near(d.Nc, 30.140, 1e-3, 'Nc at 30 deg');
  near(d.Ng, 2 * (d.Nq - 1) * Math.tan(Math.PI / 6), 1e-9, 'Ng');
});

test('pad footing: bad input is reported, not thrown', () => {
  const values = defaultValues();
  values.h = '0.05';
  const out = solvePad(buildInput(values, defaultHeader()));
  assert.ok(isPadError(out));
  const none = defaultValues();
  none.B = '';
  assert.ok(isPadError(solvePad(buildInput(none, defaultHeader()))));
});

test('pad footing: B1/VM4 mode keeps the ULS results and does not gate on settlement', () => {
  const vm2 = solve();
  const header = { ...defaultHeader(), basis: 'B1/VM4' };
  const vm4 = solve(buildInput(defaultValues(), header));
  near(vm4.qu[1], vm2.qu[1], 1e-9, 'qu');
  near(vm4.uOverall, vm2.uOverall, 1e-12, 'overall utilisation');
  const values = defaultValues();
  Object.assign(values, { B: '4.2', L: '3.8', h: '0.9', qsls: '250', qUltReport: '600' });
  const ok = solve(buildInput(values, header));
  assert.equal(ok.overall, 'CHECKS PASS - SEE LIMITATIONS');
  const ok2 = solve(buildInput(values, defaultHeader()));
  assert.equal(ok2.overall, 'SETTLEMENT REVIEW REQUIRED');
});
