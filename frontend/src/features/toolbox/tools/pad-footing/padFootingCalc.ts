// Pad footing design to NZBC B1: biaxial actions on a buried concrete pad with earth load.
// Port of the "Footing" sheet of Pad_Footing_NZ_B1_Design_Revised.xlsm.
//
//   Actions       AS/NZS 1170.0 combinations (B1/VM1): 1.35G, 1.2G+1.5Q, wind, earthquake and SLS G+Q
//   Geotechnical  B1/VM2 2nd edition (effective 28 Jul 2025): bearing strength with effective area,
//                 shape / depth / inclination factors, sliding, eccentricity limit B/6
//                 (the earlier B1/VM4 gives the same ULS equations and strength reduction ranges)
//   Structure     NZS 3101:2006 (B1/VM1): flexure at the column face, anchorage, one-way shear at d,
//                 punching shear at d/2
//   Settlement    preliminary 2V:1H layer compression (not a B1/VM2 prescribed method)
//
// Units: kN, kPa, m, mm, MPa unless a name says otherwise.

export const COMBO_NAMES = [
  '1: 1.35G', '2: 1.2G+1.5Q', '3: 1.2G+Wu+ψcQ', '4: 1.2G-Wu+ψcQ',
  '5: 0.9G+Wu', '6: 0.9G-Wu', '7: G+Eu+ψEQ', '8: G-Eu+ψEQ',
] as const;
export const SLS_NAME = 'SLS: G+Q';
const NU = 8; // ULS combinations; index 8 is the SLS combination

export type CodeBasis = 'B1/VM2' | 'B1/VM4';

export interface PadInput {
  basis: CodeBasis;
  // geometry
  B: number; L: number; h: number; cx: number; cy: number; Df: number; Dw: number;
  // soil
  gc: number; gamma: number; gammaSat: number; gammaW: number; qs: number;
  drained: 'Drained' | 'Undrained'; cEff: number; phiEff: number; su: number;
  loose: 'Yes' | 'No'; depthFactors: 'Yes' | 'No';
  phiBc: number; phiBcE: number; phiSl: number; Pp: number; qsls: number;
  // concrete
  fc: number; fy: number; cover: number; dbx: number; sx: number; dby: number; sy: number;
  bottom: 'X' | 'Y'; phiF: number; phiV: number; eOver: 'Yes' | 'No'; ka: number;
  beamMin: 'Yes' | 'No'; rhoS: number;
  // combinations
  psiC: number; psiE: number; plotComb: number;
  // actions [G, Q, W, E]
  N: [number, number, number, number];
  Hx: [number, number, number, number];
  Hy: [number, number, number, number];
  Mx: [number, number, number, number];
  My: [number, number, number, number];
  // geotechnical report limits
  qUltReport: number; phiReport: number;
  // settlement
  Hcomp: number; Ecomp: number; nu: number; gamma0: number; Dgw: number; Dinv: number;
  stiffConfirmed: 'Yes' | 'No'; deepConfirmed: 'Yes' | 'No';
  limitTotal: number; refSettlement: number; distance: number; diffCriterion: number;
}

export type PadError = { error: string };
export const isPadError = (v: PadResult | PadError): v is PadError => 'error' in v;

const rad = (d: number) => (d * Math.PI) / 180;
const deg = (r: number) => (r * 180) / Math.PI;
const max = Math.max;
const min = Math.min;
const arr = <T,>(n: number, fn: (i: number) => T): T[] => Array.from({ length: n }, (_, i) => fn(i));
const maxOf = (a: number[], n = NU) => Math.max(...a.slice(0, n));

export interface StripDiagram {
  x: number[]; p: number[]; V: number[]; M: number[]; pTotLo: number[]; pTotMid: number[]; pTotHi: number[];
}

export interface SettlementLayer {
  no: number; zTop: number; zBot: number; h: number; depthBgl: number; iAvg: number; stress: number; ds: number; sum: number; peak: number;
}

export type Status = 'OK' | 'FAIL';

export interface SummaryRow {
  key: string; check: string; ref: string; demand: number | null; capacity: number | null; util: number; comb: string; unit: string; status: Status;
}

export interface PadResult {
  // 2.1 plan properties
  A: number; Ac: number; fill: number; hsd: number; hsw: number; Wp: number; Ws: number; Wq: number; uf: number;
  // combination factors
  fG: number[]; fQ: number[]; uQ: number[]; fW: number[]; fE: number[]; eq: number[];
  phiBc: number[]; phiF: number[]; phiS: number[];
  // 2.3 actions (index 0-7 ULS, 8 SLS)
  V: number[]; Vuf: number[]; Hx: number[]; Hy: number[]; Hxuf: number[]; Hyuf: number[];
  Mx: number[]; My: number[]; Mxb: number[]; Myb: number[]; Nu: number[]; ex: number[]; ey: number[];
  // 2.4 contact pressure
  p0: number[]; dpx: number[]; dpy: number[]; pc: number[][]; pmax: number[]; pmin: number[]; kern: number[];
  // 3 soil
  drainedFlag: boolean; phiD: number; cD: number; suD: number; Nq: number; Nc: number; Ng: number; qEff: number; Gam: number;
  Beff: number[]; Leff: number[]; Aeff: number[]; Bmin: number[]; Lmax: number[]; aspect: number[];
  lcs: number[]; lqs: number[]; lgs: number[]; DfB: number[]; lqd: number[]; lcd: number[];
  H: number[]; Huf: number[]; HufB: number[]; HufL: number[]; hRatio: number[]; wL: number[]; wB: number[];
  lqi: number[]; lgi: number[]; lci: number[];
  qu: number[]; qdbs: number[]; qd: number[]; uBear: number[]; uEcc: number[];
  S: number[]; Rsl: number[]; uSlide: number[]; uKern: number[]; uSls: number; sanity: number;
  // 4 net pressure
  pu0: number[]; dpux: number[]; dpuy: number[];
  // 5 parameters
  alpha1: number; beta1: number; Knlim: number; vbMax: number; vbMin: number; dX: number; dY: number; dAvg: number;
  // 6 flexure (x = bars parallel to X)
  fx: Flex; fy: Flex;
  // 7 shear
  sx: Shear; sy: Shear; pun: Punch;
  // 8 utilisation
  uStruct: number[]; uGeo: number; uStructAll: number; uOverall: number; plotIndex: number;
  // 9 report caps
  qDep: number; qdMax: number; uReport: number; reportOk: Status;
  settle: Settlement;
  // result
  overall: string; summary: SummaryRow[]; allOk: boolean;
  diagrams: { x: StripDiagram; y: StripDiagram };
}

export interface Flex {
  span: number; strip: number; col: number; a: number; d: number; AsProv: number; nBars: number; AsMin: number; stress: number; Mn: number;
  pfPlus: number[]; pePlus: number[]; pfMinus: number[]; peMinus: number[];
  Mplus: number[]; Mminus: number[]; Mstar: number[]; mstar: number[]; phiMn: number[]; Kn: number[]; AsReq: number[];
  uM: number[]; uAs: number[]; uKn: number[]; uAsMax: number;
  Ldb: number; Ld: number; Lav: number; uAnch: number;
  maxM: number; maxmstar: number; maxAsReq: number; maxuM: number; maxuAs: number; maxuKn: number;
}

export interface Shear {
  aMinusD: number; rhoW: number; vb: number; kd: number; vc: number;
  psPlus: number[]; psMinus: number[]; Vplus: number[]; Vminus: number[]; Vstar: number[]; phiVc: number[]; util: number[];
  maxV: number; maxUtil: number;
}

export interface Punch {
  b1: number; b2: number; bo: number; Acs: number; inside: boolean; betaC: number; vc: number; gx: number; gy: number; Jx: number; Jy: number;
  Vp: number[]; vStar: number[]; phiVc: number[]; util: number[]; maxV: number; maxUtil: number;
}

export interface Settlement {
  Mmod: number | null; u: number; sigma0: number; qMeanEff: number; qMaxEff: number; qnet: number; qnetPeak: number; pminSls: number;
  valid: boolean; layers: SettlementLayer[]; total: number | null; peakTotal: number | null; stressRatio: number | null; recon: number;
  diff: number | null; totalCheck: string; diffCheck: string; coverage: string; status: string; zoneBottom: number;
}

// ---------------------------------------------------------------------------
// Solver
// ---------------------------------------------------------------------------

function flexure(
  inp: PadInput, r: { pu0: number[]; dpu: number[]; phiF: number[] },
  span: number, strip: number, col: number, d: number, db: number, sp: number, alpha1: number, Knlim: number,
): Flex {
  const { fc, fy, cover, h, beamMin, rhoS } = inp;
  const a = (span - col) / 2;
  const AsProv = (Math.PI * db * db / 4) * 1000 / sp;
  const nBars = Math.floor((strip * 1000 - 2 * cover) / sp) + 1;
  const AsMin = max(beamMin === 'Yes' ? (Math.sqrt(fc) / (4 * fy)) * 1000 * d : 0, rhoS * 1000 * h * 1000);
  const stress = (AsProv * fy) / (alpha1 * fc * 1000);
  const Mn = (AsProv * fy * (d - stress / 2)) / 1e6;
  const n = NU;
  const pfPlus = arr(n, (i) => r.pu0[i] + (r.dpu[i] * col) / span);
  const pePlus = arr(n, (i) => r.pu0[i] + r.dpu[i]);
  const pfMinus = arr(n, (i) => r.pu0[i] - (r.dpu[i] * col) / span);
  const peMinus = arr(n, (i) => r.pu0[i] - r.dpu[i]);
  const Mplus = arr(n, (i) => (strip * a * a * (pfPlus[i] + 2 * pePlus[i])) / 6);
  const Mminus = arr(n, (i) => (strip * a * a * (pfMinus[i] + 2 * peMinus[i])) / 6);
  const Mstar = arr(n, (i) => max(Mplus[i], Mminus[i]));
  const mstar = Mstar.map((m) => m / strip);
  const phiMn = arr(n, (i) => r.phiF[i] * Mn);
  const Kn = arr(n, (i) => (max(0, mstar[i]) * 1e6) / (r.phiF[i] * alpha1 * fc * 1000 * d * d));
  const AsReq = arr(n, (i) => max(((alpha1 * fc * 1000 * (1 - Math.sqrt(max(0, 1 - 2 * min(Kn[i], 0.5)))) * d) / fy), AsMin));
  const uM = arr(n, (i) => (mstar[i] <= 0 ? 0 : mstar[i] / phiMn[i]));
  const uAs = arr(n, (i) => AsReq[i] / AsProv);
  const uKn = arr(n, (i) => Kn[i] / Knlim);
  const maxAsReq = maxOf(AsReq);
  const Ldb = max(max((0.5 * fy * db) / Math.sqrt(fc), 0.04 * fy * db), 200);
  const Ld = max(max((Ldb * maxAsReq) / AsProv, 0.04 * fy * db), 200);
  const Lav = a * 1000 - cover;
  return {
    span, strip, col, a, d, AsProv, nBars, AsMin, stress, Mn,
    pfPlus, pePlus, pfMinus, peMinus, Mplus, Mminus, Mstar, mstar, phiMn, Kn, AsReq, uM, uAs, uKn,
    uAsMax: AsProv / (0.04 * 1000 * h * 1000),
    Ldb, Ld, Lav, uAnch: Lav > 0 ? Ld / Lav : 9.99,
    maxM: maxOf(Mstar), maxmstar: maxOf(mstar), maxAsReq, maxuM: maxOf(uM), maxuAs: maxOf(uAs), maxuKn: maxOf(uKn),
  };
}

function oneWayShear(
  inp: PadInput, pu0: number[], dpu: number[], pe: { plus: number[]; minus: number[] }, span: number, strip: number, col: number, a: number,
  d: number, AsProv: number, phiS: number[], vbMax: number, vbMin: number,
): Shear {
  const { fc, ka } = inp;
  const aMinusD = a - d / 1000;
  const rhoW = AsProv / (1000 * d);
  const vb = min(vbMax, max(vbMin, (0.07 + 10 * rhoW) * Math.sqrt(fc)));
  const kd = d <= 400 ? 1 : Math.pow(400 / d, 0.25);
  const vc = kd * ka * vb;
  const n = NU;
  const psPlus = arr(n, (i) => pu0[i] + (dpu[i] * (col + (2 * d) / 1000)) / span);
  const psMinus = arr(n, (i) => pu0[i] - (dpu[i] * (col + (2 * d) / 1000)) / span);
  const Vplus = arr(n, (i) => (aMinusD > 0 ? (strip * aMinusD * (psPlus[i] + pe.plus[i])) / 2 : 0));
  const Vminus = arr(n, (i) => (aMinusD > 0 ? (strip * aMinusD * (psMinus[i] + pe.minus[i])) / 2 : 0));
  const Vstar = arr(n, (i) => max(Vplus[i], Vminus[i]));
  const phiVc = arr(n, (i) => phiS[i] * vc * strip * d);
  const util = arr(n, (i) => Vstar[i] / phiVc[i]);
  return { aMinusD, rhoW, vb, kd, vc, psPlus, psMinus, Vplus, Vminus, Vstar, phiVc, util, maxV: maxOf(Vstar), maxUtil: maxOf(util) };
}

function stripDiagram(
  inp: PadInput, dir: 'X' | 'Y', Nu: number, pu0: number, dpuSpan: number, Mb: number, tot: { p0: number; dpSpan: number; dpOther: number },
): StripDiagram {
  // Same section functions as the chart-data tables of the sheet. span = pad dimension along the strip axis.
  const span = dir === 'X' ? inp.B : inp.L;
  const col = dir === 'X' ? inp.cx : inp.cy;
  const xs: number[] = [];
  const half = span / 2;
  const nOut = 15;
  for (let k = 0; k < nOut; k++) xs.push(-half + (k * (half - col / 2)) / nOut);
  for (let k = 0; k <= 8; k++) xs.push(-col / 2 + (k * col) / 8);
  for (let k = 1; k <= nOut; k++) xs.push(col / 2 + (k * (half - col / 2)) / nOut);
  // the sheet lists 15 + 5 + 15 + closing points; use a monotone, de-duplicated version of the same range
  const x = Array.from(new Set(xs.map((v) => Number(v.toFixed(6))))).sort((a, b) => a - b);
  const p = x.map((v) => pu0 + (2 * dpuSpan * v) / span);
  const V = x.map((v) =>
    (Nu / span) * (v + half) + ((6 * Mb) / span ** 3) * (v * v - (span * span) / 4) - Nu * min(1, max(0, (v + col / 2) / col)),
  );
  const M = x.map((v) => {
    const cant = v < -col / 2 ? 0 : v < col / 2 ? (Nu * (v + col / 2) ** 2) / (2 * col) : Nu * v;
    const base = (Nu / (2 * span)) * (v + half) ** 2 + ((6 * Mb) / span ** 3) * (v ** 3 / 3 - (span * span * v) / 4 - span ** 3 / 12);
    return base - cant + (v >= 0 ? Mb : 0);
  });
  const lo = x.map((v) => tot.p0 + (2 * tot.dpSpan * v) / span - tot.dpOther);
  const mid = x.map((v) => tot.p0 + (2 * tot.dpSpan * v) / span);
  const hi = x.map((v) => tot.p0 + (2 * tot.dpSpan * v) / span + tot.dpOther);
  return { x, p, V, M, pTotLo: lo, pTotMid: mid, pTotHi: hi };
}

export function solvePad(inp: PadInput): PadResult | PadError {
  const bad = [
    ['B', inp.B], ['L', inp.L], ['h', inp.h], ['cx', inp.cx], ['cy', inp.cy], ['fc', inp.fc], ['fy', inp.fy], ['sx', inp.sx], ['sy', inp.sy],
    ['dbx', inp.dbx], ['dby', inp.dby],
  ].find(([, v]) => !(typeof v === 'number' && v > 0));
  if (bad) return { error: `${bad[0]} must be greater than zero.` };
  if (inp.Df <= 0) return { error: 'Depth to underside of pad Df must be greater than zero.' };
  const { B, L, h, cx, cy, Df, Dw } = inp;
  const A = B * L;
  const Ac = cx * cy;
  const fill = max(0, Df - h);
  const hsd = min(fill, max(Dw, 0));
  const hsw = fill - hsd;
  const Wp = inp.gc * A * h;
  const Ws = (A - Ac) * (inp.gamma * hsd + inp.gammaSat * hsw);
  const Wq = inp.qs * (A - Ac);
  const uf = inp.gammaW * max(0, Df - Dw);

  // 2.2 combination factors
  const fG = [1.35, 1.2, 1.2, 1.2, 0.9, 0.9, 1, 1, 1];
  const fQ = [0, 1.5, inp.psiC, inp.psiC, 0, 0, inp.psiE, inp.psiE, 1];
  const uQ = [0, 1, inp.psiC, inp.psiC, 0, 0, inp.psiE, inp.psiE, 1];
  const fW = [0, 0, 1, -1, 1, -1, 0, 0, 0];
  const fE = [0, 0, 0, 0, 0, 0, 1, -1, 0];
  const eq = [0, 0, 0, 0, 0, 0, 1, 1, 0];
  const ov = inp.eOver === 'Yes';
  const phiBcA = eq.map((e) => (e === 1 && ov ? inp.phiBcE : inp.phiBc));
  const phiFA = eq.map((e) => (e === 1 && ov ? 1 : inp.phiF));
  const phiSA = eq.map((e) => (e === 1 && ov ? 1 : inp.phiV));

  // 2.3 design actions
  const [NG, NQ, NW, NE] = inp.N;
  const permanent = NG + Wp + Ws;
  const T = 9;
  const comb = (g: number, q: number, w: number, e: number, i: number) => fG[i] * g + fQ[i] * q + fW[i] * w + fE[i] * e;
  const V = arr(T, (i) => fG[i] * permanent + fQ[i] * (NQ + Wq) + fW[i] * NW + fE[i] * NE);
  const Vuf = arr(T, (i) => permanent + uQ[i] * (NQ + Wq) + fW[i] * NW + fE[i] * NE);
  const Hx = arr(T, (i) => comb(inp.Hx[0], inp.Hx[1], inp.Hx[2], inp.Hx[3], i));
  const Hy = arr(T, (i) => comb(inp.Hy[0], inp.Hy[1], inp.Hy[2], inp.Hy[3], i));
  const unf = (v: [number, number, number, number], i: number) => v[0] + uQ[i] * v[1] + fW[i] * v[2] + fE[i] * v[3];
  const Hxuf = arr(T, (i) => unf(inp.Hx, i));
  const Hyuf = arr(T, (i) => unf(inp.Hy, i));
  const Mx = arr(T, (i) => comb(inp.Mx[0], inp.Mx[1], inp.Mx[2], inp.Mx[3], i));
  const My = arr(T, (i) => comb(inp.My[0], inp.My[1], inp.My[2], inp.My[3], i));
  const Mxb = arr(T, (i) => Mx[i] + Hy[i] * h);
  const Myb = arr(T, (i) => My[i] + Hx[i] * h);
  const Nu = arr(T, (i) => comb(NG, NQ, NW, NE, i));
  const ex = arr(T, (i) => (V[i] > 0 ? Myb[i] / V[i] : 0));
  const ey = arr(T, (i) => (V[i] > 0 ? Mxb[i] / V[i] : 0));
  const sanityV = arr(T, (i) => (V[i] > 0 ? 0 : 9.99));

  // 2.4 contact pressure, linear full-contact model
  const p0 = V.map((v) => v / A);
  const dpx = Myb.map((m) => (6 * m) / (L * B * B));
  const dpy = Mxb.map((m) => (6 * m) / (B * L * L));
  const pc = arr(T, (i) => [p0[i] + dpx[i] + dpy[i], p0[i] - dpx[i] + dpy[i], p0[i] - dpx[i] - dpy[i], p0[i] + dpx[i] - dpy[i]]);
  const pmax = pc.map((c) => Math.max(...c));
  const pmin = pc.map((c) => Math.min(...c));
  const kern = arr(T, (i) => (6 * Math.abs(ex[i])) / B + (6 * Math.abs(ey[i])) / L);

  // 3.1 soil parameters
  const drainedFlag = inp.drained !== 'Undrained';
  const phiD = drainedFlag ? (inp.loose === 'Yes' ? deg(Math.atan(0.67 * Math.tan(rad(inp.phiEff)))) : inp.phiEff) : 0;
  const phiR = rad(phiD);
  const cD = inp.loose === 'Yes' ? 0.67 * inp.cEff : inp.cEff;
  const suD = inp.loose === 'Yes' ? 0.67 * inp.su : inp.su;
  const Nq = Math.exp(Math.PI * Math.tan(phiR)) * Math.pow(Math.tan(Math.PI / 4 + phiR / 2), 2);
  const Nc = phiD < 0.01 ? 5.14 : (Nq - 1) / Math.tan(phiR);
  const Ng = 2 * (Nq - 1) * Math.tan(phiR);
  const qEff = drainedFlag
    ? inp.gamma * min(Df, Dw) + (inp.gammaSat - inp.gammaW) * max(0, Df - Dw)
    : inp.gamma * min(Df, Dw) + inp.gammaSat * max(0, Df - Dw);
  const Gam = Dw - Df > 2 * B ? inp.gamma : inp.gammaSat - inp.gammaW;

  // 3.2 effective dimensions (ULS combinations only)
  const n = NU;
  const Beff = arr(n, (i) => max(0.01, B - 2 * Math.abs(ex[i])));
  const Leff = arr(n, (i) => max(0.01, L - 2 * Math.abs(ey[i])));
  const Aeff = arr(n, (i) => Beff[i] * Leff[i]);
  const Bmin = arr(n, (i) => min(Beff[i], Leff[i]));
  const Lmax = arr(n, (i) => max(Beff[i], Leff[i]));
  const aspect = arr(n, (i) => Bmin[i] / Lmax[i]);

  // 3.3 shape, depth, inclination factors
  const lcs = aspect.map((r) => 1 + (r * Nq) / Nc);
  const lqs = aspect.map((r) => 1 + r * Math.tan(phiR));
  const lgs = aspect.map((r) => 1 - 0.4 * r);
  const DfB = Bmin.map((b) => Df / b);
  const useDepth = inp.depthFactors === 'Yes';
  const dfun = (x: number) => (x <= 1 ? x : Math.atan(x));
  const lqd = DfB.map((x) => (useDepth ? 1 + 2 * Math.tan(phiR) * Math.pow(1 - Math.sin(phiR), 2) * dfun(x) : 1));
  const lcd = arr(n, (i) => (!useDepth ? 1 : drainedFlag ? lqd[i] - (1 - lqd[i]) / (Nq * Math.tan(max(phiR, 0.001))) : 1 + 0.4 * dfun(DfB[i])));
  const H = arr(n, (i) => Math.hypot(Hx[i], Hy[i]));
  const Huf = arr(n, (i) => Math.hypot(Hxuf[i], Hyuf[i]));
  const HufB = arr(n, (i) => (Beff[i] <= Leff[i] ? Math.abs(Hxuf[i]) : Math.abs(Hyuf[i])));
  const HufL = arr(n, (i) => (Beff[i] <= Leff[i] ? Math.abs(Hyuf[i]) : Math.abs(Hxuf[i])));
  const hRatio = arr(n, (i) => (drainedFlag ? min(1, Huf[i] / (Vuf[i] + (Aeff[i] * cD) / Math.tan(max(phiR, 0.001)))) : 0));
  const wL = arr(n, (i) => (Huf[i] === 0 ? 0 : (HufL[i] * HufL[i]) / (Huf[i] * Huf[i])));
  const wB = arr(n, (i) => (Huf[i] === 0 ? 0 : (HufB[i] * HufB[i]) / (Huf[i] * Huf[i])));
  const lqi = arr(n, (i) => (drainedFlag ? (Huf[i] === 0 ? 1 : wL[i] * (1 - hRatio[i]) + wB[i] * Math.pow(1 - 0.7 * hRatio[i], 3)) : 1));
  const lgi = arr(n, (i) => (drainedFlag ? (Huf[i] === 0 ? 1 : wL[i] * (1 - hRatio[i]) + wB[i] * Math.pow(1 - hRatio[i], 3)) : 1));
  const lci = arr(n, (i) =>
    drainedFlag ? (Nq > 1 ? (lqi[i] * Nq - 1) / (Nq - 1) : 1) : 0.5 * (1 + Math.sqrt(max(0, 1 - H[i] / (Aeff[i] * max(suD, 0.001))))),
  );

  // 3.4 bearing
  const qu = arr(n, (i) =>
    drainedFlag
      ? cD * Nc * lcs[i] * lcd[i] * lci[i] + qEff * Nq * lqs[i] * lqd[i] * lqi[i] + 0.5 * Gam * Bmin[i] * Ng * lgs[i] * lgi[i]
      : suD * Nc * lcs[i] * lcd[i] * lci[i] + qEff,
  );
  const qdbs = arr(n, (i) => phiBcA[i] * qu[i]);
  const qd = arr(n, (i) => V[i] / Aeff[i]);
  const uBear = arr(n, (i) => qd[i] / qdbs[i]);
  const uEcc = arr(n, (i) => max(B / 3 / Beff[i], L / 3 / Leff[i]));

  // 3.5 sliding
  const S = arr(n, (i) =>
    drainedFlag ? cD * Aeff[i] + max(0, V[i] - uf * Aeff[i]) * Math.tan(rad(phiD)) : Aeff[i] * suD,
  );
  const Rsl = arr(n, (i) => inp.phiSl * S[i] + phiBcA[i] * inp.Pp);
  const uSlide = arr(n, (i) => (H[i] === 0 ? 0 : Rsl[i] <= 0 ? 9.99 : H[i] / Rsl[i]));
  const uKern = kern.slice(0, n);
  const uSls = inp.qsls > 0 ? pmax[8] / inp.qsls : 0;
  const sanity = max(max(Df > h ? 0 : 9.99, cx <= B && cy <= L ? 0 : 9.99), ...sanityV);

  // 4 net pressure for the pad structure
  const pu0 = arr(n, (i) => Nu[i] / A);
  const dpux = arr(n, (i) => dpx[i]);
  const dpuy = arr(n, (i) => dpy[i]);

  // 5 design parameters
  const { fc } = inp;
  const alpha1 = fc <= 55 ? 0.85 : max(0.75, 0.85 - 0.004 * (fc - 55));
  const beta1 = fc <= 30 ? 0.85 : max(0.65, 0.85 - 0.008 * (fc - 30));
  const Knlim = beta1 * 0.5 * (1 - (beta1 * 0.5) / 2);
  const vbMax = 0.2 * Math.sqrt(fc);
  const vbMin = 0.08 * Math.sqrt(fc);
  const bx = inp.bottom === 'X';
  const dX = h * 1000 - inp.cover - (bx ? inp.dbx / 2 : inp.dby + inp.dbx / 2);
  const dY = h * 1000 - inp.cover - (bx ? inp.dbx + inp.dby / 2 : inp.dby / 2);
  const dAvg = (dX + dY) / 2;
  if (dX <= 0 || dY <= 0) return { error: 'Effective depth is not positive: increase the pad thickness or reduce cover / bar sizes.' };

  const partial = { pu0, phiF: phiFA.slice(0, n) };
  const fxr = flexure(inp, { ...partial, dpu: dpux }, B, L, cx, dX, inp.dbx, inp.sx, alpha1, Knlim);
  const fyr = flexure(inp, { ...partial, dpu: dpuy }, L, B, cy, dY, inp.dby, inp.sy, alpha1, Knlim);

  const phiSn = phiSA.slice(0, n);
  const sxr = oneWayShear(inp, pu0, dpux, { plus: arr(n, (i) => pu0[i] + dpux[i]), minus: arr(n, (i) => pu0[i] - dpux[i]) }, B, L, cx, fxr.a, dX, fxr.AsProv, phiSn, vbMax, vbMin);
  const syr = oneWayShear(inp, pu0, dpuy, { plus: arr(n, (i) => pu0[i] + dpuy[i]), minus: arr(n, (i) => pu0[i] - dpuy[i]) }, L, B, cy, fyr.a, dY, fyr.AsProv, phiSn, vbMax, vbMin);

  // 7.3 punching
  const b1 = cx * 1000 + dAvg;
  const b2 = cy * 1000 + dAvg;
  const bo = 2 * (b1 + b2);
  const Acs = (b1 * b2) / 1e6;
  const inside = b1 / 1000 <= B && b2 / 1000 <= L;
  const betaC = Math.max(cx, cy) / Math.min(cx, cy);
  const vcP = min(min(((1 + 2 / betaC) * Math.sqrt(fc)) / 6, ((40 * dAvg) / bo + 2) * Math.sqrt(fc) / 12), Math.sqrt(fc) / 3);
  const gx = 1 - 1 / (1 + (2 / 3) * Math.sqrt(b1 / b2));
  const gy = 1 - 1 / (1 + (2 / 3) * Math.sqrt(b2 / b1));
  const Jx = (dAvg * b1 ** 3) / 6 + (b1 * dAvg ** 3) / 6 + (dAvg * b2 * b1 * b1) / 2;
  const Jy = (dAvg * b2 ** 3) / 6 + (b2 * dAvg ** 3) / 6 + (dAvg * b1 * b2 * b2) / 2;
  const Vp = arr(n, (i) => (inside ? max(0, Nu[i] * (1 - Acs / A)) : 0));
  const vStar = arr(n, (i) =>
    inside ? (Vp[i] * 1000) / (bo * dAvg) + (gx * Math.abs(Myb[i]) * 1e6 * (b1 / 2)) / Jx + (gy * Math.abs(Mxb[i]) * 1e6 * (b2 / 2)) / Jy : 0,
  );
  const phiVcP = arr(n, (i) => phiSn[i] * vcP);
  const uPunch = arr(n, (i) => (inside ? vStar[i] / phiVcP[i] : 0));
  const pun: Punch = { b1, b2, bo, Acs, inside, betaC, vc: vcP, gx, gy, Jx, Jy, Vp, vStar, phiVc: phiVcP, util: uPunch, maxV: maxOf(vStar), maxUtil: maxOf(uPunch) };

  // 8 utilisation
  const uStruct = arr(n, (i) => max(max(fxr.uM[i], fyr.uM[i], fxr.uAs[i], fyr.uAs[i]), max(sxr.util[i], syr.util[i], uPunch[i])));
  const uStructMax = maxOf(uStruct);
  const uGeo = max(maxOf(uBear), maxOf(uEcc), maxOf(uSlide), maxOf(uKern), uSls, sanity);
  const uStructAll = max(uStructMax, fxr.maxuKn, fyr.maxuKn, fxr.uAsMax, fyr.uAsMax, fxr.uAnch, fyr.uAnch);
  const uOverall = max(uGeo, uStructAll);
  const plotIndex = inp.plotComb === 0 ? uStruct.indexOf(uStructMax) : min(7, max(0, Math.round(inp.plotComb) - 1));

  // 9.5 report caps
  const qDep = inp.qUltReport * inp.phiReport;
  const qdMax = maxOf(qd);
  const uReport = qdMax / qDep;
  const reportOk: Status = uReport <= 1 ? 'OK' : 'FAIL';

  const settle = settlement(inp, V[8], pmax[8], pmin[8]);

  // B1/VM4 covers the ultimate limit state only (its 1.0.3), so the settlement review does not gate the result there.
  const vm4 = inp.basis === 'B1/VM4';
  const overall =
    uOverall > 1 || reportOk === 'FAIL' || (!vm4 && settle.status === 'FAIL')
      ? 'CHECK FAILS - REVISE'
      : !vm4 && settle.status !== 'CHECKED ASSUMPTIONS'
        ? 'SETTLEMENT REVIEW REQUIRED'
        : 'CHECKS PASS - SEE LIMITATIONS';

  // design summary rows
  const idx = (a: number[]) => a.indexOf(maxOf(a));
  const cn = (i: number) => String(i + 1);
  const st = (u: number): Status => (u <= 1 ? 'OK' : 'FAIL');
  const vm = inp.basis === 'B1/VM4' ? 'B1/VM4 3.2' : 'B1/VM2 2.1.1';
  const summary: SummaryRow[] = [];
  const add = (key: string, check: string, ref: string, demand: number | null, capacity: number | null, util: number, comb: string, unit: string) =>
    summary.push({ key, check, ref, demand, capacity, util, comb, unit, status: st(util) });
  add('sanity', 'Input sanity (Df > h, column fits pad, V > 0)', '', null, null, sanity, '-', '-');
  const ib = idx(uBear);
  add('bearing', 'Bearing: qd vs φbc·qu', vm, qd[ib], qdbs[ib], maxOf(uBear), cn(ib), 'kPa');
  const ie = idx(uEcc);
  add('ecc', "Eccentricity: B' ≥ B/3, L' ≥ L/3", inp.basis === 'B1/VM4' ? 'B1/VM4 3.1.4' : 'B1/VM2 2.1.1.8', null, null, maxOf(uEcc), cn(ie), '-');
  const isl = idx(uSlide);
  add('sliding', 'Sliding: H vs φsl S + φpp Pp', inp.basis === 'B1/VM4' ? 'B1/VM4 3.4' : 'B1/VM2 2.3', H[isl], Rsl[isl], maxOf(uSlide), cn(isl), 'kN');
  const ik = idx(uKern);
  add('kern', 'Full-contact model validity (kern)', 'pad bending model', null, null, maxOf(uKern), cn(ik), '-');
  add('sls', 'SLS pressure vs report allowable pressure', 'geotech report', pmax[8], inp.qsls, uSls, 'G+Q', 'kPa');
  const imx = idx(fxr.uM);
  add('bendX', 'Bending X: m* vs φMn', 'NZS 3101 7.4', fxr.mstar[imx], fxr.phiMn[imx], fxr.maxuM, cn(imx), 'kNm/m');
  const imy = idx(fyr.uM);
  add('bendY', 'Bending Y: m* vs φMn', 'NZS 3101 7.4', fyr.mstar[imy], fyr.phiMn[imy], fyr.maxuM, cn(imy), 'kNm/m');
  const iax = idx(fxr.uAs);
  add('asX', 'Reinforcement X: As,req vs As,prov', 'NZS 3101 9.3.8', fxr.AsReq[iax], fxr.AsProv, fxr.maxuAs, cn(iax), 'mm²/m');
  const iay = idx(fyr.uAs);
  add('asY', 'Reinforcement Y: As,req vs As,prov', 'NZS 3101 9.3.8', fyr.AsReq[iay], fyr.AsProv, fyr.maxuAs, cn(iay), 'mm²/m');
  add('anchX', 'Anchorage X: Ld vs available', 'NZS 3101 8.6', fxr.Ld, fxr.Lav, fxr.uAnch, '-', 'mm');
  add('anchY', 'Anchorage Y: Ld vs available', 'NZS 3101 8.6', fyr.Ld, fyr.Lav, fyr.uAnch, '-', 'mm');
  const isx = idx(sxr.util);
  add('shearX', 'One-way shear X at d from face', 'NZS 3101 9.3.9', sxr.Vstar[isx], sxr.phiVc[isx], sxr.maxUtil, cn(isx), 'kN');
  const isy = idx(syr.util);
  add('shearY', 'One-way shear Y at d from face', 'NZS 3101 9.3.9', syr.Vstar[isy], syr.phiVc[isy], syr.maxUtil, cn(isy), 'kN');
  const ip = idx(uPunch);
  add('punch', 'Punching at d/2 from column face', 'NZS 3101 12.7', vStar[ip], phiVcP[ip], pun.maxUtil, cn(ip), 'MPa');
  add('report', 'ULS bearing: report dependable cap', 'geotech report', qdMax, qDep, uReport, cn(idx(qd)), 'kPa');

  const diagrams = {
    x: stripDiagram(inp, 'X', Nu[plotIndex], pu0[plotIndex], dpux[plotIndex], Myb[plotIndex], { p0: p0[plotIndex], dpSpan: dpx[plotIndex], dpOther: dpy[plotIndex] }),
    y: stripDiagram(inp, 'Y', Nu[plotIndex], pu0[plotIndex], dpuy[plotIndex], Mxb[plotIndex], { p0: p0[plotIndex], dpSpan: dpy[plotIndex], dpOther: dpx[plotIndex] }),
  };

  return {
    A, Ac, fill, hsd, hsw, Wp, Ws, Wq, uf,
    fG, fQ, uQ, fW, fE, eq, phiBc: phiBcA, phiF: phiFA, phiS: phiSA,
    V, Vuf, Hx, Hy, Hxuf, Hyuf, Mx, My, Mxb, Myb, Nu, ex, ey,
    p0, dpx, dpy, pc, pmax, pmin, kern,
    drainedFlag, phiD, cD, suD, Nq, Nc, Ng, qEff, Gam,
    Beff, Leff, Aeff, Bmin, Lmax, aspect, lcs, lqs, lgs, DfB, lqd, lcd, H, Huf, HufB, HufL, hRatio, wL, wB, lqi, lgi, lci,
    qu, qdbs, qd, uBear, uEcc, S, Rsl, uSlide, uKern, uSls, sanity,
    pu0, dpux, dpuy,
    alpha1, beta1, Knlim, vbMax, vbMin, dX, dY, dAvg,
    fx: fxr, fy: fyr, sx: sxr, sy: syr, pun,
    uStruct, uGeo, uStructAll, uOverall, plotIndex,
    qDep, qdMax, uReport, reportOk, settle, overall, summary,
    allOk: overall === 'CHECKS PASS - SEE LIMITATIONS',
    diagrams,
  };
}

// ---------------------------------------------------------------------------
// 9 SLS settlement (preliminary): 2V:1H stress spread, 10 layers below the pad
// ---------------------------------------------------------------------------

function settlement(inp: PadInput, Vsls: number, pmaxSls: number, pminSls: number): Settlement {
  const { B, L, Df, Hcomp, Ecomp, nu, gamma0, gammaSat, gammaW, Dgw } = inp;
  const Mmod = Ecomp > 0 && nu >= 0 && nu < 0.49 ? (Ecomp * (1 - nu)) / ((1 + nu) * (1 - 2 * nu)) : null;
  const u = gammaW * max(0, Df - Dgw);
  const sigma0 = gamma0 * min(Df, Dgw) + (gammaSat - gammaW) * max(0, Df - Dgw);
  const qMeanEff = Vsls / (B * L) - u;
  const qMaxEff = pmaxSls - u;
  const qnet = qMeanEff - sigma0;
  const qnetPeak = qMaxEff - sigma0;
  const valid =
    Hcomp > 0 && Mmod !== null && gamma0 > 0 && gammaSat > gammaW && Dgw >= 0 && Df >= 0 && B > 0 && L > 0 && Vsls > 0 && pminSls >= 0 && qnet >= 0;
  const hh = Hcomp / 10;
  const layers: SettlementLayer[] = [];
  let sum = 0;
  let peakSum = 0;
  for (let i = 1; i <= 10; i++) {
    const zt = (i - 1) * hh;
    const zb = i * hh;
    const e = zb - zt;
    const iAvg = !valid
      ? Number.NaN
      : Math.abs(B - L) < 1e-6
        ? (B * B) / ((B + zt) * (B + zb))
        : ((B * L) / ((L - B) * e)) * Math.log(((B + zb) * (L + zt)) / ((L + zb) * (B + zt)));
    const stress = valid ? qnet * iAvg : Number.NaN;
    const ds = valid ? ((stress * e) / (Mmod as number)) * 1000 : Number.NaN;
    const peak = valid ? ((qnetPeak * iAvg * e) / (Mmod as number)) * 1000 : Number.NaN;
    if (valid) { sum += ds; peakSum += peak; }
    layers.push({ no: i, zTop: zt, zBot: zb, h: e, depthBgl: Df + (zt + zb) / 2, iAvg, stress, ds, sum: valid ? sum : Number.NaN, peak });
  }
  const total = valid ? sum : null;
  const peakTotal = valid ? peakSum : null;
  const stressRatio = valid ? (B * L) / ((B + Hcomp) * (L + Hcomp)) : null;
  const recon = layers.reduce((a, l) => a + l.h, 0) - Hcomp;
  const refOk = Number.isFinite(inp.refSettlement) && inp.refSettlement >= 0;
  const diff = valid && refOk && total !== null ? Math.abs(total - inp.refSettlement) : null;
  const limitOk = Number.isFinite(inp.limitTotal) && inp.limitTotal > 0;
  const totalCheck = !valid ? 'REVIEW INPUTS' : !limitOk ? 'LIMIT REQUIRED' : (total as number) <= inp.limitTotal ? 'OK' : 'FAIL';
  const diffCheck = !valid
    ? 'REVIEW INPUTS'
    : !refOk
      ? 'ADJACENT DATA'
      : inp.distance !== 6 || !(inp.diffCriterion > 0)
        ? 'CRITERION REVIEW'
        : (diff as number) <= inp.diffCriterion ? 'OK' : 'FAIL';
  const zoneBottom = Df + Hcomp;
  const coverage = zoneBottom <= inp.Dinv ? 'WITHIN REPORT' : inp.deepConfirmed === 'Yes' ? 'DEEP PROFILE CONFIRMED' : 'BELOW REPORT';
  const status = !valid
    ? 'REVIEW INPUTS'
    : totalCheck === 'FAIL' || diffCheck === 'FAIL'
      ? 'FAIL'
      : inp.stiffConfirmed !== 'Yes' || (zoneBottom > inp.Dinv && inp.deepConfirmed !== 'Yes') || totalCheck !== 'OK' || diffCheck !== 'OK'
        ? 'REVIEW REQUIRED'
        : 'CHECKED ASSUMPTIONS';
  return { Mmod, u, sigma0, qMeanEff, qMaxEff, qnet, qnetPeak, pminSls, valid, layers, total, peakTotal, stressRatio, recon, diff, totalCheck, diffCheck, coverage, status, zoneBottom };
}
