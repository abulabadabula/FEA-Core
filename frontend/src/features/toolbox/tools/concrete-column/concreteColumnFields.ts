// Input list of the concrete column tool, numbered like the concrete beam tool's tables.
// Section layout and bar arrangement follow the abulabadabula/column tool; materials and
// design parameters use NZS 3101:Part 1:2006.

import type { ColumnInput } from './concreteColumnCalc.ts';

/** Clause status column: cross-checked (✓), to confirm (?) or none. */
export type ClauseStatus = '✓' | '?' | '';

export interface FieldDef {
  key: keyof ColumnInput;
  no: string;
  label: string;
  symbol: string;
  unit: string;
  def: string;
  basis?: string;
  st: ClauseStatus;
}

export type InputRow =
  | { kind: 'group'; title: string }
  | { kind: 'field'; field: FieldDef };

const F = (
  no: string, key: keyof ColumnInput, label: string, symbol: string, unit: string, def: string,
  basis: string | undefined, st: ClauseStatus,
): InputRow => ({ kind: 'field', field: { no, key, label, symbol, unit, def, basis, st } });

const G = (title: string): InputRow => ({ kind: 'group', title });

export const MATERIAL_ROWS: InputRow[] = [
  G('Materials'),
  F('1.1', 'fc', 'Specified compressive strength', "f'c", 'MPa', '30', "NZS 3101 5.2.1; durability minimum f'c - Sec. 3", '?'),
  F('1.2', 'fy', 'Yield strength - longitudinal bars', 'fy', 'MPa', '500', 'NZS 3101 5.3.3 (fy ≤ 500 MPa); AS/NZS 4671', '?'),
  F('1.3', 'fyt', 'Yield strength - transverse bars (stirrups)', 'fyt', 'MPa', '300', 'NZS 3101 5.3.3; AS/NZS 4671 (shown on the drawing only)', '?'),
  F('1.4', 'Es', 'Elastic modulus of reinforcement', 'Es', 'MPa', '200000', 'NZS 3101 5.3.3', '?'),
  F('1.5', 'ecu', 'Ultimate concrete compressive strain', 'εcu', '-', '0.003', 'NZS 3101 7.4.2.1', '?'),
];

export const SECTION_ROWS: InputRow[] = [
  G('Section and reinforcement'),
  F('1.6', 'b', 'Width (x direction)', 'b', 'mm', '400', 'Geometry', ''),
  F('1.7', 'h', 'Depth (y direction)', 'h', 'mm', '600', 'Geometry', ''),
  F('1.8', 'c', 'Concrete cover to stirrups', 'c', 'mm', '40', 'NZS 3101 Sec. 3 (cover); NZBC B2', '?'),
  F('1.9', 'dCorner', 'Corner bars - diameter (HD, 4 bars)', 'dc', 'mm', '20', 'Detailing', ''),
  F('1.10', 'nSideX', 'Intermediate bars on each top / bottom face - number', 'nx', 'no.', '2', 'Detailing (spread along b between the corner bars)', ''),
  F('1.11', 'dSideX', 'Intermediate bars on top / bottom faces - diameter', 'dx', 'mm', '16', 'Detailing', ''),
  F('1.12', 'nSideY', 'Intermediate bars on each left / right face - number', 'ny', 'no.', '2', 'Detailing (spread along h between the corner bars)', ''),
  F('1.13', 'dSideY', 'Intermediate bars on left / right faces - diameter', 'dy', 'mm', '16', 'Detailing', ''),
  F('1.14', 'dv', 'Stirrup bar diameter', 'dv', 'mm', '10', 'Detailing', ''),
  F('1.15', 's', 'Stirrup spacing along the column', 's', 'mm', '100', 'Detailing (shown on the drawing only)', ''),
  F('1.16', 'legsX', 'Stirrup legs, vertical (spread along b, 2 = outer hoop only)', 'legs,x', 'no.', '4', 'Detailing', ''),
  F('1.17', 'legsY', 'Stirrup legs, horizontal (spread along h, 2 = outer hoop only)', 'legs,y', 'no.', '4', 'Detailing', ''),
];

export const DESIGN_ROWS: InputRow[] = [
  G('Design parameters'),
  F('1.18', 'phi', 'Strength reduction factor (flexure and axial load)', 'φ', '-', '0.85', 'NZS 3101 2.3.2', '?'),
  F('1.19', 'nmaxFactor', 'Axial cap: Nn,max as a fraction of N0', 'k', '-', '0.85', 'NZS 3101 10.3.4; ductile plastic regions use a lower limit', '?'),
  F('1.20', 'rhoMin', 'Minimum longitudinal steel ratio', 'ρ,min', '%', '0.8', 'NZS 3101 Ch. 10 longitudinal steel limits - confirm', '?'),
  F('1.21', 'rhoMax', 'Maximum longitudinal steel ratio', 'ρ,max', '%', '4', 'NZS 3101 Ch. 10 longitudinal steel limits - confirm (ductile plastic regions)', '?'),
  F('1.22', 'minClear', 'Minimum clear spacing between longitudinal bars', 'sc,min', 'mm', '30', 'NZS 3101 8.3 - confirm against bar size and aggregate', '?'),
];

export const ACTION_ROWS: InputRow[] = [
  G('Design actions (ULS)'),
  F('1.23', 'Nstar', 'Design axial force (compression +ve, tension -ve)', 'N*', 'kN', '1800', 'AS/NZS 1170.0 cl 4.2.2', '?'),
  F('1.24', 'Mxstar', 'Design moment about the x-axis (magnitude)', 'Mx*', 'kN·m', '250', 'Includes second-order and minimum eccentricity effects as applicable', '?'),
  F('1.25', 'Mystar', 'Design moment about the y-axis (magnitude)', 'My*', 'kN·m', '80', 'As above', '?'),
];

export const ALL_ROWS: InputRow[] = [...MATERIAL_ROWS, ...SECTION_ROWS, ...DESIGN_ROWS, ...ACTION_ROWS];

export const FIELDS: FieldDef[] = ALL_ROWS.flatMap((r) => (r.kind === 'field' ? [r.field] : []));

export type FieldValues = Record<keyof ColumnInput, string>;

export const defaultValues = (): FieldValues =>
  Object.fromEntries(FIELDS.map((fd) => [fd.key, fd.def])) as FieldValues;

/** Default input (a 400 × 600 column, 12 HD bars). */
export const defaultInput = (): ColumnInput =>
  Object.fromEntries(FIELDS.map((fd) => [fd.key, Number(fd.def)])) as unknown as ColumnInput;

export const DESIGN_BASIS: [string, string, string, string, string][] = [
  ['3.1', 'Compliance path - NZ Building Code', 'Clause B1 Structure via B1/VM1', 'NZBC B1; B1/VM1 (cites AS/NZS 1170 and NZS 3101)', '?'],
  ['3.2', 'Concrete design standard', 'NZS 3101:Part 1:2006 incl. Amendments 1, 2 and 3', 'NZS 3101:Part 1:2006 (A1-A3)', '✓'],
  ['3.3', 'Method', 'Plane sections, equivalent rectangular stress block, elastic-plastic steel', 'NZS 3101 7.4.2', '?'],
  ['3.4', 'Biaxial bending', 'Straight-line contour Mx/Mux + My/Muy = 1 at each axial level (conservative)', 'Same approach as the reference column tool', '?'],
  ['3.5', 'Strength reduction', 'φ applied to the nominal curves; axial force capped at φ·k·N0', 'NZS 3101 2.3.2; 10.3.4', '?'],
];
