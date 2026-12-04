// 1D beam FEA and code checks, ported from the BeamFEA1 module of the workbook
// Beam_FEA_NZ_A4_v6.xlsm.
//
// Euler-Bernoulli beam, Hermite cubic elements (2 DOF per node).
// Units  : m, kN, kNm | section in mm | E in MPa | deflection in mm
// Signs  : loads +ve DOWN, reactions +ve UP, moment +ve SAGGING,
//          shear +ve = left face up, deflection +ve DOWN
//
// Material and section rules
//   Timber   NZS 3603 grades, rectangular section; E and strengths follow the grade.
//   Concrete NZS 3101: strain-compatibility flexure, cl 9.3.9 shear, Ie deflection,
//            cl 2.4.4 crack control. Rectangular or circular section.
//   Steel    UB / UC / PFC / EA tables, RHS-SHS, CHS or custom A / I / Z; NZS 3404
//            elastic section modulus, full lateral restraint assumed.

import { BeamError } from './errors.ts';
import {
  findConcrete, findTimber, isStdLvlSize, steelFy, type ConcreteProps, type TimberProps,
} from './materials.ts';
import {
  buildRC, crackedSection, effectiveI, nominalMoment, type RCSec,
} from './rcSection.ts';
import { findSteelSection } from './steelSections.ts';

// ---------------------------------------------------------------------------
// Input
// ---------------------------------------------------------------------------

export type Material = 'Timber' | 'Concrete' | 'Steel';

export const ACTION_KINDS = [
  'Dead', 'Live', 'EQ', 'Wind', 'Snow', 'EQ-SLS', 'Wind-SLS', 'Snow-SLS',
] as const;
export type ActionKind = (typeof ACTION_KINDS)[number];

export interface PointLoadIn {
  /** null = left blank */
  x: number | null;
  p: number;
  kind: ActionKind;
}

export interface DistLoadIn {
  kind: ActionKind;
  x1: number;
  x2: number;
  w1: number;
  /** null = left blank: uniform load */
  w2: number | null;
}

export interface ComboIn {
  id: string;
  state: 'ULS' | 'SLS';
  /** Dead factor; null = left blank (an error) */
  g: number | null;
  /** Live / psi factor; null = left blank */
  q: number | null;
  e: number;
  w: number;
  s: number;
}

export interface BeamInput {
  leftCant: number;
  spans: number[];
  rightCant: number;
  fixed: boolean[];

  material: Material;
  sub: string;
  eOverride: number;
  gammaOverride: number;
  k2: number;
  limSpan: number;
  limCant: number;

  sectionType: string;
  designation: string;
  axis: string;
  b: number;
  h: number;
  t: number;
  customA: number;
  customI: number; // 10^6 mm4
  customZ: number; // 10^3 mm3
  fyOverride: number;
  selfWeight: boolean;

  cover: number;
  fyl: number;
  fyt: number;
  bot1n: number;
  bot1d: number;
  bot2n: number;
  bot2d: number;
  topn: number;
  topd: number;
  ringn: number;
  ringd: number;
  legs: number;
  tdia: number;
  tspacing: number;
  crackLimit: number;

  k1: number;
  k8: number;
  kOther: number;

  points: PointLoadIn[];
  dists: DistLoadIn[];
  combos: ComboIn[];
  selected: string;
}

// ---------------------------------------------------------------------------
// Output
// ---------------------------------------------------------------------------

export interface Station {
  x: number;
  V: number;
  M: number;
  D: number;
}

export interface ComboResult {
  id: string;
  state: 'ULS' | 'SLS';
  active: boolean;
  factors: number[];
  description: string;
  stations: Station[];
  reactions: number[];
  moments: number[];
  Vmax: number; Vmin: number; Mmax: number; Mmin: number; Dmax: number; Dmin: number;
  xVmax: number; xVmin: number; xMmax: number; xMmin: number; xDmax: number; xDmin: number;
  equilibrium: number;
  /** |V|max, M+max, |M-|max, |d|max */
  table: [number, number, number, number];
}

export interface PropRow { label: string; value: number | string; note: string }

export interface SecInfo {
  kind: 'TIMBER' | 'RC' | 'STEEL';
  desc: string;
  note: string;
  area: number; // mm2
  inertia: number; // mm4
  cdist: number; // mm
  zmod: number; // mm3
  emod: number; // MPa
  gam: number; // kN/m3
  fc: number;
  fv: number;
  phi: number;
  mdPos: number;
  mdNeg: number;
  vd: number;
  warn: string;
}

export interface CheckRow {
  label: string;
  demand: number | null;
  capacity: number | null;
  util: number | null;
  status: string;
}

export interface RCSide {
  Ig: number; Icr: number; Mcr: number; Ms: number; Ie: number; As: number; d: number; kd: number;
  fs: number | null; ft: number | null; spacing: number | null; sMax: number | null;
  width: number | null; status: string; phiMn: number; c: number; eps: number;
}

export interface RCReport {
  sag: RCSide;
  hog: RCSide;
  comboId: string;
  rhoProv: number | null;
  rhoMin: number | null;
  Vc: number;
  Vs: number;
  phiVn: number;
  notes: string;
}

export interface BeamResult {
  supports: { x: number; fixed: boolean }[];
  length: number;
  spans: number[];
  leftCant: number;
  rightCant: number;
  elements: number;
  section: SecInfo;
  EI: number;
  wSelf: number;
  props: PropRow[];
  combos: ComboResult[];
  chosen: number;
  chosenFactors: number[];
  chartLoads: {
    points: { x: number; p: number }[];
    dists: { x1: number; x2: number; w1: number; w2: number }[];
    wSelf: number;
  };
  governing: { label: string; value: number | string; x: number }[];
  reactions: { x: number; R: number; M: number | null }[];
  checks: CheckRow[];
  fcLabel: string;
  fcValue: number;
  fvLabel: string;
  fvValue: number;
  phi: number;
  checkNote: string;
  pass: boolean;
  overall: string;
  envelope: string;
  rc: RCReport | null;
  status: string;
}

export type BeamOutcome = BeamResult | { error: string };
export const isBeamError = (o: BeamOutcome): o is { error: string } => 'error' in o;

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

const NDIV = 80;
const MAXST = 600;
const TOL = 1e-6;
const GRAV = 9.80665;

const KIND_INDEX: Record<string, number> = Object.fromEntries(
  ACTION_KINDS.map((kind, i) => [kind.toUpperCase(), i]),
);

function actionIndex(kind: string): number {
  const i = KIND_INDEX[kind.trim().toUpperCase()];
  if (i === undefined) {
    throw new BeamError(
      'Choose Dead, Live, EQ, Wind, Snow, EQ-SLS, Wind-SLS or Snow-SLS for every nonzero load.',
    );
  }
  return i;
}

const r1 = (v: number) => String(Math.round(v * 10) / 10);
const r2 = (v: number) => String(Math.round(v * 100) / 100);

// ---------------------------------------------------------------------------
// Section and material
// ---------------------------------------------------------------------------

interface SectionContext {
  sec: SecInfo;
  rc?: RCSec;
  timber?: TimberProps;
  conc?: ConcreteProps;
}

function resolveSection(inp: BeamInput): SectionContext {
  const { b, h, t } = inp;
  const eov = inp.eOverride;
  const gov = inp.gammaOverride;
  if (eov < 0 || gov < 0) throw new BeamError('Override values must be 0 (library value) or positive.');

  const axisY = inp.axis.toLowerCase() === 'y-y';
  const sec: SecInfo = {
    kind: 'STEEL', desc: '', note: '', area: 0, inertia: 0, cdist: 0, zmod: 0, emod: 0, gam: 0,
    fc: 0, fv: 0, phi: 0, mdPos: 0, mdNeg: 0, vd: 0, warn: '',
  };

  if (inp.material === 'Timber') {
    sec.kind = 'TIMBER';
    if (b <= 0 || h <= 0) throw new BeamError('Timber: enter b and h (mm) in the section inputs.');
    const timber = findTimber(inp.sub);
    if (!timber) throw new BeamError('Timber: choose a timber type in the sub-material cell.');
    if (inp.k1 <= 0 || inp.k8 <= 0 || inp.kOther <= 0) {
      throw new BeamError('Timber k-factors (k1, k8, other) must be greater than zero.');
    }

    sec.area = b * h;
    const d = axisY ? b : h;
    const w = axisY ? h : b;
    sec.inertia = (w * d ** 3) / 12;
    sec.cdist = d / 2;
    sec.zmod = sec.inertia / sec.cdist;
    sec.emod = eov > 0 ? eov : timber.E;
    sec.gam = gov > 0 ? gov : (timber.rho * GRAV) / 1000;

    let fb = axisY ? timber.fbF : timber.fbE;
    const fs = axisY ? timber.fsF : timber.fsE;
    if (timber.kind === 1 && d > 95) fb *= (95 / d) ** 0.154;

    sec.fc = fb;
    sec.fv = fs;
    sec.phi = timber.phi;
    sec.mdPos = timber.phi * inp.k1 * inp.k8 * inp.kOther * fb * sec.zmod * 1e-6;
    sec.mdNeg = sec.mdPos;
    sec.vd = timber.phi * inp.k1 * inp.kOther * fs * (2 / 3) * sec.area * 1e-3;

    const ax = axisY ? 'y-y' : 'x-x';
    let note = '';
    if (timber.kind === 1) {
      sec.desc = `${inp.sub} LVL ${r1(b)} x ${r1(h)} mm, bending ${ax} (${axisY ? 'flat' : 'edge'}), E = ${r2(sec.emod)} MPa`;
      if (!isStdLvlSize(inp.sub, b, h)) note = 'Non-standard LVL size - confirm availability with supplier. ';
    } else if (timber.kind === 2) {
      sec.desc = `${inp.sub} glulam ${r1(b)} x ${r1(h)} mm, bending ${ax}, E = ${r2(sec.emod)} MPa`;
    } else {
      sec.desc = `${inp.sub} sawn timber ${r1(b)} x ${r1(h)} mm, bending ${ax}, E = ${r2(sec.emod)} MPa`;
    }
    sec.note =
      note + 'Timber: phi, k1, k8, k-other as entered; check k4/k5/k6/k9 and bearing separately. Shear As = 2/3 A.';
    return { sec, timber };
  }

  if (inp.material === 'Concrete') {
    sec.kind = 'RC';
    const circular = inp.sectionType === 'Circular';
    const { rc, warn } = buildRC({
      circular, grade: inp.sub, b, h, cover: inp.cover, tdia: inp.tdia, fyl: inp.fyl, fyt: inp.fyt,
      n1: Math.trunc(inp.bot1n), d1: inp.bot1d, n2: Math.trunc(inp.bot2n), d2: inp.bot2d,
      nt: Math.trunc(inp.topn), dt: inp.topd, nc: Math.trunc(inp.ringn), dc: inp.ringd,
    });
    const conc = findConcrete(inp.sub)!;
    sec.warn = warn;
    sec.area = rc.area;
    sec.inertia = rc.Ig;
    sec.cdist = rc.h / 2;
    sec.zmod = sec.inertia / sec.cdist;
    sec.emod = eov > 0 ? eov : rc.Ec;
    rc.Ec = sec.emod;
    sec.gam = gov > 0 ? gov : 25;
    sec.desc =
      rc.shape === 'R'
        ? `Concrete f'c = ${r2(rc.fc)} MPa, rectangular ${r1(rc.b)} x ${r1(rc.h)} mm, Ec = ${r2(sec.emod)} MPa`
        : `Concrete f'c = ${r2(rc.fc)} MPa, circular D = ${r1(rc.h)} mm, Ec = ${r2(sec.emod)} MPa`;
    sec.fc = rc.fc;
    sec.fv = 0;
    sec.phi = rc.phiF;
    sec.note = 'Concrete: NZS 3101 strength by strain compatibility; shear by cl 9.3.9; deflection by Ie; crack control cl 2.4.4.';
    return { sec, rc, conc };
  }

  // Steel
  const fyo = inp.fyOverride;
  if (fyo < 0) throw new BeamError('Steel fy override must be 0 (auto) or a positive value.');
  sec.emod = eov > 0 ? eov : 200000;

  let fy = 0;
  let fyv = 0;
  let Aw = 0;
  const st = inp.sectionType;
  const ax = inp.axis.toLowerCase();

  if (st === 'UB' || st === 'UC' || st === 'PFC') {
    const s = findSteelSection(st, inp.designation);
    if (!s) throw new BeamError(`Steel ${st}: choose a designation.`);
    sec.area = s.A;
    let tv: number;
    if (axisY) {
      sec.inertia = s.Iy; sec.zmod = s.Zy; Aw = 2 * s.b * s.tf; tv = s.tf;
    } else {
      sec.inertia = s.Ix; sec.zmod = s.Zx; Aw = s.d * s.tw; tv = s.tw;
    }
    fy = steelFy(inp.sub, s.tf, fyo);
    fyv = steelFy(inp.sub, tv, fyo);
    const axd = axisY ? 'y-y (weak / flat)' : 'x-x (strong)';
    sec.desc = `${s.name} (${r1(s.d)} x ${r1(s.b)}, tf ${r1(s.tf)}, tw ${r1(s.tw)}), ${r2(s.mass)} kg/m, bending ${axd}, E = ${r2(sec.emod)} MPa`;
    sec.gam = gov > 0 ? gov : (s.mass * GRAV) / 1000 / (s.A * 1e-6);
  } else if (st === 'EA') {
    const s = findSteelSection('EA', inp.designation);
    if (!s) throw new BeamError('Steel EA: choose a designation.');
    sec.area = s.A;
    let axd: string;
    if (ax === 'u-u') { sec.inertia = s.Iu; sec.zmod = s.Zu; axd = 'u-u (major principal)'; }
    else if (ax === 'v-v') { sec.inertia = s.Iv; sec.zmod = s.Zv; axd = 'v-v (minor principal)'; }
    else { sec.inertia = s.Ix; sec.zmod = s.Zx; axd = 'x-x (parallel to a leg, Ix = Iy)'; }
    Aw = s.d * s.tf;
    fy = steelFy(inp.sub, s.tf, fyo);
    fyv = fy;
    sec.desc = `${s.name}, ${r2(s.mass)} kg/m, bending ${axd}, E = ${r2(sec.emod)} MPa`;
    sec.gam = gov > 0 ? gov : (s.mass * GRAV) / 1000 / (s.A * 1e-6);
  } else if (st === 'RHS / SHS') {
    if (b <= 0 || h <= 0 || t <= 0) throw new BeamError('RHS / SHS: enter b, h and wall thickness t (mm).');
    if (2 * t >= b || 2 * t >= h) throw new BeamError('RHS / SHS: wall thickness too large.');
    sec.area = b * h - (b - 2 * t) * (h - 2 * t);
    const Ix = (b * h ** 3 - (b - 2 * t) * (h - 2 * t) ** 3) / 12;
    const Iy = (h * b ** 3 - (h - 2 * t) * (b - 2 * t) ** 3) / 12;
    if (axisY) { sec.inertia = Iy; sec.zmod = Iy / (b / 2); Aw = 2 * b * t; }
    else { sec.inertia = Ix; sec.zmod = Ix / (h / 2); Aw = 2 * h * t; }
    fy = steelFy(inp.sub, t, fyo);
    fyv = fy;
    sec.desc = `${r1(b)} x ${r1(h)} x ${r1(t)} RHS/SHS (sharp-corner geometry), bending ${axisY ? 'y-y' : 'x-x'}, E = ${r2(sec.emod)} MPa`;
    sec.gam = gov > 0 ? gov : 78.5;
  } else if (st === 'CHS') {
    if (h <= 0 || t <= 0) throw new BeamError('CHS: enter D (h cell) and wall thickness t (mm).');
    if (2 * t >= h) throw new BeamError('CHS: wall thickness too large.');
    sec.area = (Math.PI / 4) * (h * h - (h - 2 * t) ** 2);
    sec.inertia = (Math.PI / 64) * (h ** 4 - (h - 2 * t) ** 4);
    sec.zmod = sec.inertia / (h / 2);
    Aw = sec.area / 2;
    fy = steelFy(inp.sub, t, fyo);
    fyv = fy;
    sec.desc = `${r1(h)} x ${r1(t)} CHS, E = ${r2(sec.emod)} MPa`;
    sec.gam = gov > 0 ? gov : 78.5;
  } else {
    sec.area = inp.customA;
    sec.inertia = inp.customI * 1e6;
    sec.zmod = inp.customZ * 1e3;
    if (sec.inertia <= 0 || sec.zmod <= 0) {
      throw new BeamError('Custom steel: enter A, I (10^6 mm4) and Z (10^3 mm3).');
    }
    Aw = 0;
    fy = steelFy(inp.sub, 0, fyo);
    fyv = fy;
    sec.desc = `Custom steel section, A = ${r1(sec.area)} mm2, E = ${r2(sec.emod)} MPa`;
    sec.gam = gov > 0 ? gov : 78.5;
  }

  sec.cdist = sec.inertia / sec.zmod;
  sec.fc = fy;
  sec.fv = 0.6 * fyv;
  sec.phi = 0.9;
  sec.mdPos = 0.9 * fy * sec.zmod * 1e-6;
  sec.mdNeg = sec.mdPos;
  sec.vd = Aw > 0 ? 0.9 * 0.6 * fyv * Aw * 1e-3 : 0;
  sec.note =
    'Steel: elastic Z, full lateral restraint assumed (no LTB); load through shear centre assumed ' +
    '(torsion of channels / angles, local buckling and unsymmetric bending not checked).';
  return { sec };
}

function materialProps(ctx: SectionContext): PropRow[] {
  const { sec, timber, conc } = ctx;
  const sup3 = '³';

  if (sec.kind === 'TIMBER' && timber) {
    return [
      { label: 'E  modulus of elasticity (MPa)', value: sec.emod, note: 'library value (override above)' },
      { label: `Unit weight (kN/m${sup3})`, value: sec.gam, note: 'design density x g' },
      { label: 'fb  bending, edge (MPa)', value: timber.fbE, note: 'bending about the strong axis' },
      { label: 'fb  bending, flat (MPa)', value: timber.fbF, note: 'flat use (weak axis)' },
      { label: 'fs  shear, edge (MPa)', value: timber.fsE, note: '' },
      { label: 'fs  shear, flat (MPa)', value: timber.fsF, note: '' },
      { label: `Design density (kg/m${sup3})`, value: timber.rho, note: timber.desc },
      { label: 'phi  strength reduction factor', value: timber.phi, note: 'NZS 3603 (sawn / glulam 0.8, LVL 0.9)' },
    ];
  }

  if (sec.kind === 'RC' && conc) {
    return [
      { label: 'Ec  modulus of elasticity (MPa)', value: sec.emod, note: "4700√f'c (rho/2300)^1.5  NZS 3101 cl 5.2.3(b)" },
      { label: `Unit weight (kN/m${sup3})`, value: sec.gam, note: 'reinforced concrete (override above)' },
      { label: "f'c  compressive strength (MPa)", value: conc.fc, note: 'from the sub-material' },
      { label: 'fr  modulus of rupture (MPa)', value: conc.fr, note: "0.6λ√f'c  (cracking moment, deflection)" },
      { label: 'ft  tensile strength (MPa)', value: conc.ft, note: "0.38λ√f'c  (lower bound)" },
      { label: 'alpha1  stress block', value: conc.a1, note: '0.85 (f\'c <= 55), min 0.75' },
      { label: 'beta1  stress block depth', value: conc.b1, note: "0.85 (f'c <= 30), min 0.65;  eps_cu = 0.003" },
      { label: 'phi  flexure (shear 0.75)', value: conc.phiF, note: 'NZS 3101 cl 2.3.2.2' },
    ];
  }

  return [
    { label: 'E  modulus of elasticity (MPa)', value: sec.emod, note: 'library value (override above)' },
    { label: `Unit weight (kN/m${sup3})`, value: sec.gam, note: 'section mass per metre / A' },
    { label: 'fy  yield stress used (MPa)', value: sec.fc, note: 'grade by thickness, or override' },
    { label: 'G  shear modulus (MPa)', value: 80000, note: '' },
    { label: `Density (kg/m${sup3})`, value: 7850, note: '' },
    { label: 'phi  strength reduction factor', value: sec.phi, note: 'NZS 3404 / AS 4100 bending and shear' },
  ];
}

// ---------------------------------------------------------------------------
// Finite element model
// ---------------------------------------------------------------------------

function solveBanded(ab: Float64Array, b: Float64Array, n: number, bw: number) {
  // Banded Gaussian elimination without pivoting (the stiffness matrix of a
  // supported beam is symmetric positive definite). Entry (i, j) is stored at
  // ab[i * w + (j - i + bw)].
  const w = 2 * bw + 1;
  let scl = 0;
  for (let i = 0; i < n; i += 1) scl = Math.max(scl, Math.abs(ab[i * w + bw]));

  for (let k = 0; k < n; k += 1) {
    const piv = ab[k * w + bw];
    if (Math.abs(piv) < 1e-10 * scl) throw new BeamError('The beam is unstable - add or check supports.');
    const last = Math.min(n - 1, k + bw);

    for (let i = k + 1; i <= last; i += 1) {
      const aik = ab[i * w + (k - i + bw)];
      if (aik === 0) continue;
      const f = aik / piv;
      for (let j = k; j <= last; j += 1) {
        ab[i * w + (j - i + bw)] -= f * ab[k * w + (j - k + bw)];
      }
      b[i] -= f * b[k];
    }
  }

  for (let i = n - 1; i >= 0; i -= 1) {
    let t = b[i];
    const last = Math.min(n - 1, i + bw);
    for (let j = i + 1; j <= last; j += 1) t -= ab[i * w + (j - i + bw)] * b[j];
    b[i] = t / ab[i * w + bw];
  }
}

function elemK(ei: number, L: number): number[][] {
  const c = ei / (L * L * L);
  return [
    [12 * c, 6 * L * c, -12 * c, 6 * L * c],
    [6 * L * c, 4 * L * L * c, -6 * L * c, 2 * L * L * c],
    [-12 * c, -6 * L * c, 12 * c, -6 * L * c],
    [6 * L * c, 2 * L * L * c, -6 * L * c, 4 * L * L * c],
  ];
}

const shape = (xi: number, L: number) => [
  1 - 3 * xi * xi + 2 * xi ** 3,
  L * (xi - 2 * xi * xi + xi ** 3),
  3 * xi * xi - 2 * xi ** 3,
  L * (-xi * xi + xi ** 3),
];

class Fem {
  xN: number[] = [];
  nE = 0;
  nn = 0;
  // supports
  sx: number[] = [];
  sFix: boolean[] = [];
  sNode: number[] = [];
  // loads (current factored values)
  lx1: number[] = [];
  lx2: number[] = [];
  lw1: number[] = [];
  lw2: number[] = [];
  px: number[] = [];
  pp: number[] = [];

  U = new Float64Array(0);
  F = new Float64Array(0);
  FE: number[][] = [];

  nodeAt(x: number): number {
    let best = 0;
    let bd = Infinity;
    this.xN.forEach((xn, i) => {
      const d = Math.abs(xn - x);
      if (d < bd) { bd = d; best = i; }
    });
    return best;
  }

  /** Assemble and solve with element stiffnesses EIe (kNm2); loads scaled by scl. */
  solve(EIe: number[], scl: number) {
    const nD = 2 * this.nn;
    const F = new Float64Array(nD);
    const FE: number[][] = Array.from({ length: this.nE }, () => [0, 0, 0, 0]);
    const gp = [-Math.sqrt(0.6), 0, Math.sqrt(0.6)];
    const gw = [5 / 9, 8 / 9, 5 / 9];

    for (let e = 0; e < this.nE; e += 1) {
      const xs = this.xN[e];
      const xe = this.xN[e + 1];
      const L = xe - xs;

      for (let j = 0; j < this.lx1.length; j += 1) {
        const a = Math.max(this.lx1[j], xs);
        const b = Math.min(this.lx2[j], xe);
        if (b - a <= 1e-10) continue;

        for (let g = 0; g < 3; g += 1) {
          const xx = (a + b) / 2 + (gp[g] * (b - a)) / 2;
          const wd =
            this.lw1[j] + ((this.lw2[j] - this.lw1[j]) * (xx - this.lx1[j])) / (this.lx2[j] - this.lx1[j]);
          const q = -wd * scl;
          const n = shape((xx - xs) / L, L);
          const wt = (gw[g] * (b - a)) / 2;
          for (let i = 0; i < 4; i += 1) FE[e][i] += n[i] * q * wt;
        }
      }
      for (let i = 0; i < 4; i += 1) F[2 * e + i] += FE[e][i];
    }

    for (let i = 0; i < this.px.length; i += 1) {
      F[2 * this.nodeAt(this.px[i])] -= this.pp[i] * scl;
    }

    const restr = new Array<boolean>(nD).fill(false);
    this.sNode = this.sx.map((x) => this.nodeAt(x));
    this.sNode.forEach((node, i) => {
      restr[2 * node] = true;
      if (this.sFix[i]) restr[2 * node + 1] = true;
    });

    const freeOf = new Int32Array(nD).fill(-1);
    const free: number[] = [];
    for (let i = 0; i < nD; i += 1) {
      if (!restr[i]) { freeOf[i] = free.length; free.push(i); }
    }

    const U = new Float64Array(nD);
    const nF = free.length;
    if (nF > 0) {
      const bw = 3;
      const w = 2 * bw + 1;
      const ab = new Float64Array(nF * w);
      const fr = new Float64Array(nF);
      for (let i = 0; i < nF; i += 1) fr[i] = F[free[i]];

      for (let e = 0; e < this.nE; e += 1) {
        const ke = elemK(EIe[e], this.xN[e + 1] - this.xN[e]);
        for (let i = 0; i < 4; i += 1) {
          const gi = freeOf[2 * e + i];
          if (gi < 0) continue;
          for (let j = 0; j < 4; j += 1) {
            const gj = freeOf[2 * e + j];
            if (gj < 0) continue;
            ab[gi * w + (gj - gi + bw)] += ke[i][j];
          }
        }
      }

      solveBanded(ab, fr, nF, bw);
      for (let i = 0; i < nF; i += 1) U[free[i]] = fr[i];
    }

    this.U = U;
    this.F = F;
    this.FE = FE;
    this.EI = EIe;
  }

  EI: number[] = [];

  /** Support reactions R = K u - F at the restrained DOFs. */
  reactions() {
    const Rv: number[] = [];
    const Rm: number[] = [];

    const rowSum = (node: number, dof: 0 | 1) => {
      let s = 0;
      for (const e of [node - 1, node]) {
        if (e < 0 || e >= this.nE) continue;
        const ke = elemK(this.EI[e], this.xN[e + 1] - this.xN[e]);
        const local = (e === node ? 0 : 2) + dof;
        for (let j = 0; j < 4; j += 1) s += ke[local][j] * this.U[2 * e + j];
      }
      return s - this.F[2 * node + dof];
    };

    this.sNode.forEach((node, i) => {
      Rv.push(rowSum(node, 0));
      Rm.push(this.sFix[i] ? rowSum(node, 1) : 0);
    });
    return { Rv, Rm };
  }

  /** Deflection (mm, +ve down) at 3 stations per element. */
  deflections(): number[] {
    const out: number[] = [];
    for (let e = 0; e < this.nE; e += 1) {
      const L = this.xN[e + 1] - this.xN[e];
      for (let g = 0; g < 3; g += 1) {
        const n = shape(g / 2, L);
        let v = 0;
        for (let i = 0; i < 4; i += 1) v += n[i] * this.U[2 * e + i];
        out.push(-v * 1000);
      }
    }
    return out;
  }

  /** V, M at 3 stations per element from the last solve (loads x1). */
  stations(): Station[] {
    const out: Station[] = [];

    for (let e = 0; e < this.nE; e += 1) {
      const xs = this.xN[e];
      const xe = this.xN[e + 1];
      const L = xe - xs;
      const ke = elemK(this.EI[e], L);
      let Fy1 = -this.FE[e][0];
      let M1 = -this.FE[e][1];
      for (let j = 0; j < 4; j += 1) {
        Fy1 += ke[0][j] * this.U[2 * e + j];
        M1 += ke[1][j] * this.U[2 * e + j];
      }
      const Vl = Fy1;
      const Ml = -M1;

      for (let g = 0; g < 3; g += 1) {
        const xl = (g / 2) * L;
        const xx = xs + xl;
        let Vx = Vl;
        let Mx = Ml + Vl * xl;

        for (let j = 0; j < this.lx1.length; j += 1) {
          const a = Math.max(this.lx1[j], xs);
          const b = Math.min(this.lx2[j], xe);
          if (b - a <= 1e-10) continue;

          const xp = Math.min(xx, b);
          const ss = xp - a;
          if (ss <= 0) continue;

          const sl = (this.lw2[j] - this.lw1[j]) / (this.lx2[j] - this.lx1[j]);
          const qa = -(this.lw1[j] + sl * (a - this.lx1[j]));
          const kq = -sl;
          const I1 = qa * ss + (kq * ss * ss) / 2;
          const I2 = (xx - a) * I1 - ((qa * ss * ss) / 2 + (kq * ss * ss * ss) / 3);
          Vx += I1;
          Mx += I2;
        }
        out.push({ x: xx, V: Vx, M: Mx, D: 0 });
      }
    }
    return out;
  }
}

// ---------------------------------------------------------------------------
// Reinforced concrete: strength, shear, deflection and serviceability
// ---------------------------------------------------------------------------

interface RCStrengthResult {
  MdPos: number; MdNeg: number; Vd: number; fv: number;
  cPos: number; cNeg: number; epsPos: number; epsNeg: number;
  Vc: number; Vs: number; Vn: number; d: number; Av: number; Avmin: number; s: number;
  rhoAct: number; rhoMin: number;
}

function rcStrength(rc: RCSec, legs: number, s: number): RCStrengthResult {
  const pos = nominalMoment(rc, true);
  const neg = nominalMoment(rc, false);
  const h = rc.h;
  const fc = rc.fc;
  const sq = Math.sqrt(fc);

  if (s <= 0) throw new BeamError('Enter the transverse bar spacing s (mm).');

  const dEff = [0, 0];
  const Ast = [0, 0];
  let bw: number;
  let Av: number;

  if (rc.shape === 'R') {
    bw = rc.b;
    [true, false].forEach((sag, q) => {
      let sy = 0;
      let sa = 0;
      for (let i = 0; i < rc.barY.length; i += 1) {
        const yy = sag ? rc.barY[i] : h - rc.barY[i];
        if (yy > h / 2) { sa += rc.barA[i]; sy += rc.barA[i] * yy; }
      }
      Ast[q] = sa;
      dEff[q] = sa > 0 ? sy / sa : 0;
    });
    Av = (legs * Math.PI * rc.tdia * rc.tdia) / 4;
  } else {
    bw = h;
    dEff[0] = 0.8 * h; dEff[1] = 0.8 * h;
    Ast[0] = rc.Asum / 2; Ast[1] = Ast[0];
    Av = (2 * Math.PI * rc.tdia * rc.tdia) / 4;
  }

  let best: { Vn: number; d: number; Vc: number; Vs: number; Avmin: number; } | null = null;

  for (let q = 0; q < 2; q += 1) {
    if (!(dEff[q] > 0 && Ast[q] > 0)) continue;
    const rhow = Ast[q] / (bw * dEff[q]);
    const vb = Math.min(0.2 * sq, 8, (0.07 + 10 * rhow) * sq);
    const Avmin = (Math.max(sq / 16, 0.35) * bw * s) / rc.fyt;
    const kdv = Av >= Avmin ? 1 : dEff[q] > 400 ? 0.7 : 1;
    const Vc = kdv * vb * bw * dEff[q] * 1e-3;
    const Vs = ((Av * rc.fyt * dEff[q]) / s) * 1e-3;
    const Vmax = Math.min(0.2 * fc, 8) * bw * dEff[q] * 1e-3;
    const Vn = Math.min(Vc + Vs, Vmax);
    if (!best || Vn < best.Vn) best = { Vn, d: dEff[q], Vc, Vs, Avmin };
  }
  if (!best) throw new BeamError('No tension reinforcement for shear.');

  let rhoAct = -1;
  let rhoMin = -1;
  if (rc.shape === 'R') {
    rhoAct = Ast[0] / (bw * dEff[0]);
    rhoMin = Math.max(sq / (4 * rc.fy), 1.4 / rc.fy);
  }

  return {
    MdPos: rc.phiF * pos.Mn, MdNeg: rc.phiF * neg.Mn, Vd: rc.phiV * best.Vn,
    fv: (best.Vc * 1000) / (bw * best.d),
    cPos: pos.c, cNeg: neg.c, epsPos: pos.epst, epsNeg: neg.epst,
    Vc: best.Vc, Vs: best.Vs, Vn: best.Vn, d: best.d, Av, Avmin: best.Avmin, s, rhoAct, rhoMin,
  };
}

/** SLS deflection with the effective second moment Ie, element by element. */
function rcDeflection(fem: Fem, rc: RCSec, EIg: number, Emod: number): number[] {
  const Mcr = ((rc.fr * rc.Ig) / (rc.h / 2)) * 1e-6;
  const Icrp = crackedSection(rc, true).Icr;
  const Icrn = crackedSection(rc, false).Icr;
  const EIr: number[] = new Array(fem.nE).fill(EIg);

  for (let it = 0; it < 60; it += 1) {
    fem.solve(EIr, 1);
    let maxrel = 0;

    for (let e = 0; e < fem.nE; e += 1) {
      const L = fem.xN[e + 1] - fem.xN[e];
      const Mm = (EIr[e] * (fem.U[2 * e + 3] - fem.U[2 * e + 1])) / L;
      const Ie = effectiveI(rc, Mm, Mm >= 0 ? Icrp : Icrn, Mcr);
      const relaxed = 0.5 * EIr[e] + 0.5 * (Emod * Ie * 1e-9);
      maxrel = Math.max(maxrel, Math.abs(relaxed / EIr[e] - 1));
      EIr[e] = relaxed;
    }
    if (maxrel < 1e-4) break;
  }

  fem.solve(EIr, 1);
  return fem.deflections();
}

function rcServiceability(
  rc: RCSec, sec: SecInfo, strength: RCStrengthResult, Mpos: number, Mneg: number, wlim: number,
): { sag: RCSide; hog: RCSide; bad: boolean } {
  const h = rc.h;
  const sq = Math.sqrt(rc.fc);
  const Mcr = ((rc.fr * rc.Ig) / (h / 2)) * 1e-6;
  const nmod = rc.Es / sec.emod;
  const lim04 = 0.4 * sq;
  let bad = false;

  const side = (sag: boolean): RCSide => {
    const Ms = Math.max(0, sag ? Mpos : Mneg);
    const { kd, Icr, Ast, dcen: dc, ymax } = crackedSection(rc, sag);
    const Ie = effectiveI(rc, Ms, Icr, Mcr);
    const row: RCSide = {
      Ig: rc.Ig, Icr, Mcr, Ms, Ie, As: Ast, d: dc, kd,
      fs: null, ft: null, spacing: null, sMax: null, width: null, status: '',
      phiMn: sag ? sec.mdPos : sec.mdNeg,
      c: sag ? strength.cPos : strength.cNeg,
      eps: sag ? strength.epsPos : strength.epsNeg,
    };

    if (Ms <= 1e-9) { row.status = 'no moment'; return row; }

    let fs: number;
    let kduse: number;
    if (Ms <= Mcr) {
      fs = dc > 0 ? (nmod * Ms * 1e6 * (dc - h / 2)) / rc.Ig : 0;
      kduse = h / 2;
    } else {
      fs = dc > kd ? (nmod * Ms * 1e6 * (dc - kd)) / Icr : 0;
      kduse = kd;
    }

    const cm = h - ymax;
    let layerN: number;
    let barSpacing: number;
    let cside: number;
    let dext: number;

    if (rc.shape === 'R') {
      layerN = sag ? rc.n1 : rc.nt;
      const layerD = sag ? rc.d1 : rc.dt;
      const edge = rc.cov + rc.tdia + layerD / 2;
      if (layerN >= 2) { barSpacing = (rc.b - 2 * edge) / (layerN - 1); cside = edge; }
      else { barSpacing = rc.b; cside = rc.b / 2; }
      dext = layerD;
    } else {
      layerN = rc.nc;
      barSpacing = 2 * rc.Rb * Math.sin(Math.PI / rc.nc);
      cside = barSpacing / 2;
      dext = rc.dc;
    }

    row.fs = fs;
    row.ft = (Ms * 1e6 * (h / 2)) / rc.Ig;

    if (layerN <= 0) {
      row.status = 'no tension bars';
      bad = true;
      return row;
    }

    const cc = cm - dext / 2;
    let gs = Math.sqrt((barSpacing / 2) ** 2 + cm ** 2);
    gs = Math.max(gs, Math.sqrt(cside ** 2 + cm ** 2));
    const beta = dc > kduse ? (h - kduse) / (dc - kduse) : 1;
    const w = ((2 * beta * fs) / rc.Es) * gs;
    const smax = fs > 0 ? Math.min((90000 - 2.5 * cc) / fs, 70000 / fs) : 1e9;

    row.spacing = barSpacing;
    row.sMax = smax;
    row.width = w;

    if (row.ft <= lim04) {
      row.status = 'OK (not req.)';
    } else {
      const okw = w <= wlim;
      const oks = barSpacing <= smax;
      if (okw && oks) row.status = 'OK';
      else {
        row.status = `FAIL ${[!okw ? 'width' : '', !oks ? 'spacing' : ''].join(' ').trim()}`;
        bad = true;
      }
    }
    return row;
  };

  return { sag: side(true), hog: side(false), bad };
}

// ---------------------------------------------------------------------------
// Load combinations
// ---------------------------------------------------------------------------

const compact = (v: number) => String(Number(v.toFixed(3)));

function describeCombo(id: string, f: number[]): string {
  const tags = ['G', 'Q', 'Eu', 'Wu', 'Su', 'Es', 'Ws', 'Ss'];
  let text = '';
  f.forEach((factor, i) => {
    if (factor === 0) return;
    if (text.length > 0) text += factor > 0 ? ' + ' : ' - ';
    else if (factor < 0) text = '-';
    text += compact(Math.abs(factor)) + tags[i];
  });
  return `${id}: ${text || '0'}`;
}

// ---------------------------------------------------------------------------
// Main
// ---------------------------------------------------------------------------

export function solveBeam(inp: BeamInput): BeamOutcome {
  try {
    return run(inp);
  } catch (error) {
    if (error instanceof BeamError) return { error: error.message };
    throw error;
  }
}

function run(inp: BeamInput): BeamResult {
  // ---- geometry
  const { leftCant: Lc1, rightCant: Lc2 } = inp;
  if (Lc1 < 0 || Lc2 < 0) throw new BeamError('Cantilever lengths cannot be negative.');
  if (inp.spans.some((s) => s < 0)) throw new BeamError('Span lengths cannot be negative.');

  const spans = inp.spans.filter((s) => s > 0);
  if (spans.length === 0) throw new BeamError('Enter at least one span length greater than zero.');

  const sx = [Lc1];
  spans.forEach((s, i) => sx.push(sx[i] + s));
  const nSup = sx.length;
  const Ltot = sx[nSup - 1] + Lc2;
  const sFix = sx.map((_, i) => !!inp.fixed[i]);

  // ---- material and section
  const ctx = resolveSection(inp);
  const sec = ctx.sec;
  const EIg = sec.emod * sec.inertia * 1e-9;
  const wSelf = inp.selfWeight ? sec.gam * sec.area * 1e-6 : 0;
  const props = materialProps(ctx);

  // ---- loads
  const pts: { x: number; p: number; kind: ActionKind }[] = [];
  inp.points.forEach((load, i) => {
    if (load.p === 0) return;
    if (load.x === null) throw new BeamError(`Point load P${i + 1} needs a position x.`);
    if (load.x < -TOL || load.x > Ltot + TOL) {
      throw new BeamError(`Point load P${i + 1} is outside the beam (0 to ${r2(Ltot)} m).`);
    }
    pts.push({ x: load.x, p: load.p, kind: load.kind });
  });

  const uds: { x1: number; x2: number; w1: number; w2: number; kind: ActionKind }[] = [];
  inp.dists.forEach((load, i) => {
    let { x1, x2, w1 } = load;
    let w2 = load.w2 === null ? w1 : load.w2;
    if (w1 === 0 && w2 === 0) return;
    if (x1 > x2) { [x1, x2] = [x2, x1]; [w1, w2] = [w2, w1]; }
    if (x2 - x1 <= TOL) throw new BeamError(`Distributed load W${i + 1}: x2 must be greater than x1.`);
    if (x1 < -TOL || x2 > Ltot + TOL) {
      throw new BeamError(`Distributed load W${i + 1} is outside the beam (0 to ${r2(Ltot)} m).`);
    }
    uds.push({ x1, x2, w1, w2, kind: load.kind });
  });
  if (wSelf > 0) uds.push({ x1: 0, x2: Ltot, w1: wSelf, w2: wSelf, kind: 'Dead' });

  // ---- mesh
  const keys = [0, Ltot, ...sx, ...pts.map((p) => p.x), ...uds.flatMap((u) => [u.x1, u.x2])];
  keys.sort((a, b) => a - b);
  const kk = [keys[0]];
  for (let i = 1; i < keys.length; i += 1) if (keys[i] - kk[kk.length - 1] > TOL) kk.push(keys[i]);

  const hmax = Ltot / NDIV;
  const xN = [kk[0]];
  for (let i = 0; i < kk.length - 1; i += 1) {
    const nsub = Math.floor((kk[i + 1] - kk[i]) / hmax - 1e-9) + 1;
    for (let j = 1; j <= nsub; j += 1) xN.push(kk[i] + ((kk[i + 1] - kk[i]) * j) / nsub);
  }
  if ((xN.length - 1) * 3 > MAXST) throw new BeamError('Too many elements for the chart tables.');

  const fem = new Fem();
  fem.xN = xN;
  fem.nE = xN.length - 1;
  fem.nn = xN.length;
  fem.sx = sx;
  fem.sFix = sFix;
  fem.px = pts.map((p) => p.x);
  fem.lx1 = uds.map((u) => u.x1);
  fem.lx2 = uds.map((u) => u.x2);

  // ---- combinations
  const present = new Array<boolean>(8).fill(false);
  pts.forEach((p) => { present[actionIndex(p.kind)] = true; });
  uds.forEach((u) => { present[actionIndex(u.kind)] = true; });

  let strength: RCStrengthResult | null = null;
  if (sec.kind === 'RC' && ctx.rc) {
    strength = rcStrength(ctx.rc, inp.legs, inp.tspacing);
    sec.mdPos = strength.MdPos;
    sec.mdNeg = strength.MdNeg;
    sec.vd = strength.Vd;
    sec.fv = strength.fv;
  }

  const results: ComboResult[] = [];
  let Mpos = 0, Mneg = 0, Vstar = 0, bestD = 0, bestCrack = -1;
  let gMp = '', gMn = '', gV = '', gD = '';
  let worst: { Mpos: number; Mneg: number; id: string } | null = null;
  const crackBad: string[] = [];
  const env: number[] = [];
  let envX: number[] = [];

  const evaluate = (factors: number[]) => {
    fem.pp = pts.map((p) => p.p * factors[actionIndex(p.kind)]);
    const udk = uds.map((u) => factors[actionIndex(u.kind)]);
    fem.lw1 = uds.map((u, i) => u.w1 * udk[i]);
    fem.lw2 = uds.map((u, i) => u.w2 * udk[i]);

    fem.solve(new Array(fem.nE).fill(EIg), 1);
    const { Rv, Rm } = fem.reactions();
    const stations = fem.stations();
    const defl = sec.kind === 'RC' && ctx.rc
      ? rcDeflection(fem, ctx.rc, EIg, sec.emod)
      : fem.deflections();
    stations.forEach((s, i) => { s.D = defl[i]; });

    let total = fem.pp.reduce((a, b) => a + b, 0);
    for (let i = 0; i < uds.length; i += 1) total += ((fem.lw1[i] + fem.lw2[i]) / 2) * (uds[i].x2 - uds[i].x1);
    return { Rv, Rm, stations, equilibrium: Rv.reduce((a, b) => a + b, 0) - total };
  };

  inp.combos.forEach((combo) => {
    const id = combo.id.trim();
    if (combo.g === null) throw new BeamError(`Enter a Dead factor for ${id}`);

    const f = new Array<number>(8).fill(0);
    f[0] = combo.g;
    const h = combo.state === 'ULS' ? 0 : 3;
    f[2 + h] = combo.e;
    f[3 + h] = combo.w;
    f[4 + h] = combo.s;

    let active = true;
    if (Math.abs(f[2 + h]) + Math.abs(f[3 + h]) + Math.abs(f[4 + h]) > 0) {
      active = [2, 3, 4].some((k) => Math.abs(f[k + h]) > 0 && present[k + h]);
    }

    if (combo.q === null) {
      if (active && present[1]) {
        throw new BeamError(
          `Enter the project Live combination factor for ${id}. See AS/NZS 1170.0 Table 4.1; the factor depends on occupancy and load type.`,
        );
      }
      f[1] = 0;
    } else {
      f[1] = combo.q;
    }

    const out: ComboResult = {
      id, state: combo.state, active, factors: f, description: describeCombo(id, f),
      stations: [], reactions: [], moments: [], Vmax: 0, Vmin: 0, Mmax: 0, Mmin: 0, Dmax: 0, Dmin: 0,
      xVmax: 0, xVmin: 0, xMmax: 0, xMmin: 0, xDmax: 0, xDmin: 0, equilibrium: 0, table: [0, 0, 0, 0],
    };
    results.push(out);
    if (!active) return;

    const ev = evaluate(f);
    out.stations = ev.stations;
    out.reactions = ev.Rv;
    out.moments = ev.Rm;
    out.equilibrium = ev.equilibrium;

    out.Vmax = -1e30; out.Vmin = 1e30; out.Mmax = -1e30; out.Mmin = 1e30; out.Dmax = -1e30; out.Dmin = 1e30;
    ev.stations.forEach((s) => {
      if (s.V > out.Vmax) { out.Vmax = s.V; out.xVmax = s.x; }
      if (s.V < out.Vmin) { out.Vmin = s.V; out.xVmin = s.x; }
      if (s.M > out.Mmax) { out.Mmax = s.M; out.xMmax = s.x; }
      if (s.M < out.Mmin) { out.Mmin = s.M; out.xMmin = s.x; }
      if (s.D > out.Dmax) { out.Dmax = s.D; out.xDmax = s.x; }
      if (s.D < out.Dmin) { out.Dmin = s.D; out.xDmin = s.x; }
    });
    (['Mmax', 'Mmin', 'Vmax', 'Vmin'] as const).forEach((k) => { if (Math.abs(out[k]) < 1e-7) out[k] = 0; });

    out.table = [
      Math.max(out.Vmax, -out.Vmin),
      Math.max(out.Mmax, 0),
      Math.max(-out.Mmin, 0),
      Math.max(out.Dmax, -out.Dmin),
    ];

    if (combo.state === 'ULS') {
      if (out.Mmax > Mpos) { Mpos = out.Mmax; gMp = id; }
      if (-out.Mmin > Mneg) { Mneg = -out.Mmin; gMn = id; }
      if (out.table[0] > Vstar) { Vstar = out.table[0]; gV = id; }
    } else {
      envX = ev.stations.map((s) => s.x);
      ev.stations.forEach((s, j) => {
        if (env[j] === undefined) env[j] = 0;
        if (Math.abs(s.D) > Math.abs(env[j])) env[j] = s.D;
      });
      if (out.table[3] > bestD || gD.length === 0) { bestD = out.table[3]; gD = id; }

      if (sec.kind === 'RC' && ctx.rc && strength) {
        const svc = rcServiceability(ctx.rc, sec, strength, out.Mmax, -out.Mmin, inp.crackLimit);
        if (svc.bad) crackBad.push(id);
        const width = Math.max(svc.sag.width ?? 0, svc.hog.width ?? 0);
        if (width >= bestCrack) { bestCrack = width; worst = { Mpos: out.Mmax, Mneg: -out.Mmin, id }; }
      }
    }
  });

  const activeList = results.filter((r) => r.active);
  if (activeList.length === 0) throw new BeamError('No load combination is active.');

  let chosen = results.findIndex((r) => r.active && r.id === inp.selected);
  if (chosen < 0) chosen = results.findIndex((r) => r.active);
  const sel = results[chosen];

  // ---- checks
  const k2 = inp.k2;
  if (k2 <= 0) throw new BeamError('Creep factor k2 must be greater than zero.');
  if (inp.limSpan <= 0 || inp.limCant <= 0) throw new BeamError('Deflection limits (L/n) must be greater than zero.');

  let dSpan = 0, dC1 = 0, dC2 = 0;
  envX.forEach((x, i) => {
    const d = Math.abs(env[i] ?? 0);
    if (x < sx[0] - TOL) dC1 = Math.max(dC1, d);
    else if (x > sx[nSup - 1] + TOL) dC2 = Math.max(dC2, d);
    else dSpan = Math.max(dSpan, d);
  });
  dSpan *= k2; dC1 *= k2; dC2 *= k2;

  const status = (u: number) => (u <= 1 ? 'OK' : 'FAIL');
  let allOk = true;
  let bad = '';
  const labels = sec.kind === 'TIMBER'
    ? ['Bending (+): M* vs phi.k.fb.Z (kNm)', 'Bending (-): M* vs phi.k.fb.Z (kNm)', 'Shear: V* vs phi.k.fs.(2/3)A (kN)',
      'fb  bending strength used (MPa)', 'fs  shear strength (MPa)']
    : sec.kind === 'RC'
      ? ['Bending (+): M* vs phi.Mn (kNm)', 'Bending (-): M* vs phi.Mn (kNm)', 'Shear: V* vs phi.(Vc+Vs) (kN)',
        "f'c  compressive strength (MPa)", 'vc  concrete shear stress (MPa)']
      : ['Bending (+): M* vs phi.fy.Z (kNm)', 'Bending (-): M* vs phi.fy.Z (kNm)', 'Shear: V* vs phi.0.6fy.Aw (kN)',
        'fy  yield stress used (MPa)', '0.6 fy  shear yield (MPa)'];

  const checks: CheckRow[] = [];
  const uBp = sec.mdPos > 0 ? Mpos / sec.mdPos : 0;
  const uBn = sec.mdNeg > 0 ? Mneg / sec.mdNeg : 0;
  checks.push({ label: labels[0], demand: Mpos, capacity: sec.mdPos, util: uBp, status: status(uBp) });
  checks.push({ label: labels[1], demand: Mneg, capacity: sec.mdNeg, util: uBn, status: status(uBn) });
  if (uBp > 1) { allOk = false; bad += 'bending(+) '; }
  if (uBn > 1) { allOk = false; bad += 'bending(-) '; }

  if (sec.vd > 0) {
    const uV = Vstar / sec.vd;
    checks.push({ label: labels[2], demand: Vstar, capacity: sec.vd, util: uV, status: status(uV) });
    if (uV > 1) { allOk = false; bad += 'shear '; }
  } else {
    checks.push({ label: labels[2], demand: Vstar, capacity: null, util: null, status: 'n/a' });
  }

  const Lsp = Math.max(...spans);
  const allowSp = (Lsp * 1000) / inp.limSpan;
  const uS = dSpan / allowSp;
  checks.push({ label: 'Span deflection vs L/n (mm)', demand: dSpan, capacity: allowSp, util: uS, status: status(uS) });
  if (uS > 1) { allOk = false; bad += 'span-deflection '; }

  if (Lc1 > 0 || Lc2 > 0) {
    const a1 = Lc1 > 0 ? (Lc1 * 1000) / inp.limCant : 0;
    const a2 = Lc2 > 0 ? (Lc2 * 1000) / inp.limCant : 0;
    const u1 = Lc1 > 0 ? dC1 / a1 : 0;
    const u2 = Lc2 > 0 ? dC2 / a2 : 0;
    const left = u1 >= u2;
    const u = left ? u1 : u2;
    checks.push({
      label: 'Cantilever deflection vs Lc/n (mm)', demand: left ? dC1 : dC2, capacity: left ? a1 : a2,
      util: u, status: status(u),
    });
    if (u > 1) { allOk = false; bad += 'cantilever-deflection '; }
  } else {
    checks.push({ label: 'Cantilever deflection vs Lc/n (mm)', demand: null, capacity: null, util: null, status: 'no cantilever' });
  }

  // ---- reinforced concrete report (worst serviceability combination)
  let rc: RCReport | null = null;
  if (sec.kind === 'RC' && ctx.rc && strength) {
    const w = worst ?? { Mpos: 0, Mneg: 0, id: '-' };
    const svc = rcServiceability(ctx.rc, sec, strength, w.Mpos, w.Mneg, inp.crackLimit);
    let notes = '';
    if (sec.warn) notes += `WARNING: ${sec.warn} `;
    if (strength.rhoAct >= 0 && strength.rhoAct < strength.rhoMin) {
      notes += 'Bottom steel ratio is below the NZS 3101 minimum (cl 9.3.8.2.1). ';
    }
    if (strength.Av < strength.Avmin) {
      notes += 'Transverse steel is below the minimum shear reinforcement (Av,min); vc reduced if d > 400 mm. ';
    }
    if (strength.s > 0.5 * strength.d) notes += 'Transverse spacing exceeds d/2 - check NZS 3101 cl 9.3.9.4. ';
    if (!notes) notes = 'Detailing: no warnings. Check bar anchorage, laps, min / max spacing and ductility separately.';

    rc = {
      sag: svc.sag, hog: svc.hog, comboId: w.id,
      rhoProv: strength.rhoAct >= 0 ? strength.rhoAct : null,
      rhoMin: strength.rhoAct >= 0 ? strength.rhoMin : null,
      Vc: strength.Vc, Vs: strength.Vs, phiVn: ctx.rc.phiV * strength.Vn, notes: notes.trim(),
    };
    if (crackBad.length > 0) {
      allOk = false;
      bad += `crack control (${crackBad.join(', ')}) `;
    }
  }

  const overall = allOk
    ? sec.vd > 0
      ? 'PASS - bending, shear and deflection checks satisfied'
      : 'PASS - bending and deflection satisfied (shear not checked)'
    : `FAIL - ${bad.trim()} exceeds limit`;

  // ---- governing values of the selected combination
  let maxM = sel.Mmax;
  let xM = sel.xMmax;
  if (-sel.Mmin > maxM) { maxM = -sel.Mmin; xM = sel.xMmin; }

  const governing: BeamResult['governing'] = [
    { label: 'Max shear V (kN)', value: sel.Vmax, x: sel.xVmax },
    { label: 'Min shear V (kN)', value: sel.Vmin, x: sel.xVmin },
    { label: 'Max sagging moment M (kNm)', value: sel.Mmax, x: sel.xMmax },
    { label: 'Max hogging moment M (kNm)', value: sel.Mmin, x: sel.xMmin },
    { label: 'Max downward deflection (mm)', value: sel.Dmax, x: sel.xDmax },
    { label: 'Max upward deflection (mm)', value: Math.max(0, -sel.Dmin), x: sel.xDmin },
    {
      label: 'Max bending stress M.c/I (MPa)',
      value: sec.cdist > 0 ? (maxM * 1e6 * sec.cdist) / sec.inertia : 'n/a',
      x: xM,
    },
  ];

  const f = sel.factors;
  return {
    supports: sx.map((x, i) => ({ x, fixed: sFix[i] })),
    length: Ltot,
    spans,
    leftCant: Lc1,
    rightCant: Lc2,
    elements: fem.nE,
    section: sec,
    EI: EIg,
    wSelf,
    props,
    combos: results,
    chosen,
    chosenFactors: f,
    chartLoads: {
      points: pts.map((p) => ({ x: p.x, p: p.p * f[actionIndex(p.kind)] })),
      dists: uds
        .filter((_, i) => !(wSelf > 0 && i === uds.length - 1))
        .map((u) => {
          const k = f[actionIndex(u.kind)];
          return { x1: u.x1, x2: u.x2, w1: u.w1 * k, w2: u.w2 * k };
        }),
      wSelf: wSelf * f[0],
    },
    governing,
    reactions: sx.map((x, i) => ({ x, R: sel.reactions[i], M: sFix[i] ? sel.moments[i] : null })),
    checks,
    fcLabel: labels[3],
    fcValue: sec.fc,
    fvLabel: labels[4],
    fvValue: sec.fv,
    phi: sec.phi,
    checkNote: sec.note,
    pass: allOk,
    overall,
    envelope: `Design envelope: ULS M+ ${gMp || '-'}, M- ${gMn || '-'}, shear ${gV || '-'}; SLS deflection ${gD || '-'}.`,
    rc,
    status: `OK - solved (${fem.nE} elements, ${nSup} supports; ${activeList.length} combinations)`,
  };
}
