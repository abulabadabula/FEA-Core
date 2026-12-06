// Input list of the concrete beam tool, in the order and with the numbering of the
// workbook's "4  INPUT DATA" tables (Concrete_Beam_Calc_NZS3101_rev.xlsx).
// Defaults are the workbook's current inputs (Concrete Edge Beam EB2).

import type { BeamInput } from './concreteBeamCalc.ts';

/** Clause status column of the workbook: cross-checked (✓), to confirm (?) or none. */
export type ClauseStatus = '✓' | '?' | '';

export interface FieldDef {
  key: keyof BeamInput;
  no: string;
  label: string;
  symbol: string;
  unit: string;
  def: string;
  basis?: string;
  st: ClauseStatus;
  /** Drop-down choices instead of a typed number. */
  options?: string[];
}

export type InputRow =
  | { kind: 'group'; title: string }
  | { kind: 'field'; field: FieldDef };

const F = (
  no: string, key: keyof BeamInput, label: string, symbol: string, unit: string, def: string,
  basis: string | undefined, st: ClauseStatus, options?: string[],
): InputRow => ({ kind: 'field', field: { no, key, label, symbol, unit, def, basis, st, options } });

const G = (title: string): InputRow => ({ kind: 'group', title });

export const BEAM_TYPES = ['Simple beam', 'Cantilever beam'];
export const EXPOSURES = ['A1', 'A2', 'B1', 'B2', 'C', 'U'];

export const MATERIAL_ROWS: InputRow[] = [
  G('4A  Materials'),
  F('4.1', 'rhoc', 'Concrete density', 'ρc', 'kg/m³', '2400', 'NZS 3101 5.2.3 (ρ in Eq 5-1); AS/NZS 1170.1', '?'),
  F('4.2', 'fc', 'Specified compressive strength', "f'c", 'MPa', '25', "NZS 3101 5.2.1; durability minimum f'c - Sec. 3", '?'),
  F('4.3', 'da', 'Maximum aggregate size', 'da', 'mm', '19', 'NZS 3101 9.3.9.3.4 (ka)', '?'),
  F('4.4', 'exposure', 'Exposure classification', 'A1 ... U', '', 'A2', 'NZS 3101 Table 3.1; NZBC B2 (information only)', '?', EXPOSURES),
  F('4.5', 'fy', 'Yield strength - longitudinal bars', 'fy', 'MPa', '500', 'NZS 3101 5.3.3 (fy ≤ 500 MPa); AS/NZS 4671', '?'),
  F('4.6', 'fyt', 'Yield strength - transverse bars (stirrups)', 'fyt', 'MPa', '250', 'NZS 3101 5.3.3; AS/NZS 4671 (grade 300E is current)', '?'),
  F('4.7', 'Es', 'Elastic modulus of reinforcement', 'Es', 'MPa', '200000', 'NZS 3101 5.3.3', '?'),
  F('4.8', 'ecu', 'Ultimate concrete compressive strain', 'εcu', '-', '0.003', 'NZS 3101 7.4.2.1', '?'),
  F('4.9', 'g', 'Gravitational acceleration', 'g', 'm/s²', '9.81', 'AS/NZS 1170.1', '?'),
];

export const GEOMETRY_ROWS: InputRow[] = [
  G('4B  Member geometry and reinforcement'),
  F('4.10', 'beamType', 'Beam type (tension face: simple = bottom, cantilever = top)', '', '', 'Simple beam', 'Structural model', '', BEAM_TYPES),
  F('4.11', 'B', 'Breadth', 'B = bw', 'mm', '600', 'NZS 3101 Notation (bw)', '?'),
  F('4.12', 'D', 'Overall depth', 'D', 'mm', '400', 'NZS 3101 Notation (h)', '?'),
  F('4.13', 'L', 'Span (simple) / projection (cantilever)', 'L', 'm', '2.4', 'NZS 3101 6.8 (span)', '?'),
  F('4.14', 'c', 'Concrete cover to stirrups', 'c', 'mm', '75', 'NZS 3101 Sec. 3 (cover)', '?'),
  F('4.15', 'cmin', 'Minimum cover required (exposure / ground contact)', 'c,min', 'mm', '75', 'NZS 3101 Sec. 3 cover tables; NZBC B2', '?'),
  F('4.16', 'nb1', 'Bottom bars, 1st layer - number', 'nb1', 'no.', '6', 'Detailing', ''),
  F('4.17', 'db1', 'Bottom bars, 1st layer - diameter (HD)', 'db1', 'mm', '20', 'Detailing', ''),
  F('4.18', 'nb2', 'Bottom bars, 2nd layer - number', 'nb2', 'no.', '0', 'Detailing', ''),
  F('4.19', 'db2', 'Bottom bars, 2nd layer - diameter', 'db2', 'mm', '0', 'Detailing', ''),
  F('4.20', 'nt1', 'Top bars, 1st layer - number', 'nt1', 'no.', '6', 'Detailing', ''),
  F('4.21', 'dt1', 'Top bars, 1st layer - diameter (HD)', 'dt1', 'mm', '16', 'Detailing', ''),
  F('4.22', 'nt2', 'Top bars, 2nd layer - number', 'nt2', 'no.', '0', 'Detailing', ''),
  F('4.23', 'dt2', 'Top bars, 2nd layer - diameter', 'dt2', 'mm', '0', 'Detailing', ''),
  F('4.24', 'sv', 'Clear spacing between bar layers', 'sv', 'mm', '25', 'NZS 3101 8.3 (bar spacing)', '?'),
  F('4.25', 'nlegs', 'Stirrup legs', 'nlegs', 'no.', '4', 'Detailing', ''),
  F('4.26', 'dv', 'Stirrup bar diameter', 'dv', 'mm', '10', 'Detailing', ''),
  F('4.27', 's', 'Stirrup spacing along beam', 's', 'mm', '100', 'Detailing', ''),
];

export const ACTION_ROWS: InputRow[] = [
  G('4C  Actions'),
  F('4.28', 'G', 'Additional dead load (excl. self-weight)', 'G', 'kN/m', '12', 'AS/NZS 1170.1', '?'),
  F('4.29', 'Q', 'Live load', 'Q', 'kN/m', '7.5', 'AS/NZS 1170.1', '?'),
  F('4.30', 'P', 'Concentrated action (treated as earthquake action E)', 'P', 'kN', '125', 'NZS 1170.5; AS/NZS 1170.0 cl 4.2.2(e)', '?'),
  F('4.31', 'aPos', 'Position of P from left support (simple) / fixed end (cantilever)', 'a', 'm', '1.6', 'Structural model', ''),
  F('4.32', 'psis', 'Short-term serviceability factor', 'ψs', '-', '0.7', 'AS/NZS 1170.0 Table 4.1', '?'),
  F('4.33', 'psil', 'Long-term serviceability factor', 'ψl', '-', '0.4', 'AS/NZS 1170.0 Table 4.1', '?'),
  F('4.34', 'psiE', 'Earthquake combination factor', 'ψE', '-', '0.3', 'AS/NZS 1170.0 Table 4.1', '?'),
  F('4.35', 'kP', 'Include P in serviceability deflection / crack checks (1 = yes, 0 = no)', 'kP', '-', '1', "Engineer's judgement (P is earthquake action in ULS)", '', ['1', '0']),
];

export const OTHER_ROWS: InputRow[] = [
  G('4D  Other design inputs'),
  F('4.36', 'Tstar', 'Design torsion (compatibility torsion from raft rib negative moment)', 'T*', 'kN·m', '8.04', 'NZS 3101 7.6.1', '✓'),
  F('4.37', 'Nstar', 'Axial force with torsion (tension +ve)', 'N*', 'kN', '0', 'NZS 3101 7.6.1.2', '✓'),
  F('4.38', 'Ks', 'Long-term deflection support factor', 'Ks', '-', '1', 'NZS 3101 6.8.3', '?'),
  F('4.39', 'xs', 'Short-term deflection limit denominator (simple: L/x; cantilever: 2L/x)', 'x', '-', '400', 'AS/NZS 1170.0 App. C; NZS 3101 2.4.3', '?'),
  F('4.40', 'xt', 'Total deflection limit denominator (simple: L/x; cantilever: 2L/x)', 'x', '-', '300', 'AS/NZS 1170.0 App. C; NZS 3101 2.4.3', '?'),
  F('4.41', 'wlim', 'Limiting crack width', 'w,lim', 'mm', '0.3', 'NZS 3101 2.4.4 / Table C2.1 (recommended maximum)', '?'),
  F('4.42', 'ecs', 'Free shrinkage strain', 'εcs', '-', '0.0006', 'NZS 3101 2.4.4.6', '?'),
  F('4.43', 'k5', 'Crack coefficient k5', 'k5', '-', '1', 'NZS 3101 2.4.4.6', '?'),
  F('4.44', 'k6', 'Crack coefficient k6', 'k6', '-', '1', 'NZS 3101 2.4.4.6', '?'),
  F('4.45', 'alphaA', 'Bar location factor', 'αa', '-', '1.3', 'NZS 3101 8.6.3.2', '?'),
  F('4.46', 'alphaB', 'Excess reinforcement factor (As,req / As,prov; 1.0 conservative)', 'αb', '-', '1', 'NZS 3101 8.6.3.3 Eq 8-4', '?'),
  F('4.47', 'dh', 'Hooked starter bar diameter (block wall vertical bar)', 'dh', 'mm', '16', 'NZS 3101 8.6.10', '?'),
  F('4.48', 'alpha1H', 'Hook factor α1 (cover to hook)', 'α1', '-', '0.7', 'NZS 3101 8.6.10.3.1', '?'),
  F('4.49', 'df', 'Footing transverse bar diameter (hook confinement)', 'df', 'mm', '6', 'NZS 3101 8.6.10.3.1', '?'),
  F('4.50', 'sf', 'Footing transverse bar spacing', 'sf', 'mm', '400', 'NZS 3101 8.6.10.3.1', '?'),
];

export const ALL_ROWS: InputRow[] = [...MATERIAL_ROWS, ...GEOMETRY_ROWS, ...ACTION_ROWS, ...OTHER_ROWS];

export const FIELDS: FieldDef[] = ALL_ROWS.flatMap((r) => (r.kind === 'field' ? [r.field] : []));

/** Fields that hold text (drop-downs that are not numbers). */
export const TEXT_KEYS: (keyof BeamInput)[] = ['beamType', 'exposure'];

export type FieldValues = Record<keyof BeamInput, string>;

export const defaultValues = (): FieldValues =>
  Object.fromEntries(FIELDS.map((fd) => [fd.key, fd.def])) as FieldValues;

/** Default input (the workbook's example beam EB2). */
export const defaultInput = (): BeamInput =>
  Object.fromEntries(
    FIELDS.map((fd) => [fd.key, TEXT_KEYS.includes(fd.key) ? fd.def : Number(fd.def)]),
  ) as unknown as BeamInput;

export const DESIGN_BASIS: [string, string, string, string, string][] = [
  ['3.1', 'Compliance path - NZ Building Code', 'Clauses B1 Structure and B2 Durability via B1/VM1', 'NZBC B1, B2; B1/VM1 (cites AS/NZS 1170 and NZS 3101)', '?'],
  ['3.2', 'Concrete design standard', 'NZS 3101:Part 1:2006 incl. Amendments 1, 2 and 3', 'NZS 3101:Part 1:2006 (A1-A3)', '✓'],
  ['3.3', 'Actions and load combinations', 'ULS and SLS combinations', 'AS/NZS 1170.0 cl 4.2.2 (ULS), cl 4.3 (SLS)', '?'],
  ['3.4', 'Earthquake action', 'E is entered as the point load P (as original sheet)', 'NZS 1170.5; AS/NZS 1170.0 cl 4.2.2(e)', '?'],
  ['3.5', 'Reinforcement grades', 'AS/NZS 4671 Grade 300E / 500E', 'NZS 3101 5.3; AS/NZS 4671', '?'],
];
