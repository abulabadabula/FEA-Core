// Plywood shear wall, capacity-designed (PDE / CPE) check, ported from
// SED_Plywood_Shear_Wall_Check.xlsx (BRANZ Multi-Storey Light Timber-Framed Buildings in NZ,
// Engineering Design, 3.3.1.2 - 3.3.2.3).
//
// Method: wall demand and shear flow -> design PDE (sheathing fasteners) -> overstrength shear
// flow -> size sheathing, chords, plates and connectors (CPEs) for overstrength -> elastic
// deformations D1..D6 scaled to ultimate -> fastener deformation demand against limits.
//
// Units: kN, mm, MPa (kN.m for moments, rad for rotations). Every row keeps the sheet's
// equation text and a live substitution string so a result can be traced by hand.

export interface PlywoodInput {
  // wall geometry
  l: number; h: number; bc: number; dc: number; hc: number; bs: number; sst: number;
  t: number; ns: number; w: number; hs: number;
  // loads and drift
  V: number; V1: number; Mtop: number; G: number; Q: number; psic: number; grav: number;
  mu: number; thetaU: number; Theta: number;
  // timber and plywood
  ft: number; fc: number; fp: number; E: number; E90: number; AtA: number;
  fs: number; Gp: number; g19: number;
  // modification factors
  k1: number; k4: number; k6: number; k7: number; k12c: number; k12p: number;
  k13: number; k14: number; k16: number; k17: number;
  // capacity factors
  phin: number; phit: number; phipl: number; phic: number;
  // PDE fasteners
  dn: number; Qk: number; Kser: number; s: number; smin: number; smax: number; lamo: number; elim: number;
  // CPE connectors
  Rhd: number; Ranc: number; Rhf: number; Khd: number; Kanc: number;
  Qtop: number; stop: number; Rb: number; sb: number;
  // options
  spread: number; mag: number;
}

export type Status = 'OK' | 'NG';

export interface CalcRow {
  ref: string; label: string; symbol: string; eq: string; sub: string;
  value: number; unit: string; note?: string;
  /** Present on check rows: value is then the utilisation (demand / capacity). */
  status?: Status;
}

export interface DeformRow {
  ref: string; label: string; eq: string; sub: string;
  design: number; scale: number; uls: number; demand: number; share: number;
}

export interface SummaryRow {
  no: number; label: string; clause: string; step: string; util: number; status: Status;
}

/** Numbers behind the deformed-shape drawing (sheet columns AW312:AW337). */
export interface ShapeData {
  // ULS (design-scaled) components
  d1u: number; d2u: number; d3u: number; d4u: number; t5u: number; dTu: number; t6u: number;
  // design level components
  d1d: number; d2d: number; d3d: number; d4d: number; t5d: number; dTd: number; t6d: number;
  /** Magnification of each of the six components so none exceeds 10 % of h. */
  magD: number[];
  mag: number;
}

export interface PlywoodResult {
  lc: number; n: number; m: number; nst: number; nb: number; Ku: number; kp: number;
  step1: CalcRow[]; step2: CalcRow[]; step3: CalcRow[]; step4: CalcRow[];
  step51: CalcRow[]; deform: DeformRow[]; deformTotal: DeformRow;
  step6: CalcRow[]; step7: CalcRow[];
  summary: SummaryRow[]; overall: string; allOk: boolean;
  shape: ShapeData;
  /** Key scalars, for the text export and the tests. */
  v: Record<string, number>;
}

export interface PlywoodError { error: string }
export const isPlywoodError = (r: PlywoodResult | PlywoodError): r is PlywoodError => 'error' in r;

const rd = (v: number) => {
  const x = Math.round(v * 1000) / 1000;
  return String(Object.is(x, -0) ? 0 : x);
};
const rd2 = (v: number) => {
  const x = Math.round(v * 100) / 100;
  return String(Object.is(x, -0) ? 0 : x);
};
const roundUp = (x: number) => Math.ceil(x - 1e-9);
const ratio = (demand: number, capacity: number) => (capacity === 0 ? 0 : demand / capacity);
const status = (util: number): Status => (util <= 1 ? 'OK' : 'NG');

/** Reasons the sheet would show #DIV/0! or nonsense; returns the first one found. */
export function validatePlywood(i: PlywoodInput): string | null {
  const positive: [keyof PlywoodInput, string][] = [
    ['l', 'wall length l'], ['h', 'wall height h'], ['bc', 'chord width b_c'], ['dc', 'chord depth d_c'],
    ['hc', 'plate depth h_c'], ['sst', 'mid-stud spacing s_st'], ['t', 'plywood thickness t'],
    ['w', 'sheet width w'], ['hs', 'sheet height h_s'], ['V', 'wall shear V*'], ['E', 'E'], ['E90', 'E_90'],
    ['Gp', 'plywood shear modulus G'], ['Kser', 'fastener slip modulus K_ser'], ['s', 'fastener spacing s'],
    ['smax', 's_max'], ['elim', 'slip limit e_lim'], ['Khd', 'K_hd'], ['Kanc', 'K_anc'],
    ['stop', 'top plate fastener spacing'], ['sb', 'shear anchor spacing'], ['Qk', 'fastener capacity Q_k'],
    ['lamo', 'overstrength factor'], ['mu', 'design ductility'], ['thetaU', 'ULS drift'],
  ];
  for (const [key, name] of positive) {
    if (!(i[key] > 0)) return `Enter a value greater than zero for ${name}.`;
  }
  if (!(i.l > i.bc)) return 'Wall length l must be greater than the chord width b_c.';
  if (i.ns !== 1 && i.ns !== 2) return 'Number of sheathed faces must be 1 or 2.';
  if (!(i.spread === 0 || i.spread === 1 || i.spread === 2)) return 'Bottom plate stress spread must be 0, 1 or 2.';
  if (!(i.grav === 0 || i.grav === 1)) return 'Gravity switch must be 0 or 1.';
  if (i.k1 * i.k13 * i.k14 * i.k16 * i.k17 <= 0) return 'Fastener modification factors must be greater than zero.';
  if (!(i.smin > 0)) return 'Enter a value greater than zero for s_min.';
  return null;
}

export function solvePlywood(i: PlywoodInput): PlywoodResult | PlywoodError {
  const bad = validatePlywood(i);
  if (bad) return { error: bad };

  // ---- derived geometry and constants -------------------------------------------------
  const lc = i.l - i.bc;
  const n = roundUp(i.h / i.hs) - 1;
  const m = roundUp(i.l / i.w) - 1;
  const nst = Math.max(0, roundUp((i.l - i.bc - i.bs / 2) / i.sst) - 1);
  const Ku = (2 / 3) * i.Kser;
  const kp = i.k1 * i.k13 * i.k14 * i.k16 * i.k17;
  const nb = roundUp(i.l / i.sb) + 1;

  const row = (
    ref: string, label: string, symbol: string, eq: string, sub: string,
    value: number, unit: string, note?: string,
  ): CalcRow => ({ ref, label, symbol, eq, sub, value, unit, note });
  const chk = (ref: string, label: string, eq: string, sub: string, util: number, note?: string): CalcRow => ({
    ref, label, symbol: '', eq, sub, value: util, unit: '', note, status: status(util),
  });

  // ---- 1. wall demand (3.3.1.2) -------------------------------------------------------
  const Fi = i.V - i.V1;
  const vstar = (i.V * 1000) / i.l;
  const Mi = (i.V * i.h) / 1000 + i.Mtop;
  const NGt = (i.grav * 0.9 * i.G) / 2;
  const NGc = (i.grav * (i.G + i.psic * i.Q)) / 2;
  const Tstar = Math.max(0, (Mi * 1000) / lc - NGt);
  const Cstar = (Mi * 1000) / lc + NGc;

  const step1: CalcRow[] = [
    row('3.12', 'Horizontal force on wall at this level', 'F_i', 'F_i = V_i - V_i+1', `${rd(i.V)}-${rd(i.V1)}`, Fi, 'kN'),
    row('3.14', 'Shear flow demand', 'v_i*', 'v_i* = V_i / l_i', `${rd(i.V)}·1000/${rd(i.l)}`, vstar, 'kN/m'),
    row('3.13', 'Overturning moment at base of wall', 'M_i', 'M_i = V_i.h_i + M_top',
      `${rd(i.V)}·${rd(i.h)}/1000+${rd(i.Mtop)}`, Mi, 'kNm', 'M_top from levels above'),
    row('3.15', 'Gravity relief on tension chord (if switched on)', 'N_G,t', '0.9.G/2 . switch',
      `${rd(i.grav)}·0.9·${rd(i.G)}/2`, NGt, 'kN'),
    row('3.15', 'Gravity on compression chord (if switched on)', 'N_G,c', '(G + psi.Q)/2 . switch',
      `${rd(i.grav)}·(${rd(i.G)}+${rd(i.psic)}·${rd(i.Q)})/2`, NGc, 'kN'),
    row('3.15', 'Chord tension demand', 'T_i*', 'T_i* = M_i / l_c,i - N_G,t',
      `MAX(0,${rd(Mi)}·1000/${rd(lc)}-${rd(NGt)})`, Tstar, 'kN'),
    row('3.15', 'Chord compression demand', 'C_i*', 'C_i* = M_i / l_c,i + N_G,c',
      `${rd(Mi)}·1000/${rd(lc)}+${rd(NGc)}`, Cstar, 'kN'),
  ];

  // ---- 2. PDE design at design level (3.3.1.3.1) -------------------------------------
  const phivn = (i.ns * i.phin * kp * i.Qk * 1000) / i.s;
  const pdeUtil = ratio(vstar, phivn);
  const sreq = (i.ns * i.phin * kp * i.Qk * 1000) / vstar;
  const spaceUtil = Math.max(i.smin / i.s, i.s / i.smax);
  const F1 = (vstar * i.s) / i.ns / 1000;
  const pdeSub = `${rd(i.ns)}·${rd(i.phin)}·${rd(kp)}·${rd(i.Qk)}·1000`;

  const step2: CalcRow[] = [
    row('3.16', 'Design shear-flow capacity of fasteners', 'phi.v_n', 'phi.n_s.k_p.Q_k / s',
      `${pdeSub}/${rd(i.s)}`, phivn, 'kN/m', 'Per BRANZ Eq 3.16 x n_s faces'),
    chk('3.16', 'PDE capacity check', 'demand <= capacity :  util = demand / capacity',
      `v* = ${rd2(vstar)} kN/m  <=  ${rd2(phivn)} kN/m`, pdeUtil),
    row('3.16', 'Maximum spacing required', 's_req', 's <= phi.n_s.k_p.Q_k / v*',
      `${pdeSub}/${rd(vstar)}`, sreq, 'mm'),
    chk('Input', 'Spacing within [s_min , s_max]  (utilisation)', 'max(s_min/s , s/s_max)',
      `MAX(${rd(i.smin)}/${rd(i.s)},${rd(i.s)}/${rd(i.smax)})`, spaceUtil),
    row('3.26', 'Force on a single fastener at design level', 'F_1', 'F_1 = v* . s / n_s',
      `${rd(vstar)}·${rd(i.s)}/${rd(i.ns)}/1000`, F1, 'kN'),
  ];

  // ---- 3. overstrength shear flow and CPE demands -------------------------------------
  const vn = (i.ns * kp * i.Qk * 1000) / i.s;
  const vo = i.lamo * vn;
  const Vn = (vn * i.l) / 1000;
  const Vo = (vo * i.l) / 1000;
  const r = Vo / i.V;
  const Mo = r * Mi;
  const To = Math.max(0, (Mo * 1000) / lc - NGt);
  const Co = (Mo * 1000) / lc + NGc;
  const F1o = (vo * i.s) / i.ns / 1000;

  const step3: CalcRow[] = [
    row('3.16', 'Nominal shear-flow capacity (phi = 1)', 'v_n', 'n_s.k_p.Q_k / s',
      `${rd(i.ns)}·${rd(kp)}·${rd(i.Qk)}·1000/${rd(i.s)}`, vn, 'kN/m'),
    row('cap. design', 'Overstrength shear flow', 'v_o', 'v_o = lambda_o . v_n', `${rd(i.lamo)}·${rd(vn)}`, vo, 'kN/m'),
    row('3.14', 'Nominal wall shear', 'V_n', 'V_n = v_n . l', `${rd(vn)}·${rd(i.l)}/1000`, Vn, 'kN'),
    row('3.14', 'Overstrength wall shear', 'V_o', 'V_o = v_o . l', `${rd(vo)}·${rd(i.l)}/1000`, Vo, 'kN'),
    row('', 'System overstrength ratio', 'r', 'r = V_o / V*', `${rd(Vo)}/${rd(i.V)}`, r, '-'),
    row('3.13', 'Overstrength overturning moment', 'M_o', 'M_o = r . M_i', `${rd(r)}·${rd(Mi)}`, Mo, 'kNm', 'M_top scaled by r'),
    row('3.15', 'Chord tension at overstrength', 'T_o', 'T_o = M_o / l_c - N_G,t',
      `MAX(0,${rd(Mo)}·1000/${rd(lc)}-${rd(NGt)})`, To, 'kN'),
    row('3.15', 'Chord compression at overstrength', 'C_o', 'C_o = M_o / l_c + N_G,c',
      `${rd(Mo)}·1000/${rd(lc)}+${rd(NGc)}`, Co, 'kN'),
    row('3.26', 'Fastener force at overstrength', 'F_1,o', 'F_1,o = v_o . s / n_s',
      `${rd(vo)}·${rd(i.s)}/${rd(i.ns)}/1000`, F1o, 'kN'),
  ];

  // ---- 4. capacity-protected elements -------------------------------------------------
  const Ac = i.bc * i.dc;
  const At = i.AtA * i.bc * i.dc;
  const phivs = i.phipl * i.k1 * i.k12p * i.g19 * i.fs * (2 / 3) * i.ns * i.t;
  const Ndt = (i.phit * i.k1 * i.k4 * i.k6 * i.ft * At) / 1000;
  const Ndc = (i.phit * i.k1 * i.k4 * i.k6 * i.k12c * i.fc * Ac) / 1000;
  const Ndp = (i.phit * i.k1 * i.k4 * i.k6 * i.k7 * i.fp * Ac) / 1000;
  const phivtop = (i.phin * kp * i.Qtop * 1000) / i.stop;
  const phiRhd = i.phic * i.Rhd;
  const phiRanc = i.phic * i.Ranc;
  const phiRhf = i.phic * i.Rhf;
  const phiRb = i.phic * nb * i.Rb;
  const dc_ = 'demand <= capacity :  util = demand / capacity';
  const tm = `${rd(i.phit)}·${rd(i.k1)}·${rd(i.k4)}·${rd(i.k6)}`;

  const step4: CalcRow[] = [
    row('geom', 'Chord / bearing area', 'A_c', 'A_c = b_c . d_c', `${rd(i.bc)}·${rd(i.dc)}`, Ac, 'mm2'),
    row('3.18', 'Net area of tension chord', 'A_t', 'A_t = (A_t/A) . b_c . d_c', `${rd(i.AtA)}·${rd(i.bc)}·${rd(i.dc)}`, At, 'mm2'),
    row('3.17', '4.1  Sheathing shear capacity', 'phi.v_s', 'phi.k1.k12.g19.f_s.(2/3).(n_s.t)',
      `${rd(i.phipl)}·${rd(i.k1)}·${rd(i.k12p)}·${rd(i.g19)}·${rd(i.fs)}·2/3·${rd(i.ns)}·${rd(i.t)}`, phivs, 'kN/m'),
    chk('3.17', 'Sheathing check', dc_, `v_o = ${rd2(vo)} kN/m  <=  ${rd2(phivs)} kN/m`, ratio(vo, phivs)),
    row('3.18', '4.2  Chord tension capacity', 'N_d,t', 'phi.k1.k4.k6.f_t.A_t',
      `${tm}·${rd(i.ft)}·${rd(At)}/1000`, Ndt, 'kN'),
    chk('3.18', 'Chord tension check', dc_, `T_o = ${rd2(To)} kN  <=  ${rd2(Ndt)} kN`, ratio(To, Ndt)),
    row('3.19', '4.3  Chord compression capacity', 'N_d,c', 'phi.k1.k4.k6.k12.f_c.A_c',
      `${tm}·${rd(i.k12c)}·${rd(i.fc)}·${rd(Ac)}/1000`, Ndc, 'kN'),
    chk('3.19', 'Chord compression check', dc_, `C_o = ${rd2(Co)} kN  <=  ${rd2(Ndc)} kN`, ratio(Co, Ndc)),
    row('3.20', '4.4  Bottom plate bearing capacity', 'N_d,p', 'phi.k1.k4.k6.k7.f_p.A_p  (A_p = A_c)',
      `${tm}·${rd(i.k7)}·${rd(i.fp)}·${rd(Ac)}/1000`, Ndp, 'kN'),
    chk('3.20', 'Bearing check', dc_, `C_o = ${rd2(Co)} kN  <=  ${rd2(Ndp)} kN`, ratio(Co, Ndp)),
    row('3.3.1.3.6', '4.5  Top plate shear connection capacity', 'phi.v_top', 'phi.k_p.Q_top / s_top',
      `${rd(i.phin)}·${rd(kp)}·${rd(i.Qtop)}·1000/${rd(i.stop)}`, phivtop, 'kN/m'),
    chk('3.3.1.3.6', 'Top plate connection check', dc_, `v_o = ${rd2(vo)} kN/m  <=  ${rd2(phivtop)} kN/m`, ratio(vo, phivtop)),
    row('3.3.1.3.5', '4.6  Hold-down device capacity', 'phi.R_hd', 'phi_c . R_hd', `${rd(i.phic)}·${rd(i.Rhd)}`, phiRhd, 'kN'),
    chk('3.3.1.3.5', 'Hold-down check', dc_, `T_o = ${rd2(To)} kN  <=  ${rd2(phiRhd)} kN`, ratio(To, phiRhd)),
    row('3.3.1.3.5', '4.7  Anchor / rod capacity', 'phi.R_anc', 'phi_c . R_anc', `${rd(i.phic)}·${rd(i.Ranc)}`, phiRanc, 'kN'),
    chk('3.3.1.3.5', 'Anchor check', dc_, `T_o = ${rd2(To)} kN  <=  ${rd2(phiRanc)} kN`, ratio(To, phiRanc)),
    row('3.3.1.3.5', '4.8  Hold-down fixings capacity', 'phi.R_hf', 'phi_c . R_hf', `${rd(i.phic)}·${rd(i.Rhf)}`, phiRhf, 'kN'),
    chk('3.3.1.3.5', 'Fixings check', dc_, `T_o = ${rd2(To)} kN  <=  ${rd2(phiRhf)} kN`, ratio(To, phiRhf)),
    row('3.3.1.3.6', '4.9  Base shear anchors capacity', 'phi.n_b.R_b', 'phi_c . n_b . R_b',
      `${rd(i.phic)}·${rd(nb)}·${rd(i.Rb)}`, phiRb, 'kN'),
    chk('3.3.1.3.6', 'Base shear check', dc_, `V_o = ${rd2(Vo)} kN  <=  ${rd2(phiRb)} kN`, ratio(Vo, phiRb)),
  ];
  const util = (k: number) => step4[k].value;

  // ---- 5.1 stiffness and rotation parameters ------------------------------------------
  const EA = (i.E * i.bc * i.dc) / 1000;
  const Kt = 1 / (1 / i.Khd + 1 / i.Kanc);
  const xi = i.spread === 0 ? 1
    : i.spread === 1 ? (i.bc / (2 * i.hc)) * Math.log((2 * i.hc) / i.bc + 1)
    : (i.bc / i.hc) * Math.log(i.hc / i.bc + 1);
  const xiSub = i.spread === 0 ? '1'
    : i.spread === 1 ? `${rd(i.bc)}/(2·${rd(i.hc)})·LN(2·${rd(i.hc)}/${rd(i.bc)}+1)`
    : `${rd(i.bc)}/${rd(i.hc)}·LN(${rd(i.hc)}/${rd(i.bc)}+1)`;
  const Kc = (i.E90 * Ac) / i.hc / xi / 1000;
  const Ktheta = (lc * lc * Kt * Kc) / (Kt + Kc);
  const dT = Tstar / Kt;
  const dC = Cstar / Kc;
  const theta = (dT + dC) / lc;
  const thetaChk = (Mi * 1000) / Ktheta;
  const aV = (i.V * i.h * i.h) / (EA * lc * lc);
  const aM = (2 * i.Mtop * 1000 * i.h) / (EA * lc * lc);
  const thetaTop = aV + aM + theta;

  const step51: CalcRow[] = [
    row('3.22', 'Axial stiffness of one chord (mean E)', 'EA', 'EA = E . b_c . d_c', `${rd(i.E)}·${rd(i.bc)}·${rd(i.dc)}/1000`, EA, 'kN'),
    row('3.34', 'Tension stiffness hold-down + anchor (series)', 'K_t', '1 / (1/K_hd + 1/K_anc)',
      `1/(1/${rd(i.Khd)}+1/${rd(i.Kanc)})`, Kt, 'kN/mm'),
    row('3.36/3.37', 'Stress-spread correction (continuous/discrete)', 'xi',
      'xi_c = c/(2h_c).ln(2h_c/c+1)  [c = b_c]', xiSub, xi, '-'),
    row('3.33/3.35', 'Compression stiffness of bottom plate', 'K_c', 'K_c = E_90 . A_p / (h_c . xi)',
      `${rd(i.E90)}·${rd(Ac)}/${rd(i.hc)}/${rd(xi)}/1000`, Kc, 'kN/mm'),
    row('3.43', 'Rotational stiffness due to anchorage slip', 'K_theta', 'l_c^2 . K_t . K_c / (K_t + K_c)',
      `${rd(lc)}^2·${rd(Kt)}·${rd(Kc)}/(${rd(Kt)}+${rd(Kc)})`, Ktheta, 'kN.mm/rad'),
    row('3.30', 'Tension hold-down elongation, design', 'delta_T', 'delta_T = T* / K_t', `${rd(Tstar)}/${rd(Kt)}`, dT, 'mm'),
    row('3.30', 'Bottom plate compression, design', 'delta_C', 'delta_C = C* / K_c', `${rd(Cstar)}/${rd(Kc)}`, dC, 'mm'),
    row('3.31', 'Anchorage rotation, design', 'theta_i', 'theta = (delta_T + delta_C) / l_c',
      `(${rd(dT)}+${rd(dC)})/${rd(lc)}`, theta, 'rad'),
    row('3.32', 'Check:  theta = M_i / K_theta (gravity off)', 'theta', 'theta = M_i / K_theta',
      `${rd(Mi)}·1000/${rd(Ktheta)}`, thetaChk, 'rad', 'Equals theta when switch = 0'),
    row('3.39', 'Rotation due to flexure from shear', 'alpha_V', 'V.h^2 / (EA.l_c^2)',
      `${rd(i.V)}·${rd(i.h)}^2/(${rd(EA)}·${rd(lc)}^2)`, aV, 'rad'),
    row('3.40', 'Rotation due to flexure from moment', 'alpha_M', '2.M_top.h / (EA.l_c^2)',
      `2·${rd(i.Mtop)}·1000·${rd(i.h)}/(${rd(EA)}·${rd(lc)}^2)`, aM, 'rad'),
    row('3.38', 'Cumulative rotation of levels below', 'Theta', 'input (sum of alpha_V + alpha_M + theta below)',
      `${rd(i.Theta)}`, i.Theta, 'rad'),
    row('3.38', 'Rotation passed to level above (this wall)', 'theta_top', 'alpha_V + alpha_M + theta',
      `${rd(aV)}+${rd(aM)}+${rd(theta)}`, thetaTop, 'rad', 'Information'),
  ];

  // ---- 5.2 six deformation components -------------------------------------------------
  const D1 = (2 * i.V * i.h ** 3) / (3 * EA * lc * lc);
  const D2 = (i.Mtop * 1000 * i.h * i.h) / (EA * lc * lc);
  const D3 = (i.V * 1000 * i.h) / (i.Gp * i.ns * i.t * i.l);
  const D4 = (2 * ((1 + n) * i.l + (1 + m) * i.h) * i.V * 1000 * i.s) / (i.ns * i.Kser * 1000 * i.l * i.l);
  const D5 = (i.h * (dT + dC)) / lc;
  const D6 = i.h * i.Theta;
  const H5 = (i.h * (To / Kt + Co / Kc)) / lc;
  const Du = i.thetaU * i.h;

  const G1 = r, G2 = r, G3 = r, G6 = r;
  const G4 = (r * i.Kser) / Ku;
  const G5 = D5 > 0 ? H5 / D5 : 0;
  const H1 = D1 * G1, H2 = D2 * G2, H3 = D3 * G3, H4 = D4 * G4, H6 = D6 * G6;
  const I4 = Math.max(H4, Du - (H1 + H2 + H3 + H5 + H6));
  const Itot = H1 + H2 + H3 + I4 + H5 + H6;
  const Dtot = D1 + D2 + D3 + D4 + D5 + D6;
  const Htot = H1 + H2 + H3 + H4 + H5 + H6;
  const share = (x: number) => (Itot === 0 ? 0 : x / Itot);
  const gm = `((1+${rd(n)})·${rd(i.l)}+(1+${rd(m)})·${rd(i.h)})`;
  const defRow = (
    ref: string, label: string, eq: string, sub: string,
    design: number, scale: number, uls: number, demand: number,
  ): DeformRow => ({ ref, label, eq, sub, design, scale, uls, demand, share: share(demand) });

  const deform: DeformRow[] = [
    defRow('3.22', 'D1  Flexure due to storey shear V', '2.V.h^3 / (3.EA.l_c^2)',
      `2·${rd(i.V)}·${rd(i.h)}^3/(3·${rd(EA)}·${rd(lc)}^2)`, D1, G1, H1, H1),
    defRow('3.23', 'D2  Flexure due to overturning moment M', 'M_top.h^2 / (EA.l_c^2)',
      `${rd(i.Mtop)}·1000·${rd(i.h)}^2/(${rd(EA)}·${rd(lc)}^2)`, D2, G2, H2, H2),
    defRow('3.24', 'D3  Shear deformation of sheathing panel', 'V.h / (G.d.l) ,  d = n_s.t',
      `${rd(i.V)}·1000·${rd(i.h)}/(${rd(i.Gp)}·${rd(i.ns)}·${rd(i.t)}·${rd(i.l)})`, D3, G3, H3, H3),
    defRow('3.28', 'D4  Fastener slip (K_ser design; K_u at ULS)', '2[(1+n)l+(1+m)h].V.s / (n_s.K.l^2)',
      `2·${gm}·${rd(i.V)}·1000·${rd(i.s)}/(${rd(i.ns)}·${rd(i.Kser)}·1000·${rd(i.l)}^2)`, D4, G4, H4, I4),
    defRow('3.30', 'D5  Rotation of wall from anchorage deformation', 'h.(delta_T + delta_C) / l_c',
      `${rd(i.h)}·(${rd(dT)}+${rd(dC)})/${rd(lc)}`, D5, G5, H5, H5),
    defRow('3.38', 'D6  Cumulative rotation from levels below', 'h . Theta', `${rd(i.h)}·${rd(i.Theta)}`, D6, G6, H6, H6),
  ];
  const deformTotal: DeformRow = {
    ref: '', label: 'TOTAL wall displacement', eq: '', sub: '',
    design: Dtot, scale: Dtot === 0 ? 0 : Htot / Dtot, uls: Htot, demand: Itot, share: 1,
  };

  // ---- 6. fastener deformation demand against limits ---------------------------------
  const sumEl = H1 + H2 + H3 + H5 + H6;
  const D4u = I4;
  const g = (2 * ((1 + n) * i.l + (1 + m) * i.h)) / i.l;
  const enu = D4u / g;
  const Qnom = kp * i.Qk;
  const ey = Qnom / Ku;
  const muf = enu / ey;
  const slipUtil = enu / i.elim;
  const D4cap = i.elim * g;
  const Dcap = sumEl + D4cap;
  const driftUtil = Du / Dcap;
  const Dy = (Htot * Vn) / Vo;
  const mucap = Dcap / Dy;
  const muUtil = i.mu / mucap;

  const step6: CalcRow[] = [
    row('NZS 1170.5', 'ULS drift demand', 'D_u', 'D_u = theta_u . h', `${rd(i.thetaU)}·${rd(i.h)}`, Du, 'mm'),
    row('3.21', 'Elastic non-fastener components at ULS', 'sum', 'D1 + D2 + D3 + D5 + D6  (ULS elastic)',
      `${rd(H1)}+${rd(H2)}+${rd(H3)}+${rd(H5)}+${rd(H6)}`, sumEl, 'mm'),
    row('3.21', 'Fastener-slip share of wall drift (demand)', 'D4,u', 'D4,u = max(D4 elastic , D_u - sum)', `${rd(I4)}`, D4u, 'mm'),
    row('3.25', 'Geometry factor of Eq 3.25', 'g', '2[(1+n)l + (1+m)h] / l', `2·${gm}/${rd(i.l)}`, g, '-'),
    row('3.25', 'Fastener slip demand at ultimate', 'e_n,u', 'e_n,u = D4,u / g', `${rd(D4u)}/${rd(g)}`, enu, 'mm', 'Eq 3.25 inverted'),
    row('3.16', 'Nominal fastener capacity', 'Q_nom', 'k_p . Q_k', `${rd(kp)}·${rd(i.Qk)}`, Qnom, 'kN'),
    row('3.27', 'Fastener yield slip', 'e_y', 'e_y = Q_nom / K_u', `${rd(Qnom)}/${rd(Ku)}`, ey, 'mm'),
    row('', 'Fastener slip ductility demand', 'mu_f', 'e_n,u / e_y', `${rd(enu)}/${rd(ey)}`, muf, '-', 'Information'),
    chk('3.25', 'Fastener slip check  (utilisation  e_n,u / e_lim)', 'e_n,u / e_lim', `${rd(enu)}/${rd(i.elim)}`, slipUtil),
    row('3.25', 'Fastener drift capacity', 'D4,cap', 'D4,cap = e_lim . g', `${rd(i.elim)}·${rd(g)}`, D4cap, 'mm'),
    row('3.21', 'Wall drift capacity', 'D_cap', 'D_cap = sum + D4,cap', `${rd(sumEl)}+${rd(D4cap)}`, Dcap, 'mm'),
    chk('3.21', 'Drift capacity check  (utilisation  D_u / D_cap)', 'D_u / D_cap', `${rd(Du)}/${rd(Dcap)}`, driftUtil),
    row('3.21', 'Wall yield displacement (approx.)', 'D_y', 'sum ULS elastic . V_n / V_o',
      `${rd(Htot)}·${rd(Vn)}/${rd(Vo)}`, Dy, 'mm', 'Linear scaling'),
    row('', 'Displacement ductility capacity', 'mu_cap', 'D_cap / D_y', `${rd(Dcap)}/${rd(Dy)}`, mucap, '-'),
    chk('', 'Ductility check  (mu_cap >= mu_d;  utilisation  mu_d / mu_cap)', 'mu_d / mu_cap', `${rd(i.mu)}/${rd(mucap)}`, muUtil),
  ];

  // ---- 7. equivalent stick model (3.3.2.1 - 3.3.2.3) ---------------------------------
  const beq = i.dc;
  const Eeq = (6 * i.E * i.bc * i.dc) / (beq * lc);
  const Geq = ((1 / beq) * 1.2) /
    (1 / (i.Gp * i.ns * i.t) + (2 * i.s * ((1 + n) * i.l + (1 + m) * i.h)) / (i.ns * i.Kser * 1000 * i.l * i.h));
  const Dstick = (1.2 * i.V * 1000 * i.h) / (Geq * beq * i.l);
  const D34 = D3 + D4;
  const stickOk: Status = Math.abs(Dstick - D34) < 0.001 ? 'OK' : 'NG';

  const step7: CalcRow[] = [
    row('3.3.2', 'Equivalent wall width', 'b_eq', 'b_eq = d_c (stud depth)', `${rd(i.dc)}`, beq, 'mm'),
    row('3.41', 'Equivalent elastic modulus', 'E_eq', '6.E.A_chord / (b_eq . l_c)',
      `6·${rd(i.E)}·${rd(i.bc)}·${rd(i.dc)}/(${rd(beq)}·${rd(lc)})`, Eeq, 'MPa'),
    row('3.42', 'Equivalent shear modulus', 'G_eq', '(1/b_eq) . 1.2 / [1/(G.d) + 2.s[(1+n)l+(1+m)h] / (n_s.K_ser.l.h)]',
      `1/${rd(beq)}·1.2/(1/(${rd(i.Gp)}·${rd(i.ns)}·${rd(i.t)})+2·${rd(i.s)}·${gm}/(${rd(i.ns)}·${rd(i.Kser)}·1000·${rd(i.l)}·${rd(i.h)}))`,
      Geq, 'MPa'),
    row('3.43', 'Rotational stiffness at wall base', 'K_theta', 'l_c^2.K_t.K_c / (K_t + K_c)', `${rd(Ktheta)}`, Ktheta, 'kN.mm/rad'),
    row('3.42', 'Shear deflection of stick model at V*', 'D_stick', '1.2 . V.h / (G_eq . b_eq . l)',
      `1.2·${rd(i.V)}·1000·${rd(i.h)}/(${rd(Geq)}·${rd(beq)}·${rd(i.l)})`, Dstick, 'mm'),
    row('3.24/3.28', 'D3 + D4 from Step 5.2 (design level)', 'D3+D4', 'D3 + D4', `${rd(D3)}+${rd(D4)}`, D34, 'mm'),
    {
      ref: '3.42', label: 'Verification: stick model = D3 + D4', symbol: '', eq: '', sub: '',
      value: Math.abs(Dstick - D34), unit: '', note: 'Eq 3.42 reproduces Eq 3.24 + 3.28', status: stickOk,
    },
  ];

  // ---- summary of checks --------------------------------------------------------------
  const sm = (no: number, label: string, clause: string, step: string, u: number): SummaryRow =>
    ({ no, label, clause, step, util: u, status: status(u) });
  const summary: SummaryRow[] = [
    sm(1, 'PDE fastener design capacity at design level', '3.3.1.3.1  Eq 3.16', 'Step 2', pdeUtil),
    sm(2, 'PDE fastener spacing limits', 'input limits', 'Step 2', spaceUtil),
    sm(3, 'Sheathing panel shear (overstrength)', '3.3.1.3.2  Eq 3.17', 'Step 4.1', util(3)),
    sm(4, 'Chord tension (overstrength)', '3.3.1.3.3  Eq 3.18', 'Step 4.2', util(5)),
    sm(5, 'Chord compression (overstrength)', '3.3.1.3.3  Eq 3.19', 'Step 4.3', util(7)),
    sm(6, 'Bottom plate bearing under chord', '3.3.1.3.4  Eq 3.20', 'Step 4.4', util(9)),
    sm(7, 'Top plate shear connection', '3.3.1.3.6 / 3.3.1.3.1', 'Step 4.5', util(11)),
    sm(8, 'Hold-down device', '3.3.1.3.5', 'Step 4.6', util(13)),
    sm(9, 'Anchor / rod to foundation', '3.3.1.3.5', 'Step 4.7', util(15)),
    sm(10, 'Hold-down fixings into chord', '3.3.1.3.5', 'Step 4.8', util(17)),
    sm(11, 'Base shear connection to foundation', '3.3.1.3.6', 'Step 4.9', util(19)),
    sm(12, 'Fastener slip demand <= limit', '3.3.1.4.3  Eq 3.25', 'Step 6', slipUtil),
    sm(13, 'Wall drift capacity >= ULS drift demand', '3.3.1.4  Eq 3.21', 'Step 6', driftUtil),
    sm(14, 'Ductility capacity >= assumed design ductility', '3.3.1.4', 'Step 6', muUtil),
  ];
  const allOk = summary.every((x) => x.status === 'OK');

  // ---- deformed-shape drawing data ----------------------------------------------------
  const magOf = (d: number) => Math.min(300, (0.1 * i.h) / Math.max(Math.abs(d), 0.001));
  const shape: ShapeData = {
    d1u: H1, d2u: H2, d3u: H3, d4u: I4, t5u: H5 / i.h, dTu: To / Kt, t6u: H6 / i.h,
    d1d: D1, d2d: D2, d3d: D3, d4d: D4, t5d: D5 / i.h, dTd: dT, t6d: D6 / i.h,
    magD: [magOf(H1), magOf(H2), magOf(H3), magOf(I4), magOf(H5), magOf(H6)],
    mag: i.mag,
  };

  return {
    lc, n, m, nst, nb, Ku, kp,
    step1, step2, step3, step4, step51, deform, deformTotal, step6, step7,
    summary, allOk, overall: allOk ? 'ALL OK' : 'CHECK FAILS',
    shape,
    v: {
      vstar, Mi, Tstar, Cstar, phivn, vo, Vo, Vn, r, Mo, To, Co, Kt, Kc, Ktheta, theta,
      D1, D2, D3, D4, D5, D6, Dtot, Htot, Itot, I4, Du, enu, Dcap, Dy, mucap, Geq, Eeq, Dstick,
    },
  };
}
