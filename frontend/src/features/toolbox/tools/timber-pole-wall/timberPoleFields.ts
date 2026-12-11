// Input list of the timber pole retaining wall tool, in the order of sections 1 and 2 of the
// "RTW" sheet of Timber_Pole_RTW_Design_By_Height_v2.xlsx. Defaults are the workbook's values,
// notes are its cell comments.

import type { TimberPoleInput } from './timberPoleCalc.ts';
import { parseNumber } from '../../units.ts';

export interface FieldDef {
  key: string;
  no: number;
  label: string;
  symbol: string;
  unit: string;
  def: string;
  note?: string;
  options?: string[];
}

export type InputRow = { kind: 'group'; title: string } | { kind: 'field'; field: FieldDef };

let counter = 0;
const F = (
  key: string, label: string, symbol: string, unit: string, def: string, note?: string, options?: string[],
): InputRow => {
  counter += 1;
  return { kind: 'field', field: { key, no: counter, label, symbol, unit, def, note, options } };
};
const G = (title: string): InputRow => ({ kind: 'group', title });
const YN = ['No', 'Yes'];

export const GEOMETRY_ROWS: InputRow[] = [
  G('Pole spacing and geometry'),
  F('Sp', 'Pole spacing c/c', 'Sp', 'm', '1', 'Generally 1.0 m. Guide limit Sp ≤ 6 × Dc (hole Ø is sized to comply)'),
  F('taper', 'Pole taper (diameter gain per m below GL)', '', 'mm/m', '0', 'Poles are commonly tapered ~6 mm/m (App. E.4). Pole Ø is the diameter at GL; 0 = conservative'),
  F('omegaW', 'Wall slope (lean back +ve)', 'Ωw', 'deg', '0', 'β = −Ωw. Guide: near-vertical, < 14°'),
  F('omegaRet', 'Retained backfill slope', 'Ωret', 'deg', '0', "Limit Ωret ≤ φ'bf/2 for ≥ 3H behind the wall"),
  F('Zt', 'Ineffective top depth (cohesive founding soil)', 'Zt', 'm', '0.5', '0.25-0.5 m typical (§5.2). Ignored for cohesionless'),
  F('Cc', 'Composite factor below GL', 'Cc', '-', '1', 'Keep 1.0 unless a risk assessment justifies composite action (§9.1, App. E.3)'),
  F('annulus', 'Minimum concrete annulus each side of pole', '', 'mm', '75', 'Hole Ø ≥ pole Ø + 2 × annulus (space for concrete flow, §3). Increase for tapered butt ends'),
];

export const FOUNDING_ROWS: InputRow[] = [
  G('Founding soil (at and below ground level)'),
  F('soil', 'Founding soil type', '', '-', 'Cohesive', 'Cohesive: static = drained (c\'-φ\'), seismic = undrained (su). Cohesionless: drained for all cases', ['Cohesive', 'Cohesionless']),
  F('phiF', 'Friction angle', "φ'f", 'deg', '30'),
  F('deltaF', 'Soil–pole interface friction', "δ'f", 'deg', '15', "Guide: e.g. 0.5 φ'f. Must be ≤ φ'f"),
  F('gammaF', 'Unit weight', 'γf', 'kN/m³', '18'),
  F('cEff', 'Effective cohesion (0 = ignore)', "c'", 'kPa', '0', "c' = 0: static case is treated as cohesionless (Zt = 0, Φp = 0.75), as in guide App. F"),
  F('su', 'Undrained shear strength (seismic)', 'su', 'kPa', '50'),
  G('Retained backfill (assumed cohesionless)'),
  F('phiBf', 'Friction angle', "φ'bf", 'deg', '35'),
  F('deltaBf', 'Soil–wall interface friction', "δ'bf", 'deg', '23.3', 'Guide App. A.3: e.g. 0.5 φ\'bf; App. F example uses 23.3°. Must be ≤ φ\'bf'),
  F('gammaBf', 'Unit weight', 'γbf', 'kN/m³', '20'),
];

export const LOADING_ROWS: InputRow[] = [
  G('Loading and groundwater'),
  F('wD', 'Superimposed dead load', 'ωD', 'kPa', '0', 'Uniform surcharge on the retained ground; convert line / point loads to an equivalent uniform load. No heavy traffic / crane loads (§3)'),
  F('wL', 'Superimposed live load', 'ωL', 'kPa', '2.5'),
  F('kh', 'Design seismic coefficient', 'kh', '-', '0.2', 'kh = (0.5-0.7) × PGA (NZS 1170.5); guide limit kh ≤ 0.30 (§6.3)'),
  F('water', 'Water table behind wall present?', '', '-', 'No', 'Yes: static case only, water at hw behind the wall and at ground level in front (γf − γw). Seismic with water is not modelled', YN),
  F('hwRatio', 'Water height behind wall', 'hw / H', '-', '0', 'Guide limit hw ≤ H/3 (§5.6). Applied as a ratio of each table height'),
  F('gammaW', 'Unit weight of water', 'γw', 'kN/m³', '9.81'),
];

export const POLE_ROWS: InputRow[] = [
  G('Timber pole – NZS 1720.1:2022 (guide §9, App. A.8)'),
  F('fbp', 'Characteristic bending stress of pole', 'fbp', 'MPa', '38', 'NZS 1720: normal density 38 MPa, high density 52 MPa (App. A.8)'),
  F('fsp', 'Characteristic shear stress of pole', 'fsp', 'MPa', '3.1', 'NZS 1720: normal density 3.1 MPa, high density 3.5 MPa'),
  G('Section of timber in concrete'),
  F('section', 'Section type of timber in concrete', '', '-', 'Round pole', 'Round pole: size list from the pole Ø inputs. Square post: sawn b×b list, Z = b³/6, Av = 2/3 b², no taper', ['Round pole', 'Square post']),
  F('sqFirst', 'Square post b×b: first size', '', 'mm', '75'),
  F('sqInc', 'Square post b×b: increment', '', 'mm', '25'),
];

export const SEARCH_ROWS: InputRow[] = [
  G('Size search lists (13 pole sizes, hole sizes in steps, 9 round rail sizes)'),
  F('poleFirst', 'Round pole Ø: first size', '', 'mm', '150', '13 sizes are tried: first, first + step ... (150-450 mm with the defaults; guide limit Dp ≤ 450)'),
  F('poleInc', 'Round pole Ø: increment', '', 'mm', '25'),
  F('holeFirst', 'Concrete hole Ø: first size', '', 'mm', '400'),
  F('holeInc', 'Concrete hole Ø: increment', '', 'mm', '50'),
  F('railRoundFirst', 'Round rail Ø (pipe bridge): first size', '', 'mm', '100', '9 round rail sizes are tried (100-300 mm with the defaults)'),
  F('railRoundInc', 'Round rail Ø: increment', '', 'mm', '25'),
  G('Result table settings'),
  F('hStart', 'Table start height H', 'H', 'm', '0.2'),
  F('hInc', 'Table height increment (15 rows)', '', 'm', '0.2', 'Default 0.2 m gives 0.2 ... 3.0 m'),
  F('hSel', 'Selected height for the detail, drawings and guide check', '', 'm', '2.5', 'Sections 5 and the drawings. For the App. F check set Sp = 1.2 m and H = 2.5 m'),
];

export const RAIL_ROWS: InputRow[] = [
  G('Rail type, size and span'),
  F('roundRails', 'Service pipe bridge → round rails?', '', '-', 'No', 'No: sawn rails, 1 × base section else 2 × side by side. Yes: round timber rails, smallest Ø that passes', YN),
  F('railT', 'Base sawn rail: thickness (bending direction)', 't', 'mm', '50', 'Two rails are assumed fixed face-to-face, sharing load (no composite action)'),
  F('railH', 'Base sawn rail: height (vertical)', 'h', 'mm', '150'),
  F('railTrib', 'Rail tributary height (0 = section height)', '', 'mm', '0', 'Vertical spacing of rails carrying pressure. 0 = closed lagging (rails touching)'),
  F('span', 'Span condition', '', '-', 'Simply supported', 'Span L = Sp. Simple: M = wL²/8, V = wL/2. Continuous: M = wL²/10, V = 0.6wL', ['Simply supported', 'Continuous (2+ spans)']),
  F('deflLimit', 'Deflection limit L /', '', '-', '200', "No code limit for lagging - designer's choice; guide App. E.4 asks that bowing be prevented"),
  F('j2', 'Creep factor (long-term deflection)', 'j2', '-', '2', 'Total deflection = instantaneous × (1 + j2)'),
  G('Rail material (sawn rails) and criteria'),
  F('railPhi', 'Rail capacity factor', 'φ', '-', '0.8', 'Assumed equal to Φt (0.8); verify against NZS 1720.1:2022'),
  F('railFb', 'Sawn rail characteristic bending strength', "f'b", 'MPa', '14', 'Default NZS 3603:1993 Table 2.2 radiata SG8 (dry). Verify against NZS 1720.1:2022 / supplier'),
  F('railFs', 'Sawn rail characteristic shear strength', "f's", 'MPa', '3.8', 'NZS 3603: dry radiata pine'),
  F('railE', 'Sawn rail modulus of elasticity', 'E', 'MPa', '8000', 'SG8 E = 8000 MPa (NZS 3603 Table 2.2)'),
  F('railERound', 'Round rail modulus of elasticity', 'E', 'MPa', '8000', 'ASSUMPTION - conservative; verify against NZS 1720.1 / pole supplier'),
  F('railK', 'Sawn rail other factors (k4·k6·k9·k12 ...)', '', '-', '1', 'Product of any further NZS 1720.1 factors. Round rails use the pole factors'),
];

/** A row of related inputs shown across columns. */
export interface MultiRow { label: string; symbol: string; note?: string; keys: string[]; defs: string[] }

export const MODIFIER_COLS = ['Bending', 'Shear'];
export const MODIFIER_ROWS: MultiRow[] = [
  { label: 'k21 peeling / shaving', symbol: 'k21', keys: ['k21b', 'k21s'], defs: ['0.8', '1'] },
  { label: 'k22 seasoned use', symbol: 'k22', keys: ['k22b', 'k22s'], defs: ['1.25', '1.06'] },
  { label: 'k23 steaming treatment', symbol: 'k23', keys: ['k23b', 'k23s'], defs: ['0.85', '0.9'] },
];

export const DURATION_COLS = ['Long-term', 'Seismic'];
export const DURATION_ROWS: MultiRow[] = [
  { label: 'Load duration k1 (long-term | seismic k1e)', symbol: 'k1', keys: ['k1S', 'k1E'], defs: ['0.57', '1'] },
];

export const FACTOR_COLS = ['Static', 'Seismic'];
export const FACTOR_ROWS: MultiRow[] = [
  { label: 'αa  active earth pressure', symbol: 'αa', keys: ['aaS', 'aaE'], defs: ['1.5', '1'] },
  { label: 'αq  earth pressure from surcharge', symbol: 'αq', keys: ['aqS', 'aqE'], defs: ['1.5', '1'] },
  { label: 'αD  superimposed dead load', symbol: 'αD', keys: ['aDS', 'aDE'], defs: ['1', '1'] },
  { label: 'αL  superimposed live load', symbol: 'αL', keys: ['aLS', 'aLE'], defs: ['1', '0.4'] },
  { label: 'αw  groundwater pressure', symbol: 'αw', keys: ['awS', 'awE'], defs: ['1', '1'] },
  { label: 'Φp  passive – cohesionless / drained', symbol: 'Φp', keys: ['phiPdS', 'phiPdE'], defs: ['0.75', '0.9'] },
  { label: "Φp  passive – cohesive (c' > 0) / undrained", symbol: 'Φp', keys: ['phiPcS', 'phiPcE'], defs: ['0.65', '0.8'] },
  { label: 'Φt  timber strength reduction', symbol: 'Φt', keys: ['phiTS', 'phiTE'], defs: ['0.8', '0.8'] },
];

export const PASSIVE_COLS = ['Cohesionless', 'Cohesive', 'Undrained'];
export const PASSIVE_ROWS: MultiRow[] = [
  { label: 'λ5  taper ratio of passive block 5', symbol: 'λ5', keys: ['lam5a', 'lam5b', 'lam5c'], defs: ['0.1', '0.4', '0.7'] },
  { label: 'PRM6  pressure reduction, block 6 (λ6 = 1)', symbol: 'PRM6', keys: ['prm6a', 'prm6b', 'prm6c'], defs: ['0.8', '0.6', '0.65'] },
];

const ALL_ROWS: InputRow[] = [
  ...GEOMETRY_ROWS, ...FOUNDING_ROWS, ...LOADING_ROWS, ...POLE_ROWS, ...SEARCH_ROWS, ...RAIL_ROWS,
];
const SINGLE_FIELDS: FieldDef[] = ALL_ROWS.flatMap((r) => (r.kind === 'field' ? [r.field] : []));
const MULTI_ROWS = [...MODIFIER_ROWS, ...DURATION_ROWS, ...FACTOR_ROWS, ...PASSIVE_ROWS];
const MULTI_FIELDS: FieldDef[] = MULTI_ROWS.flatMap((row) => row.keys.map((key, i) => ({
  key, no: 0, label: row.label, symbol: row.symbol, unit: '-', def: row.defs[i],
})));

export const FIELDS: FieldDef[] = [...SINGLE_FIELDS, ...MULTI_FIELDS];

export type FieldValues = Record<string, string>;

export const defaultValues = (): FieldValues => Object.fromEntries(FIELDS.map((fd) => [fd.key, fd.def]));

export interface Header { project: string; jobNo: string; date: string; rev: string }
export const defaultHeader = (): Header => ({ project: 'Timber pole retaining wall', jobNo: '', date: '11 December 2026', rev: 'A' });

/** Typed cells to numbers. Cells that are empty or not numbers become NaN and are caught by checkInput. */
export function buildInput(values: FieldValues): TimberPoleInput {
  const n = (k: string) => {
    const v = parseNumber(values[k]);
    return Number.isFinite(v) ? v : Number.NaN;
  };
  const s = (k: string) => values[k];
  const pair = (a: string, b: string): [number, number] => [n(a), n(b)];
  return {
    Sp: n('Sp'), taper: n('taper'), omegaW: n('omegaW'), omegaRet: n('omegaRet'), Zt: n('Zt'), Cc: n('Cc'), annulus: n('annulus'),
    soil: s('soil') as TimberPoleInput['soil'], phiF: n('phiF'), deltaF: n('deltaF'), gammaF: n('gammaF'), cEff: n('cEff'), su: n('su'),
    phiBf: n('phiBf'), deltaBf: n('deltaBf'), gammaBf: n('gammaBf'),
    poleFirst: n('poleFirst'), poleInc: n('poleInc'), holeFirst: n('holeFirst'), holeInc: n('holeInc'),
    railRoundFirst: n('railRoundFirst'), railRoundInc: n('railRoundInc'),
    hStart: n('hStart'), hInc: n('hInc'), hSel: n('hSel'),
    wD: n('wD'), wL: n('wL'), kh: n('kh'), water: s('water') as TimberPoleInput['water'], hwRatio: n('hwRatio'), gammaW: n('gammaW'),
    fbp: n('fbp'), fsp: n('fsp'),
    k21: pair('k21b', 'k21s'), k22: pair('k22b', 'k22s'), k23: pair('k23b', 'k23s'), k1: pair('k1S', 'k1E'),
    aa: pair('aaS', 'aaE'), aq: pair('aqS', 'aqE'), aD: pair('aDS', 'aDE'), aL: pair('aLS', 'aLE'), aw: pair('awS', 'awE'),
    phiPd: pair('phiPdS', 'phiPdE'), phiPc: pair('phiPcS', 'phiPcE'), phiT: pair('phiTS', 'phiTE'),
    lam5: [n('lam5a'), n('lam5b'), n('lam5c')], prm6: [n('prm6a'), n('prm6b'), n('prm6c')],
    section: s('section') as TimberPoleInput['section'], sqFirst: n('sqFirst'), sqInc: n('sqInc'),
    roundRails: s('roundRails') as TimberPoleInput['roundRails'], railT: n('railT'), railH: n('railH'), railTrib: n('railTrib'),
    span: s('span') as TimberPoleInput['span'], deflLimit: n('deflLimit'), j2: n('j2'),
    railPhi: n('railPhi'), railFb: n('railFb'), railFs: n('railFs'), railE: n('railE'), railERound: n('railERound'), railK: n('railK'),
  };
}

/** The workbook's default input as numbers. */
export const defaultInput = (): TimberPoleInput => buildInput(defaultValues());
