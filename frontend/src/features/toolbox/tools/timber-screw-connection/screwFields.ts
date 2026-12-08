// Inputs and lookup tables of the timber screw connection tool, in the order and with the
// numbering of the workbook's Connection sheet (sections 2 to 5 and 9) and its Tables sheet.
// Defaults are the workbook's example (C-01, 90 x 140 / 45 x 140 SG8 lap, 6 screws d6 x 100).

import { parseNumber } from '../../units.ts';
import type { ScrewInput } from './screwCalc.ts';

export type FieldKey =
  | 'N' | 'duration' | 'phiJ' | 'phiM'
  | 'gradeA' | 'tA' | 'bA' | 'gradeB' | 'tB' | 'bB' | 'moisture'
  | 'd' | 'L' | 'fu' | 'pre' | 'Qopt'
  | 'nx' | 'ny' | 'sx' | 'sy' | 'ex' | 'kef'
  | 'ko';

export type SelectKind = 'grade' | 'duration' | 'moisture' | 'yesno';

export interface FieldDef {
  key: FieldKey;
  no: number;
  label: string;
  symbol: string;
  unit: string;
  def: string;
  note?: string;
  select?: SelectKind;
  /** May be left blank. */
  optional?: boolean;
}

export type CalcKey = 'k1' | 'ftA' | 'rhoA' | 'ftB' | 'rhoB' | 'km' | 'My' | 'nTot' | 'nEf' | 'lap' | 'ey';

export type InputRow =
  | { kind: 'group'; title: string }
  | { kind: 'field'; field: FieldDef }
  | { kind: 'calc'; label: string; symbol: string; unit: string; basis: string; get: CalcKey };

const F = (
  no: number, key: FieldKey, label: string, symbol: string, unit: string, def: string,
  note?: string, select?: SelectKind, optional?: boolean,
): InputRow => ({ kind: 'field', field: { no, key, label, symbol, unit, def, note, select, optional } });

const G = (title: string): InputRow => ({ kind: 'group', title });

const C = (label: string, symbol: string, unit: string, basis: string, get: CalcKey): InputRow =>
  ({ kind: 'calc', label, symbol, unit, basis, get });

export const ACTION_ROWS: InputRow[] = [
  G('Design action (ULS)'),
  F(1, 'N', 'Design axial action, parallel to grain (tension or compression, magnitude)', 'N*', 'kN', '8', 'From AS/NZS 1170.0 combination'),
  F(2, 'duration', 'Duration of load (governing combination)', '', '', '5 months (imposed / roof live)', 'List - see lookup tables', 'duration'),
  C('Duration of load factor', 'k1', '-', 'AS 1720.1 Section 2 (verify table)', 'k1'),
  F(3, 'phiJ', 'Capacity factor, joints', 'phi_j', '-', '0.7', 'AS 1720.1 Table 2.1: select for application category - VERIFY'),
  F(4, 'phiM', 'Capacity factor, members in tension', 'phi_m', '-', '0.7', 'AS 1720.1 Table 2.1 - VERIFY'),
];

export const MEMBER_ROWS: InputRow[] = [
  G('Timber members - single-shear lap (A = main / pointside, B = side / headside)'),
  F(5, 'gradeA', 'Member A grade', '', '', 'SG8', 'List - see lookup tables', 'grade'),
  F(6, 'tA', 'Member A thickness', 't_A', 'mm', '90', 'Dimension in the direction of the screw axis'),
  F(7, 'bA', 'Member A width', 'b_A', 'mm', '140'),
  C("Member A characteristic tension strength", "f't,A", 'MPa', 'Lookup tables', 'ftA'),
  C('Member A characteristic density', 'rho_A', 'kg/m3', 'Lookup tables', 'rhoA'),
  F(8, 'gradeB', 'Member B grade', '', '', 'SG8', 'List - see lookup tables', 'grade'),
  F(9, 'tB', 'Member B thickness', 't_B', 'mm', '45', 'Headside member'),
  F(10, 'bB', 'Member B width', 'b_B', 'mm', '140'),
  C("Member B characteristic tension strength", "f't,B", 'MPa', 'Lookup tables', 'ftB'),
  C('Member B characteristic density', 'rho_B', 'kg/m3', 'Lookup tables', 'rhoB'),
  F(11, 'moisture', 'Moisture / service condition', '', '', 'Seasoned, remains dry in service', 'List - see lookup tables', 'moisture'),
  C('Joint moisture factor', 'k_m', '-', 'AS 1720.1 Section 4 joint factors - VERIFY', 'km'),
];

export const SCREW_ROWS: InputRow[] = [
  G('Screw'),
  F(12, 'd', 'Screw diameter (shank)', 'd', 'mm', '6'),
  F(13, 'L', 'Screw length (total, head to tip)', 'L', 'mm', '100'),
  F(14, 'fu', 'Screw steel tensile strength', 'f_u', 'MPa', '800', 'Per supplier / ETA'),
  F(15, 'pre', 'Pre-drilled?', '', '', 'Yes', 'Yes / No', 'yesno'),
  C('Yield moment', 'M_y', 'N.mm', '0.3 f_u d^2.6 (EC5 expression)', 'My'),
  F(16, 'Qopt', 'OPTIONAL: Q_k per screw from standard tables', 'Q_k', 'kN', '', 'Leave blank to use the yield-model value', undefined, true),
];

export const ARRANGEMENT_ROWS: InputRow[] = [
  G('Screw arrangement'),
  F(17, 'nx', 'Screws per row along grain (max 8)', 'n_x', 'no.', '3', 'In line with the load'),
  F(18, 'ny', 'Number of rows across grain (max 6)', 'n_y', 'no.', '2'),
  F(19, 'sx', 'Spacing along grain', 's_x', 'mm', '60'),
  F(20, 'sy', 'Spacing across grain', 's_y', 'mm', '30'),
  F(21, 'ex', 'End distance', 'e_x', 'mm', '75', 'Distance from member end to first screw'),
  F(22, 'kef', 'Row efficiency exponent', 'k_ef', '-', '0.9', 'n_ef(row) = n_x^k_ef; 1.0 = no reduction (conservative default 0.9)'),
  C('Total screws', 'n', 'no.', 'n_x . n_y', 'nTot'),
  C('Effective number of screws', 'n_ef', 'no.', 'n_y . n_x^k_ef', 'nEf'),
  C('Lap length', 'L_lap', 'mm', '2 e_x + (n_x - 1) s_x', 'lap'),
  C('Edge distance (narrower member)', 'e_y', 'mm', '(min(b_A, b_B) - (n_y - 1) s_y) / 2', 'ey'),
];

export const NET_ROWS: InputRow[] = [
  G('Net-section tension of members (at the screw line)'),
  F(23, 'ko', 'Other factors k_o (k4, k6, k12 ...)', 'k_o', '-', '1', 'Moisture / temperature / stability factors - VERIFY'),
];

export const ALL_ROWS: InputRow[] = [...ACTION_ROWS, ...MEMBER_ROWS, ...SCREW_ROWS, ...ARRANGEMENT_ROWS, ...NET_ROWS];

export const FIELDS: FieldDef[] = ALL_ROWS.flatMap((r) => (r.kind === 'field' ? [r.field] : []));

export type FieldValues = Record<FieldKey, string>;

export const defaultValues = (): FieldValues =>
  Object.fromEntries(FIELDS.map((fd) => [fd.key, fd.def])) as FieldValues;

// ---------------------------------------------------------------------------
// Lookup tables (workbook "Tables" sheet). INDICATIVE placeholders: replace with the values in
// NZS AS 1720.1:2022 and the supplier / grading certificate before relying on a result.
// ---------------------------------------------------------------------------

export interface TablesState {
  grades: { name: string; ft: string; rho: string }[];
  duration: { name: string; k1: string }[];
  moisture: { name: string; km: string }[];
  /** Detailing limits in multiples of the screw diameter d. */
  limits: { key: 'sx' | 'sy' | 'ex' | 'ey'; label: string; np: string; pd: string }[];
  pen: string;
}

export const defaultTables = (): TablesState => ({
  grades: [
    { name: 'SG6', ft: '6', rho: '350' },
    { name: 'SG8', ft: '8', rho: '400' },
    { name: 'SG10', ft: '10', rho: '450' },
    { name: 'SG12', ft: '12', rho: '500' },
    { name: 'Custom (edit)', ft: '10', rho: '450' },
  ],
  duration: [
    { name: '5 seconds (impact)', k1: '1.14' },
    { name: '5 minutes (wind gust)', k1: '1' },
    { name: '5 hours', k1: '0.97' },
    { name: '5 days', k1: '0.94' },
    { name: '5 months (imposed / roof live)', k1: '0.8' },
    { name: '>5 years (permanent)', k1: '0.57' },
  ],
  moisture: [
    { name: 'Seasoned, remains dry in service', km: '1' },
    { name: 'Unseasoned at fabrication, seasons in service', km: '0.8' },
    { name: 'Wet / unseasoned in service', km: '0.7' },
  ],
  limits: [
    { key: 'sx', label: 'Spacing along grain', np: '20', pd: '10' },
    { key: 'sy', label: 'Spacing across grain', np: '10', pd: '3' },
    { key: 'ex', label: 'End distance (loaded end)', np: '20', pd: '12' },
    { key: 'ey', label: 'Edge distance', np: '5', pd: '3' },
  ],
  pen: '8',
});

export const YESNO = ['Yes', 'No'];

export const optionsFor = (kind: SelectKind, tables: TablesState): string[] => {
  switch (kind) {
    case 'grade': return tables.grades.map((x) => x.name);
    case 'duration': return tables.duration.map((x) => x.name);
    case 'moisture': return tables.moisture.map((x) => x.name);
    default: return YESNO;
  }
};

/** Resolve the typed cells and lookups into the numbers the calculation uses. */
export function resolveInput(values: FieldValues, tables: TablesState): ScrewInput | { error: string } {
  const num = (key: FieldKey) => parseNumber(values[key]);
  for (const fd of FIELDS) {
    if (fd.select || fd.optional) continue;
    if (!Number.isFinite(num(fd.key))) {
      return { error: `Cell ${fd.symbol ? `${fd.symbol} (${fd.label.toLowerCase()})` : fd.label.toLowerCase()} is empty or not a number.` };
    }
  }
  if (values.Qopt.trim() !== '' && !Number.isFinite(num('Qopt'))) {
    return { error: 'The optional tabulated Q_k is not a number (leave it blank to use the yield model).' };
  }

  const grade = (name: string) => tables.grades.find((x) => x.name === name);
  const gA = grade(values.gradeA);
  const gB = grade(values.gradeB);
  const dur = tables.duration.find((x) => x.name === values.duration);
  const moi = tables.moisture.find((x) => x.name === values.moisture);
  if (!gA || !gB || !dur || !moi) return { error: 'A drop-down choice is not in the lookup tables. Pick it again.' };

  const tn = (text: string, what: string): number | { error: string } => {
    const v = parseNumber(text);
    return Number.isFinite(v) ? v : { error: `Lookup-table cell for ${what} is empty or not a number.` };
  };
  const pick = {
    k1: tn(dur.k1, `k1 (${dur.name})`),
    ftA: tn(gA.ft, `f't of ${gA.name}`), rhoA: tn(gA.rho, `rho_k of ${gA.name}`),
    ftB: tn(gB.ft, `f't of ${gB.name}`), rhoB: tn(gB.rho, `rho_k of ${gB.name}`),
    km: tn(moi.km, `joint moisture factor (${moi.name})`),
    pen: tn(tables.pen, 'minimum penetration'),
  };
  for (const v of Object.values(pick)) if (typeof v !== 'number') return v;
  const lim = (col: 'np' | 'pd') => {
    const out: number[] = [];
    for (const row of tables.limits) {
      const v = parseNumber(row[col]);
      if (!Number.isFinite(v)) return { error: `Detailing-limit cell for ${row.label.toLowerCase()} is empty or not a number.` };
      out.push(v);
    }
    return out as [number, number, number, number];
  };
  const limNP = lim('np');
  if (!Array.isArray(limNP)) return limNP;
  const limPD = lim('pd');
  if (!Array.isArray(limPD)) return limPD;

  return {
    N: num('N'), k1: pick.k1 as number, phiJ: num('phiJ'), phiM: num('phiM'),
    tA: num('tA'), bA: num('bA'), tB: num('tB'), bB: num('bB'),
    ftA: pick.ftA as number, rhoA: pick.rhoA as number, ftB: pick.ftB as number, rhoB: pick.rhoB as number,
    km: pick.km as number,
    d: num('d'), L: num('L'), fu: num('fu'), pre: values.pre === 'Yes' ? 1 : 0,
    Qopt: values.Qopt.trim() === '' ? Number.NaN : num('Qopt'),
    nx: num('nx'), ny: num('ny'), sx: num('sx'), sy: num('sy'), ex: num('ex'), kef: num('kef'),
    ko: num('ko'),
    limNP, limPD, limPen: pick.pen as number,
  };
}

/** Default input as numbers (the workbook's example connection). */
export const defaultInput = (): ScrewInput => {
  const r = resolveInput(defaultValues(), defaultTables());
  if ('error' in r) throw new Error(r.error);
  return r;
};
