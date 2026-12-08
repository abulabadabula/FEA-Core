// Raft (waffle) slab on expansive soil, beam-on-springs check, ported from
// Raft_Slab_Calc_18_Madison_Place_RevC.xlsm (sheets "Raft Calc" and "BEF Solver", VBA module
// modBeamOnSprings).
//
// Method: every rib strip (width = rib spacing s) is a T-section beam on Winkler springs whose
// supporting soil surface is displaced by the AS 2870 style heave profile. Four cases are
// solved: long / short strip x centre / edge heave. Section capacities, rib shear, differential
// deflection and bearing checks follow the sheet, formula for formula. The earlier end-cantilever
// model is kept as a bounding check.
//
// Units: kN, m, kPa for the solver; mm, MPa for sections. Sagging moment +ve, hogging -ve.

export type PointKey = `${'lx' | 'lG' | 'lQ' | 'sx' | 'sG' | 'sQ'}${1 | 2 | 3 | 4 | 5}`;
export type SensKey = `sens${1 | 2 | 3 | 4 | 5}`;

export interface RaftScalars {
  // design basis and geometry
  ys: number; Hs: number; qa: number; L: number; Bov: number; area: number;
  t: number; D: number; bw: number; s: number; ebw: number; ebd: number;
  // materials, factors, options
  fc: number; fy: number; phiF: number; phiV: number; covTop: number; covBot: number;
  hardfill: number; ieff: number; heaveF: number; psiL: number; liveCant: number;
  deflDen: number; wf: number;
  // reinforcement
  HDt: number; nTop: number; HDb: number; nBot: number; mesh: number;
  stirDia: number; stirLegs: number; stirSp: number; fyt: number;
  // unit loads (kPa)
  roofG: number; roofQ: number; wallTimG: number; wallBrickG: number; intWallG: number;
  floorG: number; floorQ: number; slabQ: number;
  // edge line loads, long wall (L) and end wall (E)
  roofTribL: number; roofTribE: number; h1L: number; h1E: number; h2L: number; h2E: number;
  floorTribL: number; floorTribE: number;
  // internal bearing wall, strip footing and pads
  intWallH: number; intFloorTrib: number; stripW: number; padSide: number;
  pad1G: number; pad1Q: number; pad2G: number; pad2Q: number;
  // total building load
  floorArea: number; lenTim: number; lenBrick: number; lenInt: number;
  // solver
  ks: number; nLong: number; nShort: number; tension: number; maxIter: number;
  fgC: number; fqC: number; fgE: number; fqE: number; deflCap: number; soilInPF: number;
}

export type RaftInput = RaftScalars & Record<PointKey | SensKey, number>;

export const CASE_NAMES = ['Long - Centre', 'Long - Edge', 'Short - Centre', 'Short - Edge'] as const;
export const POINT_ROWS = [1, 2, 3, 4, 5] as const;

export type Status = 'OK' | 'FAIL';

export interface StripOut {
  x: number[]; v: number[]; M: number[]; V: number[]; p: number[];
  /** Deflection relative to the chord through the two strip ends (mm), as plotted in the sheet. */
  vRel: number[];
  Mmin: number; xMmin: number; Mmax: number; xMmax: number;
  Vrib: number; Vall: number; dy: number; pmax: number;
  conv: boolean; iter: number; nEl: number;
}

export interface Derived {
  B: number; Ec: number; meshArea: number; selfW: number; slabDead: number;
  GwL: number; QwL: number; GwE: number; QwE: number; Gb: number;
  bf: number; yc: number; Ig: number; EI: number; q: number; k: number; nExp: number;
}

export interface LoadRow { item: string; qty: number; h: number | null; deadKPa: number; deadKN: number; liveKPa: number | null; liveKN: number | null }

export interface BearingRow {
  item: string; width: number; G: number; Q: number; uls: number; pressure: number; cap: number; dc: number; status: Status;
}

export interface Capacity {
  As: number; d: number; b: number; a: number; phiMn: number; rw: number; phiVc: number; phiVs: number; phiVn: number;
}

export interface BoundingCase {
  len: number; ym: number; e: number; k: number; F: number; Pstar: number; wstar: number;
  Mstar: number; Vstar: number; flexUtil: number; shearUtil: number; avs: number; spacing: number;
}

export interface CaseResult {
  name: string; mode: 1 | 2;
  len: number; ym: number; e: number; EI: number; nEl: number;
  /** Factored end point load, UDL and the internal point loads (kN, kN/m, [x, F]). */
  Pend: number; wUdl: number; internal: [number, number][];
  capHog: number; capSag: number; capShear: number;
  Mneg: number; Mpos: number; Vrib: number; Vall: number; dy: number; limit: number; pmax: number; qa: number;
  utilHog: number; utilSag: number; utilShear: number; utilDefl: number; utilSoil: number;
  avs: number; spacing: number; solverOk: boolean; status: Status;
  out: StripOut; bound: BoundingCase;
}

export interface RaftResult {
  derived: Derived;
  loadRows: LoadRow[];
  deadTotal: number; liveTotal: number; totalLoad: number; liveReduction: number;
  bearing: BearingRow[];
  capCentre: Capacity; capEdge: Capacity;
  cases: CaseResult[];
  /** sens[block][multiplier][case]; blocks: |M-|, M+, rib shear, soil pressure. */
  sens: number[][][];
  allOk: boolean; overall: string;
}

export interface RaftError { error: string }
export const isRaftError = (r: RaftResult | RaftError): r is RaftError => 'error' in r;

// ---------------------------------------------------------------------------
// Beam-on-springs solver (module modBeamOnSprings)
// ---------------------------------------------------------------------------

interface Globals { ks: number; bmRib: number; bmEdge: number; nExp: number; tension: boolean; maxIter: number; edgeLen: number }
interface StripCase {
  Ld: number; mode: 1 | 2; ym: number; e: number; nEl: number; EI: number;
  Pend: number; xEnd: number; wUdl: number;
}

/** Soil-surface displacement (m, up) at x: decay g = ym (1 - xm/e)^n. */
function soilProfile(x: number, L: number, mode: number, ym: number, e: number, nExp: number): number {
  const xm = Math.min(x, L - x);
  const g = xm < e ? ym * (1 - xm / e) ** nExp : 0;
  return mode === 1 ? ym - g : g;
}

/** Distribute a downward point load to the nodes of the element holding it (Hermite shape functions). */
function addPoint(fe: Float64Array, n: number, dx: number, xp: number, P: number) {
  let el = Math.floor(xp / dx);
  if (el > n - 1) el = n - 1;
  const xi = (xp - el * dx) / dx;
  fe[el * 4] -= P * (1 - 3 * xi ** 2 + 2 * xi ** 3);
  fe[el * 4 + 1] -= P * dx * (xi - 2 * xi ** 2 + xi ** 3);
  fe[el * 4 + 2] -= P * (3 * xi ** 2 - 2 * xi ** 3);
  fe[el * 4 + 3] -= P * dx * (-(xi ** 2) + xi ** 3);
}

/** Symmetric positive-definite banded solve, AB[i*4+k] = A(i,i+k); no pivoting. */
function bandSolve(AB: Float64Array, b: Float64Array, x: Float64Array, n: number) {
  const hb = 3;
  for (let i = 0; i < n; i += 1) {
    const piv = AB[i * 4];
    for (let k = 1; k <= hb; k += 1) {
      if (i + k <= n - 1) {
        const fct = AB[i * 4 + k] / piv;
        for (let m = k; m <= hb; m += 1) {
          if (i + m <= n - 1) AB[(i + k) * 4 + (m - k)] -= fct * AB[i * 4 + m];
        }
        b[i + k] -= fct * b[i];
      }
    }
  }
  for (let i = n - 1; i >= 0; i -= 1) {
    let sum = b[i];
    for (let m = 1; m <= hb; m += 1) {
      if (i + m <= n - 1) sum -= AB[i * 4 + m] * x[i + m];
    }
    x[i] = sum / AB[i * 4];
  }
}

export function solveStrip(cs: StripCase, gi: Globals, intX: number[], intF: number[]): StripOut {
  const n = cs.nEl;
  const dx = cs.Ld / n;
  const nd = 2 * (n + 1);

  // 1. element stiffness (uniform mesh)
  const c = cs.EI / dx ** 3;
  const ke = [
    [12 * c, 6 * dx * c, -12 * c, 6 * dx * c],
    [6 * dx * c, 4 * dx ** 2 * c, -6 * dx * c, 2 * dx ** 2 * c],
    [-12 * c, -6 * dx * c, 12 * c, -6 * dx * c],
    [6 * dx * c, 2 * dx ** 2 * c, -6 * dx * c, 4 * dx ** 2 * c],
  ];

  // 2. banded beam matrix and element loads
  const AB0 = new Float64Array(nd * 4);
  const fe = new Float64Array(n * 4);
  for (let i = 0; i < n; i += 1) {
    const d0 = 2 * i;
    for (let ea = 0; ea < 4; ea += 1) {
      for (let eb = ea; eb < 4; eb += 1) AB0[(d0 + ea) * 4 + (eb - ea)] += ke[ea][eb];
    }
    fe[i * 4] = (-cs.wUdl * dx) / 2;
    fe[i * 4 + 1] = (-cs.wUdl * dx ** 2) / 12;
    fe[i * 4 + 2] = (-cs.wUdl * dx) / 2;
    fe[i * 4 + 3] = (cs.wUdl * dx ** 2) / 12;
  }
  addPoint(fe, n, dx, cs.xEnd, cs.Pend);
  addPoint(fe, n, dx, cs.Ld - cs.xEnd, cs.Pend);
  intX.forEach((xp, k) => addPoint(fe, n, dx, xp, intF[k]));
  const fv = new Float64Array(nd);
  for (let i = 0; i < n; i += 1) for (let ea = 0; ea < 4; ea += 1) fv[2 * i + ea] += fe[i * 4 + ea];

  // 3. springs and soil-surface displacement
  const kSpr = new Float64Array(n + 1);
  const sSoil = new Float64Array(n + 1);
  const active: boolean[] = new Array(n + 1).fill(true);
  const vNode = new Float64Array(n + 1);
  const rX: number[] = new Array(n + 1);
  for (let i = 0; i <= n; i += 1) {
    const xi = i * dx;
    rX[i] = xi;
    const bm = xi < gi.edgeLen || xi > cs.Ld - gi.edgeLen ? gi.bmEdge : gi.bmRib;
    const tr = i === 0 || i === n ? dx / 2 : dx;
    kSpr[i] = gi.ks * bm * tr;
    sSoil[i] = soilProfile(xi, cs.Ld, cs.mode, cs.ym, cs.e, gi.nExp);
  }

  // 4. compression-only iteration
  const u = new Float64Array(nd);
  let iter = 0;
  let conv = false;
  for (;;) {
    iter += 1;
    const AB = AB0.slice();
    const bv = fv.slice();
    for (let i = 0; i <= n; i += 1) {
      if (active[i]) {
        AB[2 * i * 4] += kSpr[i];
        bv[2 * i] += kSpr[i] * sSoil[i];
      }
    }
    bandSolve(AB, bv, u, nd);
    let changed = false;
    for (let i = 0; i <= n; i += 1) {
      vNode[i] = u[2 * i];
      const next = sSoil[i] - vNode[i] > 0 || gi.tension;
      if (next !== active[i]) changed = true;
      active[i] = next;
    }
    if (!changed) { conv = true; break; }
    if (iter >= gi.maxIter) break;
  }

  // 5. internal forces from element end forces, q = ke.u - fe
  const Ml = new Float64Array(n + 1);
  const Mr = new Float64Array(n + 1);
  const Vl = new Float64Array(n + 1);
  const Vr = new Float64Array(n + 1);
  for (let i = 0; i < n; i += 1) {
    const q = [0, 0, 0, 0];
    for (let ea = 0; ea < 4; ea += 1) {
      q[ea] = -fe[i * 4 + ea];
      for (let eb = 0; eb < 4; eb += 1) q[ea] += ke[ea][eb] * u[2 * i + eb];
    }
    Ml[i] = -q[1]; Vl[i] = q[0];
    Mr[i + 1] = q[3]; Vr[i + 1] = -q[2];
  }
  const rDef: number[] = new Array(n + 1);
  const rMom: number[] = new Array(n + 1);
  const rShr: number[] = new Array(n + 1);
  const rPres: number[] = new Array(n + 1);
  for (let i = 0; i <= n; i += 1) {
    rDef[i] = vNode[i];
    if (i === 0) { rMom[i] = Ml[0]; rShr[i] = Vl[0]; }
    else if (i === n) { rMom[i] = Mr[n]; rShr[i] = Vr[n]; }
    else { rMom[i] = 0.5 * (Ml[i] + Mr[i]); rShr[i] = Vl[i]; }
    rPres[i] = active[i] ? gi.ks * (sSoil[i] - vNode[i]) : 0;
  }

  // 6. extremes
  let Mmin = rMom[0], xMmin = rX[0], Mmax = rMom[0], xMmax = rX[0];
  let Vrib = 0, Vall = 0, pmax = 0, vmin = rDef[0], vmax = rDef[0];
  for (let i = 0; i <= n; i += 1) {
    if (rMom[i] < Mmin) { Mmin = rMom[i]; xMmin = rX[i]; }
    if (rMom[i] > Mmax) { Mmax = rMom[i]; xMmax = rX[i]; }
    if (Math.abs(rShr[i]) > Vall) Vall = Math.abs(rShr[i]);
    if (rX[i] >= gi.edgeLen && rX[i] <= cs.Ld - gi.edgeLen && Math.abs(rShr[i]) > Vrib) Vrib = Math.abs(rShr[i]);
    if (rPres[i] > pmax) pmax = rPres[i];
    if (rDef[i] < vmin) vmin = rDef[i];
    if (rDef[i] > vmax) vmax = rDef[i];
  }
  const vEnd = 0.5 * (rDef[0] + rDef[n]);
  return {
    x: rX, v: rDef, M: rMom, V: rShr, p: rPres, vRel: rDef.map((v) => (v - vEnd) * 1000),
    Mmin, xMmin, Mmax, xMmax, Vrib, Vall, dy: (vmax - vmin) * 1000, pmax, conv, iter, nEl: n,
  };
}

// ---------------------------------------------------------------------------
// Sheet calculations (sheet "Raft Calc")
// ---------------------------------------------------------------------------

const MESH_DIA: Record<number, number> = { 62: 6.1, 72: 7, 82: 8, 92: 9 };
const rounddownTens = (x: number) => Math.floor(x / 10) * 10;
const status = (ok: boolean): Status => (ok ? 'OK' : 'FAIL');

export function validate(i: RaftInput): string | null {
  const positive: (keyof RaftScalars)[] = ['L', 'area', 't', 'D', 'bw', 's', 'ebw', 'ebd', 'fc', 'fy', 'ks', 'qa', 'phiF', 'phiV', 'fyt', 'wf', 'ieff', 'deflDen'];
  const bad = positive.find((k) => !(i[k] > 0));
  if (bad) return `Input ${bad} must be greater than zero.`;
  if (!(i.D > i.t)) return 'Raft overall depth D must exceed the slab thickness t.';
  if (!(i.wf > 0 && i.wf < 1)) return 'Walsh factor wf must be between 0 and 1.';
  if (!(i.mesh in MESH_DIA)) return 'Mesh SE type must be 62, 72, 82 or 92.';
  if (!(i.nLong >= 20 && i.nLong <= 400 && i.nShort >= 20 && i.nShort <= 400)) return 'Elements per strip must be between 20 and 400.';
  if (!(i.maxIter >= 1)) return 'Max iterations must be at least 1.';
  if (Number.isFinite(i.Bov) && !(i.Bov > 0)) return 'Building width B must be positive (or blank for area / L).';
  if (i.D - i.covTop - i.HDt / 2 <= 0 || i.D - i.covBot - i.HDb / 2 <= 0) return 'Effective depth is not positive: check D, cover and bar diameters.';
  if (i.ebw / 1000 * 2 >= Math.min(i.L, Number.isFinite(i.Bov) ? i.Bov : i.area / i.L)) return 'Edge beam width is too large for the building.';
  return null;
}

function capacity(i: RaftInput, kind: 'C' | 'E', meshArea: number): Capacity {
  const { t, D, bw, s, fc, fy, phiF, phiV } = i;
  const centre = kind === 'C';
  const As = centre ? i.nTop * Math.PI * i.HDt ** 2 / 4 + meshArea * s : i.nBot * Math.PI * i.HDb ** 2 / 4;
  const d = centre ? D - i.covTop - i.HDt / 2 : D - i.covBot - i.HDb / 2;
  const b = centre ? bw : Math.min(s * 1000, bw + 16 * t);
  const a0 = As * fy / (0.85 * fc * b);
  const flange = a0 <= t;
  let a: number; let phiMn: number;
  if (centre) {
    a = a0;
    phiMn = phiF * As * fy * (d - a / 2) / 1e6;
  } else if (flange) {
    a = a0;
    phiMn = phiF * As * fy * (d - a / 2) / 1e6;
  } else {
    const Cf = 0.85 * fc * (b - bw) * t;
    a = (As * fy - Cf) / (0.85 * fc * bw);
    phiMn = phiF * (Cf * (d - t / 2) + (As * fy - Cf) * (d - a / 2)) / 1e6;
  }
  const rw = As / (bw * d);
  const phiVc = phiV * (d > 400 ? (400 / d) ** 0.25 : 1) * Math.min((0.07 + 10 * rw) * Math.sqrt(fc), 0.2 * Math.sqrt(fc)) * bw * d / 1000;
  const phiVs = i.stirDia > 0 ? phiV * i.stirLegs * Math.PI * i.stirDia ** 2 / 4 * i.fyt * d / i.stirSp / 1000 : 0;
  const phiVn = Math.min(phiVc + phiVs, phiV * Math.min(0.2 * fc, 8) * bw * d / 1000);
  return { As, d, b, a, phiMn, rw, phiVc, phiVs, phiVn };
}

/** Required Av/s and the maximum 2-leg spacing for a shear V (kN) on a strip, rows 99/100 and 182/183. */
function stirrups(i: RaftInput, V: number, cap: Capacity): { avs: number; spacing: number } {
  const avs = V > 0.5 * cap.phiVc
    ? Math.max((V - cap.phiVc) / i.phiV * 1000 / (i.fyt * cap.d), Math.max(Math.sqrt(i.fc) / 16, 0.35) * i.bw / i.fyt)
    : 0;
  const dia = i.stirDia > 0 ? i.stirDia : 10;
  const spacing = avs > 0 ? rounddownTens(Math.min(2 * Math.PI * dia ** 2 / 4 / avs, 0.5 * cap.d, 600)) : 0;
  return { avs, spacing };
}

export function solveRaft(i: RaftInput): RaftResult | RaftError {
  const err = validate(i);
  if (err) return { error: err };

  // ----- derived quantities -----
  const B = Number.isFinite(i.Bov) ? i.Bov : i.area / i.L;
  const Ec = 4700 * Math.sqrt(i.fc);
  const meshArea = Math.PI / 4 * MESH_DIA[i.mesh] ** 2 * 5;
  const selfW = 24 * (i.t + 2 * i.bw * (i.D - i.t) / (i.s * 1000)) / 1000;
  const slabDead = selfW + 0.02 * i.hardfill;
  const GwL = i.roofG * i.roofTribL + i.wallTimG * (i.h1L + i.h2L) + i.floorG * i.floorTribL;
  const GwE = i.roofG * i.roofTribE + i.wallTimG * (i.h1E + i.h2E) + i.floorG * i.floorTribE;
  const QwL = i.roofQ * i.roofTribL + i.floorQ * i.floorTribL;
  const QwE = i.roofQ * i.roofTribE + i.floorQ * i.floorTribE;
  const Gb = 24 * i.ebw * i.ebd / 1e6;
  const bf = Math.min(i.s * 1000, i.bw + 16 * i.t);
  const hw = i.D - i.t;
  const yc = (bf * i.t * i.t / 2 + i.bw * hw * (i.t + hw / 2)) / (bf * i.t + i.bw * hw);
  const Ig = bf * i.t ** 3 / 12 + bf * i.t * (yc - i.t / 2) ** 2 + i.bw * hw ** 3 / 12 + i.bw * hw * (i.t + hw / 2 - yc) ** 2;
  const EI = Ec * i.ieff * Ig / 1e9;
  const nExp = i.wf / (1 - i.wf);

  // ----- total building load -----
  const red = Math.min(1, 0.3 + 3 / Math.sqrt(i.area));
  const loadRows: LoadRow[] = [
    { item: 'Roof area', qty: i.area, h: null, deadKPa: i.roofG, deadKN: i.area * i.roofG, liveKPa: i.roofQ, liveKN: i.area * i.roofQ },
    { item: 'Timber (first) floor area', qty: i.floorArea, h: null, deadKPa: i.floorG, deadKN: i.floorArea * i.floorG, liveKPa: i.floorQ, liveKN: i.floorArea * i.floorQ * red },
    { item: 'Raft slab (ground floor) area', qty: i.area, h: null, deadKPa: slabDead, deadKN: i.area * slabDead, liveKPa: i.slabQ, liveKN: i.area * i.slabQ * red },
    { item: 'External timber wall length', qty: i.lenTim, h: i.h1L + i.h2L, deadKPa: i.wallTimG, deadKN: i.lenTim * (i.h1L + i.h2L) * i.wallTimG, liveKPa: null, liveKN: null },
    { item: 'External brick wall length', qty: i.lenBrick, h: i.h2L, deadKPa: i.wallBrickG, deadKN: i.lenBrick * i.h2L * i.wallBrickG, liveKPa: null, liveKN: null },
    { item: 'Internal timber wall length', qty: i.lenInt, h: i.h2L, deadKPa: i.intWallG, deadKN: i.lenInt * i.h2L * i.intWallG, liveKPa: null, liveKN: null },
  ];
  const deadTotal = loadRows.reduce((a, r) => a + r.deadKN, 0);
  const liveTotal = loadRows.reduce((a, r) => a + (r.liveKN ?? 0), 0);
  const totalLoad = deadTotal + liveTotal;
  const q = totalLoad / i.area;
  const k = Math.max(100 * q, 1000);

  // ----- bearing pressure checks (ULS 1.2G + 1.5Q) -----
  const bear = (item: string, width: number, G: number, Q: number, square: boolean): BearingRow => {
    const uls = 1.2 * G + 1.5 * Q;
    const pressure = square ? uls / (width / 1000) ** 2 : uls / (width / 1000);
    const dc = pressure / i.qa;
    return { item, width, G, Q, uls, pressure, cap: i.qa, dc, status: status(dc <= 1) };
  };
  const bearing = [
    bear('Edge beam - long wall', i.ebw, GwL + Gb, QwL, false),
    bear('Edge beam - end wall', i.ebw, GwE + Gb, QwE, false),
    bear('Internal wall strip footing', i.stripW, i.intWallG * i.intWallH + i.floorG * i.intFloorTrib, i.floorQ * i.intFloorTrib, false),
    bear('Internal pad 1 (b12)', i.padSide, i.pad1G, i.pad1Q, true),
    bear('Internal pad 2 (b21)', i.padSide, i.pad2G, i.pad2Q, true),
  ];

  // ----- section capacities -----
  const capCentre = capacity(i, 'C', meshArea);
  const capEdge = capacity(i, 'E', meshArea);

  // ----- four beam-on-springs cases -----
  const gi: Globals = {
    ks: i.ks, bmRib: i.bw / 1000, bmEdge: i.ebw / 1000, nExp, tension: i.tension === 1,
    maxIter: Math.round(i.maxIter), edgeLen: i.ebw / 1000,
  };
  const modes: (1 | 2)[] = [1, 2, 1, 2];
  const lens = [i.L, i.L, B, B];
  const xEnd = i.ebw / 2000;

  const caseInputs = (c: number) => {
    const long = c < 2;
    const centre = modes[c] === 1;
    const gG = centre ? i.fgC : i.fgE;
    const gQ = centre ? i.fqC : i.fqE;
    const Gend = long ? GwE : GwL; // long strips carry the end wall, short strips the long wall
    const Qend = long ? QwE : QwL;
    const Pend = i.s * (gG * (Gend + Gb) + gQ * Qend);
    const wUdl = i.s * (gG * slabDead + gQ * i.liveCant * i.slabQ);
    const ym = (centre ? 0.7 : 0.5) * i.ys;
    const e = centre ? Math.max(i.Hs / 8 + ym / 36, i.s) : Math.min(0.2 * lens[c], 0.6 + ym / 25);
    const internal: [number, number][] = [];
    POINT_ROWS.forEach((r) => {
      const x = long ? i[`lx${r}`] : i[`sx${r}`];
      const G = long ? i[`lG${r}`] : i[`sG${r}`];
      const Q = long ? i[`lQ${r}`] : i[`sQ${r}`];
      const F = gG * (G || 0) + gQ * (Q || 0);
      if ((x || 0) > 0 && x < lens[c] && F !== 0) internal.push([x, F]);
    });
    const cs: StripCase = {
      Ld: lens[c], mode: modes[c], ym: ym / 1000, e, nEl: Math.round(long ? i.nLong : i.nShort), EI, Pend, xEnd, wUdl,
    };
    return { cs, internal, ym, e };
  };

  const cases: CaseResult[] = CASE_NAMES.map((name, c) => {
    const { cs, internal, ym, e } = caseInputs(c);
    const out = solveStrip(cs, gi, internal.map((p) => p[0]), internal.map((p) => p[1]));
    const centre = modes[c] === 1;
    const cap = centre ? capCentre : capEdge;
    const limit = Math.min(cs.Ld * 1000 / i.deflDen, i.deflCap);
    const utilHog = Math.abs(Math.min(out.Mmin, 0)) / capCentre.phiMn;
    const utilSag = Math.max(out.Mmax, 0) / capEdge.phiMn;
    const utilShear = out.Vrib / cap.phiVn;
    const utilDefl = out.dy / limit;
    const utilSoil = out.pmax / i.qa;
    const { avs, spacing } = stirrups(i, out.Vrib, cap);
    const solverOk = out.conv;
    const ok = Math.max(utilHog, utilSag, utilShear, utilDefl) <= 1 && solverOk && (i.soilInPF !== 1 || utilSoil <= 1);

    // quick bounding check, end-cantilever model (rows 160+)
    const kk = centre ? 0 : k;
    const F = centre ? 0 : kk * (1 - i.wf) * e * ym / 1000;
    const Gend = c < 2 ? GwE : GwL;
    const Qend = c < 2 ? QwE : QwL;
    const Pstar = centre ? i.s * (1.2 * (Gend + Gb) + 1.5 * Qend) : i.s * 0.9 * (Gend + Gb);
    const wstar = centre ? i.s * (1.2 * slabDead + 1.5 * i.liveCant * i.slabQ) : i.s * 0.9 * slabDead;
    const Mstar = centre
      ? Pstar * e + wstar * e * e / 2
      : i.s * i.heaveF * F * i.wf * e - (Pstar * e + wstar * e * e / 2);
    const Vstar = centre ? Pstar + wstar * e : i.s * i.heaveF * F - (Pstar + wstar * e);
    const bst = stirrups(i, Math.max(Vstar, 0), cap);
    const bound: BoundingCase = {
      len: cs.Ld, ym, e, k: kk, F, Pstar, wstar, Mstar, Vstar,
      flexUtil: Math.max(Mstar, 0) / cap.phiMn, shearUtil: Math.max(Vstar, 0) / cap.phiVn,
      avs: bst.avs, spacing: bst.spacing,
    };

    return {
      name, mode: modes[c], len: cs.Ld, ym, e, EI, nEl: cs.nEl, Pend: cs.Pend, wUdl: cs.wUdl, internal,
      capHog: capCentre.phiMn, capSag: capEdge.phiMn, capShear: cap.phiVn,
      Mneg: out.Mmin, Mpos: out.Mmax, Vrib: out.Vrib, Vall: out.Vall, dy: out.dy, limit, pmax: out.pmax, qa: i.qa,
      utilHog, utilSag, utilShear, utilDefl, utilSoil, avs, spacing, solverOk, status: status(ok), out, bound,
    };
  });

  // ----- sensitivity to the Winkler modulus (macro RunSensitivity) -----
  const mults = [i.sens1, i.sens2, i.sens3, i.sens4, i.sens5];
  const sens: number[][][] = [0, 1, 2, 3].map(() => mults.map(() => [0, 0, 0, 0]));
  mults.forEach((m, mi) => {
    for (let c = 0; c < 4; c += 1) {
      const { cs, internal } = caseInputs(c);
      const o = solveStrip(cs, { ...gi, ks: gi.ks * m }, internal.map((p) => p[0]), internal.map((p) => p[1]));
      sens[0][mi][c] = Math.abs(o.Mmin);
      sens[1][mi][c] = o.Mmax;
      sens[2][mi][c] = o.Vrib;
      sens[3][mi][c] = o.pmax;
    }
  });

  const allOk = cases.every((c) => c.status === 'OK') && bearing.every((r) => r.status === 'OK');
  return {
    derived: { B, Ec, meshArea, selfW, slabDead, GwL, QwL, GwE, QwE, Gb, bf, yc, Ig, EI, q, k, nExp },
    loadRows, deadTotal, liveTotal, totalLoad, liveReduction: red,
    bearing, capCentre, capEdge, cases, sens, allOk,
    overall: allOk
      ? 'RESULT: ALL CHECKS SATISFIED - PILES NOT REQUIRED'
      : 'RESULT: ONE OR MORE CHECKS FAIL - REVISE RIBS / REINFORCEMENT OR PROVIDE PILES',
  };
}
