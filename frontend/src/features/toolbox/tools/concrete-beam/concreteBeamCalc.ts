// Reinforced concrete beam design calculation to NZS 3101:Part 1:2006, ported from
// Concrete_Beam_Calc_NZS3101_rev.xlsx (sheet "Concrete Beam"). Section numbers 5 to 13 and the
// row numbers inside them follow the workbook, so a result can be traced line by line.
//
// Units: N, mm, MPa for member checks; kN, kN.m and m where the workbook uses them
// (spans, actions). Every row keeps the workbook's expression text and a live substitution.

export interface BeamInput {
  // materials
  rhoc: number; fc: number; da: number; exposure: string; fy: number; fyt: number;
  Es: number; ecu: number; g: number;
  // geometry and reinforcement
  beamType: string; B: number; D: number; L: number; c: number; cmin: number;
  nb1: number; db1: number; nb2: number; db2: number;
  nt1: number; dt1: number; nt2: number; dt2: number;
  sv: number; nlegs: number; dv: number; s: number;
  // actions
  G: number; Q: number; P: number; aPos: number; psis: number; psil: number; psiE: number; kP: number;
  // other design inputs
  Tstar: number; Nstar: number; Ks: number; xs: number; xt: number; wlim: number;
  ecs: number; k5: number; k6: number; alphaA: number; alphaB: number;
  dh: number; alpha1H: number; df: number; sf: number;
}

export type Check = 'OK' | 'NOT OK' | 'N/A' | 'Neglect' | 'Required' | 'Exceeds' | 'Not req.' | 'Check req.';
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

/** Numbers behind the section drawing. */
export interface Geometry {
  simple: boolean;
  /** Tension face layers (the face carrying the design moment) and the opposite face. */
  tens: { n1: number; d1: number; n2: number; d2: number };
  comp: { n1: number; d1: number; n2: number; d2: number };
  d: number; ybar: number; spacing: number; clear: number; legSp: number;
  /** Neutral axis depth c and stress block depth a, from the compression face. */
  cNA: number; aBlock: number;
  Av: number;
}

export interface BeamResult {
  sections: Section[];
  summary: SummaryRow[];
  overall: 'ALL OK' | 'NOT OK';
  allOk: boolean;
  geom: Geometry;
  /** Key scalars, for the text export and the tests. */
  v: Record<string, number>;
}

export interface BeamError { error: string }
export const isBeamError = (r: BeamResult | BeamError): r is BeamError => 'error' in r;

const rd = (v: number) => {
  const x = Math.round(v * 1000) / 1000;
  return String(Object.is(x, -0) ? 0 : x);
};
const rd1 = (v: number) => {
  const x = Math.round(v * 10) / 10;
  return String(Object.is(x, -0) ? 0 : x);
};

export const SIMPLE = 'Simple beam';

/** Reasons the sheet would show #DIV/0! or nonsense; returns the first one found. */
export function validateBeam(i: BeamInput): string | null {
  const positive: [keyof BeamInput, string][] = [
    ['rhoc', 'concrete density'], ['fc', "f'c"], ['fy', 'fy'], ['fyt', 'fyt'], ['Es', 'Es'], ['ecu', 'εcu'],
    ['g', 'g'], ['B', 'breadth B'], ['D', 'overall depth D'], ['L', 'span L'], ['dv', 'stirrup diameter dv'],
    ['s', 'stirrup spacing s'], ['xs', 'short-term limit denominator'], ['xt', 'total limit denominator'],
    ['wlim', 'limiting crack width'], ['da', 'aggregate size'], ['alphaA', 'αa'], ['alphaB', 'αb'],
    ['sf', 'footing bar spacing'],
  ];
  for (const [key, name] of positive) {
    if (!((i[key] as number) > 0)) return `Enter a value greater than zero for ${name}.`;
  }
  if (i.beamType !== SIMPLE && i.beamType !== 'Cantilever beam') return 'Beam type must be Simple beam or Cantilever beam.';
  if (!(i.kP === 0 || i.kP === 1)) return 'kP must be 0 or 1.';
  const counts: [keyof BeamInput, string][] = [
    ['nb1', 'bottom bars, 1st layer'], ['nb2', 'bottom bars, 2nd layer'],
    ['nt1', 'top bars, 1st layer'], ['nt2', 'top bars, 2nd layer'],
  ];
  for (const [key, name] of counts) {
    const n = i[key] as number;
    if (!(n >= 0) || !Number.isInteger(n)) return `Number of ${name} must be a whole number, 0 or more.`;
  }
  if (!Number.isInteger(i.nlegs) || i.nlegs < 2) return 'Stirrups need at least 2 legs (whole number).';
  const simple = i.beamType === SIMPLE;
  const [n1, d1, n2, d2] = simple ? [i.nb1, i.db1, i.nb2, i.db2] : [i.nt1, i.dt1, i.nt2, i.dt2];
  if (!(n1 > 0) || !(d1 > 0)) return `Tension face needs a 1st layer of bars: enter the number and diameter of the ${simple ? 'bottom' : 'top'} bars.`;
  if (n2 > 0 && !(d2 > 0)) return `Enter the diameter of the ${simple ? 'bottom' : 'top'} bars, 2nd layer.`;
  for (const [key, name] of [['db1', 'bottom bars, 1st layer'], ['db2', 'bottom bars, 2nd layer'], ['dt1', 'top bars, 1st layer'], ['dt2', 'top bars, 2nd layer']] as [keyof BeamInput, string][]) {
    if (!((i[key] as number) >= 0)) return `Diameter of ${name} cannot be negative.`;
  }
  const dCover = i.c + i.dv;
  if (!(i.B > 2 * dCover + d1)) return 'Breadth B is too small for the cover, stirrup and tension bar.';
  if (!(i.D > 2 * dCover)) return 'Overall depth D is too small for the cover and stirrups.';
  if (!(i.c >= 0) || !(i.cmin >= 0) || !(i.sv >= 0)) return 'Cover and bar-layer spacing cannot be negative.';
  return null;
}

export function solveBeam(i: BeamInput): BeamResult | BeamError {
  const bad = validateBeam(i);
  if (bad) return { error: bad };

  const simple = i.beamType === SIMPLE;
  const sections: Section[] = [];
  const sec = (id: string, title: string): Section => {
    const s: Section = { id, title, rows: [] };
    sections.push(s);
    return s;
  };
  const grp = (s: Section, group: string) => { s.rows.push({ group }); };

  /** Add a calculated row and return its value. */
  const add = <T extends number | string>(
    s: Section, ref: string, label: string, expr: string, sub: string, value: T, unit: string,
    clause: string, st: ClauseStatus = '',
  ): T => {
    s.rows.push({ ref, label, expr, sub, value, unit, clause, st });
    return value;
  };
  /** Add a row that carries a limit and a check status, and return the status. */
  const chk = (
    s: Section, ref: string, label: string, expr: string, sub: string, value: number | string, unit: string,
    limit: number | string, check: Check, clause: string, st: ClauseStatus = '',
  ): Check => {
    s.rows.push({ ref, label, expr, sub, value, unit, limit, check, clause, st });
    return check;
  };
  const okIf = (cond: boolean): Check => (cond ? 'OK' : 'NOT OK');

  const { B, D, L, c: cov, dv, fy, fyt, Es, ecu } = i;
  const fc = i.fc;
  const PI = Math.PI;
  const sqrtFc = Math.sqrt(fc);

  // ---- 4  input checks ---------------------------------------------------------------
  const s4 = sec('4', '4  INPUT CHECKS');
  const g34 = chk(s4, '4.5', 'Yield strength - longitudinal bars', 'fy ≤ 500 MPa', `${rd(fy)} ≤ 500`, fy, 'MPa', 500, okIf(fy <= 500), 'NZS 3101 5.3.3 (fy ≤ 500 MPa); AS/NZS 4671', '?');
  const g35 = chk(s4, '4.6', 'Yield strength - transverse bars', 'fyt ≤ 500 MPa', `${rd(fyt)} ≤ 500`, i.fyt, 'MPa', 500, okIf(fyt <= 500), 'NZS 3101 5.3.3; AS/NZS 4671 (grade 300E is current)', '?');
  const g121 = okIf(i.aPos >= 0 && i.aPos <= L);

  // ---- 5  material properties ----------------------------------------------------------
  const s5 = sec('5', '5  MATERIAL PROPERTIES');
  const lam = add(s5, '5.1', 'Concrete density factor', 'λ = 0.4 + 0.6ρ/2200 ≤ 1.0', `min(1, 0.4 + 0.6·${rd(i.rhoc)}/2200)`, Math.min(1, 0.4 + (0.6 * i.rhoc) / 2200), '-', 'NZS 3101 5.2.4 (Eq 5-2)', '?');
  add(s5, '5.2', 'Direct tensile strength', "ft = 0.38 λ √f'c", `0.38·${rd(lam)}·√${rd(fc)}`, 0.38 * lam * sqrtFc, 'MPa', 'NZS 3101 5.2.4', '?');
  const fr = add(s5, '5.3', 'Flexural tensile strength (modulus of rupture)', "fr = 0.6 λ √f'c", `0.6·${rd(lam)}·√${rd(fc)}`, 0.6 * lam * sqrtFc, 'MPa', 'NZS 3101 5.2.4 (Eq 5-3)', '?');
  const Ec = add(s5, '5.4', 'Elastic modulus of concrete', "Ec = 4700 √f'c (ρ/2300)^1.5", `4700·√${rd(fc)}·(${rd(i.rhoc)}/2300)^1.5`, 4700 * sqrtFc * (i.rhoc / 2300) ** 1.5, 'MPa', 'NZS 3101 5.2.3 (Eq 5-1)', '?');
  const nMod = add(s5, '5.5', 'Modular ratio', 'n = Es / Ec', `${rd(Es)}/${rd(Ec)}`, Es / Ec, '-', 'NZS 3101 6.8.3', '?');
  add(s5, '5.6', "Reference only: Ec using f'c + 10 (not used)", "4700 √(f'c+10) (ρ/2300)^1.5", `4700·√${rd(fc + 10)}·(${rd(i.rhoc)}/2300)^1.5`, 4700 * Math.sqrt(fc + 10) * (i.rhoc / 2300) ** 1.5, 'MPa', 'Original sheet value - not used');

  // ---- 6  section properties and reinforcement geometry ---------------------------------
  const s6 = sec('6', '6  SECTION PROPERTIES AND REINFORCEMENT GEOMETRY');
  const Ag = add(s6, '6.1', 'Gross section area', 'Ag = B D', `${rd(B)}·${rd(D)}`, B * D, 'mm²', 'NZS 3101 7.6.1.2 (Ag)', '?');
  const Ig = add(s6, '6.2', 'Gross second moment of area', 'Ig = B D³ / 12', `${rd(B)}·${rd(D)}³/12`, (B * D ** 3) / 12, 'mm⁴', 'NZS 3101 6.8.3', '?');
  add(s6, '6.3', 'Elastic section modulus', 'Z = B D² / 6', `${rd(B)}·${rd(D)}²/6`, (B * D * D) / 6, 'mm³', 'Mechanics');
  const yt = add(s6, '6.4', 'Centroid to tension face', 'yt = D / 2', `${rd(D)}/2`, D / 2, 'mm', 'NZS 3101 6.8.3 (Eq 6-2a)', '?');
  add(s6, '6.5', 'Tension face under design moment', 'Simple: bottom; cantilever: top', i.beamType, simple ? 'Bottom' : 'Top', '', 'Structural model');

  const tn1 = simple ? i.nb1 : i.nt1; const td1 = simple ? i.db1 : i.dt1;
  const tn2 = simple ? i.nb2 : i.nt2; const td2 = simple ? i.db2 : i.dt2;
  const cn1 = simple ? i.nt1 : i.nb1; const cd1 = simple ? i.dt1 : i.db1;
  const cn2 = simple ? i.nt2 : i.nb2; const cd2 = simple ? i.dt2 : i.db2;
  add(s6, '6.6', 'Tension steel, 1st layer - number', '', i.beamType, tn1, 'no.', 'Detailing');
  add(s6, '6.7', 'Tension steel, 1st layer - bar diameter', '', i.beamType, td1, 'mm', 'Detailing');
  add(s6, '6.8', 'Tension steel, 2nd layer - bar diameter', '', i.beamType, td2, 'mm', 'Detailing');
  add(s6, '6.9', 'Compression steel, 1st layer - bar diameter', '', i.beamType, cd1, 'mm', 'Detailing');
  add(s6, '6.10', 'Compression steel, 2nd layer - bar diameter', '', i.beamType, cd2, 'mm', 'Detailing');
  const area = (n: number, d: number) => (n * PI * d * d) / 4;
  const At1 = add(s6, '6.11', 'Tension steel, 1st layer - area', 'n π d² / 4', `${tn1}·π·${rd(td1)}²/4`, area(tn1, td1), 'mm²', 'Mechanics');
  const At2 = add(s6, '6.12', 'Tension steel, 2nd layer - area', 'n π d² / 4', `${tn2}·π·${rd(td2)}²/4`, area(tn2, td2), 'mm²', 'Mechanics');
  const Ac1 = add(s6, '6.13', 'Compression steel, 1st layer - area', 'n π d² / 4', `${cn1}·π·${rd(cd1)}²/4`, area(cn1, cd1), 'mm²', 'Mechanics');
  const Ac2 = add(s6, '6.14', 'Compression steel, 2nd layer - area', 'n π d² / 4', `${cn2}·π·${rd(cd2)}²/4`, area(cn2, cd2), 'mm²', 'Mechanics');
  const As = add(s6, '6.15', 'Tension steel area', 'As', `${rd(At1)} + ${rd(At2)}`, At1 + At2, 'mm²', 'NZS 3101 Notation (As)', '?');
  const Asc = add(s6, '6.16', 'Compression steel area', "As'", `${rd(Ac1)} + ${rd(Ac2)}`, Ac1 + Ac2, 'mm²', "NZS 3101 Notation (A's)", '?');
  const ybar = add(s6, '6.17', 'Tension face to centroid of tension steel', 'ȳ = Σ Ai yi / As',
    `(${rd(At1)}·${rd(cov + dv + td1 / 2)} + ${rd(At2)}·${rd(cov + dv + td1 + i.sv + td2 / 2)}) / ${rd(As)}`,
    (At1 * (cov + dv + td1 / 2) + At2 * (cov + dv + td1 + i.sv + td2 / 2)) / As, 'mm', 'NZS 3101 Notation (d)', '?');
  const d = add(s6, '6.18', 'Effective depth to tension steel', 'd = D − ȳ', `${rd(D)} − ${rd(ybar)}`, D - ybar, 'mm', 'NZS 3101 Notation (d)', '?');
  if (!(d > 0)) return { error: 'Effective depth is zero or negative: check the overall depth, cover and bar layers.' };
  const g108 = okIf(d > 0);
  s6.rows[s6.rows.length - 1] = { ...(s6.rows[s6.rows.length - 1] as CalcRow), limit: 0, check: g108 };
  const spacing = add(s6, '6.19', 'Tension bar spacing, centre-to-centre (1st layer)', '(B − 2(c + dv) − db) / (n − 1)',
    tn1 > 1 ? `(${rd(B)} − 2·(${rd(cov)} + ${rd(dv)}) − ${rd(td1)}) / (${tn1} − 1)` : `${rd(B)} − 2·(${rd(cov)} + ${rd(dv)})`,
    tn1 > 1 ? (B - 2 * (cov + dv) - td1) / (tn1 - 1) : B - 2 * (cov + dv), 'mm', 'NZS 3101 2.4.4.6; 8.3', '?');
  const clear = add(s6, '6.20', 'Tension bar clear spacing (1st layer)', 's − db', `${rd(spacing)} − ${rd(td1)}`, spacing - td1, 'mm', 'NZS 3101 8.3', '?');
  const g111 = chk(s6, '6.21', 'Cover provided vs minimum required', 'c ≥ c,min', `${rd(cov)} ≥ ${rd(i.cmin)}`, cov, 'mm', i.cmin, okIf(cov >= i.cmin), 'NZS 3101 Sec. 3 cover tables; NZBC B2', '?');

  // ---- 7  design actions -----------------------------------------------------------------
  const s7 = sec('7', '7  DESIGN ACTIONS');
  grp(s7, '7A  Self-weight and load combinations (ULS)');
  const sw = add(s7, '7.1', 'Self-weight of beam', 'ρc g B D', `${rd(i.rhoc)}·${rd(i.g)}·${rd(B)}·${rd(D)}/10⁹`, (i.rhoc * i.g * B * D) / 1e9, 'kN/m', 'AS/NZS 1170.1', '?');
  const Gs = add(s7, '7.2', 'Total permanent action', 'G* = self-weight + G', `${rd(sw)} + ${rd(i.G)}`, sw + i.G, 'kN/m', 'AS/NZS 1170.1', '?');
  const u1 = add(s7, '7.3', 'ULS-1  1.35G', '1.35 G*', `1.35·${rd(Gs)}`, 1.35 * Gs, 'kN/m', 'AS/NZS 1170.0 cl 4.2.2(a)', '?');
  const u2 = add(s7, '7.4', 'ULS-2  1.2G + 1.5Q', '1.2 G* + 1.5 Q', `1.2·${rd(Gs)} + 1.5·${rd(i.Q)}`, 1.2 * Gs + 1.5 * i.Q, 'kN/m', 'AS/NZS 1170.0 cl 4.2.2(b)', '?');
  const w1 = add(s7, '7.5', 'Governing gravity UDL', 'w1 = max(ULS-1, ULS-2)', `max(${rd(u1)}, ${rd(u2)})`, Math.max(u1, u2), 'kN/m', 'AS/NZS 1170.0 cl 4.2.2', '?');
  const w3 = add(s7, '7.6', 'ULS-3 UDL with earthquake  G + ψE Q + E', 'w3 = G* + ψE Q', `${rd(Gs)} + ${rd(i.psiE)}·${rd(i.Q)}`, Gs + i.psiE * i.Q, 'kN/m', 'AS/NZS 1170.0 cl 4.2.2(e)', '?');
  const bPos = add(s7, '7.7', 'Distance of P from right support (simple beam)', 'b = L − a', simple ? `${rd(L)} − ${rd(i.aPos)}` : 'cantilever: 0', simple ? L - i.aPos : 0, 'm', 'Structural model');
  s7.rows.push({ ref: '7.8', label: 'Position of P lies within the member', expr: '0 ≤ a ≤ L', sub: `0 ≤ ${rd(i.aPos)} ≤ ${rd(L)}`, value: i.aPos, unit: 'm', limit: L, check: g121, clause: 'Structural model', st: '' });

  grp(s7, '7B  Design moment and shear (ULS)');
  const M1 = add(s7, '7.9', 'M* for ULS-1/2', 'Simple: w1 L²/8;  cantilever: w1 L²/2',
    simple ? `${rd(w1)}·${rd(L)}²/8` : `${rd(w1)}·${rd(L)}²/2`, simple ? (w1 * L * L) / 8 : (w1 * L * L) / 2, 'kN·m', 'Statics; AS/NZS 1170.0 cl 4.2.2', '?');
  const M3 = add(s7, '7.10', 'M* for ULS-3', 'Simple: w3 L²/8 + P a b/L;  cantilever: w3 L²/2 + P a',
    simple ? `${rd(w3)}·${rd(L)}²/8 + ${rd(i.P)}·${rd(i.aPos)}·${rd(bPos)}/${rd(L)}` : `${rd(w3)}·${rd(L)}²/2 + ${rd(i.P)}·${rd(i.aPos)}`,
    simple ? (w3 * L * L) / 8 + (i.P * i.aPos * bPos) / L : (w3 * L * L) / 2 + i.P * i.aPos, 'kN·m', 'Statics; AS/NZS 1170.0 cl 4.2.2(e)', '?');
  const Mstar = add(s7, '7.11', 'Design moment', 'M* = max(M1*, M2*)', `max(${rd(M1)}, ${rd(M3)})`, Math.max(M1, M3), 'kN·m', 'NZS 3101 2.3.1', '?');
  add(s7, '7.12', 'Governing combination for M*', '', `${rd(M3)} ${M3 >= M1 ? '≥' : '<'} ${rd(M1)}`, M3 >= M1 ? 'ULS-3 (EQ)' : 'ULS-1/2', '', 'AS/NZS 1170.0 cl 4.2.2', '?');
  const V1 = add(s7, '7.13', 'V* for ULS-1/2 at support', 'Simple: w1 L/2;  cantilever: w1 L', simple ? `${rd(w1)}·${rd(L)}/2` : `${rd(w1)}·${rd(L)}`, simple ? (w1 * L) / 2 : w1 * L, 'kN', 'Statics');
  const V3 = add(s7, '7.14', 'V* for ULS-3 at the more heavily loaded support', 'Simple: w3 L/2 + P·max(a, b)/L;  cantilever: w3 L + P',
    simple ? `${rd(w3)}·${rd(L)}/2 + ${rd(i.P)}·max(${rd(i.aPos)}, ${rd(bPos)})/${rd(L)}` : `${rd(w3)}·${rd(L)} + ${rd(i.P)}`,
    simple ? (w3 * L) / 2 + (i.P * Math.max(i.aPos, bPos)) / L : w3 * L + i.P, 'kN', 'Statics');
  const Vstar = add(s7, '7.15', 'Design shear force (taken at support, conservative)', 'V* = max(V1*, V2*)', `max(${rd(V1)}, ${rd(V3)})`, Math.max(V1, V3), 'kN', 'NZS 3101 7.5.1', '✓');
  add(s7, '7.16', 'Governing combination for V*', '', `${rd(V3)} ${V3 >= V1 ? '≥' : '<'} ${rd(V1)}`, V3 >= V1 ? 'ULS-3 (EQ)' : 'ULS-1/2', '', 'AS/NZS 1170.0 cl 4.2.2', '?');

  grp(s7, '7C  Serviceability actions (SLS)');
  const ws = add(s7, '7.17', 'Short-term UDL', 'ws = G* + ψs Q', `${rd(Gs)} + ${rd(i.psis)}·${rd(i.Q)}`, Gs + i.psis * i.Q, 'kN/m', 'AS/NZS 1170.0 cl 4.3', '?');
  const wl = add(s7, '7.18', 'Long-term (sustained) UDL', 'wl = G* + ψl Q', `${rd(Gs)} + ${rd(i.psil)}·${rd(i.Q)}`, Gs + i.psil * i.Q, 'kN/m', 'AS/NZS 1170.0 cl 4.3', '?');
  const Ms = add(s7, '7.19', 'Short-term service moment', 'Simple: ws L²/8 + kP P a b/L;  cantilever: ws L²/2 + kP P a',
    simple ? `${rd(ws)}·${rd(L)}²/8 + ${i.kP}·${rd(i.P)}·${rd(i.aPos)}·${rd(bPos)}/${rd(L)}` : `${rd(ws)}·${rd(L)}²/2 + ${i.kP}·${rd(i.P)}·${rd(i.aPos)}`,
    simple ? (ws * L * L) / 8 + (i.kP * i.P * i.aPos * bPos) / L : (ws * L * L) / 2 + i.kP * i.P * i.aPos, 'kN·m', 'NZS 3101 6.8.3 (Ma)', '?');
  const Ml = add(s7, '7.20', 'Sustained service moment (P excluded)', 'Simple: wl L²/8;  cantilever: wl L²/2', simple ? `${rd(wl)}·${rd(L)}²/8` : `${rd(wl)}·${rd(L)}²/2`, simple ? (wl * L * L) / 8 : (wl * L * L) / 2, 'kN·m', 'NZS 3101 6.8.3 (Ma)', '?');

  // ---- 8  flexural design (ULS) ----------------------------------------------------------
  const s8 = sec('8', '8  FLEXURAL DESIGN (ULS)');
  const phib = add(s8, '8.1', 'Strength reduction factor - flexure', 'φb', '0.85', 0.85, '-', 'NZS 3101 2.3.2.2', '✓');
  const alpha1 = add(s8, '8.2', 'Stress block factor α1', "0.85 for f'c ≤ 55 MPa", fc <= 55 ? `f'c = ${rd(fc)} ≤ 55` : `max(0.75, 0.85 − 0.004·(${rd(fc)} − 55))`, fc <= 55 ? 0.85 : Math.max(0.75, 0.85 - 0.004 * (fc - 55)), '-', 'NZS 3101 7.4.2.7 (Eq 7-2)', '✓');
  const beta1 = add(s8, '8.3', 'Stress block factor β1', "0.85 for f'c ≤ 30 MPa", fc <= 30 ? `f'c = ${rd(fc)} ≤ 30` : `max(0.65, 0.85 − 0.008·(${rd(fc)} − 30))`, fc <= 30 ? 0.85 : Math.max(0.65, 0.85 - 0.008 * (fc - 30)), '-', 'NZS 3101 7.4.2.7 (Eq 7-3)', '✓');
  const aBlock = add(s8, '8.4', 'Depth of equivalent stress block', "a = As fy / (α1 f'c B)", `${rd(As)}·${rd(fy)} / (${rd(alpha1)}·${rd(fc)}·${rd(B)})`, (As * fy) / (alpha1 * fc * B), 'mm', 'NZS 3101 7.4.2.7', '✓');
  const cNA = add(s8, '8.5', 'Neutral axis depth', 'c = a / β1', `${rd(aBlock)}/${rd(beta1)}`, aBlock / beta1, 'mm', 'NZS 3101 7.4.2.7', '✓');
  const cb = add(s8, '8.6', 'Neutral axis depth at balanced strain', 'cb = d εcu / (εcu + fy/Es)', `${rd(d)}·${rd(ecu)} / (${rd(ecu)} + ${rd(fy)}/${rd(Es)})`, (d * ecu) / (ecu + fy / Es), 'mm', 'NZS 3101 7.4.2.8', '✓');
  const g143 = chk(s8, '8.7', 'Maximum neutral axis depth', 'c ≤ 0.75 cb', `${rd(cNA)} ≤ 0.75·${rd(cb)}`, cNA, 'mm', 0.75 * cb, okIf(cNA <= 0.75 * cb), 'NZS 3101 9.3.8.1', '✓');
  const phiMn = (phib * As * fy * (d - aBlock / 2)) / 1e6;
  const g144 = chk(s8, '8.8', 'Design flexural strength', 'φMn = φb As fy (d − a/2)', `${rd(phib)}·${rd(As)}·${rd(fy)}·(${rd(d)} − ${rd(aBlock)}/2)/10⁶`, phiMn, 'kN·m', Mstar, okIf(phiMn >= Mstar), 'NZS 3101 7.4.2, 2.3.2.2', '?');
  const utilM = Mstar / phiMn;
  add(s8, '8.9', 'Flexural utilisation', 'M* / φMn', `${rd(Mstar)}/${rd(phiMn)}`, utilM, 'ratio', 'NZS 3101 7.4.2', '?');
  const rho = add(s8, '8.10', 'Tension steel ratio', 'ρ = As / (B d)', `${rd(As)}/(${rd(B)}·${rd(d)})`, As / (B * d), '-', 'NZS 3101 9.3.8', '?');
  const rhoMin = add(s8, '8.11', 'Minimum steel ratio', "ρmin = max(√f'c / 4fy, 1.4 / fy)", `max(√${rd(fc)}/(4·${rd(fy)}), 1.4/${rd(fy)})`, Math.max(sqrtFc / (4 * fy), 1.4 / fy), '-', 'NZS 3101 9.3.8.2.1 (Eq 9-1)', '✓');
  const AsMin = add(s8, '8.12', 'Minimum tension steel area', 'As,min = ρmin B d', `${rd(rhoMin)}·${rd(B)}·${rd(d)}`, rhoMin * B * d, 'mm²', 'NZS 3101 9.3.8.2.1', '✓');
  s8.rows[s8.rows.length - 1] = { ...(s8.rows[s8.rows.length - 1] as CalcRow), limit: As, check: okIf(As >= AsMin) };
  const g148 = okIf(As >= AsMin);
  chk(s8, '8.13', 'Ductile plastic-region limit (informative): ρ ≤ 0.025', 'ρ', `${rd(rho)} ≤ 0.025`, rho, '-', 0.025, rho <= 0.025 ? 'OK' : 'Exceeds', 'NZS 3101 9.4.3.3 (ductile members only)', '✓');
  chk(s8, '8.14', "Ductile plastic-region limit (informative): ρ ≤ (f'c+10)/(6fy)", 'ρ', `${rd(rho)} ≤ (${rd(fc)}+10)/(6·${rd(fy)})`, rho, '-', (fc + 10) / (6 * fy), rho <= (fc + 10) / (6 * fy) ? 'OK' : 'Exceeds', 'NZS 3101 9.4.3.3 (ductile members only)', '?');
  const work = add(s8, '8.15', 'Required-steel working term', "d² − 2M* / (φb α1 f'c B)", `${rd(d)}² − 2·${rd(Mstar)}·10⁶/(${rd(phib)}·${rd(alpha1)}·${rd(fc)}·${rd(B)})`, d * d - (2 * Mstar * 1e6) / (phib * alpha1 * fc * B), 'mm²', 'NZS 3101 7.4.2', '?');
  const aReq = add(s8, '8.16', 'Stress block depth for M*', "a,req = d − √(d² − 2M*/(φb α1 f'c B))", work < 0 ? 'working term < 0: 0' : `${rd(d)} − √${rd(work)}`, work < 0 ? 0 : d - Math.sqrt(work), 'mm', 'NZS 3101 7.4.2.7', '✓');
  const AsReq = add(s8, '8.17', 'Tension steel required for M*', 'As,req = M* / (φb fy (d − a,req/2))', work < 0 ? `working term < 0: As = ${rd(As)}` : `${rd(Mstar)}·10⁶ / (${rd(phib)}·${rd(fy)}·(${rd(d)} − ${rd(aReq)}/2))`, work < 0 ? As : (Mstar * 1e6) / (phib * fy * (d - aReq / 2)), 'mm²', 'NZS 3101 7.4.2', '✓');
  const g154 = okIf(g144 === 'OK' && g143 === 'OK' && g148 === 'OK' && g108 === 'OK');
  chk(s8, '8.18', 'Flexure - overall check', 'strength, c ≤ 0.75cb, As ≥ As,min', `${g144}, ${g143}, ${g148}, d > 0`, '', '', '', g154, 'NZS 3101 7.4, 9.3.8', '?');

  // ---- 9  shear design (ULS) -------------------------------------------------------------
  const s9 = sec('9', '9  SHEAR DESIGN (ULS)');
  const phis = add(s9, '9.1', 'Strength reduction factor - shear and torsion', 'φs', '0.75', 0.75, '-', 'NZS 3101 2.3.2.2', '✓');
  const Av = add(s9, '9.2', 'Area of stirrup legs', 'Av = nlegs π dv² / 4', `${i.nlegs}·π·${rd(dv)}²/4`, (i.nlegs * PI * dv * dv) / 4, 'mm²', 'Mechanics');
  const AvS = add(s9, '9.3', 'Stirrup area per unit length', 'Av / s', `${rd(Av)}/${rd(i.s)}`, Av / i.s, 'mm²/mm', 'NZS 3101 9.3.9.4.2', '✓');
  const vstar = add(s9, '9.4', 'Design shear stress', 'v* = V* / (bw d)', `${rd(Vstar)}·1000/(${rd(B)}·${rd(d)})`, (Vstar * 1000) / (B * d), 'MPa', 'NZS 3101 7.5.1', '✓');
  const vmax = add(s9, '9.5', 'Maximum shear stress', "vmax = min(0.2 f'c, 8 MPa)", `min(0.2·${rd(fc)}, 8)`, Math.min(0.2 * fc, 8), 'MPa', 'NZS 3101 7.5.2, 9.3.9.3.3', '✓');
  const g161 = chk(s9, '9.6', 'Shear stress limit', 'v* ≤ vmax', `${rd(vstar)} ≤ ${rd(vmax)}`, vstar, 'MPa', vmax, okIf(vstar <= vmax), 'NZS 3101 7.5.2, 9.3.9.3.3', '✓');
  grp(s9, '9A  Concrete contribution');
  const rhow = add(s9, '9.7', 'Tension steel ratio for shear', 'ρw = As / (bw d)', `${rd(As)}/(${rd(B)}·${rd(d)})`, As / (B * d), '-', 'NZS 3101 9.3.9.3.4', '✓');
  const sf50 = Math.sqrt(Math.min(fc, 50));
  const vb = add(s9, '9.8', 'Basic shear stress', "vb = (0.07 + 10ρw)√f'c, 0.08√f'c ≤ vb ≤ 0.2√f'c  (f'c ≤ 50 MPa)", `(0.07 + 10·${rd(rhow)})·${rd(sf50)}`, Math.max(0.08 * sf50, Math.min((0.07 + 10 * rhow) * sf50, 0.2 * sf50)), 'MPa', 'NZS 3101 9.3.9.3.4 (Eq 9-5)', '✓');
  const ka = add(s9, '9.9', 'Aggregate size factor', 'ka = 1.0 (da ≥ 20 mm), 0.85 (da ≤ 10 mm), linear between', `da = ${rd(i.da)}`, Math.max(0.85, Math.min(1, 0.85 + (0.15 * (i.da - 10)) / 10)), '-', 'NZS 3101 9.3.9.3.4', '?');
  const AvSmin = add(s9, '9.10', 'Minimum stirrup area per unit length', "(Av/s)min = √f'c bw / (16 fyt)", `√${rd(fc)}·${rd(B)}/(16·${rd(fyt)})`, (sqrtFc * B) / (16 * fyt), 'mm²/mm', 'NZS 3101 9.3.9.4.15', '✓');
  s9.rows[s9.rows.length - 1] = { ...(s9.rows[s9.rows.length - 1] as CalcRow), limit: AvS, check: okIf(AvS >= AvSmin) };
  const g166 = okIf(AvS >= AvSmin);
  const kd = add(s9, '9.11', 'Depth factor', 'kd = 1.0 if d ≤ 400 mm or Av ≥ minimum;  else (400/d)^0.25', d <= 400 || AvS >= AvSmin ? 'kd = 1.0' : `(400/${rd(d)})^0.25`, d <= 400 || AvS >= AvSmin ? 1 : (400 / d) ** 0.25, '-', 'NZS 3101 9.3.9.3.4', '✓');
  const vc = add(s9, '9.12', 'Concrete shear stress', 'vc = kd ka vb', `${rd(kd)}·${rd(ka)}·${rd(vb)}`, kd * ka * vb, 'MPa', 'NZS 3101 9.3.9.3.4', '✓');
  const Vc = add(s9, '9.13', 'Concrete shear capacity', 'Vc = vc bw d', `${rd(vc)}·${rd(B)}·${rd(d)}/1000`, (vc * B * d) / 1000, 'kN', 'NZS 3101 9.3.9.3.2', '?');
  grp(s9, '9B  Stirrup contribution and strength');
  const Vs = add(s9, '9.14', 'Stirrup shear capacity', 'Vs = Av fyt d / s', `${rd(AvS)}·${rd(fyt)}·${rd(d)}/1000`, (AvS * fyt * d) / 1000, 'kN', 'NZS 3101 9.3.9.4.2 (Eq 9-7)', '✓');
  const phiVn = phis * (Vc + Vs);
  const g172 = chk(s9, '9.15', 'Design shear strength', 'φVn = φs (Vc + Vs)', `${rd(phis)}·(${rd(Vc)} + ${rd(Vs)})`, phiVn, 'kN', Vstar, okIf(phiVn >= Vstar), 'NZS 3101 7.5.3 (Eq 7-6)', '?');
  const utilV = Vstar / phiVn;
  add(s9, '9.16', 'Shear utilisation', 'V* / φVn', `${rd(Vstar)}/${rd(phiVn)}`, utilV, 'ratio', 'NZS 3101 7.5.3', '?');
  const smax = add(s9, '9.17', 'Maximum stirrup spacing', "min(0.5d, 600);  min(0.25d, 300) if Vs > 0.33√f'c bw d", Vs * 1000 <= 0.33 * sqrtFc * B * d ? `min(0.5·${rd(d)}, 600)` : `min(0.25·${rd(d)}, 300)`, Vs * 1000 <= 0.33 * sqrtFc * B * d ? Math.min(0.5 * d, 600) : Math.min(0.25 * d, 300), 'mm', 'NZS 3101 9.3.9.4.12', '?');
  const g175 = chk(s9, '9.18', 'Stirrup spacing', 's ≤ smax', `${rd(i.s)} ≤ ${rd(smax)}`, i.s, 'mm', smax, okIf(i.s <= smax), 'NZS 3101 9.3.9.4.12', '?');
  const legSp = (B - 2 * cov - dv) / (i.nlegs - 1);
  const legLimit = Math.min(0.5 * D, 600);
  const g176 = chk(s9, '9.19', 'Spacing between stirrup legs across width', '(B − 2c − dv) / (nlegs − 1)', `(${rd(B)} − 2·${rd(cov)} − ${rd(dv)}) / (${i.nlegs} − 1)`, legSp, 'mm', legLimit, okIf(legSp <= legLimit), 'NZS 3101 9.3.9.4.13', '?');
  const VsReq = add(s9, '9.20', 'Stirrup shear capacity required', 'Vs,req = max(V*/φs − Vc, (Av/s)min fyt d)', `max(${rd(Vstar)}/${rd(phis)} − ${rd(Vc)}, ${rd(AvSmin)}·${rd(fyt)}·${rd(d)}/1000)`, Math.max(Vstar / phis - Vc, (AvSmin * fyt * d) / 1000), 'kN', 'NZS 3101 9.3.9.4.2, 9.3.9.4.15', '✓');
  const AvSreq = add(s9, '9.21', 'Stirrup area per unit length required for shear', '(Av/s)req = Vs,req / (fyt d)', `${rd(VsReq)}·1000/(${rd(fyt)}·${rd(d)})`, (VsReq * 1000) / (fyt * d), 'mm²/mm', 'NZS 3101 9.3.9.4.2', '✓');
  const g179 = okIf(g161 === 'OK' && g172 === 'OK' && g166 === 'OK' && g175 === 'OK' && g176 === 'OK');
  chk(s9, '9.22', 'Shear - overall check', 'v* ≤ vmax, φVn ≥ V*, (Av/s)min, s ≤ smax, leg spacing', `${g161}, ${g172}, ${g166}, ${g175}, ${g176}`, '', '', '', g179, 'NZS 3101 7.5, 9.3.9', '✓');

  // ---- 10  torsion design (ULS) ----------------------------------------------------------
  const s10 = sec('10', '10  TORSION DESIGN (ULS)');
  const phit = add(s10, '10.1', 'Strength reduction factor - torsion', 'φt', '0.75', 0.75, '-', 'NZS 3101 2.3.2.2', '✓');
  const Aco = add(s10, '10.2', 'Area enclosed by outside perimeter', 'Aco = B D', `${rd(B)}·${rd(D)}`, B * D, 'mm²', 'NZS 3101 7.1', '✓');
  const pc = add(s10, '10.3', 'Outside perimeter', 'pc = 2(B + D)', `2·(${rd(B)} + ${rd(D)})`, 2 * (B + D), 'mm', 'NZS 3101 7.1', '✓');
  const tc = add(s10, '10.4', 'Effective wall thickness - outside section', 'tc = 0.75 Aco / pc', `0.75·${rd(Aco)}/${rd(pc)}`, (0.75 * Aco) / pc, 'mm', 'NZS 3101 7.1', '✓');
  const cs = add(s10, '10.5', 'Outside face to stirrup centreline', 'c + dv/2', `${rd(cov)} + ${rd(dv)}/2`, cov + dv / 2, 'mm', 'NZS 3101 7.1', '✓');
  const Ao = (B - 2 * cs) * (D - 2 * cs);
  if (!(Ao > 0)) return { error: 'The stirrup centreline encloses no area: check B, D, cover and stirrup diameter.' };
  add(s10, '10.6', 'Area enclosed by stirrup centreline', 'Ao = (B − 2cs)(D − 2cs)', `(${rd(B)} − 2·${rd(cs)})·(${rd(D)} − 2·${rd(cs)})`, Ao, 'mm²', 'NZS 3101 7.1', '✓');
  const po = add(s10, '10.7', 'Perimeter of stirrup centreline', 'po = 2[(B − 2cs) + (D − 2cs)]', `2·((${rd(B)} − 2·${rd(cs)}) + (${rd(D)} − 2·${rd(cs)}))`, 2 * (B - 2 * cs + (D - 2 * cs)), 'mm', 'NZS 3101 7.1', '✓');
  const to = add(s10, '10.8', 'Effective wall thickness - stirrup centreline', 'to = 0.75 Ao / po', `0.75·${rd(Ao)}/${rd(po)}`, (0.75 * Ao) / po, 'mm', 'NZS 3101 7.1', '✓');
  const axialArg = 1 + (i.Nstar * 1000) / (0.33 * Ag * lam * sqrtFc);
  if (!(axialArg >= 0)) return { error: 'Axial force N* (tension +ve) is too large for the torsion axial-force factor (negative square root).' };
  const axial = add(s10, '10.9', 'Axial force factor', "√(1 + N* / (0.33 Ag λ√f'c))", `√(1 + ${rd(i.Nstar)}·1000/(0.33·${rd(Ag)}·${rd(lam)}·√${rd(fc)}))`, Math.sqrt(axialArg), '-', 'NZS 3101 7.6.1.2', '✓');
  const Tthr = add(s10, '10.10', 'Threshold torsion (torsion may be neglected below)', "φt 0.11 Aco tc λ√f'c × factor", `${rd(phit)}·0.11·${rd(Aco)}·${rd(tc)}·${rd(lam)}·√${rd(fc)}·${rd(axial)}/10⁶`, (phit * 0.11 * Aco * tc * lam * sqrtFc * axial) / 1e6, 'kN·m', 'NZS 3101 7.6.1.2', '✓');
  const g190: Check = i.Tstar <= Tthr ? 'Neglect' : 'Required';
  s10.rows[s10.rows.length - 1] = { ...(s10.rows[s10.rows.length - 1] as CalcRow), limit: i.Tstar, check: g190 };
  const neglect = g190 === 'Neglect';
  const Tcr = add(s10, '10.11', 'Cracking torque limit', "Tn,min = 0.3 Aco tc λ√f'c × factor", `0.3·${rd(Aco)}·${rd(tc)}·${rd(lam)}·√${rd(fc)}·${rd(axial)}/10⁶`, (0.3 * Aco * tc * lam * sqrtFc * axial) / 1e6, 'kN·m', 'NZS 3101 7.6.2.1', '?');
  const Tn = add(s10, '10.12', 'Design nominal torsion (compatibility torsion)', 'Tn = min(T*/φt, Tn,min)', `min(${rd(i.Tstar)}/${rd(phit)}, ${rd(Tcr)})`, Math.min(i.Tstar / phit, Tcr), 'kN·m', 'NZS 3101 7.6.2.1', '?');
  const vtn = add(s10, '10.13', 'Torsional shear stress', 'vtn = Tn / (2 Ao to)', `${rd(Tn)}·10⁶/(2·${rd(Ao)}·${rd(to)})`, (Tn * 1e6) / (2 * Ao * to), 'MPa', 'NZS 3101 7.6.1.6', '✓');
  const vcomb = vstar + vtn;
  const g194: Check = neglect ? 'N/A' : okIf(vcomb <= vmax);
  chk(s10, '10.14', 'Combined shear and torsion stress', 'v* + vtn ≤ vmax', `${rd(vstar)} + ${rd(vtn)} ≤ ${rd(vmax)}`, vcomb, 'MPa', vmax, g194, 'NZS 3101 7.6.1.8', '✓');
  const AtS = add(s10, '10.15', 'Closed stirrup area required for torsion (one leg)', 'At/s = Tn / (2 Ao fyt)  [cot θ = 1]', `${rd(Tn)}·10⁶/(2·${rd(Ao)}·${rd(fyt)})`, (Tn * 1e6) / (2 * Ao * fyt), 'mm²/mm', 'NZS 3101 7.6.4.2', '✓');
  const Al = add(s10, '10.16', 'Longitudinal torsion steel required', 'Al = Tn po / (2 Ao fy)  [cot θ = 1]', `${rd(Tn)}·10⁶·${rd(po)}/(2·${rd(Ao)}·${rd(fy)})`, (Tn * 1e6 * po) / (2 * Ao * fy), 'mm²', 'NZS 3101 7.6.4.3', '✓');
  const Ab = add(s10, '10.17', 'Area of one stirrup leg', 'Ab = π dv² / 4', `π·${rd(dv)}²/4`, (PI * dv * dv) / 4, 'mm²', 'Mechanics');
  const AbS = add(s10, '10.18', 'Single-leg area per unit length provided', 'Ab / s', `${rd(Ab)}/${rd(i.s)}`, Ab / i.s, 'mm²/mm', 'Mechanics');
  const outer = AtS + AvSreq / i.nlegs;
  const g199: Check = neglect ? 'N/A' : okIf(outer <= AbS);
  chk(s10, '10.19', 'Outer-leg area per unit length required (torsion + shear share)', 'At/s + (Av/s)req / nlegs', `${rd(AtS)} + ${rd(AvSreq)}/${i.nlegs}`, outer, 'mm²/mm', AbS, g199, 'NZS 3101 7.6.4.2, 7.6.5', '?');
  const AlAvail = As + Asc - AsReq;
  const g200: Check = neglect ? 'N/A' : okIf(AlAvail >= Al);
  chk(s10, '10.20', 'Longitudinal steel available for torsion', "As + As' − As,req (flexure)", `${rd(As)} + ${rd(Asc)} − ${rd(AsReq)}`, AlAvail, 'mm²', Al, g200, 'NZS 3101 7.6.4.3', '?');
  const TnProv = (2 * Ao * Math.min((AbS - AvSreq / i.nlegs) * fyt, (AlAvail * fy) / po)) / 1e6;
  const g201: Check = neglect ? 'N/A' : okIf(TnProv >= Tn);
  chk(s10, '10.21', 'Torsion strength provided', 'Tn,prov = 2 Ao min[(Ab/s − (Av/s)req/nlegs) fyt, Al,avail fy / po]', `2·${rd(Ao)}·min((${rd(AbS)} − ${rd(AvSreq)}/${i.nlegs})·${rd(fyt)}, ${rd(AlAvail)}·${rd(fy)}/${rd(po)})/10⁶`, TnProv, 'kN·m', Tn, g201, 'NZS 3101 7.6.4.2, 7.6.4.3', '?');
  const utilT: number | null = neglect ? null : i.Tstar / (phit * TnProv);
  add(s10, '10.22', 'Torsion utilisation', 'T* / (φt Tn,prov)', neglect ? 'torsion neglected' : `${rd(i.Tstar)}/(${rd(phit)}·${rd(TnProv)})`, utilT === null ? 'N/A' : utilT, 'ratio', 'NZS 3101 7.6', '✓');
  const g203: Check = neglect ? 'N/A' : okIf(g194 === 'OK' && g199 === 'OK' && g200 === 'OK' && g201 === 'OK');
  chk(s10, '10.23', 'Torsion - overall check', 'combined stress, stirrups, longitudinal steel, strength', neglect ? 'torsion neglected' : `${g194}, ${g199}, ${g200}, ${g201}`, '', '', '', g203, 'NZS 3101 7.6', '✓');

  // ---- 11  serviceability - deflection ---------------------------------------------------
  const s11 = sec('11', '11  SERVICEABILITY - DEFLECTION (SLS)');
  const Mcr = add(s11, '11.1', 'Cracking moment', 'Mcr = fr Ig / yt', `${rd(fr)}·${rd(Ig)}/${rd(yt)}/10⁶`, (fr * Ig) / yt / 1e6, 'kN·m', 'NZS 3101 6.8.3 (Eq 6-2a)', '?');
  const tTerm = add(s11, '11.2', 'Transformed section term', 'B / (n As)', `${rd(B)}/(${rd(nMod)}·${rd(As)})`, B / (nMod * As), '1/mm', 'NZS 3101 6.8.3', '?');
  const kdCr = add(s11, '11.3', 'Neutral axis depth, cracked section', 'kd = (√(2 d B/(n As) + 1) − 1) / (B/(n As))', `(√(2·${rd(d)}·${rd(tTerm)} + 1) − 1)/${rd(tTerm)}`, (Math.sqrt(2 * tTerm * d + 1) - 1) / tTerm, 'mm', 'NZS 3101 6.8.3', '?');
  const Icr = add(s11, '11.4', 'Cracked second moment of area', 'Icr = B kd³/3 + n As (d − kd)²', `${rd(B)}·${rd(kdCr)}³/3 + ${rd(nMod)}·${rd(As)}·(${rd(d)} − ${rd(kdCr)})²`, (B * kdCr ** 3) / 3 + nMod * As * (d - kdCr) ** 2, 'mm⁴', 'NZS 3101 6.8.3', '?');
  const effI = (Ma: number) => (Ma <= Mcr ? Ig : Math.min(Ig, (Mcr / Ma) ** 3 * Ig + (1 - (Mcr / Ma) ** 3) * Icr));
  const Ies = add(s11, '11.5', 'Effective I - short-term load', 'Ie = (Mcr/Ma)³ Ig + [1 − (Mcr/Ma)³] Icr ≤ Ig', Ms <= Mcr ? `Ms ${rd(Ms)} ≤ Mcr ${rd(Mcr)}: Ig` : `(${rd(Mcr)}/${rd(Ms)})³·Ig + (1 − (${rd(Mcr)}/${rd(Ms)})³)·Icr`, effI(Ms), 'mm⁴', 'NZS 3101 6.8.3 (Eq 6-2)', '?');
  const Iel = add(s11, '11.6', 'Effective I - sustained load', 'Ie = (Mcr/Ma)³ Ig + [1 − (Mcr/Ma)³] Icr ≤ Ig', Ml <= Mcr ? `Ml ${rd(Ml)} ≤ Mcr ${rd(Mcr)}: Ig` : `(${rd(Mcr)}/${rd(Ml)})³·Ig + (1 − (${rd(Mcr)}/${rd(Ml)})³)·Icr`, effI(Ml), 'mm⁴', 'NZS 3101 6.8.3 (Eq 6-2)', '?');
  const sNear = add(s11, '11.7', 'Distance of P from nearer support (simple beam)', 'min(a, L − a)', simple ? `min(${rd(i.aPos)}, ${rd(L)} − ${rd(i.aPos)})·1000` : 'cantilever: 0', simple ? Math.min(i.aPos, L - i.aPos) * 1000 : 0, 'mm', 'Structural analysis');
  const Lmm = L * 1000;
  const amm = i.aPos * 1000;
  const d1 = simple
    ? (5 * ws * Lmm ** 4) / (384 * Ec * Ies) + (i.kP * i.P * 1000 * sNear * (Lmm * Lmm - sNear * sNear) ** 1.5) / (9 * Math.sqrt(3) * Ec * Ies * Lmm)
    : (ws * Lmm ** 4) / (8 * Ec * Ies) + (i.kP * i.P * 1000 * amm * amm * (3 * Lmm - amm)) / (6 * Ec * Ies);
  const delta1 = add(s11, '11.8', 'Short-term deflection, total load', 'Simple: 5wL⁴/384EI + P s (L² − s²)^1.5 / (9√3 EI L);  cantilever: wL⁴/8EI + P a²(3L − a)/6EI',
    simple ? `5·${rd(ws)}·${rd(Lmm)}⁴/(384·${rd(Ec)}·${rd(Ies)}) + ${i.kP}·P term (s = ${rd(sNear)})` : `${rd(ws)}·${rd(Lmm)}⁴/(8·${rd(Ec)}·${rd(Ies)}) + ${i.kP}·P term`, d1, 'mm', 'NZS 3101 6.8.3', '?');
  const dSus = add(s11, '11.9', 'Short-term deflection, sustained load', 'As above with wl, Ie,l, no P', simple ? `5·${rd(wl)}·${rd(Lmm)}⁴/(384·${rd(Ec)}·${rd(Iel)})` : `${rd(wl)}·${rd(Lmm)}⁴/(8·${rd(Ec)}·${rd(Iel)})`, simple ? (5 * wl * Lmm ** 4) / (384 * Ec * Iel) : (wl * Lmm ** 4) / (8 * Ec * Iel), 'mm', 'NZS 3101 6.8.3', '?');
  const pc2 = add(s11, '11.10', 'Compression steel ratio', "p' = As' / (B d)", `${rd(Asc)}/(${rd(B)}·${rd(d)})`, Asc / (B * d), '-', 'NZS 3101 6.8.3', '?');
  const Kcp = add(s11, '11.11', 'Long-term multiplier', "Kcp = 2 / (1 + 50 p')", `2/(1 + 50·${rd(pc2)})`, 2 / (1 + 50 * pc2), '-', 'NZS 3101 6.8.3', '?');
  const dLt = add(s11, '11.12', 'Additional long-term deflection', 'Δlt = Ks Kcp Δsustained', `${rd(i.Ks)}·${rd(Kcp)}·${rd(dSus)}`, i.Ks * Kcp * dSus, 'mm', 'NZS 3101 6.8.3', '?');
  const dTot = add(s11, '11.13', 'Total deflection', 'Δtotal = Δ1 + Δlt', `${rd(delta1)} + ${rd(dLt)}`, delta1 + dLt, 'mm', 'NZS 3101 6.8.3', '?');
  const limS = add(s11, '11.14', 'Short-term deflection limit', 'L/x (simple) or 2L/x (cantilever)', simple ? `${rd(Lmm)}/${rd(i.xs)}` : `2·${rd(Lmm)}/${rd(i.xs)}`, simple ? Lmm / i.xs : (2 * Lmm) / i.xs, 'mm', 'AS/NZS 1170.0 App. C; NZS 3101 2.4.3', '?');
  const g219 = chk(s11, '11.15', 'Short-term deflection check', 'Δ1 ≤ limit', `${rd(delta1)} ≤ ${rd(limS)}`, delta1, 'mm', limS, okIf(delta1 <= limS), 'AS/NZS 1170.0 App. C; NZS 3101 2.4.3', '?');
  const limT = add(s11, '11.16', 'Total deflection limit', 'L/x (simple) or 2L/x (cantilever)', simple ? `${rd(Lmm)}/${rd(i.xt)}` : `2·${rd(Lmm)}/${rd(i.xt)}`, simple ? Lmm / i.xt : (2 * Lmm) / i.xt, 'mm', 'AS/NZS 1170.0 App. C; NZS 3101 2.4.3', '?');
  const g221 = chk(s11, '11.17', 'Total deflection check', 'Δtotal ≤ limit', `${rd(dTot)} ≤ ${rd(limT)}`, dTot, 'mm', limT, okIf(dTot <= limT), 'AS/NZS 1170.0 App. C; NZS 3101 2.4.3', '?');

  // ---- 12  serviceability - crack control ------------------------------------------------
  const s12 = sec('12', '12  SERVICEABILITY - CRACK CONTROL (SLS)');
  const sigT = (Ms * 1e6 * yt) / Ig;
  const sigLim = 0.4 * sqrtFc;
  const g223: Check = sigT <= sigLim ? 'Not req.' : 'Check req.';
  chk(s12, '12.1', 'Tensile stress in uncracked section at service moment', 'σt = Ms yt / Ig', `${rd(Ms)}·10⁶·${rd(yt)}/${rd(Ig)}`, sigT, 'MPa', sigLim, g223, 'NZS 3101 2.4.4', '?');
  const fs = add(s12, '12.2', 'Steel stress at service moment, cracked section', 'fs = n Ms (d − kd) / Icr', `${rd(nMod)}·${rd(Ms)}·10⁶·(${rd(d)} − ${rd(kdCr)})/${rd(Icr)}`, (nMod * Ms * 1e6 * (d - kdCr)) / Icr, 'MPa', 'NZS 3101 2.4.4.6', '?');
  const heff = add(s12, '12.3', 'Effective tension zone depth', 'heff = min(2.5(D − d), D/2)', `min(2.5·(${rd(D)} − ${rd(d)}), ${rd(D)}/2)`, Math.min(2.5 * (D - d), D / 2), 'mm', 'NZS 3101 2.4.4.6', '?');
  const rhoEff = add(s12, '12.4', 'Effective steel ratio', 'ρeff = As / (B heff)', `${rd(As)}/(${rd(B)}·${rd(heff)})`, As / (B * heff), '-', 'NZS 3101 2.4.4.6', '?');
  const k4 = add(s12, '12.5', 'Shrinkage coefficient k4', 'k4 = 1 / (1 + 50 ρeff)', `1/(1 + 50·${rd(rhoEff)})`, 1 / (1 + 50 * rhoEff), '-', 'NZS 3101 2.4.4.6', '?');
  const fsc = add(s12, '12.6', 'Steel stress due to shrinkage', 'fs,c = εcs Es k4 k5 k6', `${rd(i.ecs)}·${rd(Es)}·${rd(k4)}·${rd(i.k5)}·${rd(i.k6)}`, i.ecs * Es * k4 * i.k5 * i.k6, 'MPa', 'NZS 3101 2.4.4.6', '?');
  const fsch = add(s12, '12.7', 'Effective steel stress for crack width', 'fs,ch = fs − 0.5 fs,c', `${rd(fs)} − 0.5·${rd(fsc)}`, fs - 0.5 * fsc, 'MPa', 'NZS 3101 2.4.4.6', '?');
  const betaP = add(s12, '12.8', 'Strain gradient factor', "β' = (D − kd) / (d − kd)", `(${rd(D)} − ${rd(kdCr)})/(${rd(d)} − ${rd(kdCr)})`, (D - kdCr) / (d - kdCr), '-', 'NZS 3101 2.4.4.6', '?');
  const cm = add(s12, '12.9', 'Cover to centre of nearest bar', 'cm = c + dv + db/2', `${rd(cov)} + ${rd(dv)} + ${rd(td1)}/2`, cov + dv + td1 / 2, 'mm', 'NZS 3101 2.4.4.6', '?');
  const gs = add(s12, '12.10', 'Crack spacing parameter', 'gs = √((s/2)² + cm²)', `√((${rd(spacing)}/2)² + ${rd(cm)}²)`, Math.sqrt((spacing / 2) ** 2 + cm ** 2), 'mm', 'NZS 3101 2.4.4.6', '?');
  const wCr = (2 * betaP * fsch * gs) / Es;
  const g233: Check = g223 === 'Not req.' ? 'N/A' : okIf(wCr <= i.wlim);
  chk(s12, '12.11', 'Calculated crack width', "w = 2 β' fs,ch gs / Es", `2·${rd(betaP)}·${rd(fsch)}·${rd(gs)}/${rd(Es)}`, wCr, 'mm', i.wlim, g233, 'NZS 3101 2.4.4.6 (Eq 2-7)', '?');
  const g234 = g233;
  chk(s12, '12.12', 'Crack control - overall check', 'w ≤ w,lim', g233 === 'N/A' ? 'crack check not required' : `${rd(wCr)} ≤ ${rd(i.wlim)}`, '', '', '', g234, 'NZS 3101 2.4.4', '?');

  // ---- 13  development and anchorage -----------------------------------------------------
  const s13 = sec('13', '13  DEVELOPMENT AND ANCHORAGE OF REINFORCEMENT');
  const Ldb = add(s13, '13.1', 'Basic development length - tension bars', "Ldb = 0.5 αa fy db / √f'c", `0.5·${rd(i.alphaA)}·${rd(fy)}·${rd(td1)}/√${rd(fc)}`, (0.5 * i.alphaA * fy * td1) / sqrtFc, 'mm', 'NZS 3101 8.6.3.2 (Eq 8-2)', '?');
  const cmDev = add(s13, '13.2', 'Cover or half clear spacing', 'cm = min(c + dv, s,clear / 2)', `min(${rd(cov)} + ${rd(dv)}, ${rd(clear)}/2)`, Math.min(cov + dv, clear / 2), 'mm', 'NZS 3101 8.6.3.3', '?');
  const alphaC = add(s13, '13.3', 'Confinement factor', 'αc = 1 + 0.5 (cm/db − 1.5)', `1 + 0.5·(${rd(cmDev)}/${rd(td1)} − 1.5)`, 1 + 0.5 * (cmDev / td1 - 1.5), '-', 'NZS 3101 8.6.3.3 (Eq 8-5)', '?');
  const nDev = add(s13, '13.4', 'Bars developed along splitting plane', 'n', `${tn1}`, tn1, 'no.', 'NZS 3101 8.6.3.3', '?');
  const alphaD = add(s13, '13.5', 'Transverse reinforcement factor', 'αd = 1 + √[(Atr/s) fyt / (80 n db)]', `1 + √((${rd(Av)}/${rd(i.s)})·${rd(fyt)}/(80·${nDev}·${rd(td1)}))`, 1 + Math.sqrt(((Av / i.s) * fyt) / (80 * nDev * td1)), '-', 'NZS 3101 8.6.3.3 (Eq 8-6)', '?');
  const Ld = add(s13, '13.6', 'Development length of tension bars', 'Ld = αb Ldb / (αc αd)', `${rd(i.alphaB)}/(${rd(alphaC)}·${rd(alphaD)})·${rd(Ldb)}`, (i.alphaB / (alphaC * alphaD)) * Ldb, 'mm', 'NZS 3101 8.6.3.3 (Eq 8-3)', '?');
  const AtrS = add(s13, '13.7', 'Hook confinement: footing transverse steel per unit length', 'Atr/s', `π·${rd(i.df)}²/4/${rd(i.sf)}`, (PI * i.df * i.df) / 4 / i.sf, 'mm²/mm', 'NZS 3101 8.6.10.3.1', '?');
  const hookThr = add(s13, '13.8', 'Hook confinement threshold', 'Ab / 1000', `π·${rd(i.dh)}²/4/1000`, (PI * i.dh * i.dh) / 4 / 1000, 'mm²/mm', 'NZS 3101 8.6.10.3.1', '?');
  const alpha2 = add(s13, '13.9', 'Hook factor α2', '1.0 if Atr/s < threshold, else 0.8', `${rd(AtrS)} ${AtrS < hookThr ? '<' : '≥'} ${rd(hookThr)}`, AtrS < hookThr ? 1 : 0.8, '-', 'NZS 3101 8.6.10.3.1', '?');
  const Ldh = add(s13, '13.10', 'Development length of hooked bar', "Ldh = 0.24 αb α1 α2 fy dh / √f'c", `0.24·${rd(i.alphaB)}·${rd(i.alpha1H)}·${rd(alpha2)}·${rd(fy)}·${rd(i.dh)}/√${rd(fc)}`, (0.24 * i.alphaB * i.alpha1H * alpha2 * fy * i.dh) / sqrtFc, 'mm', 'NZS 3101 8.6.10.3.1 (Eq 8-12)', '?');

  // ---- 2  design summary -----------------------------------------------------------------
  const crackRatio = wCr / i.wlim;
  const summary: SummaryRow[] = [
    { no: 1, label: 'Flexural strength (ULS)', expr: 'M* ÷ φMn', value: utilM, unit: 'ratio', check: g154, clause: 'NZS 3101 7.4.2, 9.3.8', st: '?' },
    { no: 2, label: 'Shear strength (ULS)', expr: 'V* ÷ φVn', value: utilV, unit: 'ratio', check: g179, clause: 'NZS 3101 7.5, 9.3.9', st: '✓' },
    { no: 3, label: 'Torsion (ULS)', expr: 'T* ÷ φTn,prov', value: utilT, unit: 'ratio', check: g203, clause: 'NZS 3101 7.6', st: '✓' },
    { no: 4, label: 'Deflection - short-term (SLS)', expr: 'Δ1 ÷ limit', value: delta1 / limS, unit: 'ratio', check: g219, clause: 'NZS 3101 2.4.3, 6.8; AS/NZS 1170.0 App. C', st: '?' },
    { no: 5, label: 'Deflection - total incl. long-term (SLS)', expr: 'Δtotal ÷ limit', value: dTot / limT, unit: 'ratio', check: g221, clause: 'NZS 3101 2.4.3, 6.8; AS/NZS 1170.0 App. C', st: '?' },
    { no: 6, label: 'Crack width (SLS)', expr: 'w ÷ w,lim', value: crackRatio, unit: 'ratio', check: g234, clause: 'NZS 3101 2.4.4', st: '?' },
    { no: 7, label: 'Concrete cover (durability)', expr: 'c ≥ c,min', value: cov, unit: 'mm', check: g111, clause: 'NZS 3101 Sec. 3; NZBC B2', st: '?' },
  ];
  const allOk = !summary.some((x) => x.check === 'NOT OK');

  return {
    sections,
    summary,
    overall: allOk ? 'ALL OK' : 'NOT OK',
    allOk,
    geom: {
      simple,
      tens: { n1: tn1, d1: td1, n2: tn2, d2: td2 },
      comp: { n1: cn1, d1: cd1, n2: cn2, d2: cd2 },
      d, ybar, spacing, clear, legSp, cNA, aBlock, Av,
    },
    v: {
      lam, Ec, nMod, As, Asc, d, ybar, spacing, clear, sw, Gs, w1, w3, Mstar, Vstar, Ms, Ml,
      aBlock, cNA, cb, phiMn, utilM, rho, rhoMin, AsMin, AsReq, vstar, vmax, vc, Vc, Vs, phiVn, utilV, smax, legSp,
      Tthr, Tn, TnProv, utilT: utilT ?? Number.NaN, Mcr, Icr, delta1, dLt, dTot, limS, limT,
      sigT, fs, wCr, Ldb, Ld, Ldh, g34: g34 === 'OK' ? 1 : 0, g35: g35 === 'OK' ? 1 : 0, ok: allOk ? 1 : 0,
    },
  };
}
