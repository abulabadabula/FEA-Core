// Timber beam analysis and design to NZS AS 1720.1:2022 (New Zealand).
//
// Analysis: Euler-Bernoulli finite elements over 1 to 4 spans with optional cantilevers.
// Every load source (G, Q on each segment, W, each position of the moving Q_c) is solved
// once; combinations are superpositions, so imposed-load patterning is an exact envelope.
//
// Design: bending with lateral stability (S1, rho_b, k12), shear, bearing (k7), notched
// sections and deflection. Each ultimate combination is checked with its own k1.
//
// Units: x in m, section in mm, loads kN and kN/m, M kNm, V kN, deflection mm, stress MPa.
// Loads and deflections are positive downward; sagging moment is positive.

export type Restraint = 'continuous' | 'discrete' | 'none';
export interface Duration { name: string; k1: number }
export interface EdgeRestraint { type: Restraint; lay: number }

export interface BeamInput {
  gradeName: string; kind: 'sawn' | 'glulam' | 'lvl';
  fb: number; fs: number; fsj: number; fp: number; E: number; Elb: number; rho: number; phi: number;
  b: number; d: number; ncom: number; nmem: number; spacing: number;
  k4: number; k6: number; k11: number;
  spans: number[]; cantL: number; cantR: number; lbEnd: number; lbInt: number;
  top: EdgeRestraint; bot: EdgeRestraint; combinedBreadth: boolean; r: number;
  selfWt: boolean; g: number; q: number; qc: number; w: number; durQ: Duration;
  points: { x: number; g: number; q: number }[];
  psiS: number; psiL: number; psiC: number; j2: number; limS: number; limL: number;
  notch: 'none' | 'end' | 'span'; dn: number; ln: number; xn: number; face: 'top' | 'bottom'; g40: number;
}

export interface Segment {
  name: string; x0: number; x1: number; L: number; clear: number; cantilever: boolean;
}
export interface Support { name: string; x: number; lb: number; atEnd: boolean }

export interface Station { x: number; seg: number }

export interface Envelope {
  Vmax: number[]; Vmin: number[]; Mmax: number[]; Mmin: number[];
  Dmax: number[]; Dmin: number[]; Rmax: number[]; Rmin: number[];
}

export interface Combo extends Envelope {
  id: string; label: string; k1: number; duration: string;
}

export interface Stability {
  segment: string; edge: 'top' | 'bottom'; S1: number; basis: string; rhoS: number; k12: number;
}

export type Status = 'OK' | 'NG';
export interface CalcRow {
  ref: string; label: string; symbol: string; eq: string; sub: string;
  value: number; unit: string; note?: string; status?: Status;
}
export interface SummaryRow {
  no: number; label: string; clause: string; demand: number; capacity: number; unit: string;
  util: number; status: Status; where: string;
}
export interface BearingRow {
  support: string; x: number; lb: number; k7: number; R: number; capacity: number;
  combo: string; util: number; uplift: number; status: Status;
}
export interface DeflRow {
  segment: string; combo: string; delta: number; x: number; limit: number; util: number; status: Status;
}
export interface NotchRow {
  where: string; x: number; face: 'top' | 'bottom'; combo: string; M: number; V: number; tension: boolean;
  stress: number; strength: number; utilFracture: number | null; utilShear: number; utilBend: number;
}

export interface BeamResult {
  error?: undefined;
  length: number; segments: Segment[]; supports: Support[]; stations: Station[];
  uls: Combo[]; sls: Combo[]; ulsEnv: Envelope;
  gSelf: number; gTotal: number;
  bt: number; A: number; Z: number; I: number; Edef: number;
  k9: number; k11: number; rhoB: number; g40: number;
  stability: Stability[];
  /** Design moment capacity along the beam for the combination, sagging (+) and hogging (-). */
  capacity: { plus: number[]; minus: number[] }[];
  shearCap: number[];
  bearing: BearingRow[]; deflection: DeflRow[]; notches: NotchRow[];
  summary: SummaryRow[]; allOk: boolean; overall: 'PASS' | 'FAIL';
  warnings: string[];
  stepSection: CalcRow[]; stepBending: CalcRow[]; stepShear: CalcRow[];
  stepBearing: CalcRow[]; stepNotch: CalcRow[]; stepDefl: CalcRow[];
}

export type Outcome = BeamResult | { error: string };
export const isBeamError = (o: Outcome): o is { error: string } => typeof o.error === 'string';

const GRAV = 9.81;
const fx = (v: number, n = 2) => (Number.isFinite(v) ? String(Number(v.toFixed(n))) : '-');
const status = (util: number): Status => (util <= 1.0005 ? 'OK' : 'NG');

// ---------------------------------------------------------------------------
// Code factors
// ---------------------------------------------------------------------------

/** Table 2.6: length-of-bearing factor, linear between the tabulated lengths. */
export function k7Factor(lb: number): number {
  const table = [[12, 1.75], [25, 1.4], [50, 1.2], [75, 1.15], [125, 1.1], [150, 1.0]];
  if (lb <= table[0][0]) return table[0][1];
  for (let i = 1; i < table.length; i += 1) {
    const [x1, y1] = table[i - 1];
    const [x2, y2] = table[i];
    if (lb <= x2) return y1 + ((y2 - y1) * (lb - x1)) / (x2 - x1);
  }
  return 1;
}

/** Table 2.7: geometric factor for load sharing by the number of elements. */
const g3x = (n: number) => [1, 1, 1.14, 1.2, 1.24, 1.26, 1.28, 1.3, 1.31, 1.32, 1.33][Math.min(10, Math.max(1, Math.round(n)))];

/** Appendix E: material constant for bending stability of seasoned timber. */
export const materialConstant = (E: number, fb: number, r: number) =>
  14.71 * (E / fb) ** -0.48 * r ** -0.061;

/** Clause 3.2.4: stability factor from rho_b.S1. */
export function k12Factor(rhoS: number): number {
  if (rhoS <= 10) return 1;
  if (rhoS <= 20) return 1.5 - 0.05 * rhoS;
  return 200 / rhoS ** 2;
}

/**
 * Clause 3.2.3: slenderness coefficient S1 of a rectangular beam. `comp` is the edge in
 * compression, `tens` the other one. The least slender of the applicable cases is used.
 */
export function slenderness(
  b: number, d: number, Lseg: number, comp: EdgeRestraint, tens: EdgeRestraint, rhoB: number,
): { S1: number; basis: string } {
  const out: { S1: number; basis: string }[] = [];
  const lay = (e: EdgeRestraint) => Math.min(e.lay, Lseg);
  const discreteComp = (L: number, basis: string) =>
    out.push({ S1: 1.25 * (d / b) * Math.sqrt(L / d), basis: `${basis}: 1.25(d/b)(L_ay/d)^0.5, L_ay = ${fx(L, 0)}` });

  if (comp.type === 'continuous') {
    const limit = 64 * (b / (rhoB * d)) ** 2;
    // A continuously fastened edge is restrained at fastener spacing; fully restrained.
    out.push({ S1: 0, basis: `continuous restraint of compression edge (fastener spacing/d <= ${fx(limit)})` });
  }
  discreteComp(comp.type === 'discrete' ? lay(comp) : Lseg, comp.type === 'discrete' ? 'compression edge restrained' : 'supports only');
  if (tens.type === 'discrete') {
    out.push({
      S1: (d / b) ** 1.35 * (lay(tens) / d) ** 0.25,
      basis: `tension edge restrained: (d/b)^1.35 (L_ay/d)^0.25, L_ay = ${fx(lay(tens), 0)}`,
    });
  }
  if (tens.type === 'continuous') out.push({ S1: 2.25 * (d / b), basis: 'continuous restraint of tension edge: 2.25 d/b' });

  return out.reduce((best, c) => (c.S1 < best.S1 ? c : best));
}

// ---------------------------------------------------------------------------
// Finite element analysis
// ---------------------------------------------------------------------------

interface Mesh { nodes: number[]; elemSeg: number[]; supportNodes: number[] }

/** Load source: line load per element (kN/m) and nodal point loads (kN). */
interface Source { w: Float64Array; p: Float64Array }

interface Response { V: number[]; M: number[]; D: number[]; R: number[] }

function buildMesh(length: number, segments: Segment[], supports: Support[], extra: number[]): Mesh {
  const keys = [0, length, ...supports.map((s) => s.x), ...extra.filter((x) => x > 0 && x < length)];
  segments.forEach((s) => {
    for (let i = 1; i < 40; i += 1) keys.push(s.x0 + (s.L * i) / 40);
  });
  keys.sort((a, b) => a - b);
  const nodes: number[] = [];
  // merge points closer than 1 mm so no element is degenerate
  keys.forEach((x) => { if (!nodes.length || x - nodes[nodes.length - 1] > 1e-3) nodes.push(x); });
  const nearest = (x: number) => nodes.reduce((best, n, i) => (Math.abs(n - x) < Math.abs(nodes[best] - x) ? i : best), 0);
  const elemSeg = nodes.slice(1).map((x, i) => {
    const mid = (x + nodes[i]) / 2;
    return Math.max(0, segments.findIndex((s) => mid < s.x1));
  });
  return { nodes, elemSeg, supportNodes: supports.map((s) => nearest(s.x)) };
}

/** Solve all load sources with one factorisation of the banded stiffness matrix. */
function solveSources(mesh: Mesh, EI: number, sources: Source[]): Response[] {
  const { nodes, supportNodes } = mesh;
  const n = 2 * nodes.length;
  const BW = 3;
  const K = Array.from({ length: n }, () => new Float64Array(2 * BW + 1)); // K[i][j - i + BW]
  const kes: number[][][] = [];
  for (let e = 0; e < nodes.length - 1; e += 1) {
    const h = nodes[e + 1] - nodes[e];
    const c = EI / h ** 3;
    // dofs: v1 (down), t1 = dv/dx, v2, t2
    const ke = [
      [12, 6 * h, -12, 6 * h],
      [6 * h, 4 * h * h, -6 * h, 2 * h * h],
      [-12, -6 * h, 12, -6 * h],
      [6 * h, 2 * h * h, -6 * h, 4 * h * h],
    ].map((row) => row.map((x) => x * c));
    kes.push(ke);
    for (let i = 0; i < 4; i += 1) {
      for (let j = 0; j < 4; j += 1) K[2 * e + i][j - i + BW] += ke[i][j];
    }
  }
  const fixed = new Set(supportNodes.map((i) => 2 * i));
  const A = K.map((row) => Float64Array.from(row));
  for (const dof of fixed) {
    for (let k = -BW; k <= BW; k += 1) {
      const j = dof + k;
      if (j < 0 || j >= n) continue;
      A[dof][k + BW] = k === 0 ? 1 : 0;
      if (k !== 0) A[j][-k + BW] = 0;
    }
  }
  // LU without pivoting (the constrained matrix is symmetric positive definite)
  for (let i = 0; i < n; i += 1) {
    for (let r = i + 1; r <= Math.min(n - 1, i + BW); r += 1) {
      const m = A[r][i - r + BW] / A[i][BW];
      A[r][i - r + BW] = m;
      for (let c = i + 1; c <= Math.min(n - 1, i + BW); c += 1) A[r][c - r + BW] -= m * A[i][c - i + BW];
    }
  }

  return sources.map(({ w, p }) => {
    const F = new Float64Array(n);
    for (let e = 0; e < nodes.length - 1; e += 1) {
      const h = nodes[e + 1] - nodes[e];
      const q = w[e];
      F[2 * e] += (q * h) / 2;
      F[2 * e + 1] += (q * h * h) / 12;
      F[2 * e + 2] += (q * h) / 2;
      F[2 * e + 3] -= (q * h * h) / 12;
    }
    p.forEach((P, i) => { F[2 * i] += P; });

    const u = Float64Array.from(F);
    for (const dof of fixed) u[dof] = 0;
    for (let i = 0; i < n; i += 1) {
      for (let j = Math.max(0, i - BW); j < i; j += 1) u[i] -= A[i][j - i + BW] * u[j];
    }
    for (let i = n - 1; i >= 0; i -= 1) {
      for (let j = i + 1; j <= Math.min(n - 1, i + BW); j += 1) u[i] -= A[i][j - i + BW] * u[j];
      u[i] /= A[i][BW];
    }

    const R = supportNodes.map((node) => {
      const dof = 2 * node;
      let s = 0;
      for (let k = -BW; k <= BW; k += 1) {
        const j = dof + k;
        if (j >= 0 && j < n) s += K[dof][k + BW] * u[j];
      }
      return F[dof] - s; // upward reaction
    });

    const V: number[] = [];
    const M: number[] = [];
    const D: number[] = [];
    for (let e = 0; e < nodes.length - 1; e += 1) {
      const h = nodes[e + 1] - nodes[e];
      const q = w[e];
      const d = [u[2 * e], u[2 * e + 1], u[2 * e + 2], u[2 * e + 3]];
      const end = kes[e].map((row) => row.reduce((s, k, j) => s + k * d[j], 0));
      // member end forces = k.d - consistent load vector
      const V1 = -(end[0] - (q * h) / 2); // shear just right of node 1
      const M1 = end[1] - (q * h * h) / 12; // sagging moment at node 1
      for (const s of [0, h / 2, h]) {
        V.push(V1 - q * s);
        M.push(M1 + V1 * s - (q * s * s) / 2);
        const t = s / h;
        const v = (1 - 3 * t * t + 2 * t ** 3) * d[0] + h * (t - 2 * t * t + t ** 3) * d[1]
          + (3 * t * t - 2 * t ** 3) * d[2] + h * (t ** 3 - t * t) * d[3]
          + (q * s * s * (h - s) ** 2) / (24 * EI);
        D.push(v * 1000);
      }
    }
    return { V, M, D, R };
  });
}

// ---------------------------------------------------------------------------
// Envelopes
// ---------------------------------------------------------------------------

const KEYS = ['V', 'M', 'D', 'R'] as const;

/** fG.G + patterned fQ.Q + moving fQc.Qc + fW.W, as max / min envelopes. */
function envelope(G: Response, Q: Response[], Qc: Response[], W: Response, fG: number, fQ: number, fQc: number, fW: number): Envelope {
  const out = {} as Record<string, number[]>;
  for (const key of KEYS) {
    const max: number[] = [];
    const min: number[] = [];
    for (let i = 0; i < G[key].length; i += 1) {
      let hi = fG * G[key][i] + fW * W[key][i];
      let lo = hi;
      if (fQ) {
        for (const q of Q) {
          const v = fQ * q[key][i];
          if (v > 0) hi += v; else lo += v;
        }
      }
      if (fQc && Qc.length) {
        let up = 0;
        let down = 0;
        for (const q of Qc) {
          const v = fQc * q[key][i];
          up = Math.max(up, v);
          down = Math.min(down, v);
        }
        hi += up;
        lo += down;
      }
      max.push(hi);
      min.push(lo);
    }
    out[`${key}max`] = max;
    out[`${key}min`] = min;
  }
  return out as unknown as Envelope;
}

const mergeEnvelopes = (list: Envelope[]): Envelope => {
  const out = {} as Record<string, number[]>;
  for (const key of KEYS) {
    const hi = `${key}max` as keyof Envelope;
    const lo = `${key}min` as keyof Envelope;
    out[hi] = list[0][hi].map((_, i) => Math.max(...list.map((e) => e[hi][i])));
    out[lo] = list[0][lo].map((_, i) => Math.min(...list.map((e) => e[lo][i])));
  }
  return out as unknown as Envelope;
};

// ---------------------------------------------------------------------------
// Solve
// ---------------------------------------------------------------------------

export function solveTimberBeam(inp: BeamInput): Outcome {
  const { b, d, ncom } = inp;
  const bt = b * ncom;
  const warnings: string[] = [];

  // ---- effective geometry: support centres, but no further than d/2 from the face -------
  const nSpan = inp.spans.length;
  const lbAt = (i: number) => {
    const atEnd = (i === 0 && inp.cantL === 0) || (i === nSpan && inp.cantR === 0);
    return { lb: i === 0 || i === nSpan ? inp.lbEnd : inp.lbInt, atEnd };
  };
  const half = (i: number) => Math.min(lbAt(i).lb, d) / 2000; // m

  const segments: Segment[] = [];
  let x = 0;
  const addSegment = (name: string, clear: number, L: number, cantilever: boolean) => {
    segments.push({ name, x0: x, x1: x + L, L, clear, cantilever });
    x += L;
  };
  if (inp.cantL > 0) addSegment('Left cantilever', inp.cantL, inp.cantL + half(0), true);
  const supports: Support[] = [];
  inp.spans.forEach((clear, i) => {
    supports.push({ name: `S${i + 1}`, x, ...lbAt(i) });
    addSegment(`Span ${i + 1}`, clear, clear + half(i) + half(i + 1), false);
  });
  supports.push({ name: `S${nSpan + 1}`, x, ...lbAt(nSpan) });
  if (inp.cantR > 0) addSegment('Right cantilever', inp.cantR, inp.cantR + half(nSpan), true);
  const length = x;

  if (inp.points.some((p) => p.x > length + 1e-6)) return { error: `Point loads must lie within the beam (0 to ${fx(length, 3)} m).` };
  if (inp.notch === 'span' && inp.xn > length) return { error: `The notch position must lie within the beam (0 to ${fx(length, 3)} m).` };

  // ---- section -------------------------------------------------------------------------
  const A = bt * d;
  const Z = (bt * d * d) / 6;
  const I = (bt * d ** 3) / 12;
  const Edef = (inp.E + inp.Elb) / 2;
  const gSelf = inp.selfWt ? (inp.rho * GRAV * A) / 1e9 : 0;
  const gTotal = inp.g + gSelf;

  let k9 = 1;
  let g31 = 1;
  let g32 = 1;
  const longest = Math.max(...segments.map((s) => s.L));
  if (inp.kind === 'sawn' && ncom * inp.nmem > 1) {
    g31 = g3x(ncom);
    g32 = g3x(ncom * inp.nmem);
    const s = inp.nmem > 1 ? inp.spacing : 0;
    k9 = Math.max(1, g31 + (g32 - g31) * (1 - (2 * s) / (longest * 1000)));
  }
  const k11Auto = inp.kind === 'lvl' ? (d > 95 ? (95 / d) ** 0.154 : 1)
    : inp.kind === 'sawn' && d > 300 ? (300 / d) ** 0.167 : 1;
  const k11 = Number.isFinite(inp.k11) ? inp.k11 : k11Auto;
  const rhoB = materialConstant(inp.E, inp.fb, inp.r);

  // ---- notch locations -----------------------------------------------------------------
  const notchAt: { where: string; x: number; face: 'top' | 'bottom' }[] = [];
  if (inp.notch === 'end') {
    [supports[0], supports[supports.length - 1]].forEach((s, i) => {
      if (!s.atEnd) return;
      const inset = Math.max(0, inp.ln - s.lb / 2) / 1000;
      notchAt.push({ where: `End notch at ${s.name}`, x: i === 0 ? s.x + inset : s.x - inset, face: 'bottom' });
    });
    if (!notchAt.length) warnings.push('End notches need a beam that stops at a support; both ends are cantilevers, so no notch was checked.');
  } else if (inp.notch === 'span') {
    notchAt.push({ where: 'In-span notch', x: inp.xn, face: inp.face });
  }

  // ---- analysis ------------------------------------------------------------------------
  const qcPos: number[] = [];
  if (inp.qc > 0) {
    segments.forEach((s) => {
      for (let i = 0; i <= 8; i += 1) qcPos.push(s.x0 + (s.L * i) / 8);
      qcPos.push(Math.min(s.x1, s.x0 + d / 1000), Math.max(s.x0, s.x1 - d / 1000));
    });
  }
  const mesh = buildMesh(length, segments, supports, [...inp.points.map((p) => p.x), ...notchAt.map((n) => n.x), ...qcPos]);
  const nodeAt = (px: number) =>
    mesh.nodes.reduce((best, n, i) => (Math.abs(n - px) < Math.abs(mesh.nodes[best] - px) ? i : best), 0);
  const empty = (): Source => ({ w: new Float64Array(mesh.nodes.length - 1), p: new Float64Array(mesh.nodes.length) });

  const sG = empty();
  sG.w.fill(gTotal);
  const sW = empty();
  sW.w.fill(inp.w);
  const sQ = segments.map((_, si) => {
    const s = empty();
    mesh.elemSeg.forEach((es, e) => { if (es === si) s.w[e] = inp.q; });
    return s;
  });
  inp.points.forEach((p) => {
    const i = nodeAt(p.x);
    sG.p[i] += p.g;
    const si = Math.max(0, segments.findIndex((s) => p.x <= s.x1 + 1e-9));
    sQ[si].p[i] += p.q;
  });
  const sQc = [...new Set(qcPos.map(nodeAt))].map((i) => {
    const s = empty();
    s.p[i] = inp.qc;
    return s;
  });

  const EI = Edef * I * 1e-9; // kN.m2
  const solved = solveSources(mesh, EI, [sG, sW, ...sQ, ...sQc]);
  const rG = solved[0];
  const rW = solved[1];
  const rQ = solved.slice(2, 2 + sQ.length);
  const rQc = solved.slice(2 + sQ.length);

  const stations: Station[] = [];
  for (let e = 0; e < mesh.nodes.length - 1; e += 1) {
    const x1 = mesh.nodes[e];
    const x2 = mesh.nodes[e + 1];
    for (const px of [x1, (x1 + x2) / 2, x2]) stations.push({ x: px, seg: mesh.elemSeg[e] });
  }

  const hasQ = inp.q > 0 || inp.points.some((p) => p.q !== 0);
  const combo = (id: string, label: string, k1: number, duration: string, fG: number, fQ: number, fQc: number, fW: number): Combo =>
    ({ id, label, k1, duration, ...envelope(rG, rQ, rQc, rW, fG, fQ, fQc, fW) });

  const uls: Combo[] = [combo('U1', '1.35G', 0.57, 'permanent', 1.35, 0, 0, 0)];
  if (hasQ) uls.push(combo('U2', '1.2G + 1.5Q', inp.durQ.k1, inp.durQ.name, 1.2, 1.5, 0, 0));
  if (inp.qc > 0) uls.push(combo('U3', '1.2G + 1.5Qc', 0.94, 'short', 1.2, 0, 1.5, 0));
  if (inp.w > 0) uls.push(combo('U4', '1.2G + Wu + psi_c Q', 1, 'brief', 1.2, inp.psiC, 0, 1));
  if (inp.w < 0) uls.push(combo('U5', '0.9G + Wu (uplift)', 1, 'brief', 0.9, 0, 0, 1));

  const sls: Combo[] = [
    combo('S1', 'G + psi_s Q', 1, 'short', 1, inp.psiS, 0, 0),
    combo('S2', 'k2 (G + psi_l Q)', 1, 'long', inp.j2, inp.j2 * inp.psiL, 0, 0),
  ];
  if (inp.qc > 0) sls.push(combo('S3', 'G + Qc', 1, 'short', 1, 0, 1, 0));

  // ---- stability and bending capacity --------------------------------------------------
  const bS = inp.combinedBreadth ? bt : b;
  const stability: Stability[] = [];
  segments.forEach((s) => {
    const Lseg = s.L * 1000 * (s.cantilever ? 2 : 1);
    (['top', 'bottom'] as const).forEach((edge) => {
      const comp = edge === 'top' ? inp.top : inp.bot;
      const tens = edge === 'top' ? inp.bot : inp.top;
      const { S1, basis } = slenderness(bS, d, Lseg, comp, tens, rhoB);
      stability.push({ segment: s.name, edge, S1, basis, rhoS: rhoB * S1, k12: k12Factor(rhoB * S1) });
    });
  });

  const phiK = (k1: number) => inp.phi * k1 * inp.k4 * inp.k6;
  const Mn = (k1: number, seg: number, edge: 0 | 1) =>
    phiK(k1) * k9 * k11 * stability[2 * seg + edge].k12 * inp.fb * Z * 1e-6;
  const capacity = uls.map((c) => ({
    plus: stations.map((s) => Mn(c.k1, s.seg, 0)),
    minus: stations.map((s) => -Mn(c.k1, s.seg, 1)),
  }));
  const shearCap = uls.map((c) => phiK(c.k1) * inp.fs * (2 / 3) * A * 1e-3);

  interface Gov { util: number; demand: number; cap: number; combo: Combo; station: number; sign: number }
  const none: Gov = { util: -1, demand: 0, cap: 1, combo: uls[0], station: 0, sign: 1 };
  let bendPos = none;
  let bendNeg = none;
  let shear = none;
  uls.forEach((c, ci) => {
    stations.forEach((_, i) => {
      const up = c.Mmax[i] / capacity[ci].plus[i];
      if (up > bendPos.util) bendPos = { util: up, demand: Math.max(0, c.Mmax[i]), cap: capacity[ci].plus[i], combo: c, station: i, sign: 1 };
      const dn = c.Mmin[i] / capacity[ci].minus[i];
      if (dn > bendNeg.util) bendNeg = { util: dn, demand: Math.max(0, -c.Mmin[i]), cap: -capacity[ci].minus[i], combo: c, station: i, sign: -1 };
      const V = Math.max(Math.abs(c.Vmax[i]), Math.abs(c.Vmin[i]));
      const uv = V / shearCap[ci];
      if (uv > shear.util) shear = { util: uv, demand: V, cap: shearCap[ci], combo: c, station: i, sign: 1 };
    });
  });
  [bendPos, bendNeg].forEach((g) => { g.util = Math.max(0, g.util); });

  // ---- bearing -------------------------------------------------------------------------
  const bearing: BearingRow[] = supports.map((s, i) => {
    // k7 applies only to bearings at least 75 mm from the end of the member
    const overhang = i === 0 ? inp.cantL * 1000 : i === supports.length - 1 ? inp.cantR * 1000 : Infinity;
    const k7 = overhang >= 75 ? k7Factor(s.lb) : 1;
    let best = { util: -1, R: 0, capacity: 0, combo: '' };
    let uplift = 0;
    uls.forEach((c) => {
      const cap = phiK(c.k1) * k7 * inp.fp * bt * s.lb * 1e-3;
      const R = Math.max(0, c.Rmax[i]);
      if (R / cap > best.util) best = { util: R / cap, R, capacity: cap, combo: c.id };
      uplift = Math.max(uplift, -c.Rmin[i]);
    });
    if (uplift > 1e-6) warnings.push(`${s.name}: uplift of ${fx(uplift)} kN - provide a hold-down connection (not checked here).`);
    return { support: s.name, x: s.x, lb: s.lb, k7, ...best, uplift, status: status(best.util) };
  });

  // ---- notches -------------------------------------------------------------------------
  const dNet = d - inp.dn;
  const g40 = Number.isFinite(inp.g40) ? inp.g40 : 9 / d ** 0.33;
  const notches: NotchRow[] = notchAt.map((n) => {
    // all stations at the notch root (both sides of a node)
    const target = mesh.nodes[nodeAt(n.x)];
    const at = stations.map((s, i) => ({ s, i })).filter(({ s }) => Math.abs(s.x - target) < 1e-9);
    let row: NotchRow | null = null;
    let worst = -1;
    uls.forEach((c) => {
      at.forEach(({ s, i }) => {
        // sagging and hogging are checked separately: each puts a different face in tension
        for (const [M, edge] of [[Math.max(0, c.Mmax[i]), 0], [Math.min(0, c.Mmin[i]), 1]] as [number, 0 | 1][]) {
          const V = Math.max(Math.abs(c.Vmax[i]), Math.abs(c.Vmin[i]));
          // an end notch is a re-entrant corner at the support: always check fracture there
          const tension = inp.notch === 'end' || (n.face === 'bottom' ? M > 1e-9 : M < -1e-9);
          const strength = phiK(c.k1) * inp.fsj;
          const stress = (6 * Math.abs(M) * 1e6) / (bt * dNet ** 2) + (g40 * V * 1e3) / (bt * dNet);
          const utilFracture = tension ? stress / strength : null;
          const utilShear = (V * 1e3) / (phiK(c.k1) * inp.fs * (2 / 3) * bt * dNet);
          const Mcap = phiK(c.k1) * k9 * k11 * stability[2 * s.seg + edge].k12 * inp.fb * ((bt * dNet ** 2) / 6) * 1e-6;
          const utilBend = Math.abs(M) / Mcap;
          const u = Math.max(utilFracture ?? 0, utilShear, utilBend);
          if (u > worst) {
            worst = u;
            row = { where: n.where, x: n.x, face: n.face, combo: c.id, M, V, tension, stress, strength, utilFracture, utilShear, utilBend };
          }
        }
      });
    });
    return row as unknown as NotchRow;
  });
  if (inp.notch !== 'none') {
    if (inp.dn > 0.25 * d) warnings.push('Notch deeper than d/4: consider reinforcing the notch or changing the support detail.');
    warnings.push('Notch: confirm g40 and f\'sj against NZS AS 1720.1 before use. Deflection ignores the notch.');
  }

  // ---- deflection ----------------------------------------------------------------------
  const deflection: DeflRow[] = [];
  segments.forEach((s, si) => {
    sls.forEach((c) => {
      let delta = 0;
      let at = s.x0;
      stations.forEach((st, i) => {
        if (st.seg !== si) return;
        const v = Math.abs(c.Dmax[i]) >= Math.abs(c.Dmin[i]) ? c.Dmax[i] : c.Dmin[i];
        if (Math.abs(v) > Math.abs(delta)) { delta = v; at = st.x; }
      });
      const ratio = c.duration === 'long' ? inp.limL : inp.limS;
      const limit = ((s.cantilever ? 2 : 1) * s.L * 1000) / ratio;
      const util = Math.abs(delta) / limit;
      deflection.push({ segment: s.name, combo: c.id, delta, x: at, limit, util, status: status(util) });
    });
  });

  // ---- summary -------------------------------------------------------------------------
  const where = (i: number) => `x = ${fx(stations[i].x)} m, ${segments[stations[i].seg].name}`;
  const summary: SummaryRow[] = [];
  const add = (label: string, clause: string, demand: number, cap: number, unit: string, at: string) => {
    const util = demand / cap;
    summary.push({ no: summary.length + 1, label, clause, demand, capacity: cap, unit, util, status: status(util), where: at });
  };
  add('Bending, sagging (with stability)', 'Cl 3.2.1', bendPos.demand, bendPos.cap, 'kNm', `${bendPos.combo.id}, ${where(bendPos.station)}`);
  if (bendNeg.demand > 1e-6) {
    add('Bending, hogging (with stability)', 'Cl 3.2.1', bendNeg.demand, bendNeg.cap, 'kNm', `${bendNeg.combo.id}, ${where(bendNeg.station)}`);
  }
  add('Flexural shear', 'Cl 3.2.5', shear.demand, shear.cap, 'kN', `${shear.combo.id}, ${where(shear.station)}`);
  const worstB = bearing.reduce((a, c) => (c.util > a.util ? c : a));
  add('Bearing perpendicular to grain', 'Cl 3.2.6', worstB.R, worstB.capacity, 'kN', `${worstB.combo}, ${worstB.support}`);
  if (notches.length) {
    const frac = notches.filter((n) => n.utilFracture !== null);
    if (frac.length) {
      const w = frac.reduce((a, c) => ((c.utilFracture as number) > (a.utilFracture as number) ? c : a));
      add('Notch fracture', 'App. E', w.stress, w.strength, 'MPa', `${w.combo}, ${w.where}`);
    }
    const s = notches.reduce((a, c) => (c.utilShear > a.utilShear ? c : a));
    add('Shear on notched section', 'Cl 3.2.5', s.V, s.V / s.utilShear || 1, 'kN', `${s.combo}, ${s.where}`);
    const m = notches.reduce((a, c) => (c.utilBend > a.utilBend ? c : a));
    if (m.utilBend > 0) add('Bending on notched section', 'Cl 3.2.1', Math.abs(m.M), Math.abs(m.M) / m.utilBend, 'kNm', `${m.combo}, ${m.where}`);
  }
  for (const c of sls) {
    const w = deflection.filter((r) => r.combo === c.id).reduce((a, r) => (r.util > a.util ? r : a));
    add(`Deflection ${c.label}`, 'SLS', Math.abs(w.delta), w.limit, 'mm', `${w.segment}, x = ${fx(w.x)} m`);
  }
  const allOk = summary.every((s) => s.status === 'OK');

  if (inp.kind === 'sawn' && d / b > 7) warnings.push('d/b of a single member exceeds 7: check handling and restraint at supports.');
  if (stability.some((s) => s.rhoS > 20)) warnings.push('rho_b.S1 > 20: the beam is very slender; add lateral restraint.');
  if (inp.kind === 'lvl') warnings.push('LVL: use the manufacturer\'s current NZ properties, size factor and phi.');

  // ---- step tables ---------------------------------------------------------------------
  const row = (ref: string, label: string, symbol: string, eq: string, sub: string, value: number, unit: string, extra?: Partial<CalcRow>): CalcRow =>
    ({ ref, label, symbol, eq, sub, value, unit, ...extra });

  const stepSection: CalcRow[] = [
    row('1.1', 'Total breadth', 'b_t', 'n_com . b', `${ncom} x ${fx(b)}`, bt, 'mm'),
    row('1.2', 'Section area', 'A', 'b_t . d', `${fx(bt)} x ${fx(d)}`, A, 'mm2'),
    row('1.3', 'Section modulus', 'Z', 'b_t d^2 / 6', `${fx(bt)} x ${fx(d)}^2 / 6`, Z, 'mm3'),
    row('1.4', 'Second moment of area', 'I', 'b_t d^3 / 12', `${fx(bt)} x ${fx(d)}^3 / 12`, I, 'mm4'),
    row('1.5', 'Self-weight', 'G_sw', 'rho g A', inp.selfWt ? `${fx(inp.rho)} x 9.81 x ${fx(A, 0)}` : 'not added', gSelf, 'kN/m'),
    ...segments.map((s, i) => row(`1.${6 + i}`, `Effective ${s.cantilever ? 'length' : 'span'}, ${s.name}`, 'L_ef',
      s.cantilever ? 'L_clear + min(l_b, d)/2' : 'L_clear + min(l_b, d)/2 each end', `${fx(s.clear, 3)} m clear`, s.L, 'm')),
  ];

  const bendingRows = (g: Gov, edge: 0 | 1, ref: string): CalcRow[] => {
    const si = stations[g.station].seg;
    const st = stability[2 * si + edge];
    const side = edge === 0 ? 'sagging' : 'hogging';
    return [
      row(`${ref}.1`, `Slenderness, ${side} (${st.edge} edge in compression), ${st.segment}`, 'S1', st.basis,
        `d = ${fx(d)}, b = ${fx(bS)}`, st.S1, '-'),
      row(`${ref}.2`, 'Stability parameter', 'rho_b S1', 'rho_b . S1', `${fx(rhoB, 3)} x ${fx(st.S1)}`, st.rhoS, '-'),
      row(`${ref}.3`, 'Stability factor', 'k12', '1.0 (<=10); 1.5 - 0.05x (<=20); 200/x^2', `x = ${fx(st.rhoS)}`, st.k12, '-'),
      row(`${ref}.4`, `Design moment capacity (${g.combo.id}: ${g.combo.label})`, 'phi M', "phi k1 k4 k6 k9 k11 k12 f'b Z",
        `${inp.phi} x ${g.combo.k1} x ${inp.k4} x ${inp.k6} x ${fx(k9, 3)} x ${fx(k11, 3)} x ${fx(st.k12, 3)} x ${inp.fb} x ${fx(Z, 0)}`, g.cap, 'kNm'),
      row(`${ref}.5`, `${side[0].toUpperCase()}${side.slice(1)} moment check at ${where(g.station)}`, 'M*/phi M', 'M* <= phi M',
        `${fx(g.demand)} / ${fx(g.cap)}`, g.util, '', { status: status(g.util) }),
    ];
  };
  const stepBending: CalcRow[] = [
    row('2.1', 'Material constant', 'rho_b', "14.71 (E/f'b)^-0.480 r^-0.061", `E = ${inp.E}, f'b = ${inp.fb}, r = ${inp.r}`, rhoB, '-'),
    row('2.2', 'Load-sharing factor', 'k9', 'g31 + (g32 - g31)(1 - 2s/L) >= 1', inp.kind === 'sawn' ? `g31 = ${g31}, g32 = ${g32}` : 'glulam / LVL', k9, '-'),
    row('2.3', 'Size factor', 'k11', inp.kind === 'lvl' ? '(95/d)^0.154' : '(300/d)^0.167 if d > 300', Number.isFinite(inp.k11) ? 'user value' : `d = ${fx(d)}`, k11, '-'),
    ...bendingRows(bendPos, 0, '2A'),
    ...(bendNeg.demand > 1e-6 ? bendingRows(bendNeg, 1, '2B') : []),
  ];

  const stepShear: CalcRow[] = [
    row('3.1', 'Shear plane area', 'A_s', '2/3 b_t d', `2/3 x ${fx(bt)} x ${fx(d)}`, (2 / 3) * A, 'mm2'),
    row('3.2', `Design shear capacity (${shear.combo.id})`, 'phi V', "phi k1 k4 k6 f's A_s",
      `${inp.phi} x ${shear.combo.k1} x ${inp.k4} x ${inp.k6} x ${inp.fs} x ${fx((2 / 3) * A, 0)}`, shear.cap, 'kN'),
    row('3.3', `Shear check at ${where(shear.station)}`, 'V*/phi V', 'V* <= phi V', `${fx(shear.demand)} / ${fx(shear.cap)}`, shear.util, '', { status: status(shear.util) }),
  ];

  const stepBearing: CalcRow[] = bearing.map((r, i) => {
    const c = uls.find((u) => u.id === r.combo) as Combo;
    return row(`4.${i + 1}`, `Bearing at ${r.support}, l_b = ${fx(r.lb)} mm (${r.combo})`, 'R*/phi N_p',
      "R* <= phi k1 k4 k6 k7 f'p b_t l_b",
      `${fx(r.R)} / (${inp.phi} x ${c.k1} x ${inp.k4} x ${inp.k6} x ${fx(r.k7, 3)} x ${inp.fp} x ${fx(bt)} x ${fx(r.lb)} = ${fx(r.capacity)} kN)`,
      r.util, '', { status: r.status });
  });

  const stepNotch: CalcRow[] = notches.flatMap((n, i) => {
    const ref = `5.${i + 1}`;
    const out = [
      row(`${ref}a`, `${n.where}: net depth`, 'd_n', 'd - d_notch', `${fx(d)} - ${fx(inp.dn)}`, dNet, 'mm'),
      row(`${ref}b`, `${n.where}: notch coefficient`, 'g40', Number.isFinite(inp.g40) ? 'user value' : '9.0 / d^0.33', `d = ${fx(d)}`, g40, '-', { note: 'verify' }),
    ];
    if (n.utilFracture !== null) {
      out.push(row(`${ref}c`, `${n.where}: fracture at the notch root (${n.combo})`, 'ratio',
        "6M*/(b d_n^2) + g40 V*/(b d_n) <= phi k1 k4 k6 f'sj",
        `M* = ${fx(Math.abs(n.M))} kNm, V* = ${fx(n.V)} kN: ${fx(n.stress)} / ${fx(n.strength)} MPa`,
        n.utilFracture, '', { status: status(n.utilFracture) }));
    }
    out.push(
      row(`${ref}d`, `${n.where}: shear on net section`, 'ratio', "V* <= phi k1 k4 k6 f's (2/3) b d_n", `V* = ${fx(n.V)} kN`, n.utilShear, '', { status: status(n.utilShear) }),
      row(`${ref}e`, `${n.where}: bending on net section`, 'ratio', "M* <= phi k.. f'b b d_n^2/6", `M* = ${fx(Math.abs(n.M))} kNm`, n.utilBend, '', { status: status(n.utilBend) }),
    );
    return out;
  });

  const stepDefl: CalcRow[] = [
    row('6.0', 'Modulus used for deflection', 'E_def', '(E + E_lb) / 2', `(${inp.E} + ${inp.Elb}) / 2`, Edef, 'MPa'),
    ...deflection.map((r, i) => row(`6.${i + 1}`, `${r.segment}: ${sls.find((c) => c.id === r.combo)?.label}`, 'delta/limit',
      'delta <= L / n', `${fx(Math.abs(r.delta))} mm / ${fx(r.limit)} mm`, r.util, '', { status: r.status })),
  ];

  return {
    length, segments, supports, stations, uls, sls, ulsEnv: mergeEnvelopes(uls),
    gSelf, gTotal, bt, A, Z, I, Edef, k9, k11, rhoB, g40,
    stability, capacity, shearCap, bearing, deflection, notches,
    summary, allOk, overall: allOk ? 'PASS' : 'FAIL', warnings,
    stepSection, stepBending, stepShear, stepBearing, stepNotch, stepDefl,
  };
}
