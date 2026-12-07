// Reinforced concrete column: biaxial N-M capacity to NZS 3101:Part 1:2006.
//
// The section geometry, the plane-sections / equivalent-rectangular-stress-block method, the
// two uniaxial N-M curves and the 3D biaxial surface follow the abulabadabula/column tool
// (GB 50010 there; NZS 3101 material parameters and strength reduction here). On top of that
// this version adds the design action check (N*, Mx*, My*) and a sheet-style step list, so the
// tool reads like the other toolbox calculators.
//
// Units inside the solver: N, mm, MPa; origin at the section centroid, x along b, y along h.
// Outputs for display are kN and kN·m. Mx is the moment about the x-axis (resisted over the
// depth h), My the moment about the y-axis (resisted over the width b).

export interface ColumnInput {
  // materials
  fc: number; fy: number; fyt: number; Es: number; ecu: number;
  // section and reinforcement
  b: number; h: number; c: number;
  dCorner: number; nSideX: number; dSideX: number; nSideY: number; dSideY: number;
  dv: number; s: number; legsX: number; legsY: number;
  // design parameters
  phi: number; nmaxFactor: number; rhoMin: number; rhoMax: number; minClear: number;
  // design actions (moments as magnitudes)
  Nstar: number; Mxstar: number; Mystar: number;
}

export type Check = 'OK' | 'NOT OK' | 'N/A';
export type ClauseStatus = '✓' | '?' | '';

export interface CalcRow {
  ref: string; label: string; expr: string; sub: string;
  value: number | string; unit: string;
  limit?: number | string; check?: Check;
  clause: string; st: ClauseStatus;
}
export interface GroupRow { group: string }
export type SheetRow = CalcRow | GroupRow;
export const isGroup = (r: SheetRow): r is GroupRow => 'group' in r;
export interface Section { id: string; title: string; rows: SheetRow[] }

export interface SummaryRow {
  no: number; label: string; expr: string; value: number | string | null; unit: string;
  check: Check; clause: string; st: ClauseStatus;
}

export type BarType = 'corner' | 'sideX' | 'sideY';
export interface Bar { x: number; y: number; d: number; A: number; type: BarType }

export interface NMPoint { N: number; M: number }
export interface CurvePoint extends NMPoint { xn: number }

export interface ControlPoint {
  name: string; short: string; desc: string;
  /** Nominal values (kN, kN·m). */
  N: number; Mx: number; My: number;
}

export interface Surface { X: number[][]; Y: number[][]; Z: number[][] }

export interface ColumnResult {
  sections: Section[];
  summary: SummaryRow[];
  overall: 'ALL OK' | 'NOT OK';
  allOk: boolean;
  bars: Bar[];
  /** Positions (mm from the centroid) of the extra stirrup legs, vertical then horizontal. */
  legXs: number[];
  legYs: number[];
  /** Uniaxial curves (kN, kN·m): nominal and design (φ applied, axial cap applied). */
  nominalX: NMPoint[]; nominalY: NMPoint[];
  designX: NMPoint[]; designY: NMPoint[];
  /** Biaxial surface in the first quadrant, nominal and design. */
  surfaceNominal: Surface;
  surfaceDesign: Surface;
  controlPoints: ControlPoint[];
  /** The design action as plotted: |Mx*|, |My*|, N* (kN, kN·m). */
  design: { N: number; Mx: number; My: number; ratio: number; ok: boolean };
  /** Key scalars, for the text export and the tests. */
  v: Record<string, number>;
}

export interface ColumnError { error: string }
export const isColumnError = (r: ColumnResult | ColumnError): r is ColumnError => 'error' in r;

const rd = (v: number) => {
  const x = Math.round(v * 1000) / 1000;
  return String(Object.is(x, -0) ? 0 : x);
};
const rd1 = (v: number) => {
  const x = Math.round(v * 10) / 10;
  return String(Object.is(x, -0) ? 0 : x);
};

// ---------------------------------------------------------------------------
// Section geometry
// ---------------------------------------------------------------------------

export const barArea = (d: number) => (Math.PI * d * d) / 4;

/**
 * Longitudinal bars: four corner bars, nSideX intermediate bars on each of the top and bottom
 * faces (spread along b between the corner bars), nSideY on each of the left and right faces.
 * Bar centres sit at cover + stirrup + half bar diameter from the concrete face.
 */
export function buildBars(
  b: number, h: number, c: number, dv: number,
  dCorner: number, nSideX: number, dSideX: number, nSideY: number, dSideY: number,
): Bar[] {
  const offCorner = c + dv + dCorner / 2;
  const offX = c + dv + dSideX / 2;
  const offY = c + dv + dSideY / 2;
  const cx = Math.max(b / 2 - offCorner, 0);
  const cy = Math.max(h / 2 - offCorner, 0);
  const mk = (x: number, y: number, d: number, type: BarType): Bar => ({ x, y, d, A: barArea(d), type });

  const bars: Bar[] = [
    mk(-cx, -cy, dCorner, 'corner'), mk(cx, -cy, dCorner, 'corner'),
    mk(cx, cy, dCorner, 'corner'), mk(-cx, cy, dCorner, 'corner'),
  ];
  if (nSideX > 0) {
    const yy = Math.max(h / 2 - offX, 0);
    for (let i = 1; i <= nSideX; i++) {
      const tx = -cx + (2 * cx * i) / (nSideX + 1);
      bars.push(mk(tx, -yy, dSideX, 'sideX'), mk(tx, yy, dSideX, 'sideX'));
    }
  }
  if (nSideY > 0) {
    const xx = Math.max(b / 2 - offY, 0);
    for (let i = 1; i <= nSideY; i++) {
      const ty = -cy + (2 * cy * i) / (nSideY + 1);
      bars.push(mk(-xx, ty, dSideY, 'sideY'), mk(xx, ty, dSideY, 'sideY'));
    }
  }
  return bars;
}

/** Minimum clear distance between neighbouring bars on the top face (axis x) or right face (axis y). */
export function minFaceClear(bars: Bar[], axis: 'x' | 'y'): number {
  const onFace = bars.filter((br) =>
    axis === 'x'
      ? br.type === 'corner' ? br.y > 0 : br.type === 'sideX' && br.y > 0
      : br.type === 'corner' ? br.x > 0 : br.type === 'sideY' && br.x > 0);
  const sorted = [...onFace].sort((p, q) => (axis === 'x' ? p.x - q.x : p.y - q.y));
  let min = Infinity;
  for (let k = 0; k < sorted.length - 1; k++) {
    const p = sorted[k];
    const q = sorted[k + 1];
    const cc = axis === 'x' ? q.x - p.x : q.y - p.y;
    min = Math.min(min, cc - (p.d + q.d) / 2);
  }
  return min;
}

// ---------------------------------------------------------------------------
// Stress block and N-M curves
// ---------------------------------------------------------------------------

/** Equivalent rectangular stress block factors: stress α1·f'c over depth a = β1·c. */
export function stressBlock(fc: number): { alpha1: number; beta1: number } {
  const alpha1 = fc <= 55 ? 0.85 : Math.max(0.75, 0.85 - 0.004 * (fc - 55));
  const beta1 = fc <= 30 ? 0.85 : Math.max(0.65, 0.85 - 0.008 * (fc - 30));
  return { alpha1, beta1 };
}

export interface SectionData {
  b: number; h: number; bars: Bar[];
  fc: number; alpha1: number; beta1: number; ecu: number; fy: number; Es: number;
}

export interface Uniaxial {
  /** Ascending in neutral axis depth, so ascending in N. N in N, M in N·mm. */
  points: CurvePoint[];
  N0: number; Nt: number; AsTotal: number;
  balanced: CurvePoint; maxMoment: CurvePoint; pureBending: NMPoint;
  dMax: number; xnBal: number;
}

/**
 * Uniaxial N-M curve by the plane-sections method. axis 'x' bends about the x-axis (depth h
 * resists, compression on the +y face); axis 'y' bends about the y-axis (width b resists).
 * With deductDisplaced, the concrete displaced by compression bars inside the stress block is
 * taken off (consistent with N0 = α1·f'c(Ag − Ast) + fy·Ast); the reference tool does not.
 */
export function computeUniaxial(sec: SectionData, axis: 'x' | 'y', deductDisplaced = true): Uniaxial {
  const { b, h, bars, fc, alpha1, beta1, ecu, fy, Es } = sec;
  const width = axis === 'x' ? b : h;
  const half = axis === 'x' ? h / 2 : b / 2;
  const coord = (bar: Bar) => (axis === 'x' ? bar.y : bar.x);

  const evalAt = (xn: number): NMPoint => {
    const a = Math.min(beta1 * xn, 2 * half);
    const Cc = alpha1 * fc * width * a;
    let N = Cc;
    let M = Cc * (half - a / 2);
    for (const bar of bars) {
      const d = half - coord(bar);
      const eps = (ecu * (xn - d)) / xn;
      const sig = Math.max(-fy, Math.min(fy, Es * eps));
      N += sig * bar.A;
      M += sig * bar.A * coord(bar);
      if (deductDisplaced && d <= a) {
        N -= alpha1 * fc * bar.A;
        M -= alpha1 * fc * bar.A * coord(bar);
      }
    }
    return { N, M };
  };

  const minC = Math.min(...bars.map(coord));
  const dMax = half - minC;
  const xnBal = (ecu / (ecu + fy / Es)) * dMax;

  const xs: number[] = [];
  const nPts = 100;
  const x0 = 0.04 * dMax;
  const x1 = 3.0 * dMax;
  for (let i = 0; i < nPts; i++) xs.push(x0 * Math.pow(x1 / x0, i / (nPts - 1)));
  xs.push(xnBal * 0.99, xnBal, xnBal * 1.01);
  xs.sort((p, q) => p - q);
  const points: CurvePoint[] = xs.map((xn) => ({ xn, ...evalAt(xn) }));

  const AsTotal = bars.reduce((sum, br) => sum + br.A, 0);
  const N0 = deductDisplaced
    ? alpha1 * fc * (b * h - AsTotal) + fy * AsTotal
    : alpha1 * fc * b * h + fy * AsTotal;
  const balanced: CurvePoint = { xn: xnBal, ...evalAt(xnBal) };

  let pureBending: NMPoint = { N: 0, M: 0 };
  for (let i = 0; i < points.length - 1; i++) {
    const p = points[i];
    const q = points[i + 1];
    if (p.N <= 0 && q.N >= 0 && p.N !== q.N) {
      const t = (0 - p.N) / (q.N - p.N);
      pureBending = { N: 0, M: p.M + t * (q.M - p.M) };
      break;
    }
  }
  const maxMoment = points.reduce((m, p) => (p.M > m.M ? p : m), points[0]);

  return { points, N0, Nt: -fy * AsTotal, AsTotal, balanced, maxMoment, pureBending, dMax, xnBal };
}

/** Largest moment on a curve at axial force Nt (envelope when the curve crosses Nt more than once). */
export function momentAtN(points: NMPoint[], Nt: number): number {
  let best = 0;
  for (let i = 0; i < points.length - 1; i++) {
    const a = points[i];
    const p2 = points[i + 1];
    if ((a.N - Nt) * (p2.N - Nt) <= 0 && a.N !== p2.N) {
      const t = (Nt - a.N) / (p2.N - a.N);
      const M = a.M + t * (p2.M - a.M);
      if (M > best) best = M;
    }
  }
  return best;
}

/**
 * Design curve: nominal curve scaled by φ and cut off at the axial cap (N ≤ Ncap), with the
 * point on the cap interpolated. Input and output ascend in N.
 */
export function designCurve(points: NMPoint[], phi: number, Ncap: number): NMPoint[] {
  const out: NMPoint[] = [];
  const scaled = points.map((p) => ({ N: p.N * phi, M: p.M * phi })).sort((p, q) => p.N - q.N);
  for (let i = 0; i < scaled.length; i++) {
    const p = scaled[i];
    if (p.N <= Ncap) {
      out.push(p);
      continue;
    }
    const prev = scaled[i - 1];
    if (prev && prev.N < Ncap) {
      const t = (Ncap - prev.N) / (p.N - prev.N);
      out.push({ N: Ncap, M: prev.M + t * (p.M - prev.M) });
    }
    break;
  }
  return out;
}

/**
 * Biaxial surface (first quadrant): at each axial level the contour is the straight line
 * Mx/Mux + My/Muy = 1, a conservative approximation of the true surface.
 */
export function buildBiaxialSurface(
  ptsX: NMPoint[], ptsY: NMPoint[], Nlo: number, Nhi: number, nLevel = 36, nArc = 25,
): Surface {
  const X: number[][] = [];
  const Y: number[][] = [];
  const Z: number[][] = [];
  for (let k = 0; k < nLevel; k++) {
    const N = Nlo + ((Nhi - Nlo) * k) / (nLevel - 1);
    const Mx = momentAtN(ptsX, N);
    const My = momentAtN(ptsY, N);
    const rowX: number[] = [];
    const rowY: number[] = [];
    const rowZ: number[] = [];
    for (let j = 0; j < nArc; j++) {
      const t = j / (nArc - 1);
      rowX.push(Mx * (1 - t));
      rowY.push(My * t);
      rowZ.push(N);
    }
    X.push(rowX); Y.push(rowY); Z.push(rowZ);
  }
  return { X, Y, Z };
}

// ---------------------------------------------------------------------------
// Validation
// ---------------------------------------------------------------------------

export function validateColumn(i: ColumnInput): string | null {
  const positive: [keyof ColumnInput, string][] = [
    ['fc', "f'c"], ['fy', 'fy'], ['fyt', 'fyt'], ['Es', 'Es'], ['ecu', 'εcu'],
    ['b', 'width b'], ['h', 'depth h'], ['dCorner', 'corner bar diameter'], ['dv', 'stirrup diameter dv'],
    ['s', 'stirrup spacing s'], ['phi', 'strength reduction factor φ'], ['nmaxFactor', 'axial cap factor'],
  ];
  for (const [key, name] of positive) {
    if (!((i[key] as number) > 0)) return `Enter a value greater than zero for ${name}.`;
  }
  if (i.phi > 1) return 'The strength reduction factor φ cannot exceed 1.';
  if (i.nmaxFactor > 1) return 'The axial cap factor cannot exceed 1.';
  if (!(i.c >= 0)) return 'Cover cannot be negative.';
  for (const [key, name] of [['nSideX', 'intermediate bars on the top/bottom faces'], ['nSideY', 'intermediate bars on the left/right faces']] as [keyof ColumnInput, string][]) {
    const n = i[key] as number;
    if (!Number.isInteger(n) || n < 0 || n > 10) return `Number of ${name} must be a whole number from 0 to 10.`;
  }
  if (i.nSideX > 0 && !(i.dSideX > 0)) return 'Enter the diameter of the intermediate bars on the top/bottom faces.';
  if (i.nSideY > 0 && !(i.dSideY > 0)) return 'Enter the diameter of the intermediate bars on the left/right faces.';
  for (const [key, name] of [['legsX', 'vertical stirrup legs'], ['legsY', 'horizontal stirrup legs']] as [keyof ColumnInput, string][]) {
    const n = i[key] as number;
    if (!Number.isInteger(n) || n < 2) return `Stirrups need at least 2 ${name} (whole number).`;
  }
  const edge = i.c + i.dv;
  if (!(i.b > 2 * edge + i.dCorner) || !(i.h > 2 * edge + i.dCorner)) {
    return 'The section is too small for the cover, stirrup and corner bars.';
  }
  if (!(i.rhoMin >= 0) || !(i.rhoMax > 0) || !(i.minClear >= 0)) return 'Steel ratio limits and minimum bar spacing cannot be negative.';
  return null;
}

// ---------------------------------------------------------------------------
// Solver
// ---------------------------------------------------------------------------

const K_N = 1e-3;
const K_M = 1e-6;

export function solveColumn(i: ColumnInput): ColumnResult | ColumnError {
  const bad = validateColumn(i);
  if (bad) return { error: bad };

  const { fc, fy, Es, ecu, b, h, c, dv, phi } = i;
  const { alpha1, beta1 } = stressBlock(fc);
  const bars = buildBars(b, h, c, dv, i.dCorner, i.nSideX, i.dSideX, i.nSideY, i.dSideY);
  const sec: SectionData = { b, h, bars, fc, alpha1, beta1, ecu, fy, Es };
  const ux = computeUniaxial(sec, 'x');
  const uy = computeUniaxial(sec, 'y');

  const Ag = b * h;
  const Ast = ux.AsTotal;
  const rho = (Ast / Ag) * 100;
  const N0 = ux.N0;
  const NnMax = i.nmaxFactor * N0;
  const NcapDesign = phi * NnMax;
  const Nt = ux.Nt;

  const tension: NMPoint = { N: Nt, M: 0 };
  const top: NMPoint = { N: N0, M: 0 };
  const nominalX = [tension, ...ux.points, top].map((p) => ({ N: p.N * K_N, M: p.M * K_M }));
  const nominalY = [tension, ...uy.points, top].map((p) => ({ N: p.N * K_N, M: p.M * K_M }));
  const capKN = NcapDesign * K_N;
  const designX = designCurve(nominalX, phi, capKN);
  const designY = designCurve(nominalY, phi, capKN);

  const surfaceNominal = buildBiaxialSurface(nominalX, nominalY, 0, N0 * K_N);
  const surfaceDesign = buildBiaxialSurface(designX, designY, 0, capKN);

  // ---- design action check ----
  const Nstar = i.Nstar;
  const MxStar = Math.abs(i.Mxstar);
  const MyStar = Math.abs(i.Mystar);
  const phiMux = momentAtN(designX, Nstar);
  const phiMuy = momentAtN(designY, Nstar);
  const term = (M: number, Mu: number) => (Mu > 1e-9 ? M / Mu : M > 1e-9 ? Infinity : 0);
  const rx = term(MxStar, phiMux);
  const ry = term(MyStar, phiMuy);
  const ratio = rx + ry;
  const inRange = Nstar <= capKN + 1e-9 && Nstar >= Nt * K_N * phi - 1e-9;
  const ok = inRange && ratio <= 1 + 1e-9;

  const controlPoints: ControlPoint[] = [
    { name: 'Axial compression', short: 'N0', N: N0 * K_N, Mx: 0, My: 0, desc: "N0 = α1·f'c(Ag − Ast) + fy·Ast (no reduction, no eccentricity)" },
    { name: 'Balanced failure, about x', short: 'Bal(x)', N: ux.balanced.N * K_N, Mx: ux.balanced.M * K_M, My: 0, desc: 'Extreme tension steel yields as the concrete reaches εcu' },
    { name: 'Balanced failure, about y', short: 'Bal(y)', N: uy.balanced.N * K_N, Mx: 0, My: uy.balanced.M * K_M, desc: 'As above, bending about the y-axis' },
    { name: 'Peak moment, about x', short: 'Mmax(x)', N: ux.maxMoment.N * K_N, Mx: ux.maxMoment.M * K_M, My: 0, desc: 'Largest moment capacity on the Mx curve' },
    { name: 'Peak moment, about y', short: 'Mmax(y)', N: uy.maxMoment.N * K_N, Mx: 0, My: uy.maxMoment.M * K_M, desc: 'Largest moment capacity on the My curve' },
    { name: 'Pure bending, about x', short: 'M0(x)', N: 0, Mx: ux.pureBending.M * K_M, My: 0, desc: 'Moment capacity at N = 0' },
    { name: 'Pure bending, about y', short: 'M0(y)', N: 0, Mx: 0, My: uy.pureBending.M * K_M, desc: 'Moment capacity at N = 0' },
    { name: 'Axial tension', short: 'Nt', N: Nt * K_N, Mx: 0, My: 0, desc: 'Nt = −fy·Ast' },
  ];

  // ---- clear spacing and legs ----
  const clearX = minFaceClear(bars, 'x');
  const clearY = minFaceClear(bars, 'y');
  const minClearFound = Math.min(clearX, clearY);
  const extraV = Math.max(0, i.legsX - 2);
  const extraH = Math.max(0, i.legsY - 2);
  const legXs = Array.from({ length: extraV }, (_, k) => -b / 2 + c + dv / 2 + ((b - 2 * c - dv) * (k + 1)) / (extraV + 1));
  const legYs = Array.from({ length: extraH }, (_, k) => -h / 2 + c + dv / 2 + ((h - 2 * c - dv) * (k + 1)) / (extraH + 1));

  // ---- sheet rows ----
  const sections: Section[] = [];
  const sec_ = (id: string, title: string): Section => {
    const s: Section = { id, title, rows: [] };
    sections.push(s);
    return s;
  };
  const add = <T extends number | string>(
    s: Section, ref: string, label: string, expr: string, sub: string, value: T, unit: string,
    clause: string, st: ClauseStatus = '',
  ): T => {
    s.rows.push({ ref, label, expr, sub, value, unit, clause, st });
    return value;
  };
  const chk = (
    s: Section, ref: string, label: string, expr: string, sub: string, value: number, unit: string,
    limit: number, status: Check, clause: string, st: ClauseStatus = '',
  ): Check => {
    s.rows.push({ ref, label, expr, sub, value, unit, limit, check: status, clause, st });
    return status;
  };

  const s4 = sec_('4', '4  Material and stress block parameters');
  add(s4, '4.1', 'Stress block factor', 'α1 = 0.85 (f\'c ≤ 55 MPa); 0.85 − 0.004(f\'c − 55) ≥ 0.75 above', `f'c = ${rd(fc)} MPa`, alpha1, '-', 'NZS 3101 7.4.2 (equivalent rectangular stress block)', '?');
  add(s4, '4.2', 'Stress block depth factor', 'β1 = 0.85 (f\'c ≤ 30 MPa); 0.85 − 0.008(f\'c − 30) ≥ 0.65 above', `f'c = ${rd(fc)} MPa`, beta1, '-', 'NZS 3101 7.4.2', '?');
  add(s4, '4.3', 'Ultimate concrete strain', 'εcu (input)', `εcu = ${rd(ecu)}`, ecu, '-', 'NZS 3101 7.4.2.1', '?');
  add(s4, '4.4', 'Yield strain of longitudinal steel', 'εy = fy / Es', `${rd(fy)} / ${rd(Es)}`, fy / Es, '-', 'NZS 3101 5.3.3', '?');

  const s5 = sec_('5', '5  Section and reinforcement');
  add(s5, '5.1', 'Gross area', 'Ag = b·h', `${rd(b)} × ${rd(h)}`, Ag, 'mm²', 'Geometry', '');
  add(s5, '5.2', 'Number of longitudinal bars', '4 + 2·nx + 2·ny', `4 + 2×${i.nSideX} + 2×${i.nSideY}`, bars.length, 'no.', 'Detailing', '');
  add(s5, '5.3', 'Area of longitudinal steel', 'Ast = Σ π·d²/4', `4×${rd(barArea(i.dCorner))} + 2×${i.nSideX}×${rd(barArea(i.dSideX))} + 2×${i.nSideY}×${rd(barArea(i.dSideY))}`, Ast, 'mm²', 'Geometry', '');
  const rhoStatus: Check = rho >= i.rhoMin && rho <= i.rhoMax ? 'OK' : 'NOT OK';
  chk(s5, '5.4', 'Longitudinal steel ratio', 'ρ = Ast / Ag × 100 (limits are inputs 1.21, 1.22)', `${rd(Ast)} / ${rd(Ag)} × 100  (${rd(i.rhoMin)}% to ${rd(i.rhoMax)}%)`, rho, '%', i.rhoMax, rhoStatus, 'NZS 3101 Ch. 10 longitudinal steel limits - confirm', '?');
  chk(s5, '5.5', 'Clear bar spacing, top / bottom faces', 'min of (c/c − (d1 + d2)/2) between neighbours', `corner ø${rd(i.dCorner)}, intermediate ø${rd(i.dSideX)} × ${i.nSideX}`, clearX, 'mm', i.minClear, clearX >= i.minClear ? 'OK' : 'NOT OK', 'NZS 3101 8.3 (bar spacing) - confirm against aggregate size', '?');
  chk(s5, '5.6', 'Clear bar spacing, left / right faces', 'min of (c/c − (d1 + d2)/2) between neighbours', `corner ø${rd(i.dCorner)}, intermediate ø${rd(i.dSideY)} × ${i.nSideY}`, clearY, 'mm', i.minClear, clearY >= i.minClear ? 'OK' : 'NOT OK', 'NZS 3101 8.3 (bar spacing) - confirm against aggregate size', '?');

  const s6 = sec_('6', '6  Axial capacity');
  add(s6, '6.1', 'Nominal axial capacity', "N0 = α1·f'c(Ag − Ast) + fy·Ast", `${rd(alpha1)}×${rd(fc)}×(${rd(Ag)} − ${rd(Ast)}) + ${rd(fy)}×${rd(Ast)}`, N0 * K_N, 'kN', 'NZS 3101 10.3.4 (axial load limit)', '?');
  add(s6, '6.2', 'Maximum nominal axial force', 'Nn,max = k·N0 (k is input 1.20)', `${rd(i.nmaxFactor)} × ${rd1(N0 * K_N)}`, NnMax * K_N, 'kN', 'NZS 3101 10.3.4; plastic regions of ductile columns have a lower limit', '?');
  add(s6, '6.3', 'Design axial cap', 'φNn,max', `${rd(phi)} × ${rd1(NnMax * K_N)}`, NcapDesign * K_N, 'kN', 'NZS 3101 2.3.2 (strength reduction factors)', '?');
  add(s6, '6.4', 'Axial tension capacity', 'Nt = −fy·Ast', `−${rd(fy)} × ${rd(Ast)}`, Nt * K_N, 'kN', 'NZS 3101 7.4.2', '?');
  add(s6, '6.5', 'Design axial tension capacity', 'φNt', `${rd(phi)} × ${rd1(Nt * K_N)}`, phi * Nt * K_N, 'kN', 'NZS 3101 2.3.2', '?');

  const axisRows = (s: Section, tag: string, name: string, u: Uniaxial, depthLabel: string, ref: string) => {
    add(s, `${ref}.1`, `${name}: depth to extreme tension steel`, `dmax = ${depthLabel}/2 − min(coord)`, `${rd(u.dMax)}`, u.dMax, 'mm', 'Geometry', '');
    add(s, `${ref}.2`, `${name}: balanced neutral axis depth`, 'xb = εcu/(εcu + εy)·dmax', `${rd(ecu)}/(${rd(ecu)} + ${rd(fy / Es)}) × ${rd(u.dMax)}`, u.xnBal, 'mm', 'NZS 3101 7.4.2', '?');
    add(s, `${ref}.3`, `${name}: balanced axial force Nb`, 'plane sections at xb', `${tag}`, u.balanced.N * K_N, 'kN', 'NZS 3101 7.4.2', '?');
    add(s, `${ref}.4`, `${name}: balanced moment Mb`, 'plane sections at xb', `${tag}`, u.balanced.M * K_M, 'kN·m', 'NZS 3101 7.4.2', '?');
    add(s, `${ref}.5`, `${name}: pure bending capacity M0 (N = 0)`, 'interpolated on the curve', `${tag}`, u.pureBending.M * K_M, 'kN·m', 'NZS 3101 7.4.2', '?');
    add(s, `${ref}.6`, `${name}: peak moment`, 'maximum on the curve', `at N = ${rd1(u.maxMoment.N * K_N)} kN`, u.maxMoment.M * K_M, 'kN·m', 'NZS 3101 7.4.2', '?');
  };
  const s7 = sec_('7', '7  Uniaxial capacities (nominal)');
  axisRows(s7, 'Mx curve', 'About x (depth h)', ux, 'h', '7.1');
  axisRows(s7, 'My curve', 'About y (width b)', uy, 'b', '7.2');

  const s8 = sec_('8', '8  Design actions (biaxial check)');
  add(s8, '8.1', 'Design axial force', 'N* (input)', `N* = ${rd(Nstar)} kN`, Nstar, 'kN', 'Actions', '');
  add(s8, '8.2', 'Design moments', 'Mx*, My* (input, magnitudes)', `${rd(MxStar)}, ${rd(MyStar)}`, `${rd(MxStar)} / ${rd(MyStar)}`, 'kN·m', 'Actions', '');
  add(s8, '8.3', 'Design moment capacity about x at N*', 'φMux from the φ-scaled curve', `N* = ${rd(Nstar)} kN`, phiMux, 'kN·m', 'NZS 3101 2.3.2; 7.4.2', '?');
  add(s8, '8.4', 'Design moment capacity about y at N*', 'φMuy from the φ-scaled curve', `N* = ${rd(Nstar)} kN`, phiMuy, 'kN·m', 'NZS 3101 2.3.2; 7.4.2', '?');
  add(s8, '8.5', 'Moment ratio about x', 'Mx* / φMux', `${rd(MxStar)} / ${rd(phiMux)}`, Number.isFinite(rx) ? rx : 'unbounded', '-', 'Straight-line contour', '?');
  add(s8, '8.6', 'Moment ratio about y', 'My* / φMuy', `${rd(MyStar)} / ${rd(phiMuy)}`, Number.isFinite(ry) ? ry : 'unbounded', '-', 'Straight-line contour', '?');
  chk(s8, '8.7', 'Biaxial interaction', 'Mx*/φMux + My*/φMuy ≤ 1', `${rd(rx)} + ${rd(ry)}`, Number.isFinite(ratio) ? ratio : 1e9, '-', 1, ok ? 'OK' : 'NOT OK', 'Straight-line contour of the surface (conservative)', '?');

  // ---- summary ----
  const axialOk = Nstar <= capKN + 1e-9;
  const tensionApplies = Nstar < 0;
  const tensionOk = Nstar >= Nt * K_N * phi - 1e-9;
  const summary: SummaryRow[] = [
    { no: 1, label: 'Longitudinal steel ratio', expr: `${rd(i.rhoMin)}% ≤ ρ ≤ ${rd(i.rhoMax)}%`, value: rho, unit: '%', check: rhoStatus, clause: 'NZS 3101 Ch. 10 limits - confirm', st: '?' },
    { no: 2, label: 'Clear bar spacing', expr: `≥ ${rd(i.minClear)} mm`, value: minClearFound, unit: 'mm', check: minClearFound >= i.minClear ? 'OK' : 'NOT OK', clause: 'NZS 3101 8.3 - confirm', st: '?' },
    { no: 3, label: 'Axial compression', expr: `N* ≤ φNn,max = ${rd1(capKN)} kN`, value: Nstar, unit: 'kN', check: tensionApplies ? 'N/A' : axialOk ? 'OK' : 'NOT OK', clause: 'NZS 3101 10.3.4', st: '?' },
    { no: 4, label: 'Axial tension', expr: `N* ≥ φNt = ${rd1(phi * Nt * K_N)} kN`, value: Nstar, unit: 'kN', check: tensionApplies ? (tensionOk ? 'OK' : 'NOT OK') : 'N/A', clause: 'NZS 3101 7.4.2', st: '?' },
    { no: 5, label: 'Biaxial moment interaction', expr: 'Mx*/φMux + My*/φMuy ≤ 1', value: Number.isFinite(ratio) ? ratio : null, unit: '-', check: ok ? 'OK' : 'NOT OK', clause: 'Straight-line contour', st: '?' },
  ];
  const allOk = summary.every((x) => x.check !== 'NOT OK');

  return {
    sections, summary, overall: allOk ? 'ALL OK' : 'NOT OK', allOk,
    bars, legXs, legYs,
    nominalX, nominalY, designX, designY, surfaceNominal, surfaceDesign, controlPoints,
    design: { N: Nstar, Mx: MxStar, My: MyStar, ratio: Number.isFinite(ratio) ? ratio : Infinity, ok },
    v: {
      alpha1, beta1, Ag, Ast, rho, N0: N0 * K_N, NnMax: NnMax * K_N, phiNnMax: capKN, Nt: Nt * K_N,
      NbX: ux.balanced.N * K_N, MbX: ux.balanced.M * K_M, NbY: uy.balanced.N * K_N, MbY: uy.balanced.M * K_M,
      M0X: ux.pureBending.M * K_M, M0Y: uy.pureBending.M * K_M,
      phiMux, phiMuy, ratio, clearX, clearY,
    },
  };
}
