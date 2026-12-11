import assert from 'node:assert/strict';
import test from 'node:test';
import { readFile } from 'node:fs/promises';
import { buildInput, defaultValues, defaultInput } from '../src/features/toolbox/tools/timber-pole-wall/timberPoleFields.ts';
import { solveTimberPole, isTimberPoleError, guideCheck } from '../src/features/toolbox/tools/timber-pole-wall/timberPoleCalc.ts';

// Reference values are the cells of Timber_Pole_RTW_Design_By_Height_v2.xlsx: the default scenario holds the
// original cached Excel values, the other scenarios are the same workbook with changed inputs, recalculated
// with LibreOffice (which reproduces every cached Excel value of the original exactly).
const fx = JSON.parse(await readFile(new URL('./fixtures/timber-pole-rtw-reference.json', import.meta.url), 'utf8'));

// Workbook input cell -> field key.
const CELL = {
  E8: 'Sp', E9: 'taper', E10: 'omegaW', E11: 'omegaRet', E12: 'Zt', E13: 'Cc', E14: 'annulus', E16: 'soil',
  E17: 'phiF', E18: 'deltaF', E19: 'gammaF', E20: 'cEff', E21: 'su', E23: 'phiBf', E24: 'deltaBf', E25: 'gammaBf',
  E34: 'hStart', E35: 'hInc', E36: 'hSel', L8: 'wD', L9: 'wL', L10: 'kh', L11: 'water', L12: 'hwRatio',
  L35: 'section', E40: 'roundRails', E41: 'railT', E42: 'railH', E43: 'railTrib', E44: 'span', E45: 'deflLimit', E46: 'j2',
};

const solve = (overrides) => {
  const values = defaultValues();
  for (const [cell, v] of Object.entries(overrides)) values[CELL[cell]] = String(v);
  const out = solveTimberPole(buildInput(values));
  assert.ok(!isTimberPoleError(out), isTimberPoleError(out) ? out.error : '');
  return out;
};

const close = (actual, expected, label, rel = 1e-7) => {
  if (typeof expected === 'string') return assert.equal(String(actual), expected, label);
  const tol = rel * Math.max(1, Math.abs(expected));
  assert.ok(Math.abs(actual - expected) <= tol, `${label}: expected ${expected}, received ${actual}`);
};

for (const [name, scenario] of Object.entries(fx.scenarios)) {
  const c = scenario.cells;
  const cell = (a) => c[a];

  test(`timber pole wall [${name}]: result table by height agrees with the workbook`, () => {
    const r = solve(scenario.overrides);
    r.rows.forEach((row, k) => {
      const n = 117 + k;
      const at = (col) => cell(`${col}${n}`);
      const tag = `H=${row.H}`;
      close(row.H, at('A'), `${tag} H`);
      close(row.poleMin === null ? 'NG' : row.poleMin, at('B'), `${tag} pole`);
      close(row.holeMin, at('C'), `${tag} hole`);
      close(row.Le, at('D'), `${tag} Le`);
      close(row.poleLength, at('E'), `${tag} length`);
      close(row.rails.label, at('F'), `${tag} rails`);
      close(row.MstarS, at('G'), `${tag} M* static`);
      close(row.MstarE, at('H'), `${tag} M* seismic`);
      close(row.Vmax, at('I'), `${tag} V*`);
      close(row.uBend, at('J'), `${tag} u bending`);
      close(row.uShear, at('K'), `${tag} u shear`);
      close(row.uRails, at('L'), `${tag} u rails`);
      close(row.uGov, at('M'), `${tag} u governing`);
      close(row.status, at('N'), `${tag} status`);
    });
    close(r.badHeights, cell('I114'), 'NG / CHECK count');
  });

  test(`timber pole wall [${name}]: embedment and rail detail agree with the workbook`, () => {
    const r = solve(scenario.overrides);
    r.rows.forEach((row, k) => {
      const e = 138 + k;
      const t = 158 + k;
      const tag = `H=${row.H}`;
      const em = row.embed;
      close(em.LeS, cell(`B${e}`), `${tag} Le static`);
      close(em.LeE, cell(`C${e}`), `${tag} Le seismic`);
      close(em.minRule, cell(`D${e}`), `${tag} min rule`);
      close(em.LeAdopted, cell(`E${e}`), `${tag} Le adopted`);
      close(em.ZbmS, cell(`F${e}`), `${tag} Zbm static`);
      close(em.ZbmE, cell(`G${e}`), `${tag} Zbm seismic`);
      close(em.MglS, cell(`H${e}`), `${tag} M*p static`);
      close(em.MpzS, cell(`I${e}`), `${tag} M*pz static`);
      close(em.MglE, cell(`J${e}`), `${tag} M*p seismic`);
      close(em.MpzE, cell(`K${e}`), `${tag} M*pz seismic`);
      close(em.VS, cell(`L${e}`), `${tag} V static`);
      close(em.VE, cell(`M${e}`), `${tag} V seismic`);
      close(row.solverOk ? 'OK' : 'CHECK', cell(`N${e}`), `${tag} solver`);
      const rl = row.rails;
      close(rl.label, cell(`B${t}`), `${tag} rail size`);
      close(rl.pS, cell(`C${t}`), `${tag} p* static`);
      close(rl.pE, cell(`D${t}`), `${tag} p* seismic`);
      close(rl.Ms, cell(`E${t}`), `${tag} rail M static`);
      close(rl.Me, cell(`F${t}`), `${tag} rail M seismic`);
      close(rl.Vs, cell(`G${t}`), `${tag} rail V static`);
      close(rl.Ve, cell(`H${t}`), `${tag} rail V seismic`);
      close(rl.uBendS, cell(`I${t}`), `${tag} rail bending static`);
      close(rl.uBendE, cell(`J${t}`), `${tag} rail bending seismic`);
      close(rl.uShear, cell(`K${t}`), `${tag} rail shear`);
      close(rl.delta, cell(`L${t}`), `${tag} rail deflection`);
      close(rl.uDefl, cell(`M${t}`), `${tag} rail deflection ratio`);
      close(rl.status, cell(`N${t}`), `${tag} rail status`);
    });
  });

  test(`timber pole wall [${name}]: derived parameters, scope checks, capacities and selected-height detail agree`, () => {
    const r = solve(scenario.overrides);
    const { S, E, Dc1 } = r.derived;
    const pairs = [
      [50, 'code'], [52, 'beta'], [53, 'theta'], [54, 'Ka1'], [55, 'Kaq'], [56, 'Ka2'], [57, 'Ka4'], [58, 'Kp'],
      [59, 'gammaFw'], [60, 'hwRatio'], [61, 'c'], [62, 'Zt'], [63, 'lam5'], [64, 'prm6'], [65, 'aa'], [66, 'aq'],
      [67, 'aw'], [68, 'phiP'], [69, 'omega'], [70, 'gammaMin'], [71, 'minEmbed'],
    ];
    for (const [row, key] of pairs) {
      close(Math.abs(S[key]) < 1e-12 ? 0 : S[key], Math.abs(cell(`E${row}`)) < 1e-12 ? 0 : cell(`E${row}`), `static ${key}`, 1e-9);
      close(Math.abs(E[key]) < 1e-12 ? 0 : E[key], Math.abs(cell(`F${row}`)) < 1e-12 ? 0 : cell(`F${row}`), `seismic ${key}`, 1e-9);
    }
    close(Dc1, cell('E72'), 'Dc1');
    r.scope.checks.forEach((chk, i) => close(chk.status, cell(`M${50 + i}`), `scope ${chk.id}`));
    close(r.scope.overall, cell('M64'), 'overall scope');

    r.capacities.poles.forEach((p, i) => {
      const n = 80 + i;
      close(p.size, cell(`A${n}`), 'size'); close(p.Zp, cell(`B${n}`), 'Zp');
      close(p.MnS, cell(`C${n}`), 'MnS'); close(p.MnE, cell(`D${n}`), 'MnE');
      close(p.VnS, cell(`E${n}`), 'VnS'); close(p.VnE, cell(`F${n}`), 'VnE');
    });
    r.capacities.roundRails.forEach((rr, i) => {
      const n = 91 + i;
      close(rr.size, cell(`H${n}`), 'round size'); close(rr.Z, cell(`I${n}`), 'round Z'); close(rr.I, cell(`J${n}`), 'round I');
      close(rr.MnS, cell(`K${n}`), 'round MnS'); close(rr.MnE, cell(`L${n}`), 'round MnE');
      close(rr.VnS, cell(`M${n}`), 'round VnS'); close(rr.VnE, cell(`N${n}`), 'round VnE');
    });
    const rp = r.capacities.rail;
    close(rp.Z, cell('L78'), 'rail Z'); close(rp.I, cell('L79'), 'rail I'); close(rp.Av, cell('L80'), 'rail Av');
    close(rp.MnS, cell('L83'), 'rail MnS'); close(rp.MnE, cell('M83'), 'rail MnE');
    close(rp.VnS, cell('L84'), 'rail VnS'); close(rp.VnE, cell('M84'), 'rail VnE');
    close(rp.limit, cell('L89'), 'rail limit');

    const dt = r.detail;
    close(dt.S.Zo, cell('E103'), 'Zo static'); close(dt.E.Zo, cell('F103'), 'Zo seismic');
    close(dt.S.Le, cell('E104'), 'Lemin static'); close(dt.E.Le, cell('F104'), 'Lemin seismic');
    close(dt.minApp, cell('E105'), 'min A.1'); close(dt.LeAdopted, cell('E106'), 'Le adopted');
    close(dt.S.Zbm, cell('E107'), 'Zbm static'); close(dt.E.Zbm, cell('F107'), 'Zbm seismic');
    close(dt.S.Vgl, cell('E108'), 'V*p static'); close(dt.E.Vgl, cell('F108'), 'V*p seismic');
    close(dt.S.Mgl, cell('E109'), 'M*p static'); close(dt.E.Mgl, cell('F109'), 'M*p seismic');
    close(dt.S.Mpz, cell('E110'), 'M*pz static'); close(dt.E.Mpz, cell('F110'), 'M*pz seismic');
    close(dt.S.ok ? 'OK' : 'CHECK', cell('E111'), 'solver static');
    close(dt.E.ok ? 'OK' : 'CHECK', cell('F111'), 'solver seismic');
    close(dt.ruleOfThumb, cell('M103'), 'rule of thumb'); close(dt.LePlus25, cell('M105'), 'Le + 25%'); close(dt.LeOverH, cell('M106'), 'Le/H');
  });
}

test('timber pole wall: guide App. F worked example is reproduced', () => {
  for (const g of guideCheck(defaultInput())) {
    // The guide quotes 2-3 significant figures.
    assert.ok(Math.abs(g.value - g.guide) <= 0.05, `${g.label}: guide ${g.guide}, tool ${g.value}`);
  }
});

test('timber pole wall: the selected-height design uses the table procedure', () => {
  const r = solve({ E36: 1.2 });
  const row = r.rows.find((x) => Math.abs(x.H - 1.2) < 1e-9);
  assert.equal(r.selected.poleMin, row.poleMin);
  assert.equal(r.selected.holeMin, row.holeMin);
  assert.equal(r.selected.Le, row.Le);
  assert.equal(r.selected.rails.label, row.rails.label);
});

test('timber pole wall: out-of-range and inconsistent inputs are reported, not computed', () => {
  const values = defaultValues();
  values.Sp = '9';
  assert.match(solveTimberPole(buildInput(values)).error, /Pole spacing/);
  const v2 = defaultValues();
  v2.deltaF = '40';
  assert.match(solveTimberPole(buildInput(v2)).error, /Interface friction/);
  const v3 = defaultValues();
  v3.Sp = '';
  assert.match(solveTimberPole(buildInput(v3)).error, /Pole spacing/);
});
