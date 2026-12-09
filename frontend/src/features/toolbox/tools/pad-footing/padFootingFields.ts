// Input list of the pad footing tool, in the order of section 1 of the "Footing" sheet of
// Pad_Footing_NZ_B1_Design_Revised.xlsm (geometry, soil, concrete, combination factors, actions),
// then the settlement and geotechnical report inputs of sections 9.2 and 9.5.
// Defaults are the workbook's values.

import type { CodeBasis, PadInput } from './padFootingCalc.ts';
import { parseNumber } from '../../units.ts';

export interface FieldDef {
  key: string;
  no: number;
  label: string;
  symbol: string;
  unit: string;
  def: string;
  note?: string;
  /** Drop-down choices instead of a typed number. */
  options?: string[];
  /** Blank is allowed (the cell then means "none" / "unknown"). */
  optional?: boolean;
}

export type InputRow = { kind: 'group'; title: string } | { kind: 'field'; field: FieldDef };

let counter = 0;
const F = (
  key: string, label: string, symbol: string, unit: string, def: string, note?: string,
  extra?: { options?: string[]; optional?: boolean },
): InputRow => {
  counter += 1;
  return { kind: 'field', field: { key, no: counter, label, symbol, unit, def, note, ...extra } };
};
const G = (title: string): InputRow => ({ kind: 'group', title });
const YN = ['Yes', 'No'];

export const GEOMETRY_ROWS: InputRow[] = [
  G('1.1 Geometry'),
  F('B', 'Pad breadth in X direction', 'B', 'm', '3.2', 'Pad plan dimension along x'),
  F('L', 'Pad length in Y direction', 'L', 'm', '2.8', 'Pad plan dimension along y'),
  F('h', 'Pad thickness', 'h', 'm', '0.75'),
  F('cx', 'Column dimension in X', 'c_x', 'm', '0.5', 'Column concentric on pad'),
  F('cy', 'Column dimension in Y', 'c_y', 'm', '0.4'),
  F('Df', 'Depth from ground surface to underside of pad', 'D_f', 'm', '2', 'Must exceed h; fill over pad = Df - h'),
  F('Dw', 'Depth of water table below ground surface', 'D_w', 'm', '6', 'Most adverse groundwater (B1/VM2 1.2.1.5); large value = none'),
];

export const SOIL_ROWS: InputRow[] = [
  G('1.2 Soil, earth load and geotechnical strength (B1/VM2)'),
  F('gc', 'Unit weight of reinforced concrete', 'γc', 'kN/m³', '25'),
  F('gamma', 'Unit weight of soil above water table', 'γ', 'kN/m³', '18', 'Fill over pad and soil beside pad'),
  F('gammaSat', 'Saturated unit weight of soil', 'γsat', 'kN/m³', '20', 'Below water table'),
  F('gammaW', 'Unit weight of water', 'γw', 'kN/m³', '9.81'),
  F('qs', 'Ground surface surcharge (imposed, Q)', 'q_s', 'kPa', '10', "On soil over pad; ignored in q' (B1/VM2 2.1.1.7: surcharge may be removed)"),
  F('drained', 'Analysis type (B1/VM2 1.2.1.6-7)', '-', '-', 'Drained', "Drained (c', φ') or Undrained (su, φ = 0). Cohesionless soils: always Drained", { options: ['Drained', 'Undrained'] }),
  F('cEff', 'Effective cohesion', "c'", 'kPa', '0', 'Drained analysis'),
  F('phiEff', 'Effective angle of shearing resistance', "φ'", 'deg', '30', 'Drained analysis'),
  F('su', 'Undrained shear strength', 's_u', 'kPa', '60', 'Undrained analysis only'),
  F('loose', 'Loose sand (Dr<40%) or clay with LI > 0.7?', '-', '-', 'No', "Yes: use 0.67c and atan(0.67 tanφ) (B1/VM2 2.2.1.3)", { options: YN }),
  F('depthFactors', 'Include depth factors λqd, λcd?', '-', '-', 'Yes', 'B1/VM2 2.2.4.2. Select No to ignore embedment benefit (conservative)', { options: YN }),
  F('phiBc', 'Strength reduction factor, bearing / passive', 'φbc', '-', '0.5', 'Table 2.1.2.1: 0.45-0.60 (all combinations except EQ overstrength). Nominate and justify.'),
  F('phiBcE', 'Strength reduction factor, bearing - EQ overstrength', 'φbc,E', '-', '0.85', 'Table 2.1.2.1: 0.80-0.90; used only if E is an overstrength action (below)'),
  F('phiSl', 'Strength reduction factor, sliding', 'φsl', '-', '0.85', 'Table 2.1.2.1: 0.80-0.90, all combinations'),
  F('Pp', 'Ultimate passive earth resistance (side of pad)', 'P_p', 'kN', '0', 'Not allowed if clay may shrink away or soil may be removed (2.3.1.2)'),
  F('qsls', 'Geotechnical serviceability (limiting) bearing pressure', 'q_sls', 'kPa', '100', 'Geotechnical report allowable pressure (FoS = 3). Applied to the SLS G+Q maximum gross contact pressure. 0 = not used'),
];

export const CONCRETE_ROWS: InputRow[] = [
  G('1.3 Concrete, reinforcement and strength reduction (NZS 3101)'),
  F('fc', 'Specified concrete compressive strength', "f'c", 'MPa', '30', 'Lower of design / durability strength (NZS 3101 Table 3.5-3.6)'),
  F('fy', 'Lower characteristic yield strength of reinforcement', 'f_y', 'MPa', '500', 'Grade 500E (AS/NZS 4671)'),
  F('cover', 'Cover to bottom bars (concrete cast against ground)', 'c', 'mm', '75', 'Durability cover to NZS 3101 Section 3: 75 mm typical cast against earth - confirm exposure class'),
  F('dbx', 'Bars parallel to X: diameter (HD)', 'd_bx', 'mm', '16', 'Resist bending in the X direction'),
  F('sx', 'Bars parallel to X: spacing', 's_x', 'mm', '150', 'Spaced along Y'),
  F('dby', 'Bars parallel to Y: diameter (HD)', 'd_by', 'mm', '16', 'Resist bending in the Y direction'),
  F('sy', 'Bars parallel to Y: spacing', 's_y', 'mm', '150', 'Spaced along X'),
  F('bottom', 'Bottom layer of bars runs parallel to', '-', 'X / Y', 'X', 'Lower layer gets the larger effective depth', { options: ['X', 'Y'] }),
  F('phiF', 'Strength reduction factor, flexure', 'φ', '-', '0.85', 'NZS 3101 2.3.2.2(c)'),
  F('phiV', 'Strength reduction factor, shear', 'φ', '-', '0.75', 'NZS 3101 2.3.2.2(d)'),
  F('eOver', 'Is E an overstrength / capacity-design action?', '-', '-', 'No', 'Yes: φ = 1.0 (NZS 3101 2.3.2.2(a)) and φbc,E for bearing', { options: YN }),
  F('ka', 'Aggregate size factor ka', 'k_a', '-', '1', 'NZS 3101 9.3.9.3.4: 1.0 for >= 20 mm aggregate, 0.85 for 10 mm'),
  F('beamMin', "Also apply beam-type minimum steel √f'c/(4fy)·b·d?", '-', '-', 'No', 'NZS 3101 9.3.8.2.1 is written for beams; select Yes to be conservative for the pad', { options: YN }),
  F('rhoS', 'Minimum steel ratio on gross section (shrinkage / temperature)', 'ρs', '-', '0.0014', 'Grade 500 minimum on bh - confirm against NZS 3101 8.8 for your case'),
];

export const COMBO_ROWS: InputRow[] = [
  G('1.4 Load combination parameters (AS/NZS 1170.0 Table 4.1)'),
  F('psiC', 'Combination factor for imposed action with wind', 'ψc', '-', '0.4', 'From AS/NZS 1170.0 Table 4.1 for the occupancy'),
  F('psiE', 'Earthquake combination factor for imposed action', 'ψE', '-', '0.3', 'AS/NZS 1170.0 Table 4.1 (e.g. 0.3 office / residential, 0.6 storage)'),
  F('plotComb', 'Combination shown in drawings (0 = governing structural)', '-', '1-8', '0', 'Drawings follow this combination'),
];

export const REPORT_ROWS: InputRow[] = [
  G('9.5 Geotechnical report bearing limits'),
  F('qUltReport', 'Report ultimate bearing capacity', 'q_u,rep', 'kPa', '300', 'Independent project cap in addition to the B1/VM2 analytical bearing model'),
  F('phiReport', 'Report strength reduction factor', 'φ', '-', '0.5', 'Dependable capacity = φ x ultimate'),
];

export const SETTLE_ROWS: InputRow[] = [
  G('9.2 Settlement assumptions (preliminary - not a B1/VM2 prescribed method)'),
  F('Hcomp', 'Compression depth below base', 'H', 'm', '5', 'Split into 10 layers; measured below the pad underside'),
  F('Ecomp', 'Young modulus (provisional)', 'E', 'kPa', '15000', 'Confirm drained, strain-appropriate settlement modulus'),
  F('nu', 'Poisson ratio (assumed)', 'ν', '-', '0.3', '0 <= ν < 0.49'),
  F('gamma0', 'Original soil bulk unit weight', 'γ0', 'kN/m³', '17', 'Used for the removed overburden; structural earth-load inputs are kept'),
  F('Dgw', 'Groundwater depth below ground (settlement)', 'D_gw', 'm', '3.2', 'Seasonal adverse level requires confirmation; the ULS input Dw stays separate'),
  F('Dinv', 'Investigation depth below ground', 'D_inv', 'm', '5', 'Deeper continuation is an assumption'),
  F('stiffConfirmed', 'Settlement stiffness confirmed?', '-', '-', 'No', 'Set Yes only after E, ν and drainage / strain assumptions are confirmed', { options: YN }),
  F('deepConfirmed', 'Deeper profile confirmed?', '-', '-', 'No', 'Set Yes only after the soil below the investigated depth is confirmed', { options: YN }),
  F('limitTotal', 'Agreed total settlement limit', '', 'mm', '', 'Required for a total settlement check. Leave blank until agreed', { optional: true }),
  F('refSettlement', 'Reference footing settlement', '', 'mm', '', 'Independently assessed settlement of the neighbouring footing; blank is unknown, not zero', { optional: true }),
  F('distance', 'Horizontal comparison distance', '', 'm', '6', 'B1/VM2 guidance is over 6 m; other distances need a project criterion'),
  F('diffCriterion', 'Differential settlement criterion', '', 'mm', '25', 'B1/VM2 C.2.1.2 informative guidance at 6 m'),
];

export const ACTION_ROWS = [
  { key: 'N', label: 'Vertical force N (compression +)', symbol: 'N', unit: 'kN', note: 'Wu and Eu are signed; applied with +/- in combinations 3-8' },
  { key: 'Hx', label: 'Horizontal force in X', symbol: 'Hx', unit: 'kN', note: 'Acts at the top of the pad' },
  { key: 'Hy', label: 'Horizontal force in Y', symbol: 'Hy', unit: 'kN', note: 'Acts at the top of the pad' },
  { key: 'Mx', label: 'Moment about X axis', symbol: 'Mx', unit: 'kNm', note: '+Mx: more pressure on the +y edge' },
  { key: 'My', label: 'Moment about Y axis', symbol: 'My', unit: 'kNm', note: '+My: more pressure on the +x edge' },
] as const;
export const ACTION_COLS = ['G permanent', 'Q imposed', 'Wu wind ULS', 'Eu earthq. ULS'] as const;

const ACTION_DEFAULTS: Record<string, string[]> = {
  N: ['1100', '500', '-80', '150'],
  Hx: ['15', '30', '45', '90'],
  Hy: ['10', '20', '30', '60'],
  Mx: ['90', '60', '70', '140'],
  My: ['130', '90', '100', '210'],
};

const ALL_ROWS: InputRow[] = [
  ...GEOMETRY_ROWS, ...SOIL_ROWS, ...CONCRETE_ROWS, ...COMBO_ROWS, ...REPORT_ROWS, ...SETTLE_ROWS,
];

const ROW_FIELDS: FieldDef[] = ALL_ROWS.flatMap((r) => (r.kind === 'field' ? [r.field] : []));

const ACTION_FIELDS: FieldDef[] = ACTION_ROWS.flatMap((row) =>
  ACTION_COLS.map((col, c) => ({
    key: `${row.key}${c}`, no: 0, label: `${row.label} - ${col}`, symbol: row.symbol, unit: row.unit, def: ACTION_DEFAULTS[row.key][c],
  })),
);

export const FIELDS: FieldDef[] = [...ROW_FIELDS, ...ACTION_FIELDS];

export type FieldValues = Record<string, string>;

export const defaultValues = (): FieldValues =>
  Object.fromEntries(FIELDS.map((fd) => [fd.key, fd.def]));

/** Header block (title and job data). */
export interface Header { project: string; jobNo: string; date: string; rev: string; basis: CodeBasis }
export const defaultHeader = (): Header => ({
  project: 'Pad footing', jobNo: '', date: '9 December 2026', rev: 'A', basis: 'B1/VM2',
});

/** Typed cells to numbers. A blank optional cell is NaN; any other bad cell is reported by firstProblem. */
export function buildInput(values: FieldValues, header: Header): PadInput {
  const num: Record<string, number> = {};
  FIELDS.forEach((fd) => {
    if (fd.options) return;
    const n = parseNumber(values[fd.key]);
    num[fd.key] = Number.isFinite(n) ? n : Number.NaN;
  });
  const str = (k: string) => values[k];
  const four = (k: string) => [0, 1, 2, 3].map((c) => num[`${k}${c}`]) as [number, number, number, number];
  return {
    basis: header.basis,
    B: num.B, L: num.L, h: num.h, cx: num.cx, cy: num.cy, Df: num.Df, Dw: num.Dw,
    gc: num.gc, gamma: num.gamma, gammaSat: num.gammaSat, gammaW: num.gammaW, qs: num.qs,
    drained: str('drained') as PadInput['drained'], cEff: num.cEff, phiEff: num.phiEff, su: num.su,
    loose: str('loose') as PadInput['loose'], depthFactors: str('depthFactors') as PadInput['depthFactors'],
    phiBc: num.phiBc, phiBcE: num.phiBcE, phiSl: num.phiSl, Pp: num.Pp, qsls: num.qsls,
    fc: num.fc, fy: num.fy, cover: num.cover, dbx: num.dbx, sx: num.sx, dby: num.dby, sy: num.sy,
    bottom: str('bottom') as PadInput['bottom'], phiF: num.phiF, phiV: num.phiV, eOver: str('eOver') as PadInput['eOver'],
    ka: num.ka, beamMin: str('beamMin') as PadInput['beamMin'], rhoS: num.rhoS,
    psiC: num.psiC, psiE: num.psiE, plotComb: num.plotComb,
    N: four('N'), Hx: four('Hx'), Hy: four('Hy'), Mx: four('Mx'), My: four('My'),
    qUltReport: num.qUltReport, phiReport: num.phiReport,
    Hcomp: num.Hcomp, Ecomp: num.Ecomp, nu: num.nu, gamma0: num.gamma0, Dgw: num.Dgw, Dinv: num.Dinv,
    stiffConfirmed: str('stiffConfirmed') as PadInput['stiffConfirmed'], deepConfirmed: str('deepConfirmed') as PadInput['deepConfirmed'],
    limitTotal: num.limitTotal, refSettlement: num.refSettlement, distance: num.distance, diffCriterion: num.diffCriterion,
  };
}

/** Default input as numbers (the workbook's values). */
export const defaultInput = (): PadInput => buildInput(defaultValues(), defaultHeader());
