// Input list of the raft slab tool, in the order of the "Raft Calc" and "BEF Solver" sheets of
// Raft_Slab_Calc_18_Madison_Place_RevC.xlsm. Defaults are the workbook's values for 18 Madison Pl.

import type { Derived, PointKey, RaftInput, SensKey } from './raftSlabCalc.ts';
import { parseNumber } from '../../units.ts';

export type FieldKey = keyof RaftInput;

export interface FieldDef {
  key: FieldKey;
  no: number;
  label: string;
  symbol: string;
  unit: string;
  def: string;
  basis?: string;
  note?: string;
  /** Drop-down choices instead of a typed number. */
  options?: string[];
  /** Blank is allowed (the cell then means "none" / "automatic"). */
  optional?: boolean;
}

export type InputRow =
  | { kind: 'group'; title: string }
  | { kind: 'field'; field: FieldDef }
  | { kind: 'calc'; label: string; symbol: string; unit: string; basis: string; note?: string; get: keyof Derived; scale?: number };

let counter = 0;
const F = (
  key: FieldKey, label: string, symbol: string, unit: string, def: string,
  basis?: string, note?: string, extra?: { options?: string[]; optional?: boolean },
): InputRow => {
  counter += 1;
  return { kind: 'field', field: { key, no: counter, label, symbol, unit, def, basis, note, ...extra } };
};
const G = (title: string): InputRow => ({ kind: 'group', title });
const C = (label: string, symbol: string, unit: string, get: keyof Derived, basis: string, note?: string): InputRow =>
  ({ kind: 'calc', label, symbol, unit, get, basis, note });

export const BASIS_ROWS: InputRow[] = [
  G('Design basis and geometry'),
  F('ys', 'Characteristic surface movement', 'y_s', 'mm', '78', 'geotech report', 'Per geotechnical report / NZBC B1/AS1 - keep as given'),
  F('Hs', 'Depth of design suction change', 'H_s', 'm', '1.5', 'AS 2870'),
  F('qa', 'Soil capacity (as given)', 'q_a', 'kPa', '150', 'geotech report'),
  F('L', 'Building length', 'L', 'm', '19'),
  F('Bov', 'Building width B (blank = slab area / L)', 'B', 'm', '', undefined, 'Overwrite to override area / L', { optional: true }),
  C('Building width used', 'B', 'm', 'B', 'B or area / L'),
  F('area', 'Slab (ground floor) area', 'A', 'm²', '85'),
  F('t', 'Slab thickness', 't', 'mm', '100'),
  F('D', 'Raft overall depth', 'D', 'mm', '400'),
  F('bw', 'Rib width', 'b_w', 'mm', '100'),
  F('s', 'Rib spacing (both ways)', 's', 'm', '1.2'),
  F('ebw', 'Edge beam width', 'b_e', 'mm', '400'),
  F('ebd', 'Edge beam depth', 'd_e', 'mm', '400'),
  G('Materials, factors and options'),
  F('fc', "Concrete strength", "f'c", 'MPa', '25'),
  F('fy', 'Steel strength', 'f_y', 'MPa', '500'),
  F('phiF', 'Flexure strength factor', 'phi', '-', '0.85'),
  F('phiV', 'Shear strength factor', 'phi', '-', '0.75'),
  F('covTop', 'Cover to top bars', 'c_t', 'mm', '50'),
  F('covBot', 'Cover to bottom bars', 'c_b', 'mm', '75'),
  C('Concrete modulus', 'E_c', 'MPa', 'Ec', "4700 sqrt(f'c)"),
  F('hardfill', 'Hardfill under slab (thickness)', '', 'mm', '0', undefined, 'Adds 0.02 kPa per mm to the slab dead load'),
  F('ieff', 'Ieff / Ig (cracked stiffness)', '', '-', '0.5'),
  F('heaveF', 'Heave action factor (cantilever check)', '', '-', '1'),
  F('psiL', 'Long-term live load factor', 'psi_l', '-', '0.4', undefined, 'Not used by any check in the workbook (kept as given)'),
  F('liveCant', 'Slab live on cantilever (1 = yes, 0 = no)', '', '-', '0', undefined, undefined, { options: ['0', '1'] }),
  F('deflDen', 'Deflection limit  D/l = 1 /', '', '-', '400', 'min(L/den, cap)'),
  F('wf', 'Walsh factor', 'wf', '-', '0.67', 'heave decay exponent n = wf / (1 - wf)'),
  C('Heave profile exponent', 'n', '-', 'nExp', 'wf / (1 - wf)', 'decay (1 - x/e)^n, mean height (1 - wf).ym'),
];

export const REBAR_ROWS: InputRow[] = [
  G('Reinforcement'),
  F('HDt', 'Top rib bar (hockey) diameter', 'HD', 'mm', '16'),
  F('nTop', 'Number of top bars per rib', '', 'no.', '1'),
  F('HDb', 'Bottom rib bar diameter', 'HD', 'mm', '16'),
  F('nBot', 'Number of bottom bars per rib', '', 'no.', '1'),
  F('mesh', 'Mesh SE type', 'SE', '-', '72', undefined, '62 / 72 / 82 / 92', { options: ['62', '72', '82', '92'] }),
  C('Mesh area (200 mm crs)', 'A_mesh', 'mm²/m', 'meshArea', '5 wires/m x pi/4 d²'),
  F('stirDia', 'Rib stirrup diameter (0 = none)', '', 'mm', '0'),
  F('stirLegs', 'Stirrup legs', '', 'no.', '2'),
  F('stirSp', 'Stirrup spacing', '', 'mm', '300'),
  F('fyt', 'Stirrup fyt', 'f_yt', 'MPa', '500'),
];

export const LOAD_ROWS: InputRow[] = [
  G('Unit loads (kPa)'),
  F('roofG', 'Roof (metal) - dead', 'g', 'kPa', '0.5'),
  F('roofQ', 'Roof (metal) - live', 'q', 'kPa', '0.25'),
  F('wallTimG', 'External wall - timber weatherboard', 'g', 'kPa', '0.45', undefined, 'Used for the edge-beam line loads'),
  F('wallBrickG', 'External wall - brick veneer', 'g', 'kPa', '2.4', undefined, 'Used in the total building load only'),
  F('intWallG', 'Internal wall - timber', 'g', 'kPa', '0.45'),
  F('floorG', 'Timber floor - dead', 'g', 'kPa', '0.4'),
  F('floorQ', 'Timber floor - live', 'q', 'kPa', '1.5', undefined, 'Confirm 1.5 vs 2.0 kPa'),
  F('slabQ', 'Slab live (ground floor)', 'q', 'kPa', '1.5'),
  C('Raft self-weight (t + ribs both ways)', 'g_r', 'kPa', 'selfW', '24 (t + 2 b_w (D - t) / s)'),
  C('Slab total dead (incl. fill)', 'g_s', 'kPa', 'slabDead', 'self-weight + 0.02 x hardfill'),
];

export const EDGE_ROWS: InputRow[] = [
  G('Edge line loads - long wall'),
  F('roofTribL', 'Roof tributary width', '', 'm', '3.5'),
  F('h1L', 'First-storey wall height', '', 'm', '2.4'),
  F('h2L', 'Ground-storey wall height', '', 'm', '2.7'),
  F('floorTribL', 'Floor tributary width', '', 'm', '2.2'),
  C('Dead  G_w (roof + wall + floor)', 'G_w', 'kN/m', 'GwL', 'roof g.trib + wall g.(h1+h2) + floor g.trib'),
  C('Live  Q_w (roof + floor)', 'Q_w', 'kN/m', 'QwL', 'roof q.trib + floor q.trib'),
  G('Edge line loads - end wall'),
  F('roofTribE', 'Roof tributary width', '', 'm', '3.5'),
  F('h1E', 'First-storey wall height', '', 'm', '2.4'),
  F('h2E', 'Ground-storey wall height', '', 'm', '2.7'),
  F('floorTribE', 'Floor tributary width', '', 'm', '2.2'),
  C('Dead  G_w (roof + wall + floor)', 'G_w', 'kN/m', 'GwE', 'roof g.trib + wall g.(h1+h2) + floor g.trib'),
  C('Live  Q_w (roof + floor)', 'Q_w', 'kN/m', 'QwE', 'roof q.trib + floor q.trib'),
  C('Edge beam self-weight', 'G_b', 'kN/m', 'Gb', '24 b_e d_e'),
];

export const INTERNAL_ROWS: InputRow[] = [
  G('Internal bearing wall, strip footing and pads'),
  F('intWallH', 'Internal bearing wall height', '', 'm', '4.2'),
  F('intFloorTrib', 'Internal floor tributary width', '', 'm', '8.8'),
  F('stripW', 'Internal strip footing width', '', 'mm', '300'),
  F('padSide', 'Internal pad side', '', 'mm', '700'),
  F('pad1G', 'Pad 1 (b12) point load - dead G', '', 'kN', '10.028'),
  F('pad1Q', 'Pad 1 (b12) point load - live Q', '', 'kN', '10.027'),
  F('pad2G', 'Pad 2 (b21) point load - dead G', '', 'kN', '16.257'),
  F('pad2Q', 'Pad 2 (b21) point load - live Q', '', 'kN', '13.677'),
];

export const BUILDING_ROWS: InputRow[] = [
  G('Total building load (service) - average pressure q and soil stiffness k'),
  F('floorArea', 'Timber (first) floor area', '', 'm²', '75'),
  F('lenTim', 'External timber wall length', '', 'm', '40'),
  F('lenBrick', 'External brick wall length', '', 'm', '55', undefined, 'Confirm: the edge-beam loads assume timber weatherboard'),
  F('lenInt', 'Internal timber wall length', '', 'm', '40'),
];

export const SOLVER_ROWS: InputRow[] = [
  G('Beam-on-springs solver inputs'),
  F('ks', 'Winkler subgrade modulus (confirm with geotech)', 'k_s', 'kN/m³', '10000', 'placeholder', 'Reference calc uses 10 000; results are sensitive - see the sensitivity tables'),
  F('nLong', 'Elements - long strip', '', '-', '300', undefined, '20 to 400'),
  F('nShort', 'Elements - short strip', '', '-', '100', undefined, '20 to 400'),
  F('tension', 'Springs resist tension (1 = yes, 0 = compression-only)', '', '-', '0', undefined, undefined, { options: ['0', '1'] }),
  F('maxIter', 'Max iterations (compression-only)', '', '-', '50'),
  F('fgC', 'Centre heave: factor on G', '', '-', '1', undefined, 'Reference calc: 1G + 0.5Q (confirm basis)'),
  F('fqC', 'Centre heave: factor on Q', '', '-', '0.5'),
  F('fgE', 'Edge heave: factor on G', '', '-', '1'),
  F('fqE', 'Edge heave: factor on Q', '', '-', '0.5'),
  F('deflCap', 'Deflection cap', '', 'mm', '30', undefined, 'limit = min(L / den, cap)'),
  F('soilInPF', 'Include soil pressure in pass / fail (1 / 0)', '', '-', '0', undefined, 'Heave pressure is displacement-driven (depends on k_s): shown for information', { options: ['0', '1'] }),
  F('sens1', 'Sensitivity multiplier on k_s - 1', '', 'x', '0.25'),
  F('sens2', 'Sensitivity multiplier on k_s - 2', '', 'x', '0.5'),
  F('sens3', 'Sensitivity multiplier on k_s - 3', '', 'x', '1'),
  F('sens4', 'Sensitivity multiplier on k_s - 4', '', 'x', '2'),
  F('sens5', 'Sensitivity multiplier on k_s - 5', '', 'x', '4'),
];

export const ALL_ROWS: InputRow[] = [
  ...BASIS_ROWS, ...REBAR_ROWS, ...LOAD_ROWS, ...EDGE_ROWS, ...INTERNAL_ROWS, ...BUILDING_ROWS, ...SOLVER_ROWS,
];

const POINT_COLS = ['lx', 'lG', 'lQ', 'sx', 'sG', 'sQ'] as const;
export const POINT_NUMS = [1, 2, 3, 4, 5] as const;
export const POINT_KEYS: PointKey[] = POINT_NUMS.flatMap((n) => POINT_COLS.map((c) => `${c}${n}` as PointKey));

const ROW_FIELDS: FieldDef[] = ALL_ROWS.flatMap((r) => (r.kind === 'field' ? [r.field] : []));

/** Internal point loads on the strips (blank rows are ignored, as in the macro). */
const POINT_FIELDS: FieldDef[] = POINT_KEYS.map((key) => ({
  key, no: 0, label: key, symbol: '', unit: '', def: '', optional: true,
}));

export const FIELDS: FieldDef[] = [...ROW_FIELDS, ...POINT_FIELDS];

export type FieldValues = Record<FieldKey, string>;

export const defaultValues = (): FieldValues =>
  Object.fromEntries(FIELDS.map((fd) => [fd.key, fd.def])) as FieldValues;

/** Typed cells to numbers. A blank optional cell is NaN for the building width (area / L) and 0 elsewhere. */
export function buildInput(values: FieldValues): RaftInput {
  const out: Record<string, number> = {};
  FIELDS.forEach((fd) => {
    const n = parseNumber(values[fd.key]);
    out[fd.key] = Number.isFinite(n) ? n : fd.key === 'Bov' ? Number.NaN : 0;
  });
  return out as unknown as RaftInput;
}

/** Default input as numbers (the workbook's values for 18 Madison Pl). */
export const defaultInput = (): RaftInput => buildInput(defaultValues());

/** Header fields of the sheet (title block). */
export interface Header { location: string; jobNo: string; date: string; rev: string; siteClass: string }
export const defaultHeader = (): Header => ({
  location: '18 Madison Pl', jobNo: 'LW-25090231', date: '20 November 2026', rev: 'C', siteClass: 'H',
});

export type { SensKey };
