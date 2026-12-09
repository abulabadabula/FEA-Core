// Inputs, grade table and defaults of the timber beam tool (NZS AS 1720.1:2022, New Zealand).
// All cells are kept as text, as on a sheet; resolveInput() turns them into numbers.

import { parseNumber } from '../../units.ts';
import type { BeamInput, Duration, Restraint } from './timberBeamCalc.ts';

export type GradeKind = 'sawn' | 'glulam' | 'lvl';

export const GRADE_COLS = ['fb', 'fs', 'fsj', 'fp', 'E', 'Elb', 'rho', 'phi'] as const;
export type GradeCol = (typeof GRADE_COLS)[number];
export type GradeRow = { name: string; kind: GradeKind } & Record<GradeCol, string>;

const G = (
  name: string, kind: GradeKind, fb: number, fs: number, fp: number, E: number, Elb: number, rho: number, phi: number,
): GradeRow => ({
  name, kind, fb: `${fb}`, fs: `${fs}`, fsj: `${fs}`, fp: `${fp}`, E: `${E}`, Elb: `${Elb}`, rho: `${rho}`, phi: `${phi}`,
});

// name, kind, f'b, f's, f'p, E, E lower bound, density for self-weight, phi
export const defaultGrades = (): GradeRow[] => [
  G('SG6', 'sawn', 10, 3.8, 6.9, 6000, 4000, 450, 0.8),
  G('SG8', 'sawn', 14, 3.8, 6.9, 8000, 5400, 450, 0.8),
  G('SG10', 'sawn', 20, 3.8, 6.9, 10000, 6700, 500, 0.8),
  G('SG12', 'sawn', 28, 3.8, 6.9, 12000, 8700, 540, 0.8),
  G('GL8', 'glulam', 19, 3.7, 6.9, 8000, 8000, 500, 0.8),
  G('GL10', 'glulam', 22, 3.7, 6.9, 10000, 10000, 500, 0.8),
  G('GL12', 'glulam', 25, 3.7, 6.9, 11500, 11500, 500, 0.8),
  G('LVL hySPAN', 'lvl', 50, 4.6, 12, 13200, 13200, 600, 0.9),
  G('LVL hy90', 'lvl', 34, 4.6, 12, 9500, 9500, 600, 0.9),
  G('LVL hyCHORD', 'lvl', 40, 4.4, 12, 11000, 11000, 600, 0.9),
];

export const DURATIONS: Duration[] = [
  { name: 'Permanent (50+ years)', k1: 0.57 },
  { name: 'Medium (5 months)', k1: 0.8 },
  { name: 'Short (5 days)', k1: 0.94 },
  { name: 'Brief (5 seconds)', k1: 1.0 },
];

export const RESTRAINTS: Record<Restraint, string> = {
  continuous: 'Continuous',
  discrete: 'At spacing',
  none: 'Supports only',
};
const NOTCH_TYPES = ['None', 'End supports (bottom)', 'In span'];
const YESNO = ['Yes', 'No'];
const FACES = ['Bottom', 'Top'];
const BREADTH = ['Single member', 'Combined'];

export interface FieldDef {
  key: FieldKey;
  label: string;
  symbol: string;
  unit: string;
  def: string;
  note?: string;
  options?: string[] | 'grade';
  optional?: boolean;
}

export type FieldKey =
  | 'grade' | 'b' | 'd' | 'ncom' | 'nmem' | 'spacing' | 'k4' | 'k6' | 'k11'
  | 'spans' | 'cantL' | 'cantR' | 'lbEnd' | 'lbInt'
  | 'topType' | 'topLay' | 'botType' | 'botLay' | 'breadth' | 'r'
  | 'selfWt' | 'g' | 'q' | 'qc' | 'w' | 'durQ'
  | 'psiS' | 'psiL' | 'psiC' | 'j2' | 'limS' | 'limL'
  | 'notch' | 'dn' | 'ln' | 'xn' | 'face' | 'g40';

export interface Group { title: string; fields: FieldDef[] }

const F = (
  key: FieldKey, label: string, symbol: string, unit: string, def: string,
  note?: string, options?: FieldDef['options'], optional?: boolean,
): FieldDef => ({ key, label, symbol, unit, def, note, options, optional });

export const GROUPS: Group[] = [
  {
    title: '1  Member and material',
    fields: [
      F('grade', 'Timber grade', '', '', 'SG8', 'Properties from the grade table below', 'grade'),
      F('b', 'Breadth of one member', 'b', 'mm', '45'),
      F('d', 'Depth', 'd', 'mm', '240'),
      F('ncom', 'Members fastened side by side', 'n_com', '-', '2'),
      F('nmem', 'Parallel beams sharing load', 'n_mem', '-', '1', '1 = no load sharing between beams'),
      F('spacing', 'Spacing of parallel beams', 's', 'mm', '0', 'Used only when n_mem > 1'),
      F('k4', 'Partial seasoning factor', 'k4', '-', '1', '1.0 for seasoned timber, dry in service'),
      F('k6', 'Temperature factor', 'k6', '-', '1', '1.0 for New Zealand'),
      F('k11', 'Size factor (bending)', 'k11', '-', '', 'Blank = automatic', undefined, true),
    ],
  },
  {
    title: '2  Spans and bearings',
    fields: [
      F('spans', 'Clear span(s), left to right', 'L_c', 'm', '2.925', 'Comma separated, up to 4 (e.g. 3, 3.6)'),
      F('cantL', 'Left cantilever, clear', '', 'm', '0'),
      F('cantR', 'Right cantilever, clear', '', 'm', '0'),
      F('lbEnd', 'Bearing length, end supports', 'l_b', 'mm', '75'),
      F('lbInt', 'Bearing length, interior supports', 'l_b', 'mm', '90'),
    ],
  },
  {
    title: '3  Lateral restraint (stability)',
    fields: [
      F('topType', 'Top edge restraint', '', '', 'At spacing', 'Compression edge in sagging', Object.values(RESTRAINTS)),
      F('topLay', 'Top restraint spacing', 'L_ay', 'mm', '450', 'Joist / purlin centres'),
      F('botType', 'Bottom edge restraint', '', '', 'Supports only', 'Compression edge in hogging / uplift', Object.values(RESTRAINTS)),
      F('botLay', 'Bottom restraint spacing', 'L_ay', 'mm', '1200'),
      F('breadth', 'Breadth used for slenderness', '', '', 'Single member', 'Combined only if fastened to act as one', BREADTH),
      F('r', 'Temporary / total action ratio', 'r', '-', '0.25', 'Used in the material constant rho_b'),
    ],
  },
  {
    title: '4  Actions (unfactored, + downward)',
    fields: [
      F('selfWt', 'Add self-weight', '', '', 'No', '', YESNO),
      F('g', 'Permanent line load', 'G', 'kN/m', '0.84'),
      F('q', 'Imposed line load', 'Q', 'kN/m', '3.15', 'Pattern loaded over spans'),
      F('qc', 'Imposed concentrated load (moving)', 'Q_c', 'kN', '1.8', 'Not combined with Q'),
      F('w', 'Ultimate wind line load', 'W_u', 'kN/m', '0', 'Negative = uplift'),
      F('durQ', 'Duration of the imposed load Q', '', '', 'Medium (5 months)', 'Sets k1 for 1.2G + 1.5Q', DURATIONS.map((x) => x.name)),
    ],
  },
  {
    title: '5  Serviceability and combination factors',
    fields: [
      F('psiS', 'Short-term factor', 'psi_s', '-', '0.7'),
      F('psiL', 'Long-term factor', 'psi_l', '-', '0.4'),
      F('psiC', 'Combination factor with wind', 'psi_c', '-', '0.4'),
      F('j2', 'Creep factor', 'k2', '-', '2'),
      F('limS', 'Short-term limit, span /', '', '', '400'),
      F('limL', 'Long-term limit, span /', '', '', '250'),
    ],
  },
  {
    title: '6  Notch',
    fields: [
      F('notch', 'Notch', '', '', 'None', '', NOTCH_TYPES),
      F('dn', 'Notch depth', 'd_notch', 'mm', '50'),
      F('ln', 'End notch length from member end', 'l_n', 'mm', '100', 'End notches only'),
      F('xn', 'Position of in-span notch', 'x_n', 'm', '1.0', 'From the left end; in-span only'),
      F('face', 'Face of in-span notch', '', '', 'Bottom', 'In-span only', FACES),
      F('g40', 'Notch coefficient', 'g40', '-', '', 'Blank = 9.0 / d^0.33 - VERIFY', undefined, true),
    ],
  },
];

export const FIELDS = GROUPS.flatMap((g) => g.fields);
export type FieldValues = Record<FieldKey, string>;
export interface PointRow { x: string; g: string; q: string }
export const MAX_POINTS = 6;

export const defaultValues = (): FieldValues =>
  Object.fromEntries(FIELDS.map((fd) => [fd.key, fd.def])) as FieldValues;
export const defaultPoints = (): PointRow[] =>
  Array.from({ length: MAX_POINTS }, () => ({ x: '', g: '', q: '' }));

export type Resolved = { input: BeamInput; error?: undefined } | { error: string; input?: undefined };

export function resolveInput(v: FieldValues, points: PointRow[], grades: GradeRow[]): Resolved {
  const errors: string[] = [];
  const label = (key: FieldKey) => FIELDS.find((fd) => fd.key === key)?.label ?? key;

  /** A number that must satisfy min <= x <= max. */
  const n = (key: FieldKey, min: number, max = 1e9): number => {
    const x = parseNumber(v[key]);
    if (!(x >= min && x <= max)) {
      errors.push(`${label(key)}: enter a number${max < 1e9 ? ` from ${min} to ${max}` : min > -1e9 ? ` of at least ${min}` : ''}.`);
    }
    return x;
  };
  const opt = (key: FieldKey): number => (v[key].trim() === '' ? Number.NaN : n(key, 1e-6));

  const grade = grades.find((g) => g.name === v.grade);
  if (!grade) return { error: 'Choose a timber grade.' };
  const props = Object.fromEntries(GRADE_COLS.map((c) => [c, parseNumber(grade[c])])) as Record<GradeCol, number>;
  if (GRADE_COLS.some((c) => !(props[c] > 0))) return { error: `Grade table: every value of ${grade.name} must be greater than zero.` };

  const spans = v.spans.split(/[,;\s]+/).filter(Boolean).map(parseNumber);
  if (spans.length < 1 || spans.length > 4 || spans.some((s) => !(s >= 0.2 && s <= 30))) {
    errors.push('Clear spans: enter 1 to 4 lengths between 0.2 and 30 m, separated by commas.');
  }

  const pts = points.flatMap((p, i) => {
    if (!p.x.trim() && !p.g.trim() && !p.q.trim()) return [];
    const x = parseNumber(p.x);
    const g = p.g.trim() ? parseNumber(p.g) : 0;
    const q = p.q.trim() ? parseNumber(p.q) : 0;
    if (!(x >= 0) || !Number.isFinite(g) || !Number.isFinite(q)) {
      errors.push(`Point load ${i + 1}: enter a position and numeric G / Q.`);
      return [];
    }
    return [{ x, g, q }];
  });

  const restraint = (text: string): Restraint =>
    (Object.keys(RESTRAINTS) as Restraint[]).find((k) => RESTRAINTS[k] === text) ?? 'none';
  const notch = v.notch === NOTCH_TYPES[1] ? 'end' : v.notch === NOTCH_TYPES[2] ? 'span' : 'none';
  const d = n('d', 20, 3000);
  const ncom = n('ncom', 1, 10);
  const nmem = n('nmem', 1, 100);
  if (!Number.isInteger(ncom) || !Number.isInteger(nmem)) errors.push('Member counts must be whole numbers.');

  const input: BeamInput = {
    gradeName: grade.name, kind: grade.kind, ...props,
    b: n('b', 10, 1000), d, ncom, nmem, spacing: n('spacing', 0),
    k4: n('k4', 0.1, 2), k6: n('k6', 0.1, 2), k11: opt('k11'),
    spans, cantL: n('cantL', 0, 15), cantR: n('cantR', 0, 15),
    lbEnd: n('lbEnd', 10, 1000), lbInt: n('lbInt', 10, 1000),
    top: { type: restraint(v.topType), lay: restraint(v.topType) === 'discrete' ? n('topLay', 50) : 0 },
    bot: { type: restraint(v.botType), lay: restraint(v.botType) === 'discrete' ? n('botLay', 50) : 0 },
    combinedBreadth: v.breadth === BREADTH[1], r: n('r', 0.01, 1),
    selfWt: v.selfWt === 'Yes', g: n('g', -1e8), q: n('q', 0), qc: n('qc', 0), w: n('w', -1e8),
    durQ: DURATIONS.find((x) => x.name === v.durQ) ?? DURATIONS[1],
    points: pts,
    psiS: n('psiS', 0, 1.5), psiL: n('psiL', 0, 1.5), psiC: n('psiC', 0, 1.5), j2: n('j2', 1, 4),
    limS: n('limS', 50, 2000), limL: n('limL', 50, 2000),
    notch,
    dn: notch === 'none' ? 0 : n('dn', 1, d * 0.5),
    ln: notch === 'end' ? n('ln', 1) : 0,
    xn: notch === 'span' ? n('xn', 0) : 0,
    face: v.face === 'Top' ? 'top' : 'bottom',
    g40: notch === 'none' ? Number.NaN : opt('g40'),
  };
  return errors.length ? { error: errors[0] } : { input };
}
