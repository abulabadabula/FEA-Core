// 2D portal frame analysis, ported from the modPortalFrame module of
// Portal_Frame_2D.xlsm: direct stiffness method, first-order linear-elastic
// beam-column elements (no shear deformation, no P-delta), rigid joints.
//
// Units: kN, m, kNm; E in GPa, A in mm2, I in 10^6 mm4.
// Nodes 1-5: left base, left eaves, apex, right eaves, right base.
// Members 1-4 run 1-2, 2-3, 3-4, 4-5. Local x runs node i to node j, local y is
// 90 degrees anticlockwise from local x (the outward normal for this frame).
// Internal forces: N tension +, V = V(i) + load left of the section,
// M sagging + (tension on the -y local side).

export const NM = 4;
export const NSEG = 20;
const NN = 5;
const NDOF = 15;

export const DIRECTIONS = ['Grav', 'Grav-plan', 'Glob X', 'Loc X', 'Loc Y'] as const;
export type Direction = (typeof DIRECTIONS)[number];

export const CASE_NAMES = ['Dead (G)', 'Live (Q)', 'Wind (W)', 'Seismic (E)', 'Fire (F)'] as const;

export interface MemberProps { E: number; A: number; I: number }

export interface PointLoad {
  row: number; member: number; caseIdx: number; dir: Direction; a: number; p: number;
}

export interface DistLoad {
  row: number; member: number; caseIdx: number; dir: Direction;
  a: number; b: number | null; wa: number; wb: number;
}

export interface CaseDef { name: string; factors: number[]; kind: 'Case' | 'Combo' }

export interface PortalInput {
  span: number; h1: number; h2: number; xa: number; ya: number;
  fixL: boolean; fixR: boolean;
  members: MemberProps[];
  points: PointLoad[];
  dists: DistLoad[];
  cases: CaseDef[];
  selected: number;
  deflScale: number;
}

export interface PortalError { error: string }
export const isPortalError = (v: unknown): v is PortalError =>
  typeof v === 'object' && v !== null && 'error' in v;

interface Member {
  ni: number; nj: number; L: number; ca: number; sa: number; EA: number; EI: number;
}

export interface Model {
  nx: number[]; ny: number[];
  members: Member[];
  fixL: boolean; fixR: boolean;
  points: PointLoad[];
  dists: (DistLoad & { bb: number })[];
}

export interface MemberStations {
  x: number[]; N: number[]; V: number[]; M: number[];
  u: number[]; w: number[]; ux: number[]; uy: number[];
}

export interface MemberExtremes {
  mMax: number; xMax: number; mMin: number; xMin: number;
  vMax: number; nMax: number; nMin: number; defl: number;
}

export interface CaseResult {
  /** Rx, Ry, M at the left and right base (force by support on frame) */
  reactions: { rx: number; ry: number; m: number }[];
  /** node displacements: ux, uy in mm, rotation in mrad */
  disp: { ux: number; uy: number; th: number }[];
  members: MemberStations[];
  endForces: { Ni: number; Vi: number; Mi: number; Nj: number; Vj: number; Mj: number }[];
  extremes: MemberExtremes[];
  maxM: number;
  maxV: number;
  maxD: number;
  applied: [number, number, number];
  sums: [number, number, number];
  residual: [number, number, number];
}

export interface PortalResult {
  model: Model;
  cases: CaseResult[];
  chosen: number;
  deflScaleUsed: number;
  status: string;
}

// ---------------------------------------------------------------------------

function dirK(d: Direction, ca: number, sa: number, isPoint: boolean): [number, number] {
  switch (d) {
    case 'Grav-plan':
      return isPoint ? [-sa, -ca] : [-sa * Math.abs(ca), -ca * Math.abs(ca)];
    case 'Glob X':
      return [ca, -sa];
    case 'Loc X':
      return [1, 0];
    case 'Loc Y':
      return [0, 1];
    default:
      return [-sa, -ca];
  }
}

export function buildModel(input: PortalInput): Model | PortalError {
  const { span, h1, h2, xa, ya } = input;
  if (!(span > 0) || !(h1 > 0) || !(h2 > 0) || !(ya > 0)) {
    return { error: 'Span and heights must be positive.' };
  }
  if (!(xa > 0) || !(xa < span)) return { error: 'Apex x must lie between 0 and the span.' };

  const nx = [0, 0, xa, span, span];
  const ny = [0, h1, ya, h2, 0];

  const members: Member[] = [];
  for (let m = 0; m < NM; m++) {
    const dx = nx[m + 1] - nx[m];
    const dy = ny[m + 1] - ny[m];
    const L = Math.hypot(dx, dy);
    if (L < 0.001) return { error: `Member ${m + 1} has zero length.` };
    const { E, A, I } = input.members[m];
    if (!(E > 0) || !(A > 0) || !(I > 0)) {
      return { error: `Member ${m + 1}: E, A and I must be positive.` };
    }
    members.push({ ni: m, nj: m + 1, L, ca: dx / L, sa: dy / L, EA: E * A, EI: E * I });
  }

  const points: PointLoad[] = [];
  for (const pl of input.points) {
    if (pl.p === 0) continue;
    if (pl.member < 1 || pl.member > NM) {
      return { error: `Point load P${pl.row}: choose a member from 1 to 4.` };
    }
    const L = members[pl.member - 1].L;
    if (pl.a < 0 || pl.a > L + 1e-6) {
      return { error: `Point load P${pl.row}: position must be between 0 and the member length (${L.toFixed(3)} m).` };
    }
    points.push({ ...pl, a: Math.min(pl.a, L) });
  }

  const dists: Model['dists'] = [];
  for (const dl of input.dists) {
    if (dl.wa === 0 && dl.wb === 0) continue;
    if (dl.member < 1 || dl.member > NM) {
      return { error: `Distributed load W${dl.row}: choose a member from 1 to 4.` };
    }
    const L = members[dl.member - 1].L;
    const bb = Math.min(dl.b ?? L, L);
    if (dl.a < 0 || bb - dl.a < 1e-6) {
      return { error: `Distributed load W${dl.row}: need 0 <= a < b <= member length (${L.toFixed(3)} m).` };
    }
    dists.push({ ...dl, bb });
  }

  return { nx, ny, members, fixL: input.fixL, fixR: input.fixR, points, dists };
}

// ---------------------------------------------------------------------------

function gaussSolve(A: number[][], b: number[]): boolean {
  const n = b.length;
  for (let k = 0; k < n; k++) {
    let piv = k;
    let mx = Math.abs(A[k][k]);
    for (let i = k + 1; i < n; i++) {
      if (Math.abs(A[i][k]) > mx) { mx = Math.abs(A[i][k]); piv = i; }
    }
    if (mx < 1e-12) return false;
    if (piv !== k) {
      [A[k], A[piv]] = [A[piv], A[k]];
      [b[k], b[piv]] = [b[piv], b[k]];
    }
    for (let i = k + 1; i < n; i++) {
      const fct = A[i][k] / A[k][k];
      if (fct !== 0) {
        for (let j = k; j < n; j++) A[i][j] -= fct * A[k][j];
        b[i] -= fct * b[k];
      }
    }
  }
  for (let i = n - 1; i >= 0; i--) {
    let t = b[i];
    for (let j = i + 1; j < n; j++) t -= A[i][j] * b[j];
    b[i] = t / A[i][i];
  }
  return true;
}

function transform(ca: number, sa: number): number[][] {
  const t = Array.from({ length: 6 }, () => new Array<number>(6).fill(0));
  t[0][0] = ca; t[0][1] = sa;
  t[1][0] = -sa; t[1][1] = ca;
  t[2][2] = 1;
  t[3][3] = ca; t[3][4] = sa;
  t[4][3] = -sa; t[4][4] = ca;
  t[5][5] = 1;
  return t;
}

const dofOf = (mem: Member, p: number) => (p < 3 ? 3 * mem.ni + p : 3 * mem.nj + p - 3);

/** Solve one load case / combination (factors for Dead, Live, Wind, Seismic, Fire). */
export function solveCase(model: Model, fac: number[]): CaseResult | PortalError {
  const { nx, ny, members } = model;
  const gx = [-Math.sqrt(0.6), 0, Math.sqrt(0.6)];
  const gw = [5 / 9, 8 / 9, 5 / 9];
  const totF: [number, number, number] = [0, 0, 0];
  const fe = members.map(() => new Array<number>(6).fill(0));

  // add a load acting at local position sg (weight wt) to the consistent nodal vector
  const addLoad = (m: number, sg: number, qx: number, qy: number, wt: number) => {
    const mem = members[m];
    const xi = sg / mem.L;
    const h1 = 1 - 3 * xi ** 2 + 2 * xi ** 3;
    const h2 = mem.L * (xi - 2 * xi ** 2 + xi ** 3);
    const h3 = 3 * xi ** 2 - 2 * xi ** 3;
    const h4 = mem.L * (xi ** 3 - xi ** 2);
    const f = fe[m];
    f[0] += wt * (1 - xi) * qx;
    f[1] += wt * h1 * qy;
    f[2] += wt * h2 * qy;
    f[3] += wt * xi * qx;
    f[4] += wt * h3 * qy;
    f[5] += wt * h4 * qy;
    const fgx = qx * mem.ca - qy * mem.sa;
    const fgy = qx * mem.sa + qy * mem.ca;
    const px = nx[mem.ni] + sg * mem.ca;
    const py = ny[mem.ni] + sg * mem.sa;
    totF[0] += wt * fgx;
    totF[1] += wt * fgy;
    totF[2] += wt * (px * fgy - py * fgx);
  };

  for (const d of model.dists) {
    const f = fac[d.caseIdx];
    if (f === 0) continue;
    const m = d.member - 1;
    const [kx, ky] = dirK(d.dir, members[m].ca, members[m].sa, false);
    for (let g = 0; g < 3; g++) {
      const sg = d.a + ((d.bb - d.a) * (gx[g] + 1)) / 2;
      const wt = (gw[g] * (d.bb - d.a)) / 2;
      const wv = d.wa + ((d.wb - d.wa) * (sg - d.a)) / (d.bb - d.a);
      addLoad(m, sg, f * kx * wv, f * ky * wv, wt);
    }
  }
  for (const p of model.points) {
    const f = fac[p.caseIdx];
    if (f === 0) continue;
    const m = p.member - 1;
    const [kx, ky] = dirK(p.dir, members[m].ca, members[m].sa, true);
    addLoad(m, p.a, f * kx * p.p, f * ky * p.p, 1);
  }

  const Kg = Array.from({ length: NDOF }, () => new Array<number>(NDOF).fill(0));
  const Fv = new Array<number>(NDOF).fill(0);
  members.forEach((mem, m) => {
    const { L, EA, EI } = mem;
    const kl = Array.from({ length: 6 }, () => new Array<number>(6).fill(0));
    kl[0][0] = EA / L; kl[3][3] = EA / L; kl[0][3] = -EA / L; kl[3][0] = -EA / L;
    const e1 = (12 * EI) / L ** 3;
    const e2 = (6 * EI) / L ** 2;
    const e3 = (4 * EI) / L;
    const e4 = (2 * EI) / L;
    kl[1][1] = e1; kl[4][4] = e1; kl[1][4] = -e1; kl[4][1] = -e1;
    kl[1][2] = e2; kl[2][1] = e2; kl[1][5] = e2; kl[5][1] = e2;
    kl[2][4] = -e2; kl[4][2] = -e2; kl[4][5] = -e2; kl[5][4] = -e2;
    kl[2][2] = e3; kl[5][5] = e3; kl[2][5] = e4; kl[5][2] = e4;
    const t = transform(mem.ca, mem.sa);
    for (let p = 0; p < 6; p++) {
      let s = 0;
      for (let a = 0; a < 6; a++) s += t[a][p] * fe[m][a];
      Fv[dofOf(mem, p)] += s;
      for (let q = 0; q < 6; q++) {
        let s1 = 0;
        for (let a = 0; a < 6; a++) {
          for (let b = 0; b < 6; b++) s1 += t[a][p] * kl[a][b] * t[b][q];
        }
        Kg[dofOf(mem, p)][dofOf(mem, q)] += s1;
      }
    }
  });

  const isFix = new Array<boolean>(NDOF).fill(false);
  isFix[0] = true; isFix[1] = true;
  if (model.fixL) isFix[2] = true;
  isFix[12] = true; isFix[13] = true;
  if (model.fixR) isFix[14] = true;
  const free: number[] = [];
  for (let i = 0; i < NDOF; i++) if (!isFix[i]) free.push(i);

  const Af = free.map((i) => free.map((j) => Kg[i][j]));
  const bf = free.map((i) => Fv[i]);
  if (!gaussSolve(Af, bf)) return { error: 'Frame is unstable or singular - check supports and sections.' };

  const Dg = new Array<number>(NDOF).fill(0);
  const Rg = new Array<number>(NDOF).fill(0);
  free.forEach((i, k) => { Dg[i] = bf[k]; });

  const fLoc: number[][] = [];
  const dLoc: number[][] = [];
  members.forEach((mem, m) => {
    const { L, EA, EI } = mem;
    const t = transform(mem.ca, mem.sa);
    const d = new Array<number>(6).fill(0);
    for (let p = 0; p < 6; p++) {
      let s = 0;
      for (let a = 0; a < 6; a++) s += t[p][a] * Dg[dofOf(mem, a)];
      d[p] = s;
    }
    const e1 = (12 * EI) / L ** 3;
    const e2 = (6 * EI) / L ** 2;
    const e3 = (4 * EI) / L;
    const e4 = (2 * EI) / L;
    const loc = new Array<number>(6).fill(0);
    loc[0] = (EA / L) * (d[0] - d[3]);
    loc[3] = -loc[0];
    loc[1] = e1 * (d[1] - d[4]) + e2 * (d[2] + d[5]);
    loc[4] = -loc[1];
    loc[2] = e2 * (d[1] - d[4]) + e3 * d[2] + e4 * d[5];
    loc[5] = e2 * (d[1] - d[4]) + e4 * d[2] + e3 * d[5];
    const f = loc.map((v, p) => v - fe[m][p]);
    for (let p = 0; p < 6; p++) {
      let s = 0;
      for (let a = 0; a < 6; a++) s += t[a][p] * f[a];
      Rg[dofOf(mem, p)] += s;
    }
    fLoc.push(f);
    dLoc.push(d);
  });

  // ---- internal forces and deflections at NSEG + 1 stations per member
  const stations: MemberStations[] = [];
  members.forEach((mem, m) => {
    const h = mem.L / NSEG;
    const st: MemberStations = { x: [], N: [], V: [], M: [], u: [], w: [], ux: [], uy: [] };
    const f = fLoc[m];
    for (let ix = 0; ix <= NSEG; ix++) {
      const xx = h * ix;
      let qx = 0;
      let qy = 0;
      let Mq = 0;
      for (const d of model.dists) {
        if (d.member - 1 !== m) continue;
        const ff = fac[d.caseIdx];
        if (ff === 0 || !(xx > d.a)) continue;
        const [kx, ky] = dirK(d.dir, mem.ca, mem.sa, false);
        const u = Math.min(xx, d.bb);
        const dd = u - d.a;
        const kk = (d.wb - d.wa) / (d.bb - d.a);
        for (let c = 0; c < 2; c++) {
          const qa = ff * (c === 0 ? kx : ky) * d.wa;
          const k2 = ff * (c === 0 ? kx : ky) * kk;
          const w = qa * dd + (k2 * dd ** 2) / 2;
          const sq = d.a * qa * dd + ((d.a * k2 + qa) * dd ** 2) / 2 + (k2 * dd ** 3) / 3;
          if (c === 0) qx += w;
          else { qy += w; Mq += xx * w - sq; }
        }
      }
      for (const p of model.points) {
        if (p.member - 1 !== m) continue;
        const ff = fac[p.caseIdx];
        if (ff === 0 || !(p.a <= xx + 1e-9)) continue;
        const [kx, ky] = dirK(p.dir, mem.ca, mem.sa, true);
        qx += ff * kx * p.p;
        qy += ff * ky * p.p;
        Mq += ff * ky * p.p * (xx - p.a);
      }
      st.x.push(xx);
      st.N.push(-(f[0] + qx));
      st.V.push(f[1] + qy);
      st.M.push(-f[2] + xx * f[1] + Mq);
    }
    // deflections by integrating M / EI, closed on the far-end displacement
    const d = dLoc[m];
    const th = [d[2]];
    const vv = [d[1]];
    const uu = [d[0]];
    for (let ix = 1; ix <= NSEG; ix++) {
      th.push(th[ix - 1] + (h * (st.M[ix - 1] + st.M[ix])) / 2 / mem.EI);
      vv.push(vv[ix - 1] + (h * (th[ix - 1] + th[ix])) / 2);
      uu.push(uu[ix - 1] + (h * (st.N[ix - 1] + st.N[ix])) / 2 / mem.EA);
    }
    const corr = d[4] - vv[NSEG];
    for (let ix = 0; ix <= NSEG; ix++) {
      const w = vv[ix] + (corr * ix) / NSEG;
      st.u.push(uu[ix]);
      st.w.push(w);
      st.ux.push(uu[ix] * mem.ca - w * mem.sa);
      st.uy.push(uu[ix] * mem.sa + w * mem.ca);
    }
    stations.push(st);
  });

  let maxM = 0;
  let maxV = 0;
  let maxD = 0;
  stations.forEach((st) => {
    st.M.forEach((v) => { maxM = Math.max(maxM, Math.abs(v)); });
    st.V.forEach((v) => { maxV = Math.max(maxV, Math.abs(v)); });
    st.ux.forEach((v, i) => { maxD = Math.max(maxD, Math.hypot(v, st.uy[i])); });
  });

  const extremes: MemberExtremes[] = stations.map((st) => {
    const e: MemberExtremes = {
      mMax: -1e30, xMax: 0, mMin: 1e30, xMin: 0, vMax: 0, nMax: -1e30, nMin: 1e30, defl: 0,
    };
    st.M.forEach((v, i) => {
      if (v > e.mMax) { e.mMax = v; e.xMax = st.x[i]; }
      if (v < e.mMin) { e.mMin = v; e.xMin = st.x[i]; }
      e.vMax = Math.max(e.vMax, Math.abs(st.V[i]));
      e.nMax = Math.max(e.nMax, st.N[i]);
      e.nMin = Math.min(e.nMin, st.N[i]);
      e.defl = Math.max(e.defl, Math.abs(st.w[i]));
    });
    e.defl *= 1000;
    return e;
  });

  const sx = Rg[0] + Rg[12];
  const sy = Rg[1] + Rg[13];
  const smom = Rg[2] + Rg[14] + nx[4] * Rg[13];
  return {
    reactions: [
      { rx: Rg[0], ry: Rg[1], m: Rg[2] },
      { rx: Rg[12], ry: Rg[13], m: Rg[14] },
    ],
    disp: Array.from({ length: NN }, (_, i) => ({
      ux: Dg[3 * i] * 1000, uy: Dg[3 * i + 1] * 1000, th: Dg[3 * i + 2] * 1000,
    })),
    members: stations,
    endForces: stations.map((st) => ({
      Ni: st.N[0], Vi: st.V[0], Mi: st.M[0],
      Nj: st.N[NSEG], Vj: st.V[NSEG], Mj: st.M[NSEG],
    })),
    extremes,
    maxM, maxV, maxD,
    applied: [totF[0], totF[1], totF[2]],
    sums: [sx, sy, smom],
    residual: [sx + totF[0], sy + totF[1], smom + totF[2]],
  };
}

/** Analyse every case and combination; the chosen one is drawn. */
export function solvePortal(input: PortalInput): PortalResult | PortalError {
  const model = buildModel(input);
  if (isPortalError(model)) return model;

  const cases: CaseResult[] = [];
  for (const c of input.cases) {
    const r = solveCase(model, c.factors);
    if (isPortalError(r)) return r;
    cases.push(r);
  }
  const chosen = Math.min(Math.max(input.selected, 0), cases.length - 1);

  const lref = Math.max(input.span, ...model.ny);
  const maxD = cases[chosen].maxD;
  const deflScaleUsed =
    input.deflScale > 0 ? input.deflScale : maxD > 1e-12 ? (0.06 * lref) / maxD : 1;

  return {
    model, cases, chosen, deflScaleUsed,
    status: `Analysed: ${input.cases[chosen].name}`,
  };
}
