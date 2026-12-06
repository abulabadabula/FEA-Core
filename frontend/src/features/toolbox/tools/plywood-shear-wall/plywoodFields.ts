// Input list of the plywood shear wall tool, in the order and with the numbering of the
// workbook's "A. DESIGN INPUTS" tables. Defaults are the workbook's example wall W1.

import type { PlywoodInput } from './plywoodCalc.ts';

export interface FieldDef {
  key: keyof PlywoodInput;
  no: number;
  label: string;
  symbol: string;
  unit: string;
  def: string;
  basis?: string;
  note?: string;
  /** Drop-down choices instead of a typed number. */
  options?: string[];
}

export type InputRow =
  | { kind: 'group'; title: string }
  | { kind: 'field'; field: FieldDef }
  | { kind: 'calc'; label: string; symbol: string; unit: string; basis: string; note?: string; get: 'lc' | 'n' | 'm' | 'nst' | 'Ku' | 'kp' | 'nb' };

const F = (
  no: number, key: keyof PlywoodInput, label: string, symbol: string, unit: string, def: string,
  basis?: string, note?: string, options?: string[],
): InputRow => ({ kind: 'field', field: { no, key, label, symbol, unit, def, basis, note, options } });

const G = (title: string): InputRow => ({ kind: 'group', title });

export const GEOMETRY_ROWS: InputRow[] = [
  G('Wall geometry'),
  F(1, 'l', 'Wall length (outside to outside)', 'l', 'mm', '2400', 'Fig. 7 / 10', 'Plan length of wall'),
  F(2, 'h', 'Inter-storey (wall) height', 'h', 'mm', '2400', 'Eq 3.22-3.31', 'Base of bottom plate to top of top plate'),
  F(3, 'bc', 'Chord width, in plane (built-up end post)', 'b_c', 'mm', '135', undefined, 'e.g. 3/140x45 built-up'),
  F(4, 'dc', 'Chord / wall depth, out of plane', 'd_c', 'mm', '140', undefined, 'Also used as b_eq (Eq 3.41)'),
  F(5, 'hc', 'Bottom / top plate depth (grain perpendicular)', 'h_c', 'mm', '45', 'Eq 3.33', 'Depth of plate under chord'),
  F(6, 'bs', 'Mid-stud width, in plane', 'b_s', 'mm', '45', undefined, 'Diagram only'),
  F(7, 'sst', 'Mid-stud spacing', 's_st', 'mm', '600', undefined, 'Diagram + stud count'),
  F(8, 't', 'Plywood thickness (one face)', 't', 'mm', '12', 'Eq 3.17, 3.24'),
  F(9, 'ns', 'Number of sheathed faces (1 or 2)', 'n_s', '-', '1', 'Eq 3.17, 3.24', 'd = n_s.t (both panels summed)', ['1', '2']),
  F(10, 'w', 'Plywood sheet width', 'w', 'mm', '1200', 'Eq 3.25', 'Sets vertical joints m'),
  F(11, 'hs', 'Plywood sheet height', 'h_s', 'mm', '2400', 'Eq 3.25', 'Sets horizontal joints n'),
  { kind: 'calc', label: 'Distance between chord centres', symbol: 'l_c', unit: 'mm', basis: 'l - b_c', get: 'lc' },
  { kind: 'calc', label: 'Number of horizontal joints in sheathing', symbol: 'n', unit: '-', basis: 'roundup(h/h_s) - 1', note: 'Eq 3.25', get: 'n' },
  { kind: 'calc', label: 'Number of vertical joints in sheathing', symbol: 'm', unit: '-', basis: 'roundup(l/w) - 1', note: 'Eq 3.25', get: 'm' },
  { kind: 'calc', label: 'Number of mid-studs between chords', symbol: 'n_st', unit: '-', basis: 'roundup((l-b_c-b_s/2)/s_st) - 1', get: 'nst' },
];

export const LOAD_ROWS: InputRow[] = [
  G('Loads (in-plane) and drift'),
  F(12, 'V', 'Wall shear force at this level (ULS design)', 'V_i*', 'kN', '25', 'Eq 3.9 / 3.10', 'From analysis (already ductility-reduced)'),
  F(13, 'V1', 'Wall shear force at the level above', 'V_i+1', 'kN', '6', 'Eq 3.12', '0 for top storey'),
  F(14, 'Mtop', 'Moment delivered to wall top from levels above', 'M_top', 'kNm', '15', 'Eq 3.13 / 3.23', '0 for top / single storey (see notes)'),
  F(15, 'G', 'Dead load on wall (total)', 'G', 'kN', '12', undefined, 'Only if gravity switch = 1'),
  F(16, 'Q', 'Imposed load on wall (total)', 'Q', 'kN', '4', undefined, 'Only if gravity switch = 1'),
  F(17, 'psic', 'Imposed-load combination factor', 'psi_c', '-', '0.3', undefined, 'G + psi.Q (compression)'),
  F(18, 'grav', 'Include gravity in chord forces? (1 = yes, 0 = no)', '', '-', '0', 'Eq 3.15', 'Eq 3.15 uses M/l_c only; 0 follows BRANZ exactly', ['0', '1']),
  F(19, 'mu', 'Design ductility assumed in deriving V*', 'mu', '-', '3', '3.3.1.1', 'LTF multi-storey typically 3'),
  F(20, 'thetaU', 'ULS drift demand (fraction of h)', 'theta_u', '-', '0.025', 'NZS 1170.5', '2.5 % ULS drift limit'),
  F(21, 'Theta', 'Cumulative rotation from levels below (ULS-design level)', 'Theta', 'rad', '0.001', 'Eq 3.38', '0 for ground storey / single storey'),
];

export const MATERIAL_ROWS: InputRow[] = [
  G("Timber (chords, plates) - indicative values, confirm to NZS 3603 / AS 1720.1"),
  F(22, 'ft', 'Tension parallel to grain, characteristic', "f't", 'MPa', '8', 'Eq 3.18', 'Placeholder (SG8)'),
  F(23, 'fc', 'Compression parallel to grain, characteristic', "f'c", 'MPa', '18', 'Eq 3.19', 'Placeholder (SG8)'),
  F(24, 'fp', 'Compression perpendicular to grain, characteristic', "f'p", 'MPa', '8.9', 'Eq 3.20', 'Placeholder'),
  F(25, 'E', 'Mean modulus of elasticity (chords)', 'E', 'MPa', '8000', '3.3.1.4', 'Mean value used for SLS/ULS deflections'),
  F(26, 'E90', 'Modulus perpendicular to grain (plates)', 'E_90', 'MPa', '500', 'Eq 3.33', 'Placeholder'),
  F(27, 'AtA', 'Net / gross area ratio of tension chord', 'A_t/A', '-', '0.9', 'Eq 3.18', 'Fastener holes'),
  G('Plywood sheathing'),
  F(28, 'fs', 'Panel shear (through thickness), characteristic', "f's", 'MPa', '5', 'Eq 3.17', 'Placeholder (AS/NZS 2269)'),
  F(29, 'Gp', 'Mean shear modulus of plywood', 'G', 'MPa', '600', 'Eq 3.24', 'Placeholder'),
  F(30, 'g19', 'Plywood assembly factor', 'g19', '-', '1', 'Eq 3.17', 'AS 1720.1'),
  G('Modification factors (NZS AS 1720.1)'),
  F(31, 'k1', 'Duration of load', 'k1', '-', '1', 'Eq 3.16-3.20', 'Verify for earthquake'),
  F(32, 'k4', 'Moisture content (timber)', 'k4', '-', '1', 'Eq 3.18-3.20'),
  F(33, 'k6', 'Temperature', 'k6', '-', '1', 'Eq 3.18-3.20'),
  F(34, 'k7', 'Length / bearing area factor', 'k7', '-', '1', 'Eq 3.20'),
  F(35, 'k12c', 'Stability factor, chord (compression)', 'k12', '-', '0.9', 'Eq 3.19', 'Both axes considered'),
  F(36, 'k12p', 'Stability factor, plywood', 'k12', '-', '1', 'Eq 3.17'),
  F(37, 'k13', 'Nails in side grain', 'k13', '-', '1', 'Eq 3.16', 'Equals 1 per BRANZ'),
  F(38, 'k14', 'Nails in single shear', 'k14', '-', '1', 'Eq 3.16', 'Equals 1 per BRANZ'),
  F(39, 'k16', 'Plywood / particleboard', 'k16', '-', '1.1', 'Eq 3.16', 'Equals 1.1 per BRANZ'),
  F(40, 'k17', 'Connections with more than 50 nails', 'k17', '-', '1', 'Eq 3.16', '1.2 if > 50 nails'),
  G('Capacity factors (phi)'),
  F(41, 'phin', 'Fasteners (PDE)', 'phi_n', '-', '0.8', 'Eq 3.16'),
  F(42, 'phit', 'Timber (chords, plates)', 'phi_t', '-', '0.8', 'Eq 3.18-3.20'),
  F(43, 'phipl', 'Plywood sheathing', 'phi_pl', '-', '0.7', 'Eq 3.17'),
  F(44, 'phic', 'Connectors (hold-down, anchors)', 'phi_c', '-', '0.8', '3.3.1.3.5'),
];

export const PDE_ROWS: InputRow[] = [
  G('PDE - sheathing fasteners (nails)'),
  F(45, 'dn', 'Nail diameter (information)', 'd_n', 'mm', '3.15', undefined, 'Information only'),
  F(46, 'Qk', 'Characteristic lateral capacity per fastener', 'Q_k', 'kN', '1.1', 'Eq 3.16', 'Replace with code / test value'),
  F(47, 'Kser', 'Fastener slip modulus (serviceability)', 'K_ser', 'kN/mm', '0.9', 'Eq 3.27', 'Replace with test / EC5 value'),
  F(48, 's', 'Fastener spacing, panel edges', 's', 'mm', '75', 'Eq 3.16, 3.26'),
  F(49, 'smin', 'Minimum permitted spacing', 's_min', 'mm', '50'),
  F(50, 'smax', 'Maximum permitted spacing', 's_max', 'mm', '150'),
  F(51, 'lamo', 'Overstrength factor on nominal capacity', 'lambda_o', '-', '1.5', 'cap. design', 'Confirm to code / tests'),
  F(52, 'elim', 'Fastener slip limit at ultimate (per fastener)', 'e_lim', 'mm', '12', 'Eq 3.25', 'From cyclic tests / manufacturer'),
  { kind: 'calc', label: 'Ultimate slip modulus', symbol: 'K_u', unit: 'kN/mm', basis: '2/3 . K_ser', note: 'Eq 3.28;  EC5 (BRANZ p. 46)', get: 'Ku' },
  { kind: 'calc', label: 'Product k1.k13.k14.k16.k17', symbol: 'k_p', unit: '-', basis: 'k1.k13.k14.k16.k17', note: 'Eq 3.16', get: 'kp' },
];

export const CPE_ROWS: InputRow[] = [
  G('CPE - connectors'),
  F(53, 'Rhd', 'Hold-down device, characteristic capacity', 'R_hd', 'kN', '110', '3.3.1.3.5', 'Manufacturer data'),
  F(54, 'Ranc', 'Anchor / rod into foundation, characteristic', 'R_anc', 'kN', '120', '3.3.1.3.5', 'Manufacturer data'),
  F(55, 'Rhf', 'Hold-down fixings into chord, characteristic', 'R_hf', 'kN', '105', '3.3.1.3.5', 'Manufacturer data'),
  F(56, 'Khd', 'Hold-down device elongation stiffness (tangent)', 'K_hd', 'kN/mm', '10', 'Eq 3.32', 'Tangent K_ser (capacity protected)'),
  F(57, 'Kanc', 'Anchor / rod stiffness (in series with hold-down)', 'K_anc', 'kN/mm', '30', 'Eq 3.34', 'Series'),
  F(58, 'Qtop', 'Top plate shear connection, characteristic per fastener', 'Q_top', 'kN', '3', '3.3.1.3.6', 'Diaphragm / floor to top plate'),
  F(59, 'stop', 'Top plate connection fastener spacing', 's_top', 'mm', '100', '3.3.1.3.6'),
  F(60, 'Rb', 'Foundation shear anchor, characteristic each', 'R_b', 'kN', '12', '3.3.1.3.6', 'Bolt / proprietary connector'),
  F(61, 'sb', 'Foundation shear anchor spacing', 's_b', 'mm', '450', '3.3.1.3.6'),
  { kind: 'calc', label: 'Number of shear anchors', symbol: 'n_b', unit: '-', basis: 'roundup(l/s_b) + 1', note: '3.3.1.3.6', get: 'nb' },
  G('Options'),
  F(62, 'spread', 'Bottom plate stress spread (0 none, 1 continuous, 2 discrete)', '', '-', '1', 'Eq 3.35-3.37', '1 = plate on foundation', ['0', '1', '2']),
  F(63, 'mag', 'Deformed-shape diagram magnification', 'm', 'x', '5', undefined, 'Diagrams only'),
];

export const ALL_ROWS: InputRow[] = [...GEOMETRY_ROWS, ...LOAD_ROWS, ...MATERIAL_ROWS, ...PDE_ROWS, ...CPE_ROWS];

export const FIELDS: FieldDef[] = ALL_ROWS.flatMap((r) => (r.kind === 'field' ? [r.field] : []));

export type FieldValues = Record<keyof PlywoodInput, string>;

export const defaultValues = (): FieldValues =>
  Object.fromEntries(FIELDS.map((fd) => [fd.key, fd.def])) as FieldValues;

/** Default input as numbers (the workbook's example wall). */
export const defaultInput = (): PlywoodInput =>
  Object.fromEntries(FIELDS.map((fd) => [fd.key, Number(fd.def)])) as unknown as PlywoodInput;
