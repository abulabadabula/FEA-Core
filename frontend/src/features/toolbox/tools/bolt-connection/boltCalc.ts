// Bolted steel beam connections to NZS 3404:1997 (Steel Structures Standard):
//
//   Fin plate   secondary beam web bolted to a fin plate welded to the web of the supporting member
//   Beam splice two beams end to end, bolted flange plates and web plates
//
// Calculation basis (clause numbers are those of NZS 3404.1:1997, which follows AS 4100):
//   9.3.2.1  bolt in shear         Vf = 0.62 fuf kr (nn Ac + nx Ao),  phi = 0.8
//   9.3.2.4  ply in bearing        Vb = 3.2 df tp fup <= ae tp fup,    phi = 0.9
//            ae = distance from the edge of the hole to the edge of the ply, measured in the
//            direction of the bolt force, plus half the bolt diameter
//   9.4      bolt group            elastic method: direct shear plus rotation about the centroid
//   9.6      minimum pitch / edge distance, maximum edge distance
//   9.1.9    block shear           lesser of 0.6 fu Anv + fy Agt and 0.6 fy Agv + fu Ant, phi = 0.75
//   5.11     plate in shear        Vv = 0.6 fy Ag,                      phi = 0.9
//   5.12     shear and bending     reduction of plate shear capacity when M* > 0.75 phi Ms
//   7.2      tension, net section  Nt = min(Ag fy, 0.85 kt An fu),      phi = 0.9
//
// Units: input in mm, kN, kNm, MPa. Every check reports a demand, a capacity and a ratio.
// The weld of the fin plate to the supporting member is not covered; neither is a coped beam.
// Verify the factors and clauses against the standard before relying on any result.

import { findSteelSection, type SteelSection } from '../beam-fea/steelSections';
import {
  findBoltGrade, findBoltSize, plateStrength, sectionStrength,
  type BoltGrade, type BoltSize,
} from './boltData';

export const PHI = { bolt: 0.8, ply: 0.9, member: 0.9, block: 0.75, rupture: 0.75 } as const;

export type ConnType = 'Fin plate' | 'Beam splice';
export const CONN_TYPES: ConnType[] = ['Fin plate', 'Beam splice'];

// ---------------------------------------------------------------------------
// Input and result types
// ---------------------------------------------------------------------------

export interface BoltInput {
  type: ConnType;
  /** design actions at the connection: shear (kN), moment (kNm, splice), axial (kN, + tension) */
  V: number; M: number; N: number;

  boltSize: string; boltGrade: string;
  /** threads in the shear plane (true) or the plain shank (false) */
  threadsInPlane: boolean;
  /** plate edges sheared / hand flame cut (1.75 df) instead of rolled / machine cut (1.5 df) */
  shearedEdges: boolean;

  /** the supported beam (fin plate) or the spliced beam */
  family: string; designation: string; grade: string;
  /** fin plate: the supporting member, used for the drawing and the depth check */
  supFamily: string; supDesignation: string;

  plateGrade: string;
  /** clearance allowed for the root fillet between plates and flanges */
  clr: number;
  /** set-back of the beam end from the support face (fin plate) / gap between beam ends (splice) */
  gap: number;

  // fin plate
  fpT: number; fpNr: number; fpNc: number; fpP: number; fpG: number; fpA1: number; fpE1: number; fpE2: number;

  // splice: flange plates
  spFlOuterT: number; spFlOuterB: number; spFlInner: boolean; spFlInnerT: number;
  spFlNrow: number; spFlNcol: number; spFlP: number; spFlG: number; spFlA1: number; spFlE2: number;
  // splice: web plates
  spWbBoth: boolean; spWbT: number;
  spWbNr: number; spWbNc: number; spWbPv: number; spWbPh: number; spWbA1: number; spWbE1: number; spWbE2: number;
}

export type CheckStatus = 'OK' | 'FAIL' | 'INFO';

export interface CheckRow {
  group: string;
  label: string;
  ref: string;
  /** demand, or the required minimum / the provided value for a maximum */
  demand: number;
  /** capacity, or the provided value for a minimum / the permitted maximum */
  capacity: number;
  unit: string;
  util: number;
  status: CheckStatus;
  note?: string;
}

export interface BoltRow {
  id: string;
  x: number; y: number;
  Fx: number; Fy: number; R: number;
  /** R / phi Vf */
  shear: number;
  /** utilisation of each ply in bearing / tear-out */
  bearing: number[];
}

export interface PlyReport {
  name: string; t: number;
  maxUtil: number; atBolt: string;
  demand: number; phiVb: number; ae: number;
}

export interface GroupReport {
  title: string;
  n: number;
  V: number; N: number; M: number; ex: number; Ip: number;
  phiVf: number; kr: number; planes: number;
  maxR: number; maxShear: number;
  plies: PlyReport[];
  bolts: BoltRow[];
}

export interface SecDims { name: string; family: string; d: number; b: number; tf: number; tw: number }

export interface FinGeometry {
  beam: SecDims; sup: SecDims;
  gap: number; t: number; hp: number; Lp: number;
  /** bolt centres: x from the weld line, y from the beam mid-depth (up +) */
  bolts: { x: number; y: number }[];
  nr: number; nc: number; p: number; g: number; a1: number; e1: number; e2: number; ex: number;
  df: number; dh: number;
}

export interface SpliceGeometry {
  beam: SecDims;
  gap: number;
  /** flange plates */
  outerT: number; outerB: number; inner: boolean; innerT: number; innerB: number;
  fNrow: number; fNcol: number; fP: number; fG: number; fA1: number; fE2: number; fHalf: number;
  /** web plates */
  both: boolean; wT: number; hwp: number;
  wNr: number; wNc: number; wPv: number; wPh: number; wA1: number; wE1: number; wE2: number; wHalf: number;
  df: number; dh: number;
}

export interface BoltResult {
  type: ConnType;
  title: string;
  sectionDesc: string;
  boltDesc: string;
  checks: CheckRow[];
  groups: GroupReport[];
  summary: { label: string; value: string }[];
  maxUtil: number;
  governing: string;
  pass: boolean;
  overall: string;
  notes: string[];
  fin?: FinGeometry;
  splice?: SpliceGeometry;
}

export type BoltOutcome = BoltResult | { error: string };
export const isBoltError = (o: BoltOutcome): o is { error: string } => 'error' in o;

// ---------------------------------------------------------------------------
// Bolt capacities, bearing, block shear
// ---------------------------------------------------------------------------

/** Reduction factor for the length of a bolted lap connection (NZS 3404 Table 9.3.2.1). */
export const krFactor = (Lj: number) => (Lj <= 300 ? 1 : Lj >= 1300 ? 0.75 : 1.075 - Lj / 4000);

interface ShearCaps { kr: number; planes: number; Vf: number; phiVf: number; Ntf: number }

function boltShear(size: BoltSize, grade: BoltGrade, threadsInPlane: boolean, planes: number, Lj: number): ShearCaps {
  const kr = krFactor(Lj);
  const area = threadsInPlane ? size.Ac : (Math.PI * size.df ** 2) / 4;
  const Vf = (0.62 * grade.fuf * kr * area * planes) / 1000;
  return { kr, planes, Vf, phiVf: PHI.bolt * Vf, Ntf: (size.As * grade.fuf) / 1000 };
}

/** Ply bearing capacity (kN) for the distance ae (Infinity when no free edge is in the way). */
function bearing(size: BoltSize, t: number, fu: number, ae: number) {
  const Vb = (Math.min(3.2 * size.df, ae) * t * fu) / 1000;
  return PHI.ply * Vb;
}

interface BlockIn {
  t: number; fy: number; fu: number;
  nShear: number; Lv: number; holesV: number; Lt: number; holesT: number; dh: number;
}

/** Block shear: lesser of the two failure modes, kN (before phi). */
function blockShear(b: BlockIn): number {
  const Agv = b.nShear * b.Lv * b.t;
  const Anv = b.nShear * (b.Lv - b.holesV * b.dh) * b.t;
  const Agt = b.Lt * b.t;
  const Ant = (b.Lt - b.holesT * b.dh) * b.t;
  return Math.min(0.6 * b.fu * Anv + b.fy * Agt, 0.6 * b.fy * Agv + b.fu * Ant) / 1000;
}

// ---------------------------------------------------------------------------
// Bolt group, elastic method with a free-edge search for tear-out
// ---------------------------------------------------------------------------

interface Seg { x1: number; y1: number; x2: number; y2: number }

interface PlyDef {
  name: string;
  t: number; fu: number;
  /** +1: the ply receives the force the bolts put on the beam; -1: the reaction */
  sign: 1 | -1;
  /** fraction of the bolt force that goes through this ply (double shear: 0.5 per plate) */
  share: number;
  /** free edges that a bolt can tear out toward */
  edges: Seg[];
}

/** Distance along the ray from (px, py) in direction (ux, uy) to the nearest segment. */
function rayToEdges(px: number, py: number, ux: number, uy: number, edges: Seg[]): number {
  let best = Infinity;
  for (const e of edges) {
    const qx = e.x2 - e.x1;
    const qy = e.y2 - e.y1;
    const den = ux * qy - uy * qx;
    if (Math.abs(den) < 1e-12) continue;
    const ax = e.x1 - px;
    const ay = e.y1 - py;
    const s = (ax * qy - ay * qx) / den;
    const w = (ax * uy - ay * ux) / den;
    if (s >= -1e-9 && w >= -1e-9 && w <= 1 + 1e-9) best = Math.min(best, Math.max(s, 0));
  }
  return best;
}

interface GroupIn {
  title: string;
  pts: { x: number; y: number }[];
  /** shear (kN), axial (kN, + tension), moment about the centroid (kNm, worst direction) */
  V: number; N: number; M: number;
  ex: number;
  size: BoltSize;
  caps: ShearCaps;
  plies: PlyDef[];
}

function analyseGroup(g: GroupIn): GroupReport {
  const n = g.pts.length;
  const cx = g.pts.reduce((s, p) => s + p.x, 0) / n;
  const cy = g.pts.reduce((s, p) => s + p.y, 0) / n;
  const Ip = g.pts.reduce((s, p) => s + (p.x - cx) ** 2 + (p.y - cy) ** 2, 0);
  const Vn = g.V * 1000;
  const Nn = g.N * 1000;
  const Mn = g.M * 1e6;

  const best = g.plies.map(() => ({ util: -1, atBolt: '', demand: 0, phiVb: 0, ae: Infinity }));
  const bolts: BoltRow[] = [];

  g.pts.forEach((p, i) => {
    const rx = p.x - cx;
    const ry = p.y - cy;
    // force the bolt puts on the beam: direct shear and axial, plus rotation about the centroid
    const Fx = -Nn / n + (Ip > 0 ? (Mn * ry) / Ip : 0);
    const Fy = Vn / n - (Ip > 0 ? (Mn * rx) / Ip : 0);
    const Rn = Math.hypot(Fx, Fy);
    const R = Rn / 1000;
    const id = String(i + 1);

    const bearingUtil = g.plies.map((ply, k) => {
      const ux = Rn > 0 ? (ply.sign * Fx) / Rn : 0;
      const uy = Rn > 0 ? (ply.sign * Fy) / Rn : 0;
      const s = Rn > 0 ? rayToEdges(p.x, p.y, ux, uy, ply.edges) : Infinity;
      const ae = Number.isFinite(s) ? Math.max(0, s - g.size.dh / 2 + g.size.df / 2) : Infinity;
      const phiVb = bearing(g.size, ply.t, ply.fu, ae);
      const demand = R * ply.share;
      const util = phiVb > 0 ? demand / phiVb : demand > 0 ? Infinity : 0;
      if (util > best[k].util) best[k] = { util, atBolt: id, demand, phiVb, ae };
      return util;
    });

    bolts.push({
      id, x: p.x - cx, y: p.y - cy, Fx: Fx / 1000, Fy: Fy / 1000, R,
      shear: g.caps.phiVf > 0 ? R / g.caps.phiVf : Infinity, bearing: bearingUtil,
    });
  });

  const maxR = Math.max(...bolts.map((b) => b.R));
  return {
    title: g.title, n, V: g.V, N: g.N, M: g.M, ex: g.ex, Ip,
    phiVf: g.caps.phiVf, kr: g.caps.kr, planes: g.caps.planes,
    maxR, maxShear: Math.max(...bolts.map((b) => b.shear)),
    plies: g.plies.map((ply, k) => ({
      name: ply.name, t: ply.t, maxUtil: Math.max(best[k].util, 0), atBolt: best[k].atBolt,
      demand: best[k].demand, phiVb: best[k].phiVb, ae: best[k].ae,
    })),
    bolts,
  };
}

// ---------------------------------------------------------------------------
// Check table builder
// ---------------------------------------------------------------------------

class Checks {
  rows: CheckRow[] = [];

  private push(row: Omit<CheckRow, 'util' | 'status'> & { util: number; ok: boolean }) {
    const { ok, ...rest } = row;
    this.rows.push({ ...rest, status: ok ? 'OK' : 'FAIL' });
  }

  /** demand against capacity */
  cap(group: string, label: string, ref: string, demand: number, capacity: number, unit: string, note?: string) {
    const util = capacity > 0 ? demand / capacity : demand > 0 ? Infinity : 0;
    this.push({ group, label, ref, demand, capacity, unit, util, ok: util <= 1 + 1e-9, note });
  }

  /** required minimum against the provided value */
  min(group: string, label: string, ref: string, required: number, provided: number, unit = 'mm') {
    const util = provided > 0 ? required / provided : Infinity;
    this.push({ group, label, ref, demand: required, capacity: provided, unit, util, ok: provided >= required - 1e-9 });
  }

  /** provided value against the permitted maximum */
  max(group: string, label: string, ref: string, provided: number, limit: number, unit = 'mm') {
    const util = limit > 0 ? provided / limit : Infinity;
    this.push({ group, label, ref, demand: provided, capacity: limit, unit, util, ok: provided <= limit + 1e-9 });
  }

  info(group: string, label: string, ref: string, note: string) {
    this.rows.push({ group, label, ref, demand: 0, capacity: 0, unit: '', util: 0, status: 'INFO', note });
  }
}

// ---------------------------------------------------------------------------
// Shared helpers
// ---------------------------------------------------------------------------

const dims = (s: SteelSection): SecDims => ({ name: s.name, family: s.kind, d: s.d, b: s.b, tf: s.tf, tw: s.tw });

const isCount = (v: number) => Number.isInteger(v) && v >= 1 && v <= 12;
const isPos = (v: number) => Number.isFinite(v) && v > 0;
const isNonNeg = (v: number) => Number.isFinite(v) && v >= 0;

function validateCommon(i: BoltInput): string | null {
  if (!Number.isFinite(i.V) || i.V < 0) return 'Shear V* must be zero or positive.';
  if (!Number.isFinite(i.N)) return 'Axial force N* must be a number (+ve tension).';
  if (!isNonNeg(i.clr) || !isNonNeg(i.gap)) return 'Gap and clearance must be zero or positive.';
  return null;
}

// ---------------------------------------------------------------------------
// Fin plate connection
// ---------------------------------------------------------------------------

function solveFinPlate(
  inp: BoltInput, size: BoltSize, grade: BoltGrade, sec: SteelSection, sup: SteelSection,
): BoltOutcome {
  const { fpT: t, fpNr: nr, fpNc: nc, fpP: p, fpG: g, fpA1: a1, fpE1: e1, fpE2: e2, gap } = inp;
  if (!isPos(t)) return { error: 'Fin plate thickness must be positive.' };
  if (!isCount(nr) || !isCount(nc) || nc > 2) return { error: 'Bolt rows must be 1 to 12 and bolt columns 1 or 2.' };
  if (![p, g, a1, e1, e2].every(isPos)) return { error: 'Pitch, gauge and the distances a1, e1, e2 must be positive.' };
  if (a1 <= gap) return { error: 'The first bolt column must be beyond the beam end: a1 must exceed the gap.' };

  const V = inp.V;
  const N = inp.N;
  const hw = sec.d - 2 * sec.tf;
  const hp = 2 * e1 + (nr - 1) * p;
  const Lp = a1 + (nc - 1) * g + e2;
  const ex = a1 + ((nc - 1) * g) / 2;
  const plate = plateStrength(inp.plateGrade, t);
  const web = sectionStrength(inp.grade, sec.tw);
  const ef = inp.shearedEdges ? 1.75 : 1.5;
  const Lj = Math.max((nr - 1) * p, (nc - 1) * g);
  const caps = boltShear(size, grade, inp.threadsInPlane, 1, Lj);
  const { df, dh } = size;

  const pts: { x: number; y: number }[] = [];
  for (let c = 0; c < nc; c += 1) {
    for (let r = 0; r < nr; r += 1) pts.push({ x: a1 + c * g, y: ((nr - 1) / 2 - r) * p });
  }

  const plateEdges: Seg[] = [
    { x1: 0, y1: hp / 2, x2: Lp, y2: hp / 2 },
    { x1: 0, y1: -hp / 2, x2: Lp, y2: -hp / 2 },
    { x1: Lp, y1: -hp / 2, x2: Lp, y2: hp / 2 },
  ];
  const webEdges: Seg[] = [{ x1: gap, y1: -hw / 2, x2: gap, y2: hw / 2 }];

  const group = analyseGroup({
    title: 'Bolt group: supported beam web to fin plate',
    pts, V, N, M: (V * ex) / 1000, ex, size, caps,
    plies: [
      { name: `Beam web (${sec.tw} mm)`, t: sec.tw, fu: web.fu, sign: 1, share: 1, edges: webEdges },
      { name: `Fin plate (${t} mm)`, t, fu: plate.fu, sign: -1, share: 1, edges: plateEdges },
    ],
  });

  const c = new Checks();
  const D = 'Detailing';
  if (nr > 1) c.min(D, 'Bolt pitch p', 'cl 9.6.1', 2.5 * df, p);
  if (nc > 1) c.min(D, 'Bolt gauge g', 'cl 9.6.1', 2.5 * df, g);
  c.min(D, 'Fin plate end distance e1 (top and bottom)', 'cl 9.6.2', ef * df, e1);
  c.min(D, 'Fin plate edge distance e2 (free end)', 'cl 9.6.2', ef * df, e2);
  c.min(D, 'Beam web end distance (a1 - gap, sawn end)', 'cl 9.6.2', 1.5 * df, a1 - gap);
  c.max(D, 'Fin plate max edge distance (e1, e2)', 'cl 9.6.4', Math.max(e1, e2), Math.min(12 * t, 150));
  c.max(D, 'Plate height + clearance to flanges', 'practice', hp + 2 * inp.clr, hw);
  c.min(D, 'Number of bolts', 'practice', 2, nr * nc, 'no.');
  // The fin plate is welded to the supporting member's web, so it must fit between that member's flanges.
  c.max(D, 'Plate height + clearance within supporting web (clear of flanges)', 'practice',
    hp + 2 * inp.clr, sup.d - 2 * sup.tf, 'mm');
  if (sec.d > sup.d - 2 * sup.tf) {
    c.info(D, 'Supported beam deeper than clear depth between supporting flanges', 'practice',
      'The beam flanges are coped back and the web notched to clear the supporting flanges (shown in the drawings); the cope is not designed here.');
  }

  const B = 'Bolt group';
  c.cap(B, 'Bolt in shear (most loaded bolt)', 'cl 9.3.2.1', group.maxR, caps.phiVf, 'kN',
    `${size.name} ${grade.name}, ${inp.threadsInPlane ? 'threads in' : 'threads excluded from'} the shear plane, kr = ${caps.kr.toFixed(3)}`);
  group.plies.forEach((ply) => {
    c.cap(B, `Bearing / tear-out: ${ply.name}`, 'cl 9.3.2.4', ply.demand, ply.phiVb, 'kN',
      `bolt ${ply.atBolt}, ae = ${Number.isFinite(ply.ae) ? ply.ae.toFixed(1) : 'no free edge'}`);
  });

  const F = 'Fin plate';
  const phiVv = (PHI.member * 0.6 * plate.fy * hp * t) / 1000;
  const phiMs = (PHI.member * plate.fy * t * hp * hp) / 4 / 1e6;
  const Mstar = (V * ex) / 1000;
  const ms = phiMs > 0 ? Mstar / phiMs : Infinity;
  const phiVvm = ms <= 0.75 ? phiVv : phiVv * Math.max(0, 2.2 - 1.6 * ms);
  c.cap(F, 'Plate shear yield', 'cl 5.11, 5.12', V, phiVvm, 'kN',
    ms > 0.75 ? 'reduced for combined shear and bending' : undefined);
  c.cap(F, 'Plate shear rupture, net section', 'practice', V,
    (PHI.rupture * 0.6 * plate.fu * (hp - nr * dh) * t) / 1000, 'kN');
  c.cap(F, 'Plate bending at the weld line, M* = V* e', 'cl 5.2', Mstar, phiMs, 'kNm', `e = ${ex} mm`);
  const Rbs = blockShear({
    t, fy: plate.fy, fu: plate.fu, nShear: 1, Lv: (nr - 1) * p + e1, holesV: nr - 0.5,
    Lt: (nc - 1) * g + e2, holesT: nc - 0.5, dh,
  });
  c.cap(F, 'Plate block shear', 'cl 9.1.9', V, PHI.block * Rbs, 'kN');

  const W = 'Supported beam';
  c.cap(W, 'Beam web shear rupture along the bolt line', 'practice', V,
    (PHI.rupture * 0.6 * web.fu * sec.tw * (hp - nr * dh)) / 1000, 'kN');

  return finish({
    type: 'Fin plate', title: 'Fin plate shear connection', sec, size, grade, c, groups: [group],
    summary: [
      { label: 'Fin plate (height x length x t)', value: `${hp} x ${Lp} x ${t} mm, grade ${inp.plateGrade}` },
      { label: 'Eccentricity e, weld line to bolt centroid', value: `${ex} mm` },
      { label: 'Bolt group moment M = V* e', value: `${Mstar.toFixed(2)} kNm` },
      { label: 'Plate fy | fu', value: `${plate.fy} | ${plate.fu} MPa` },
      { label: 'Beam web fy | fu', value: `${web.fy} | ${web.fu} MPa` },
      { label: 'Joint length Lj | kr', value: `${Lj} mm | ${caps.kr.toFixed(3)}` },
    ],
    notes: [
      'The reaction V* is taken to act at the support face. The bolt group carries V* with an eccentricity e to its centroid, and the fin plate is checked for V* with M* = V* e at the weld line.',
      'Not covered: the weld of the fin plate to the supporting member, local capacity of the supporting web, lateral buckling of a long fin plate, a coped beam, and the beam itself.',
    ],
    fin: {
      beam: dims(sec), sup: dims(sup), gap, t, hp, Lp,
      bolts: pts.map((q) => ({ x: q.x, y: q.y })), nr, nc, p, g, a1, e1, e2, ex, df, dh,
    },
  });
}

// ---------------------------------------------------------------------------
// Beam splice
// ---------------------------------------------------------------------------

function solveSplice(
  inp: BoltInput, size: BoltSize, grade: BoltGrade, sec: SteelSection,
): BoltOutcome {
  const {
    spFlOuterT: tfo, spFlOuterB: bfo, spFlInner: inner, spFlInnerT: tfi,
    spFlNrow: nrow, spFlNcol: ncol, spFlP: pf, spFlG: gf, spFlA1: aF1, spFlE2: eF2,
    spWbBoth: both, spWbT: twp, spWbNr: nr, spWbNc: nc, spWbPv: pv, spWbPh: ph,
    spWbA1: aW1, spWbE1: eW1, spWbE2: eW2, gap,
  } = inp;

  if (![tfo, bfo, twp].every(isPos) || (inner && !isPos(tfi))) return { error: 'Plate thicknesses and the outer plate width must be positive.' };
  if (!isCount(nrow) || !isCount(ncol) || !isCount(nr) || !isCount(nc)) return { error: 'Bolt row and column counts must be whole numbers from 1 to 12.' };
  if (inner && nrow % 2 !== 0) return { error: 'With inner flange plates use an even number of flange bolt rows.' };
  if (![pf, gf, aF1, eF2, pv, ph, aW1, eW1, eW2].every(isPos)) return { error: 'All bolt pitches, gauges and distances must be positive.' };

  const { d, b, tf, tw } = sec;
  const { df, dh } = size;
  const V = inp.V;
  const M = Math.abs(inp.M);
  const N = Math.abs(inp.N);
  const hw = d - 2 * tf;
  const Af = b * tf;
  const Aweb = sec.A - 2 * Af;
  const Iw = (tw * hw ** 3) / 12;
  const Mw = (M * Iw) / sec.Ix;
  const Mf = M - Mw;
  const Ff = (Mf * 1e6) / (d - tf) / 1000 + (N * Af) / sec.A;
  const Nw = (N * Aweb) / sec.A;

  const fl = sectionStrength(inp.grade, tf);
  const wb = sectionStrength(inp.grade, tw);
  const po = plateStrength(inp.plateGrade, tfo);
  const pi = plateStrength(inp.plateGrade, inner ? tfi : tfo);
  const pw = plateStrength(inp.plateGrade, twp);
  const ef = inp.shearedEdges ? 1.75 : 1.5;
  const rc = inp.clr;

  const bi = (b - tw) / 2 - rc;
  if (inner && bi <= 0) return { error: 'No room for inner flange plates beside the web: reduce the root clearance.' };

  // ---- flange splice ----
  const nF = nrow * ncol;
  const planesF = inner ? 2 : 1;
  const LjF = (ncol - 1) * pf;
  const capsF = boltShear(size, grade, inp.threadsInPlane, planesF, LjF);
  const Fb = Ff / nF;
  const aeFlange = aF1 - dh / 2 + df / 2;
  const aePlate = eF2 - dh / 2 + df / 2;
  const yMax = ((nrow - 1) / 2) * gf;
  const yMin = nrow % 2 === 0 ? gf / 2 : 0;

  // ---- web splice ----
  const hwp = 2 * eW1 + (nr - 1) * pv;
  const xEnd = gap / 2 + aW1 + (nc - 1) * ph + eW2;
  const exW = gap / 2 + aW1 + ((nc - 1) * ph) / 2;
  const nPl = both ? 2 : 1;
  const LjW = Math.max((nr - 1) * pv, (nc - 1) * ph);
  const capsW = boltShear(size, grade, inp.threadsInPlane, nPl, LjW);
  const MgW = Mw + (V * exW) / 1000;

  const wpts: { x: number; y: number }[] = [];
  for (let cI = 0; cI < nc; cI += 1) {
    for (let r = 0; r < nr; r += 1) wpts.push({ x: gap / 2 + aW1 + cI * ph, y: ((nr - 1) / 2 - r) * pv });
  }
  const groupW = analyseGroup({
    title: 'Web splice bolt group (one side of the joint)',
    pts: wpts, V, N: Nw, M: MgW, ex: exW, size, caps: capsW,
    plies: [
      {
        name: `Beam web (${tw} mm)`, t: tw, fu: wb.fu, sign: 1, share: 1,
        edges: [{ x1: gap / 2, y1: -hw / 2, x2: gap / 2, y2: hw / 2 }],
      },
      {
        name: `Web plate (${twp} mm)`, t: twp, fu: pw.fu, sign: -1, share: both ? 0.5 : 1,
        edges: [
          { x1: -xEnd, y1: hwp / 2, x2: xEnd, y2: hwp / 2 },
          { x1: -xEnd, y1: -hwp / 2, x2: xEnd, y2: -hwp / 2 },
          { x1: xEnd, y1: -hwp / 2, x2: xEnd, y2: hwp / 2 },
        ],
      },
    ],
  });

  const c = new Checks();
  const DF = 'Detailing: flange splice';
  if (ncol > 1) c.min(DF, 'Flange bolt pitch', 'cl 9.6.1', 2.5 * df, pf);
  if (nrow > 1) c.min(DF, 'Flange bolt gauge', 'cl 9.6.1', 2.5 * df, gf);
  c.min(DF, 'Beam flange end distance (sawn end)', 'cl 9.6.2', 1.5 * df, aF1);
  c.min(DF, 'Flange plate end distance', 'cl 9.6.2', ef * df, eF2);
  c.min(DF, 'Beam flange edge distance (rolled edge)', 'cl 9.6.2', 1.25 * df, b / 2 - yMax);
  c.min(DF, 'Outer plate edge distance', 'cl 9.6.2', ef * df, bfo / 2 - yMax);
  if (inner) {
    c.min(DF, 'Inner plate edge distance, flange tip side', 'cl 9.6.2', ef * df, b / 2 - yMax);
    c.min(DF, 'Inner plate edge distance, web side', 'cl 9.6.2', ef * df, yMin - (tw / 2 + rc));
  }
  c.max(DF, 'Flange plate max edge / end distance', 'cl 9.6.4', Math.max(eF2, bfo / 2 - yMax),
    Math.min(12 * Math.min(tfo, inner ? tfi : tfo), 150));
  c.max(DF, 'Bolt pitch, compression plate stability', 'cl 9.6.3', pf, 12 * Math.min(tfo, inner ? tfi : tf));
  c.max(DF, 'Outer plate width within the flange', 'practice', bfo, b);

  const DW = 'Detailing: web splice';
  if (nr > 1) c.min(DW, 'Web bolt pitch (vertical)', 'cl 9.6.1', 2.5 * df, pv);
  if (nc > 1) c.min(DW, 'Web bolt pitch (horizontal)', 'cl 9.6.1', 2.5 * df, ph);
  c.min(DW, 'Beam web end distance (sawn end)', 'cl 9.6.2', 1.5 * df, aW1);
  c.min(DW, 'Web plate end distance (vertical)', 'cl 9.6.2', ef * df, eW1);
  c.min(DW, 'Web plate end distance (free end)', 'cl 9.6.2', ef * df, eW2);
  c.max(DW, 'Web plate max edge distance', 'cl 9.6.4', Math.max(eW1, eW2), Math.min(12 * twp, 150));
  c.max(DW, 'Web plate height + clearance to flanges', 'practice', hwp + 2 * rc, hw);

  const FB = 'Flange bolts';
  c.cap(FB, 'Bolt in shear', 'cl 9.3.2.1', Fb, capsF.phiVf, 'kN',
    `${nF} bolts per flange per side, ${planesF === 2 ? 'double' : 'single'} shear, kr = ${capsF.kr.toFixed(3)}`);
  c.cap(FB, 'Bearing / tear-out: beam flange', 'cl 9.3.2.4', Fb, bearing(size, tf, fl.fu, aeFlange), 'kN', `ae = ${aeFlange.toFixed(1)} (beam end)`);
  c.cap(FB, 'Bearing / tear-out: outer plate', 'cl 9.3.2.4', Fb * (inner ? 0.5 : 1), bearing(size, tfo, po.fu, aePlate), 'kN', `ae = ${aePlate.toFixed(1)} (plate end)`);
  if (inner) c.cap(FB, 'Bearing / tear-out: inner plate', 'cl 9.3.2.4', Fb * 0.5, bearing(size, tfi, pi.fu, aePlate), 'kN', `ae = ${aePlate.toFixed(1)} (plate end)`);

  const FP = 'Flange plates and flange';
  const AgO = bfo * tfo;
  const AnO = (bfo - nrow * dh) * tfo;
  const AgI = inner ? 2 * bi * tfi : 0;
  const AnI = inner ? 2 * (bi - (nrow / 2) * dh) * tfi : 0;
  const NtPlates =
    PHI.member * (Math.min(AgO * po.fy, 0.85 * AnO * po.fu) + (inner ? Math.min(AgI * pi.fy, 0.85 * AnI * pi.fu) : 0)) / 1000;
  c.cap(FP, 'Flange plates in tension, gross and net section', 'cl 7.2', Ff, NtPlates, 'kN');
  const NtFlange = (PHI.member * Math.min(Af * fl.fy, 0.85 * (b - nrow * dh) * tf * fl.fu)) / 1000;
  c.cap(FP, 'Beam flange in tension, net section at the first bolt line', 'cl 7.2', Ff, NtFlange, 'kN');
  if (nrow > 1) {
    const bsFlange = blockShear({
      t: tf, fy: fl.fy, fu: fl.fu, nShear: 2, Lv: (ncol - 1) * pf + aF1, holesV: ncol - 0.5,
      Lt: (nrow - 1) * gf, holesT: nrow - 1, dh,
    });
    c.cap(FP, 'Beam flange block shear at the beam end', 'cl 9.1.9', Ff, PHI.block * bsFlange, 'kN');
    const bsPlate = blockShear({
      t: tfo, fy: po.fy, fu: po.fu, nShear: 2, Lv: (ncol - 1) * pf + eF2, holesV: ncol - 0.5,
      Lt: (nrow - 1) * gf, holesT: nrow - 1, dh,
    });
    c.cap(FP, 'Outer plate block shear at the plate end', 'cl 9.1.9', Ff * (AgO / (AgO + AgI)), PHI.block * bsPlate, 'kN');
  }

  const WB = 'Web splice';
  const phiVv = (PHI.member * 0.6 * pw.fy * hwp * twp * nPl) / 1000;
  const phiMs = (PHI.member * pw.fy * twp * nPl * hwp * hwp) / 4 / 1e6;
  const ms = phiMs > 0 ? Mw / phiMs : Infinity;
  const phiVvm = ms <= 0.75 ? phiVv : phiVv * Math.max(0, 2.2 - 1.6 * ms);
  c.cap(WB, 'Bolt in shear (most loaded bolt)', 'cl 9.3.2.1', groupW.maxR, capsW.phiVf, 'kN',
    `${nPl === 2 ? 'double' : 'single'} shear, kr = ${capsW.kr.toFixed(3)}`);
  groupW.plies.forEach((ply) => {
    c.cap(WB, `Bearing / tear-out: ${ply.name}`, 'cl 9.3.2.4', ply.demand, ply.phiVb, 'kN',
      `bolt ${ply.atBolt}, ae = ${Number.isFinite(ply.ae) ? ply.ae.toFixed(1) : 'no free edge'}`);
  });
  c.cap(WB, 'Web plate shear yield', 'cl 5.11, 5.12', V, phiVvm, 'kN', ms > 0.75 ? 'reduced for combined shear and bending' : undefined);
  c.cap(WB, 'Web plate shear rupture, net section', 'practice', V,
    (PHI.rupture * 0.6 * pw.fu * (hwp - nr * dh) * twp * nPl) / 1000, 'kN');
  c.cap(WB, 'Web plate bending at the joint, web share of M*', 'cl 5.2', Mw, phiMs, 'kNm');
  c.cap(WB, 'Beam web shear rupture along the bolt line', 'practice', V,
    (PHI.rupture * 0.6 * wb.fu * tw * (hwp - nr * dh)) / 1000, 'kN');

  return finish({
    type: 'Beam splice', title: 'Beam splice', sec, size, grade, c, groups: [groupW],
    summary: [
      { label: 'Moment shared: flanges | web (by I)', value: `${Mf.toFixed(1)} | ${Mw.toFixed(1)} kNm` },
      { label: 'Design force per flange Ff', value: `${Ff.toFixed(1)} kN` },
      { label: 'Flange bolt force (per bolt)', value: `${Fb.toFixed(1)} kN (${nF} per side)` },
      { label: 'Axial shared: flange | web (by area)', value: `${((N * Af) / sec.A).toFixed(1)} | ${Nw.toFixed(1)} kN` },
      { label: 'Web bolt group moment Mw + V* e', value: `${MgW.toFixed(2)} kNm (e = ${exW} mm)` },
      { label: 'Plate fy | fu (flange)', value: `${po.fy} | ${po.fu} MPa` },
      { label: 'Beam flange fy | fu', value: `${fl.fy} | ${fl.fu} MPa` },
    ],
    notes: [
      'The moment is shared between flanges and web in proportion to their second moments of area; the flange couple acts at d - tf. Axial force is shared by area. The design flange force uses |M*| and |N*| together.',
      'The web bolt group carries V* with the eccentricity from the joint centre line plus the web share of the moment, in the worst direction. Plates are assumed symmetrical about the joint.',
      'Not covered: web plate block shear, inner plate block shear, plate buckling beyond the maximum pitch rule, slip-critical (friction) bolts and the beam outside the splice.',
    ],
    splice: {
      beam: dims(sec), gap, outerT: tfo, outerB: bfo, inner, innerT: tfi, innerB: bi,
      fNrow: nrow, fNcol: ncol, fP: pf, fG: gf, fA1: aF1, fE2: eF2,
      fHalf: gap / 2 + aF1 + (ncol - 1) * pf + eF2,
      both, wT: twp, hwp, wNr: nr, wNc: nc, wPv: pv, wPh: ph, wA1: aW1, wE1: eW1, wE2: eW2, wHalf: xEnd,
      df, dh,
    },
  });
}

// ---------------------------------------------------------------------------
// Result assembly
// ---------------------------------------------------------------------------

interface FinishIn {
  type: ConnType; title: string; sec: SteelSection; size: BoltSize; grade: BoltGrade;
  c: Checks; groups: GroupReport[];
  summary: { label: string; value: string }[]; notes: string[];
  fin?: FinGeometry; splice?: SpliceGeometry;
}

function finish(x: FinishIn): BoltResult {
  const checks = x.c.rows;
  const real = checks.filter((r) => r.status !== 'INFO');
  // the governing ratio is the strongest demand / capacity; detailing rules only pass or fail
  const strength = real.filter((r) => !r.group.startsWith('Detailing'));
  const worst = strength.reduce((a, r) => (r.util > a.util ? r : a), strength[0]);
  const failing = real.filter((r) => r.status === 'FAIL');
  const pass = failing.length === 0;
  const maxUtil = worst ? worst.util : 0;

  return {
    type: x.type,
    title: x.title,
    sectionDesc: x.sec.name,
    boltDesc: `${x.size.name} ${x.grade.name}`,
    checks,
    groups: x.groups,
    summary: x.summary,
    maxUtil,
    governing: worst ? `${worst.group}: ${worst.label}` : '',
    pass,
    overall: pass
      ? `PASS: all ${real.length} checks satisfied, governing strength ratio ${maxUtil.toFixed(2)} (${worst?.label})`
      : `FAIL: ${failing.length} of ${real.length} checks not satisfied (${failing.map((r) => r.label).slice(0, 3).join('; ')}${failing.length > 3 ? '; ...' : ''})`,
    notes: x.notes,
    fin: x.fin,
    splice: x.splice,
  };
}

export function solveBolt(inp: BoltInput): BoltOutcome {
  const bad = validateCommon(inp);
  if (bad) return { error: bad };

  const size = findBoltSize(inp.boltSize);
  const grade = findBoltGrade(inp.boltGrade);
  if (!size || !grade) return { error: 'Choose a bolt size and grade.' };

  const sec = findSteelSection(inp.family, inp.designation);
  if (!sec) return { error: 'Choose the beam section.' };

  if (inp.type === 'Fin plate') {
    const sup = findSteelSection(inp.supFamily, inp.supDesignation);
    if (!sup) return { error: 'Choose the supporting member section.' };
    return solveFinPlate(inp, size, grade, sec, sup);
  }

  if (sec.kind !== 'UB' && sec.kind !== 'UC') return { error: 'The splice is set up for UB and UC beams.' };
  if (!Number.isFinite(inp.M) || !Number.isFinite(inp.N)) return { error: 'Moment and axial force must be numbers.' };
  return solveSplice(inp, size, grade, sec);
}
