// Cantilever concrete-encased timber pole retaining wall, designed by retained height.
//
// A port of Timber_Pole_RTW_Design_By_Height_v2.xlsx (sheet "RTW"): SESOC Design Guide v1.2
// "Timber Pole Retaining Walls" (July 2025), timber to NZS 1720.1:2022, actions via NZBC B1/VM1
// (AS/NZS 1170.0, 1170.5), good ground (B1/VM4).
//
// The workbook's calculation engine is reproduced step for step: the same pressure blocks 1-6, the
// same bisection brackets and iteration counts (22 for the rotation depth Zo, 20 for the depth of
// zero shear Zbm), the same two-pass pole / hole sizing and the same rail search, so the results
// agree with the sheet to floating point precision. Cell references in comments (E54, A117 ...)
// are the workbook's.
//
// Units: kN, m, kPa unless a name or comment says mm / MPa / kNm.

export type SoilType = 'Cohesive' | 'Cohesionless';
export type YesNo = 'Yes' | 'No';
export type SectionType = 'Round pole' | 'Square post';
export type SpanCondition = 'Simply supported' | 'Continuous (2+ spans)';

/** A pair of values: [static, seismic]. */
export type Pair = [number, number];
/** Passive modifiers: [cohesionless, cohesive, undrained]. */
export type Triple = [number, number, number];

export interface TimberPoleInput {
  // Pole spacing and geometry (E8-E14)
  Sp: number; taper: number; omegaW: number; omegaRet: number; Zt: number; Cc: number; annulus: number;
  // Founding soil (E16-E21)
  soil: SoilType; phiF: number; deltaF: number; gammaF: number; cEff: number; su: number;
  // Retained backfill (E23-E25)
  phiBf: number; deltaBf: number; gammaBf: number;
  // Size search lists (E27-E32)
  poleFirst: number; poleInc: number; holeFirst: number; holeInc: number; railRoundFirst: number; railRoundInc: number;
  // Result table (E34-E36)
  hStart: number; hInc: number; hSel: number;
  // Loading and groundwater (L8-L13)
  wD: number; wL: number; kh: number; water: YesNo; hwRatio: number; gammaW: number;
  // Timber pole (L15-M21)
  fbp: number; fsp: number;
  k21: Pair; k22: Pair; k23: Pair; // [bending, shear]
  k1: Pair;                        // [long-term, seismic k1e]
  // Design factors, App. B (L23-M30), each [static, seismic]
  aa: Pair; aq: Pair; aD: Pair; aL: Pair; aw: Pair;
  phiPd: Pair; // passive, cohesionless / drained
  phiPc: Pair; // passive, cohesive (c' > 0) / undrained
  phiT: Pair;  // timber strength reduction
  // Passive modifiers, App. A.6 (L32-N33)
  lam5: Triple; prm6: Triple;
  // Timber section in concrete (L35-M36)
  section: SectionType; sqFirst: number; sqInc: number;
  // Rails (E40-E46, L40-L45)
  roundRails: YesNo; railT: number; railH: number; railTrib: number; span: SpanCondition;
  deflLimit: number; j2: number;
  railPhi: number; railFb: number; railFs: number; railE: number; railERound: number; railK: number;
}

export interface TimberPoleError { error: string }
export const isTimberPoleError = (v: unknown): v is TimberPoleError =>
  typeof v === 'object' && v !== null && 'error' in v;

// ---------------------------------------------------------------------------
// Small helpers
// ---------------------------------------------------------------------------

const RAD = Math.PI / 180;
const cosd = (d: number) => Math.cos(d * RAD);
const sind = (d: number) => Math.sin(d * RAD);

/** Excel ROUNDUP for non-negative values, ignoring floating point noise just above an integer. */
export function roundUpTo(x: number, digits: number): number {
  const f = 10 ** digits;
  const y = x * f;
  const r = Math.round(y);
  return (Math.abs(y - r) < 1e-7 ? r : Math.ceil(y)) / f;
}
const roundTo = (x: number, digits: number) => Math.round(x * 10 ** digits) / 10 ** digits;

const NZO = 22; // Zo bisection rows (204-225)
const NZB = 20; // Zbm bisection rows (227-246)
const ZO_LO = 0.001;
const ZO_HI = 12;
const N_POLE_SIZES = 13; // A80:A92
const N_ROUND_RAILS = 9; // H91:H99
export const N_HEIGHTS = 15;

// ---------------------------------------------------------------------------
// Earth pressure coefficients (section 3, E54-E58)
// ---------------------------------------------------------------------------

/**
 * Active coefficient, horizontal component (Coulomb / Mononobe-Okabe, guide App. A).
 * phi, delta, slope (retained ground), beta (wall angle from vertical, = -wall lean), theta in degrees.
 */
export function activeK(phi: number, delta: number, slope: number, beta: number, theta: number): number {
  let base: number;
  if (phi - slope - theta < 0) {
    base = cosd(slope - beta) ** 2 / (cosd(theta) * cosd(beta) ** 2 * cosd(delta + beta + phi - slope));
  } else {
    const root = Math.sqrt(
      (sind(phi + delta) * sind(phi - slope - theta)) / (cosd(delta + beta + theta) * cosd(slope - beta)),
    );
    base = cosd(phi - beta - theta) ** 2
      / (cosd(theta) * cosd(beta) ** 2 * cosd(delta + beta + theta) * (1 + root) ** 2);
  }
  return base * cosd(delta + beta);
}

/** Passive coefficient, horizontal component (Mylonakis et al. 2007, level ground in front). */
export function passiveK(phi: number, delta: number, beta: number, theta: number): number {
  const asinD = Math.asin(sind(delta) / sind(phi));
  const asinT = Math.asin(sind(-theta) / sind(phi));
  const lead = (cosd(beta) * cosd(-theta)) / (cosd(theta) * cosd(beta) ** 2 * cosd(delta));
  const ratio = (1 + sind(phi) * Math.cos(asinD + delta * RAD))
    / (1 - sind(phi) * Math.cos(asinT + theta * RAD));
  const expo = Math.exp((asinD + (asinT + delta * RAD) - 2 * beta * RAD + theta * RAD) * Math.tan(phi * RAD));
  return lead * ratio * expo * cosd(delta - beta);
}

// ---------------------------------------------------------------------------
// Derived parameters for the static and the seismic case (section 3)
// ---------------------------------------------------------------------------

export interface CaseParams {
  name: 'Static' | 'Seismic';
  /** 1 = drained cohesionless, 2 = drained cohesive, 3 = undrained (E50 / F50). */
  code: 1 | 2 | 3;
  type: string;
  beta: number; theta: number;
  Ka1: number; Kaq: number; Ka2: number; Ka4: number; Kp: number;
  gammaFw: number; hwRatio: number; c: number; Zt: number; lam5: number; prm6: number;
  aa: number; aq: number; aw: number; phiP: number; omega: number; gammaMin: number; minEmbed: number;
}

const TYPE_NAMES = ['Drained – cohesionless', 'Drained – cohesive', 'Undrained'] as const;

export interface Derived {
  S: CaseParams;
  E: CaseParams;
  /** Dc1: base hole diameter, mm (E72). */
  Dc1: number;
  square: boolean;
  /** Effective pole taper, mm per m (E74). */
  taperEff: number;
}

export function derive(inp: TimberPoleInput): Derived {
  const square = inp.section === 'Square post';
  const taperEff = square ? 0 : inp.taper;
  const cohesive = inp.soil === 'Cohesive';
  const water = inp.water === 'Yes';
  const codeS: 1 | 2 | 3 = cohesive && inp.cEff > 0 ? 2 : 1;
  const codeE: 1 | 2 | 3 = cohesive ? 3 : 1;

  const make = (idx: 0 | 1): CaseParams => {
    const seismic = idx === 1;
    const code = seismic ? codeE : codeS;
    const theta = seismic ? Math.atan(inp.kh) / RAD : 0;
    const beta = -inp.omegaW;
    const Ka1 = activeK(inp.phiBf, inp.deltaBf, inp.omegaRet, beta, theta);
    return {
      name: seismic ? 'Seismic' : 'Static',
      code,
      type: TYPE_NAMES[code - 1],
      beta, theta,
      Ka1,
      Kaq: (Ka1 * cosd(beta)) / cosd(beta - inp.omegaRet),
      Ka2: activeK(inp.phiF, inp.deltaF, inp.omegaRet, beta, theta),
      Ka4: activeK(inp.phiF, inp.deltaF, 0, beta, theta),
      Kp: passiveK(inp.phiF, inp.deltaF, beta, theta),
      gammaFw: !seismic && water && code < 3 ? inp.gammaF - inp.gammaW : inp.gammaF,
      hwRatio: !seismic && water ? inp.hwRatio : 0,
      c: seismic ? (code === 3 ? inp.su : 0) : code === 2 ? inp.cEff : 0,
      Zt: seismic ? (code === 3 ? inp.Zt : 0) : code === 2 ? inp.Zt : 0,
      lam5: inp.lam5[code - 1],
      prm6: inp.prm6[code - 1],
      aa: inp.aa[idx], aq: inp.aq[idx], aw: inp.aw[idx],
      phiP: seismic ? (code === 3 ? inp.phiPc[1] : inp.phiPd[1]) : code === 2 ? inp.phiPc[0] : inp.phiPd[0],
      omega: inp.aD[idx] * inp.wD + inp.aL[idx] * inp.wL,
      gammaMin: 5,
      minEmbed: cohesive ? 0.75 : 1,
    };
  };

  const Dc1 = inp.holeFirst + inp.holeInc
    * roundUpTo(Math.max(0, Math.max(inp.holeFirst, (inp.Sp * 1000) / 6) - inp.holeFirst) / inp.holeInc, 0);

  return { S: make(0), E: make(1), Dc1, square, taperEff };
}

// ---------------------------------------------------------------------------
// Equilibrium analysis of one height, one case (engine blocks, rows 203-247)
// ---------------------------------------------------------------------------

interface Globals { Sp: number; gammaBf: number; gammaW: number }

export interface Analysis {
  H: number;
  /** Concrete hole diameter used, m. */
  Dc: number;
  /** Effective pressure width EPW = min(3.5 Dc, Sp), m (K203). */
  EPW: number;
  /** Water height behind the wall, m (B203). */
  hw: number;
  /** Factored shear force at ground level V*p, kN (H203). */
  Vgl: number;
  /** Factored moment at ground level M*p, kNm (I203). */
  Mgl: number;
  /** Depth to the rotation point Zo, m (A226). */
  Zo: number;
  /** Depth below the rotation point to the pole tip, m (B226). */
  Z2: number;
  /** Minimum embedment from equilibrium Le,min = Zo + Z2, m (C226). */
  Le: number;
  /** Moment residual of the Zo bisection (D226). */
  zoResid: number;
  zoOk: boolean;
  /** Depth of zero shear, m (A247). */
  Zbm: number;
  /** Shear residual of the Zbm bisection, kN (B247). */
  zbmResid: number;
  /** Maximum factored moment below ground level M*pz, kNm (C247). */
  Mpz: number;
  zbmOk: boolean;
  ok: boolean;
  // Block 5 geometry at Zo (F226:I226), used by the shear / moment profile.
  b5Top: number; b5End: number; b5pTop: number; b5pEnd: number;
  // Constants row (A203:K203).
  sigmaGL: number; qSur: number; Fact: number; Fsur: number; Fwat: number;
}

interface ProfilePoint { V: number; M: number }

/** Shear and moment on the pole at depth z below ground, 0 <= z <= Zo (P and Y of the Zbm rows). */
function belowGround(cp: CaseParams, g: Globals, an: Analysis, z: number): ProfilePoint & {
  p2Top: number; p2: number;
} {
  const { code, c, gammaFw, Kp, Ka2, aa, aq, aw, phiP } = cp;
  const { H, hw, EPW: K, Dc } = an;
  const sigma = an.sigmaGL;
  const sq = Math.sqrt;
  const D = code === 3
    ? Math.max(cp.gammaMin * H, sigma - 2 * c)
    : Math.max(0, Ka2 * sigma - 2 * c * sq(Ka2));
  const E = code === 3
    ? Math.max(cp.gammaMin * (H + z), sigma + gammaFw * z - 2 * c)
    : Math.max(0, Ka2 * sigma + Ka2 * gammaFw * z - 2 * c * sq(Ka2));
  const F = 0.5 * (D + E) * z * K;
  const G = an.qSur * z * K;
  const Hw = code === 3 ? 0 : g.gammaW * hw * z * Dc;
  const I = Math.max(an.b5Top, Math.min(z, an.b5End));
  const J = I - an.b5Top;
  const Kp_ = code === 3 ? gammaFw * I + 2 * c : Kp * gammaFw * I + 2 * c * sq(Kp);
  const L = 0.5 * (an.b5pTop + Kp_) * J * K;
  const M = Math.max(0, z - an.b5End);
  const N = an.Zo - an.b5End > 1e-9 ? (an.b5pEnd * (an.Zo - z)) / (an.Zo - an.b5End) : 0;
  const O = 0.5 * (an.b5pEnd + N) * M * K;
  const V = aa * (an.Fact + F) + aq * (an.Fsur + G) + aw * (an.Fwat + Hw) - phiP * (L + O);
  const Q = (K * z * z * (2 * D + E)) / 6;
  const R = (G * z) / 2;
  const S = (Hw * z) / 2;
  const T = 0.5 * cp.Ka1 * g.Sp
    * (g.gammaBf * H * H * (z + H / 3) - g.gammaW * hw * hw * (z + hw / 3));
  const U = an.b5pTop + Kp_ > 0 ? (J * (an.b5pTop + 2 * Kp_)) / (3 * (an.b5pTop + Kp_)) : 0;
  const Vm = L * (z - an.b5Top - U);
  const W = an.b5pEnd + N > 0 ? (M * (an.b5pEnd + 2 * N)) / (3 * (an.b5pEnd + N)) : 0;
  const X = O * (z - an.b5End - W);
  const Y = aa * (T + Q) + aq * (an.Fsur * (z + H / 2) + R) + aw * (an.Fwat * (z + hw / 3) + S) - phiP * (Vm + X);
  return { V, M: Y, p2Top: D, p2: E };
}

/**
 * One height, one case: constants row, 22-step bisection for the rotation depth Zo,
 * then a 20-step bisection for the depth of zero shear and the maximum moment below ground.
 * H in m, Dc (hole diameter) in m.
 */
export function analyse(cp: CaseParams, g: Globals, H: number, Dc: number): Analysis {
  const { code, c, gammaFw, Kp, Ka1, Ka2, Ka4, aa, aq, aw, phiP, lam5, prm6 } = cp;
  const { Sp, gammaBf, gammaW } = g;
  const sq = Math.sqrt;

  // Constants row (203)
  const hw = cp.hwRatio * H;
  const sigmaGL = gammaBf * H - gammaW * hw;
  const qSur = cp.Kaq * cp.omega;
  const Fact = 0.5 * Ka1 * (gammaBf * H * H - gammaW * hw * hw) * Sp;
  const Fsur = qSur * H * Sp;
  const Fwat = 0.5 * gammaW * hw * hw * Sp;
  const Vgl = aa * Fact + aq * Fsur + aw * Fwat;
  const Mgl = (aa * 0.5 * Ka1 * Sp * (gammaBf * H ** 3 - gammaW * hw ** 3)) / 3
    + (aq * Fsur * H) / 2 + (aw * Fwat * hw) / 3;
  const K = Math.min(3.5 * Dc, Sp);

  // Rotation depth Zo: bisection on the moment residual AK.
  let lo = ZO_LO;
  let hi = ZO_HI;
  let Zo = 0;
  let Z2 = 0;
  let resid = 0;
  const cc = phiP * 0.5 * K * prm6;
  for (let it = 0; it < NZO; it += 1) {
    const Z = (lo + hi) / 2;
    const D = Math.min(cp.Zt, Z);
    const E = D + (1 - lam5) * (Z - D);
    const F = code === 3 ? gammaFw * D + 2 * c : Kp * gammaFw * D + 2 * c * sq(Kp);
    const Gp = code === 3 ? gammaFw * E + 2 * c : Kp * gammaFw * E + 2 * c * sq(Kp);
    const Hh = 0.5 * (F + Gp) * (E - D) * K;
    const Ii = F + Gp > 0 ? Hh * (Z - D - ((E - D) * (F + 2 * Gp)) / (3 * (F + Gp))) : 0;
    const Jj = 0.5 * Gp * (Z - E) * K;
    const Kk = (Jj * 2 * (Z - E)) / 3;
    const L = code === 3 ? Math.max(cp.gammaMin * H, sigmaGL - 2 * c) : Math.max(0, Ka2 * sigmaGL - 2 * c * sq(Ka2));
    const M = code === 3
      ? Math.max(cp.gammaMin * (H + Z), sigmaGL + gammaFw * Z - 2 * c)
      : Math.max(0, Ka2 * sigmaGL + Ka2 * gammaFw * Z - 2 * c * sq(Ka2));
    const N = 0.5 * (L + M) * Z * K;
    const O = (K * Z * Z * (2 * L + M)) / 6;
    const P = qSur * Z * K;
    const Q = (P * Z) / 2;
    const R = code === 3 ? 0 : gammaW * hw * Z * Dc;
    const S = (R * Z) / 2;
    const T = 0.5 * Ka1 * Sp * (gammaBf * H * H * (Z + H / 3) - gammaW * hw * hw * (Z + hw / 3));
    const U = aa * (Fact + N) + aq * (Fsur + P) + aw * (Fwat + R) - phiP * (Hh + Jj);
    const V = aa * (T + O) + aq * (Fsur * (Z + H / 2) + Q) + aw * (Fwat * (Z + hw / 3) + S) - phiP * (Ii + Kk);
    const W = code === 3 ? 0 : Ka4 * gammaFw * Z - 2 * c * sq(Ka4);
    const X = code === 3 ? 0 : Ka4 * gammaFw;
    const Y = Math.max(W, 0);
    const Zc = W >= 0 ? 0 : -W / X; // depth over which the active pressure in front is negative (col Z)
    const AA = code === 3
      ? gammaBf * H + gammaFw * Z + 2 * c
      : Kp * (sigmaGL + gammaFw * Z) + 2 * c * sq(Kp);
    const AB = code === 3 ? gammaFw : Kp * gammaFw;
    const AC = U >= 0 ? 0 : (-cc * AA + sq(Math.max(0, (cc * AA) ** 2 - 4 * cc * AB * U))) / (2 * cc * AB);
    const AD = cc * AB - aa * K * 0.5 * X;
    const AE = cc * (2 * AB * Zc + AA) - aa * K * Y;
    const AF = cc * (AB * Zc * Zc + AA * Zc) + U;
    const AG = AF >= 0 ? 0 : Math.abs(AD) < 1e-9 ? -AF / AE : (-AE + sq(Math.max(0, AE * AE - 4 * AD * AF))) / (2 * AD);
    const AH = AC <= Zc ? AC : Zc + AG;
    const AI = AH > Zc
      ? K * ((Y * (AH * AH - Zc * Zc)) / 2 + X * ((AH ** 3 - Zc ** 3) / 3 - (Zc * (AH * AH - Zc * Zc)) / 2))
      : 0;
    const AJ = (K * prm6 * (AA + AB * AH) * AH * AH) / 3;
    const AK = V + aa * AI - phiP * AJ;
    Zo = Z; Z2 = AH; resid = AK;
    if (AK > 0) lo = Z; else hi = Z;
  }

  const b5Top = Math.min(cp.Zt, Zo);
  const b5End = b5Top + (1 - lam5) * (Zo - b5Top);
  const b5pTop = code === 3 ? gammaFw * b5Top + 2 * c : Kp * gammaFw * b5Top + 2 * c * sq(Kp);
  const b5pEnd = code === 3 ? gammaFw * b5End + 2 * c : Kp * gammaFw * b5End + 2 * c * sq(Kp);

  const an: Analysis = {
    H, Dc, EPW: K, hw, Vgl, Mgl,
    Zo, Z2, Le: Zo + Z2, zoResid: resid, zoOk: Math.abs(resid) < 0.01 && Zo < 11.9,
    Zbm: 0, zbmResid: 0, Mpz: 0, zbmOk: false, ok: false,
    b5Top, b5End, b5pTop, b5pEnd,
    sigmaGL, qSur, Fact, Fsur, Fwat,
  };

  // Depth of zero shear Zbm and the maximum moment there: bisection on the shear residual.
  let zlo = 0;
  let zhi = Zo;
  let zb = 0;
  let shear = 0;
  let moment = 0;
  for (let it = 0; it < NZB; it += 1) {
    zb = (zlo + zhi) / 2;
    const pt = belowGround(cp, g, an, zb);
    shear = pt.V; moment = pt.M;
    if (shear > 0) zlo = zb; else zhi = zb;
  }
  an.Zbm = zb;
  an.zbmResid = shear;
  an.Mpz = moment;
  an.zbmOk = Math.abs(shear) < 0.01;
  an.ok = an.zoOk && an.zbmOk;
  return an;
}

/** Factored shear and moment at depth z below ground (0 <= z <= Zo). For the action diagrams. */
export function profileBelow(cp: CaseParams, g: Globals, an: Analysis, z: number): ProfilePoint {
  const r = belowGround(cp, g, an, z);
  return { V: r.V, M: r.M };
}

/** Factored shear and moment at depth s below the top of the retained ground (0 <= s <= H). */
export function profileAbove(cp: CaseParams, g: Globals, an: Analysis, s: number): ProfilePoint {
  const hwz = Math.max(0, s - (an.H - an.hw));
  const earth = 0.5 * cp.Ka1 * g.Sp * (g.gammaBf * s * s - g.gammaW * hwz * hwz);
  const sur = an.qSur * s * g.Sp;
  const wat = 0.5 * g.gammaW * hwz * hwz * g.Sp;
  const V = cp.aa * earth + cp.aq * sur + cp.aw * wat;
  const M = (cp.aa * 0.5 * cp.Ka1 * g.Sp * (g.gammaBf * s ** 3 - g.gammaW * hwz ** 3)) / 3
    + (cp.aq * sur * s) / 2 + (cp.aw * wat * hwz) / 3;
  return { V, M };
}

// ---------------------------------------------------------------------------
// Timber section capacities (section 4)
// ---------------------------------------------------------------------------

interface PoleCtx {
  square: boolean;
  taperEff: number;
  Cc: number;
  fbpd: number;
  fspd: number;
  phiT: Pair;
  k1: Pair;
  sizes: number[];
}

const poleZp = (ctx: PoleCtx, D: number) => (ctx.square ? D ** 3 / 6 : (Math.PI * D ** 3) / 32) / 1e6;
const poleAv = (ctx: PoleCtx, D: number) => (ctx.square ? (2 / 3) * D * D : (0.75 * Math.PI * D * D) / 4);
/** Pole bending resistance phi Mn, kNm, for case idx (0 static, 1 seismic). */
const poleMn = (ctx: PoleCtx, D: number, idx: 0 | 1) => ctx.phiT[idx] * ctx.k1[idx] * ctx.fbpd * poleZp(ctx, D);
/** Pole shear resistance phi Vn, kN. */
const poleVn = (ctx: PoleCtx, D: number, idx: 0 | 1) =>
  (ctx.phiT[idx] * ctx.k1[idx] * ctx.fspd * poleAv(ctx, D)) / 1000;

export interface PoleSizeRow {
  size: number; Zp: number; MnS: number; MnE: number; VnS: number; VnE: number;
}

export interface RailProps {
  /** Sawn base rail properties, static / seismic (L77:M89). */
  label: string; Z: number; I: number; Av: number; fbd: number; fsd: number;
  MnS: number; MnE: number; VnS: number; VnE: number; trib: number;
  cM: number; cV: number; cD: number; limit: number;
}

export interface RoundRailRow { size: number; Z: number; I: number; MnS: number; MnE: number; VnS: number; VnE: number }

// ---------------------------------------------------------------------------
// Rails (section 8 and grid rows 3098-3112)
// ---------------------------------------------------------------------------

export interface RailDesign {
  /** Number of rails (sawn) or index of the round size (1-based). */
  n: number;
  label: string;
  pS: number; pE: number; pD: number;
  /** Tributary height used, m (Q). */
  trib: number;
  MnS: number; MnE: number; VnS: number; VnE: number; EI: number;
  uSawn1: number; uSawn2: number;
  noSolution: boolean;
  // Section 8 detail
  Ms: number; Me: number; Vs: number; Ve: number;
  uBendS: number; uBendE: number; uShear: number; delta: number; uDefl: number;
  uRail: number;
  status: 'OK' | 'NG';
}

// ---------------------------------------------------------------------------
// Result per height
// ---------------------------------------------------------------------------

export interface HeightResult {
  H: number;
  pass1: { S: Analysis; E: Analysis; pole: number; noPole: boolean; hole: number; fails: number; util: number[] };
  pass2: { S: Analysis; E: Analysis; pole: number; noPole: boolean; hole: number; consistent: boolean; util: number[] };
  /** Minimum pole diameter (or post size), mm; null when no listed size works (NG). */
  poleMin: number | null;
  holeMin: number;
  /** Hole depth Le rounded up to 0.1 m (D117). */
  Le: number;
  poleLength: number;
  rails: RailDesign;
  /** Design actions (G117:I117). */
  MstarS: number; MstarE: number; Vmax: number;
  uBend: number; uShear: number; uRails: number; uGov: number;
  status: 'OK' | 'NG' | 'CHECK';
  solverOk: boolean;
  // Embedment detail (section 7)
  embed: {
    LeS: number; LeE: number; minRule: number; LeAdopted: number; ZbmS: number; ZbmE: number;
    MglS: number; MpzS: number; MglE: number; MpzE: number; VS: number; VE: number;
  };
}

export interface ScopeCheck { id: string; label: string; status: 'OK' | 'CHECK' | 'NOTE' }

export interface DetailAtHeight {
  H: number;
  Dc: number;
  S: Analysis;
  E: Analysis;
  minApp: number; // Minimum per App. A.1 (E105)
  LeAdopted: number; // E106
  ruleOfThumb: number; // M103
  LePlus25: number; // M105
  LeOverH: number; // M106
  ok: boolean;
}

export interface CapacityTables {
  fbpd: number; fspd: number;
  poles: PoleSizeRow[];
  rail: RailProps;
  roundRails: RoundRailRow[];
}

export interface TimberPoleResult {
  input: TimberPoleInput;
  derived: Derived;
  scope: { checks: ScopeCheck[]; overall: 'ALL OK' | 'REVIEW' };
  capacities: CapacityTables;
  rows: HeightResult[];
  /** Same sizing procedure as the table, at the selected height (for the drawings). */
  selected: HeightResult;
  /** Section 5 detail at the selected height with the base hole diameter. */
  detail: DetailAtHeight;
  badHeights: number;
  globals: Globals;
}

// ---------------------------------------------------------------------------
// Input checks (the workbook's data validation ranges)
// ---------------------------------------------------------------------------

export function checkInput(inp: TimberPoleInput): string | null {
  const bad = (label: string, v: number, lo: number, hi: number) =>
    !Number.isFinite(v) || v < lo || v > hi ? `${label} must be between ${lo} and ${hi}.` : null;
  const list: (string | null)[] = [
    bad('Pole spacing Sp', inp.Sp, 0.3, 6),
    bad('Pole taper', inp.taper, 0, 20),
    bad('Wall slope Ωw', inp.omegaW, 0, 14),
    bad('Retained backfill slope Ωret', inp.omegaRet, 0, 30),
    bad('Ineffective top depth Zt', inp.Zt, 0, 1.5),
    bad('Composite factor Cc', inp.Cc, 1, 3),
    bad('Concrete annulus', inp.annulus, 25, 300),
    bad("Founding friction angle φ'f", inp.phiF, 15, 45),
    bad("Soil–pole interface friction δ'f", inp.deltaF, 0, 45),
    bad('Founding unit weight γf', inp.gammaF, 14, 23),
    bad("Effective cohesion c'", inp.cEff, 0, 100),
    bad('Undrained shear strength su', inp.su, 0, 300),
    bad("Backfill friction angle φ'bf", inp.phiBf, 20, 45),
    bad("Soil–wall interface friction δ'bf", inp.deltaBf, 0, 45),
    bad('Backfill unit weight γbf', inp.gammaBf, 14, 23),
    bad('First pole Ø', inp.poleFirst, 100, 450),
    bad('Pole Ø increment', inp.poleInc, 5, 50),
    bad('First hole Ø', inp.holeFirst, 200, 1500),
    bad('Hole Ø increment', inp.holeInc, 5, 200),
    bad('First round rail Ø', inp.railRoundFirst, 50, 300),
    bad('Round rail Ø increment', inp.railRoundInc, 5, 50),
    bad('Table start height', inp.hStart, 0.1, 3),
    bad('Table height increment', inp.hInc, 0.05, 0.3),
    bad('Selected height', inp.hSel, 0.1, 3),
    bad('Superimposed dead load', inp.wD, 0, 50),
    bad('Superimposed live load', inp.wL, 0, 50),
    bad('Seismic coefficient kh', inp.kh, 0, 0.3),
    bad('Water height hw / H', inp.hwRatio, 0, 0.3334),
    bad('Unit weight of water', inp.gammaW, 9.5, 10.5),
    bad('Pole bending strength fbp', inp.fbp, 10, 80),
    bad('Pole shear strength fsp', inp.fsp, 1, 8),
    bad('Square post first size', inp.sqFirst, 25, 500),
    bad('Square post increment', inp.sqInc, 5, 100),
    bad('Rail thickness', inp.railT, 20, 300),
    bad('Rail height', inp.railH, 50, 400),
    bad('Rail tributary height', inp.railTrib, 0, 600),
    bad('Deflection limit L/', inp.deflLimit, 100, 500),
    bad('Creep factor j2', inp.j2, 0, 4),
    bad('Rail capacity factor φ', inp.railPhi, 0.5, 1),
    bad("Sawn rail f'b", inp.railFb, 5, 60),
    bad("Sawn rail f's", inp.railFs, 1, 8),
    bad('Sawn rail E', inp.railE, 3000, 16000),
    bad('Round rail E', inp.railERound, 3000, 16000),
    bad('Rail other factors', inp.railK, 0.3, 1.5),
  ];
  for (const m of list) if (m) return m;
  const positive: [string, number[]][] = [
    ['k21', inp.k21], ['k22', inp.k22], ['k23', inp.k23], ['k1', inp.k1],
    ['Φp passive (cohesionless / drained)', inp.phiPd], ['Φp passive (cohesive / undrained)', inp.phiPc],
    ['Φt', inp.phiT], ['PRM6', inp.prm6],
  ];
  for (const [name, values] of positive) {
    if (values.some((v) => !Number.isFinite(v) || v <= 0)) return `${name} must be greater than zero.`;
  }
  for (const [name, values] of [['αa', inp.aa], ['αq', inp.aq], ['αD', inp.aD], ['αL', inp.aL], ['αw', inp.aw], ['λ5', inp.lam5]] as [string, number[]][]) {
    if (values.some((v) => !Number.isFinite(v) || v < 0)) return `${name} must be zero or more.`;
  }
  if (inp.lam5.some((v) => v > 1)) return 'λ5 (taper ratio of passive block 5) must not exceed 1.';
  if (inp.deltaF > inp.phiF) return "Interface friction δ'f must not exceed φ'f (the passive coefficient has no solution).";
  return null;
}

// ---------------------------------------------------------------------------
// Capacity tables
// ---------------------------------------------------------------------------

function buildPoleCtx(inp: TimberPoleInput, d: Derived): PoleCtx {
  const first = d.square ? inp.sqFirst : inp.poleFirst;
  const inc = d.square ? inp.sqInc : inp.poleInc;
  const sizes: number[] = [first];
  for (let i = 1; i < N_POLE_SIZES; i += 1) sizes.push(sizes[i - 1] + inc);
  return {
    square: d.square, taperEff: d.taperEff, Cc: inp.Cc,
    fbpd: inp.k21[0] * inp.k22[0] * inp.k23[0] * inp.fbp, // E77
    fspd: inp.k21[1] * inp.k22[1] * inp.k23[1] * inp.fsp, // E78
    phiT: inp.phiT, k1: inp.k1, sizes,
  };
}

function buildRail(inp: TimberPoleInput): RailProps {
  const { railT: t, railH: h } = inp;
  const simple = inp.span === 'Simply supported';
  const Z = (h * t * t) / 6 / 1000;
  const Av = ((2 / 3) * h * t) / 1000;
  const fbd = inp.railFb * inp.railK;
  const fsd = inp.railFs * inp.railK;
  return {
    label: `${h}×${t}`, Z, I: (h * t ** 3) / 12 / 1e6, Av, fbd, fsd,
    MnS: (inp.railPhi * inp.k1[0] * fbd * Z) / 1000,
    MnE: (inp.railPhi * inp.k1[1] * fbd * Z) / 1000,
    VnS: inp.railPhi * inp.k1[0] * fsd * Av,
    VnE: inp.railPhi * inp.k1[1] * fsd * Av,
    trib: inp.railTrib > 0 ? inp.railTrib : h,
    cM: simple ? 8 : 10, cV: simple ? 0.5 : 0.6, cD: simple ? 5 / 384 : 0.0054,
    limit: (inp.Sp * 1000) / inp.deflLimit,
  };
}

function buildRoundRails(inp: TimberPoleInput, ctx: PoleCtx): RoundRailRow[] {
  const rows: RoundRailRow[] = [];
  let size = inp.railRoundFirst;
  for (let i = 0; i < N_ROUND_RAILS; i += 1) {
    if (i > 0) size += inp.railRoundInc;
    const Z = (Math.PI * size ** 3) / 32 / 1000;
    const Av = (0.75 * Math.PI * size * size) / 4;
    rows.push({
      size, Z, I: (Math.PI * size ** 4) / 64 / 1e6,
      MnS: (inp.railPhi * inp.k1[0] * ctx.fbpd * Z) / 1000,
      MnE: (inp.railPhi * inp.k1[1] * ctx.fbpd * Z) / 1000,
      VnS: (inp.railPhi * inp.k1[0] * ctx.fspd * Av) / 1000,
      VnE: (inp.railPhi * inp.k1[1] * ctx.fspd * Av) / 1000,
    });
  }
  return rows;
}

// ---------------------------------------------------------------------------
// Rails at one height (grid rows 3098-3112 and section 8)
// ---------------------------------------------------------------------------

function designRails(
  inp: TimberPoleInput, d: Derived, rp: RailProps, rr: RoundRailRow[], H: number,
): RailDesign {
  const { Sp, gammaBf, gammaW } = inp;
  const S = d.S;
  const E = d.E;
  const hwS = S.hwRatio * H;
  const pS = S.aa * S.Ka1 * (gammaBf * H - gammaW * hwS) + S.aq * S.Kaq * S.omega + S.aw * gammaW * hwS;
  const pE = E.aa * E.Ka1 * gammaBf * H + E.aq * E.Kaq * E.omega;
  const pD = S.Ka1 * (gammaBf * H - gammaW * hwS) + S.Kaq * (inp.wD + inp.wL) + gammaW * hwS;
  const round = inp.roundRails === 'Yes';
  const L4 = (Sp * 1000) ** 4;

  const util = (tr: number, n: number, MnS: number, MnE: number, VnS: number, VnE: number, EI: number) => Math.max(
    (pS * tr * Sp * Sp) / rp.cM / (n * MnS),
    (pE * tr * Sp * Sp) / rp.cM / (n * MnE),
    (pS * tr * Sp * rp.cV) / (n * VnS),
    (pE * tr * Sp * rp.cV) / (n * VnE),
    (((pD * tr * L4 * rp.cD) / (n * EI)) * (1 + inp.j2)) / rp.limit,
  );

  let n: number; let label: string; let tr: number; let noSolution: boolean;
  let MnS: number; let MnE: number; let VnS: number; let VnE: number; let EI: number;
  let uSawn1 = 0; let uSawn2 = 0;
  if (round) {
    const us = rr.map((r) => {
      const t = Math.min(H, (inp.railTrib > 0 ? inp.railTrib : r.size) / 1000);
      return util(t, 1, r.MnS, r.MnE, r.VnS, r.VnE, inp.railERound * r.I * 1e6);
    });
    const fails = us.filter((u) => u > 1).length;
    const idx = Math.min(N_ROUND_RAILS - 1, fails);
    const r = rr[idx];
    n = idx + 1;
    label = `Ø${r.size} round`;
    tr = Math.min(H, (inp.railTrib > 0 ? inp.railTrib : r.size) / 1000);
    noSolution = fails >= N_ROUND_RAILS;
    MnS = r.MnS; MnE = r.MnE; VnS = r.VnS; VnE = r.VnE; EI = inp.railERound * r.I * 1e6;
  } else {
    const trS = Math.min(H, rp.trib / 1000);
    uSawn1 = util(trS, 1, rp.MnS, rp.MnE, rp.VnS, rp.VnE, inp.railE * rp.I * 1e6);
    uSawn2 = util(trS, 2, rp.MnS, rp.MnE, rp.VnS, rp.VnE, inp.railE * rp.I * 1e6);
    n = uSawn1 <= 1 ? 1 : 2;
    label = `${n} × ${inp.railH}×${inp.railT}`;
    tr = trS;
    noSolution = uSawn2 > 1;
    MnS = n * rp.MnS; MnE = n * rp.MnE; VnS = n * rp.VnS; VnE = n * rp.VnE;
    EI = inp.railE * n * rp.I * 1e6; // total stiffness of the n rails
  }
  // Single-rail capacity is used in util() above with n = 1 for round rails; for sawn rails the
  // totals MnS.. already include n, so the detail utilisations below divide directly.
  const Ms = (pS * tr * Sp * Sp) / rp.cM;
  const Me = (pE * tr * Sp * Sp) / rp.cM;
  const Vs = pS * tr * Sp * rp.cV;
  const Ve = pE * tr * Sp * rp.cV;
  const delta = (((pD * tr * L4 * rp.cD) / EI)) * (1 + inp.j2);
  const uBendS = Ms / MnS;
  const uBendE = Me / MnE;
  const uShear = Math.max(Vs / VnS, Ve / VnE);
  const uDefl = delta / rp.limit;
  const uRail = Math.max(uBendS, uBendE, uShear, uDefl);
  return {
    n, label, pS, pE, pD, trib: tr, MnS, MnE, VnS, VnE, EI, uSawn1, uSawn2, noSolution,
    Ms, Me, Vs, Ve, uBendS, uBendE, uShear, delta, uDefl, uRail,
    status: noSolution ? 'NG' : uRail <= 1 ? 'OK' : 'NG',
  };
}

// ---------------------------------------------------------------------------
// Design of one retained height (two passes, rails, status)
// ---------------------------------------------------------------------------

interface Ctx {
  inp: TimberPoleInput; d: Derived; g: Globals; pole: PoleCtx; rail: RailProps; round: RoundRailRow[];
}

function holeFor(ctx: Ctx, pole: number): number {
  const { inp, d } = ctx;
  const need = Math.max(d.Dc1, pole * (d.square ? Math.SQRT2 : 1) + 2 * inp.annulus);
  return inp.holeFirst + inp.holeInc * roundUpTo(Math.max(0, need - inp.holeFirst) / inp.holeInc, 0);
}

/** Utilisation of every candidate size, the smallest passing size and the no-solution flag. */
function pickPole(ctx: Ctx, S: Analysis, E: Analysis) {
  const pc = ctx.pole;
  const util = pc.sizes.map((D) => Math.max(
    S.Mgl / poleMn(ctx.pole, D, 0),
    S.Mpz / (poleMn(ctx.pole, D + pc.taperEff * S.Zbm, 0) * pc.Cc),
    E.Mgl / poleMn(ctx.pole, D, 1),
    E.Mpz / (poleMn(ctx.pole, D + pc.taperEff * E.Zbm, 1) * pc.Cc),
    S.Vgl / poleVn(ctx.pole, D, 0),
    E.Vgl / poleVn(ctx.pole, D, 1),
  ));
  const fails = util.filter((u) => u > 1).length;
  return { util, fails, pole: pc.sizes[Math.min(N_POLE_SIZES - 1, fails)], noPole: fails >= N_POLE_SIZES };
}

export function designHeight(ctx: Ctx, H: number): HeightResult {
  const { d, g, pole: pc } = ctx;
  const dc1 = d.Dc1 / 1000;
  const S1 = analyse(d.S, g, H, dc1);
  const E1 = analyse(d.E, g, H, dc1);
  const p1 = pickPole(ctx, S1, E1);
  const hole1 = holeFor(ctx, p1.pole);

  const S2 = analyse(d.S, g, H, hole1 / 1000);
  const E2 = analyse(d.E, g, H, hole1 / 1000);
  const p2 = pickPole(ctx, S2, E2);
  const hole2 = holeFor(ctx, p2.pole);
  const consistent = hole2 <= hole1;

  const P = p2.pole;
  const rails = designRails(ctx.inp, d, ctx.rail, ctx.round, H);
  const minRule = d.S.minEmbed * H;
  const Le = roundUpTo(roundTo(Math.max(S2.Le, E2.Le, minRule), 4), 1);
  const uBend = Math.max(
    S2.Mgl / poleMn(pc, P, 0),
    S2.Mpz / (poleMn(pc, P + pc.taperEff * S2.Zbm, 0) * pc.Cc),
    E2.Mgl / poleMn(pc, P, 1),
    E2.Mpz / (poleMn(pc, P + pc.taperEff * E2.Zbm, 1) * pc.Cc),
  );
  const uShear = Math.max(S2.Vgl / poleVn(pc, P, 0), E2.Vgl / poleVn(pc, P, 1));
  const uRails = rails.uRail;
  const uGov = Math.max(uBend, uShear, uRails);
  const solverOk = S2.ok && E2.ok;
  const status: HeightResult['status'] = !(solverOk && consistent)
    ? 'CHECK'
    : p2.noPole || rails.noSolution || uGov > 1.0001 ? 'NG' : 'OK';

  return {
    H,
    pass1: { S: S1, E: E1, pole: p1.pole, noPole: p1.noPole, hole: hole1, fails: p1.fails, util: p1.util },
    pass2: { S: S2, E: E2, pole: P, noPole: p2.noPole, hole: hole2, consistent, util: p2.util },
    poleMin: p2.noPole ? null : P,
    holeMin: hole1,
    Le,
    poleLength: H + Le,
    rails,
    MstarS: Math.max(S2.Mgl, S2.Mpz),
    MstarE: Math.max(E2.Mgl, E2.Mpz),
    Vmax: Math.max(S2.Vgl, E2.Vgl),
    uBend, uShear, uRails, uGov, status, solverOk,
    embed: {
      LeS: S2.Le, LeE: E2.Le, minRule, LeAdopted: Math.max(S2.Le, E2.Le, minRule),
      ZbmS: S2.Zbm, ZbmE: E2.Zbm,
      MglS: S2.Mgl, MpzS: S2.Mpz, MglE: E2.Mgl, MpzE: E2.Mpz, VS: S2.Vgl, VE: E2.Vgl,
    },
  };
}

// ---------------------------------------------------------------------------
// Scope checks (section 3, right-hand block)
// ---------------------------------------------------------------------------

function scopeChecks(inp: TimberPoleInput, d: Derived): { checks: ScopeCheck[]; overall: 'ALL OK' | 'REVIEW' } {
  const ok = (c: boolean): 'OK' | 'CHECK' => (c ? 'OK' : 'CHECK');
  const sq = d.square;
  const water = inp.water === 'Yes';
  const checks: ScopeCheck[] = [
    { id: 'height', label: 'Table & selected heights ≤ 3.0 m', status: ok(Math.max(inp.hStart + 14 * inp.hInc, inp.hSel) <= 3.0001) },
    sq
      ? { id: 'pole', label: 'Square post: guide scope is for round poles – verify', status: 'NOTE' }
      : { id: 'pole', label: 'Largest pole Ø tried ≤ 450 mm', status: ok(inp.poleFirst + 12 * inp.poleInc <= 450.001) },
    { id: 'spacing6', label: 'Pole spacing Sp ≤ 6 × Dc', status: ok(inp.Sp * 1000 <= 6 * d.Dc1 + 0.001) },
    { id: 'spacing35', label: 'Sp ≤ 3.5 Dc (EPW = Sp; hole Ø ≈ no effect)', status: inp.Sp * 1000 <= 3.5 * d.Dc1 + 0.001 ? 'OK' : 'NOTE' },
    { id: 'lean', label: 'Wall back-lean Ωw between 0 and 14°', status: ok(inp.omegaW >= 0 && inp.omegaW < 14) },
    { id: 'slope', label: "Retained slope Ωret ≤ φ'bf / 2", status: ok(inp.omegaRet <= inp.phiBf / 2) },
    { id: 'kh', label: 'kh ≤ 0.30', status: ok(inp.kh <= 0.3) },
    { id: 'kae', label: 'Kaeh (backfill, seismic) ≤ 0.65', status: ok(d.E.Ka1 <= 0.65) },
    { id: 'hw', label: 'hw ≤ H/3', status: ok(inp.hwRatio <= 1 / 3 + 0.00001) },
    { id: 'seisWater', label: 'No seismic+water with cohesionless founding', status: ok(!(water && inp.soil === 'Cohesionless')) },
    { id: 'delta', label: "Interface friction δ' ≤ φ' (both soils)", status: ok(inp.deltaF <= inp.phiF && inp.deltaBf <= inp.phiBf) },
    { id: 'gamma', label: 'γ > γw (when water table used)', status: water ? ok(inp.gammaF > inp.gammaW) : 'OK' },
    { id: 'mo', label: "Mononobe–Okabe real root (φ'bf−Ωret−θ ≥ 0)", status: inp.phiBf - inp.omegaRet - d.E.theta >= 0 ? 'OK' : 'NOTE' },
    { id: 'cc', label: 'Cc = 1.0 (composite action not relied on)', status: inp.Cc === 1 ? 'OK' : 'NOTE' },
  ];
  return { checks, overall: checks.some((c) => c.status === 'CHECK') ? 'REVIEW' : 'ALL OK' };
}

// ---------------------------------------------------------------------------
// The solver
// ---------------------------------------------------------------------------

export function solveTimberPole(inp: TimberPoleInput): TimberPoleResult | TimberPoleError {
  const problem = checkInput(inp);
  if (problem) return { error: problem };
  const d = derive(inp);
  const coeffs = [d.S.Ka1, d.S.Kaq, d.S.Ka2, d.S.Ka4, d.S.Kp, d.E.Ka1, d.E.Kaq, d.E.Ka2, d.E.Ka4, d.E.Kp];
  if (coeffs.some((k) => !Number.isFinite(k))) {
    return { error: 'The earth pressure coefficients have no solution for these angles (check φ\', δ\', Ωw, Ωret and kh).' };
  }
  const g: Globals = { Sp: inp.Sp, gammaBf: inp.gammaBf, gammaW: inp.gammaW };
  const pole = buildPoleCtx(inp, d);
  const rail = buildRail(inp);
  const round = buildRoundRails(inp, pole);
  const ctx: Ctx = { inp, d, g, pole, rail, round };

  const rows = Array.from({ length: N_HEIGHTS }, (_, k) => designHeight(ctx, inp.hStart + k * inp.hInc));
  const selected = designHeight(ctx, inp.hSel);
  const all = [...rows, selected];
  const finite = all.every((r) => [r.pass1.S, r.pass1.E, r.pass2.S, r.pass2.E]
    .every((a) => Number.isFinite(a.Zo) && Number.isFinite(a.Le) && Number.isFinite(a.Mpz) && Number.isFinite(a.Mgl)));
  if (!finite) return { error: 'The embedment calculation did not produce finite results for these inputs.' };

  const S = selected.pass1.S;
  const E = selected.pass1.E;
  const minApp = d.S.minEmbed * inp.hSel;
  const LeAdopted = Math.max(S.Le, E.Le, minApp);
  const detail: DetailAtHeight = {
    H: inp.hSel, Dc: d.Dc1, S, E, minApp, LeAdopted,
    ruleOfThumb: inp.soil === 'Cohesive' ? inp.hSel + inp.Zt : inp.water === 'Yes' ? 2 * inp.hSel : 1.5 * inp.hSel,
    LePlus25: 1.25 * LeAdopted,
    LeOverH: LeAdopted / inp.hSel,
    ok: S.ok && E.ok,
  };

  const scope = scopeChecks(inp, d);
  const capacities: CapacityTables = {
    fbpd: pole.fbpd, fspd: pole.fspd,
    poles: pole.sizes.map((size) => ({
      size, Zp: poleZp(pole, size), MnS: poleMn(pole, size, 0), MnE: poleMn(pole, size, 1),
      VnS: poleVn(pole, size, 0), VnE: poleVn(pole, size, 1),
    })),
    rail, roundRails: round,
  };

  return {
    input: inp, derived: d,
    scope: { checks: scope.checks, overall: scope.overall },
    capacities, rows, selected, detail,
    badHeights: rows.filter((r) => r.status === 'NG' || r.status === 'CHECK').length,
    globals: g,
  };
}

// ---------------------------------------------------------------------------
// Verification against the guide (App. F worked example)
// ---------------------------------------------------------------------------

export interface GuideLine { label: string; unit: string; guide: number; value: number }

/**
 * The guide's App. F example (Sp = 1.2 m, H = 2.5 m, all other inputs at the default values),
 * recomputed with the engine so the check does not depend on the current inputs.
 */
export function guideCheck(defaults: TimberPoleInput): GuideLine[] {
  const inp: TimberPoleInput = { ...defaults, Sp: 1.2, hSel: 2.5 };
  const d = derive(inp);
  const g: Globals = { Sp: inp.Sp, gammaBf: inp.gammaBf, gammaW: inp.gammaW };
  const S = analyse(d.S, g, 2.5, d.Dc1 / 1000);
  const E = analyse(d.E, g, 2.5, d.Dc1 / 1000);
  return [
    { label: 'Static: Zo', unit: 'm', guide: 2.49, value: S.Zo },
    { label: 'Static: Le,min', unit: 'm', guide: 3.01, value: S.Le },
    { label: 'Static: M*pz', unit: 'kNm', guide: 62.7, value: S.Mpz },
    { label: 'Seismic: Zo', unit: 'm', guide: 1.99, value: E.Zo },
    { label: 'Seismic: Le,min', unit: 'm', guide: 2.59, value: E.Le },
    { label: 'Seismic: M*pz', unit: 'kNm', guide: 46.6, value: E.Mpz },
  ];
}
