// Page state of the NZS 1170 loads tool: every input is kept as the text the user typed, then
// converted to the numbers the calculation needs. Defaults are the example values of the
// NZS1170_Load_Methodology.xlsm workbook (a 20 x 12 m single-storey concrete panel building,
// Auckland, IL2, 50 year life).

import { parseNumber } from '../../units.ts';
import { KL_ZONES, STRUCTURE_TYPES, WIND_DEFAULTS } from './nzsTables.ts';
import {
  LINE_DEFS, type ComponentInput, type DirectionInput, type NzsInput, type WeightLineInput, type WindFactors,
} from './nzsCalc.ts';

export type TabId = 'summary' | 'site' | 'gravity' | 'wind' | 'snow' | 'seismic' | 'combos' | 'notes';
export const TAB_IDS: TabId[] = ['summary', 'site', 'gravity', 'wind', 'snow', 'seismic', 'combos', 'notes'];

export interface DirRow {
  tc: string; md: string; ms: string; hillH: string; lu: string; x: string; hill: 'Upwind' | 'Downwind'; mlee: string;
}

export interface CompRow {
  name: string; surface: 'Wall' | 'Roof'; area: string; weight: string; tp: string; mup: string; rp: string;
  hi: string; kl: string; wind: 'Y' | 'N'; seismic: 'Y' | 'N'; spacing: string;
}

export interface LineRow { qty: string; height: string; unit: string; trib: string; incl: 'Y' | 'N' }

export interface FactorTexts {
  rho: string; cdyn: string; kceWalls: string; kceRoof: string; kceComp: string; kci: string; kp: string;
  cpiPlus: string; cpiMinus: string;
}

export interface State {
  tab: TabId;
  // site and criteria
  project: string; altitude: string; h: string; L: string; B: string; pitch: string; roofType: string;
  storeys: string; hn: string; il: string; life: string; occupancy: string; roofUse: string;
  // gravity
  G: string; Q: string; rhoC: string; tPanel: string; hPanel: string; lPanel: string;
  // wind
  region: string; mc: string; dirs: DirRow[]; factors: FactorTexts;
  wallArea: string; sealed: 'Sealed' | 'Not sealed'; cpiPlusOv: string; cpiMinusOv: string; parapet: string;
  // snow
  snowRegion: string; ce: string; sgUlsOv: string; sgSlsOv: string; muOv: string;
  // seismic
  subsoil: string; Z: string; dist: string; mu: string; structure: string; t1Ov: string; wallHt: string;
  lines: LineRow[];
  // component register
  comps: CompRow[];
}

const dir = (tc: string, md: string, hillH = '0', lu = '500'): DirRow =>
  ({ tc, md, ms: '1', hillH, lu, x: '0', hill: 'Upwind', mlee: '1' });

const comp = (
  name: string, surface: 'Wall' | 'Roof', area: string, weight: string, mup: string, kl: string,
  wind: 'Y' | 'N', spacing = '',
): CompRow => ({ name, surface, area, weight, tp: '0.3', mup, rp: '1', hi: '', kl, wind, seismic: 'Y', spacing });

const line = (qty: string, unit: string, trib: string, incl: 'Y' | 'N' = 'Y', height = ''): LineRow =>
  ({ qty, height, unit, trib, incl });

export const defaultState = (): State => ({
  tab: 'summary',
  project: 'Commercial building - Lot 1 DP 505338', altitude: '25', h: '5.5', L: '20', B: '12', pitch: '3',
  roofType: 'Flat', storeys: '1', hn: '', il: '2', life: '50', occupancy: 'Offices', roofUse: 'All other roofs',
  G: '0.2', Q: '0.25', rhoC: '24', tPanel: '150', hPanel: '5.8', lPanel: '3.5',
  region: 'NZ2', mc: '1',
  dirs: [
    dir('3', '0.9'), dir('3', '0.95'), dir('3', '0.95'), dir('3', '0.95'),
    dir('3', '0.9', '3', '120'), dir('3', '1'), dir('3', '1'), dir('3', '0.95', '3', '120'),
  ],
  factors: {
    rho: String(WIND_DEFAULTS.rho), cdyn: String(WIND_DEFAULTS.cdyn), kceWalls: String(WIND_DEFAULTS.kceWalls),
    kceRoof: String(WIND_DEFAULTS.kceRoof), kceComp: String(WIND_DEFAULTS.kceComp), kci: String(WIND_DEFAULTS.kci),
    kp: String(WIND_DEFAULTS.kp), cpiPlus: String(WIND_DEFAULTS.cpiPlus), cpiMinus: String(WIND_DEFAULTS.cpiMinus),
  },
  wallArea: '10', sealed: 'Sealed', cpiPlusOv: '', cpiMinusOv: '', parapet: '0.9',
  snowRegion: 'None', ce: '1', sgUlsOv: '', sgSlsOv: '', muOv: '',
  subsoil: 'C', Z: '0.13', dist: '99', mu: '1.25', structure: STRUCTURE_TYPES[3].name, t1Ov: '', wallHt: '',
  lines: [
    line('', '', '1'), line('', '0.15', '1', 'N'), line('', '0.3', '1', 'N'), line('0', '0.15', '1'),
    line('', '', '0.5'), line('0', '0.45', '0.5'), line('0', '0.5', '0.5'), line('0', '', '0.5'),
    line('0', '0.4', '0.5'), line('0', '0.35', '0.5'), line('0', '2.5', '0.5'),
    line('0', '5', '1'), line('0', '3', '1'), line('', '0.1', '1', 'N'), line('0', '10', '1'),
    line('0', '', '1', 'Y', '0.9'), line('0', '0.3', '1'), line('0', '', '1'), line('0', '', '1'), line('0', '', '1'),
    line('', '', '1'), line('0', '', '1'),
  ],
  comps: [
    comp('Concrete wall panel (out-of-plane)', 'Wall', '', '', '1', KL_ZONES[0].name, 'Y'),
    comp('Panel fixings / cast-in connections', 'Wall', '5', '', '1', KL_ZONES[1].name, 'Y'),
    comp('Wall girt / steel cladding', 'Wall', '9', '0.15', '1.25', KL_ZONES[1].name, 'Y', '1.5'),
    comp('Roof sheeting fixing', 'Roof', '0.5', '0.1', '1.25', KL_ZONES[3].name, 'Y'),
    comp('Roof purlin', 'Roof', '7.2', '0.15', '1.25', KL_ZONES[2].name, 'Y', '1.2'),
    comp('Suspended ceiling and services', 'Roof', '1', '0.3', '1', KL_ZONES[0].name, 'N'),
    comp('Rooftop plant item (example)', 'Roof', '1', '5', '1', KL_ZONES[0].name, 'N'),
  ],
});

export function loadState(storageKey: string): State {
  try {
    const raw = window.localStorage.getItem(storageKey);
    if (raw) {
      const saved = JSON.parse(raw) as Partial<State>;
      const base = defaultState();
      const merged: State = { ...base, ...saved, factors: { ...base.factors, ...(saved.factors ?? {}) } };
      if (!TAB_IDS.includes(merged.tab)) merged.tab = base.tab;
      if (!Array.isArray(merged.dirs) || merged.dirs.length !== base.dirs.length) merged.dirs = base.dirs;
      if (!Array.isArray(merged.lines) || merged.lines.length !== base.lines.length) merged.lines = base.lines;
      if (!Array.isArray(merged.comps) || merged.comps.length !== base.comps.length) merged.comps = base.comps;
      return merged;
    }
  } catch {
    // Fall through to the defaults.
  }
  return defaultState();
}

// ---------------------------------------------------------------------------
// State -> calculation input
// ---------------------------------------------------------------------------

/** A number, or 0 when the cell is empty or not a number. */
export const val = (text: string) => {
  const v = parseNumber(text);
  return Number.isFinite(v) ? v : 0;
};

/** A number, or null when the cell is empty (so the default the workbook links to is used). */
export const opt = (text: string) => {
  const v = parseNumber(text);
  return Number.isFinite(v) ? v : null;
};

/** Every text that has to be a number (optional ones may also be empty). */
export function numericStrings(s: State): string[] {
  return [
    s.altitude, s.h, s.L, s.B, s.pitch, s.hn, s.il, s.life,
    s.G, s.Q, s.rhoC, s.tPanel, s.hPanel, s.lPanel, s.mc,
    ...s.dirs.flatMap((d) => [d.md, d.ms, d.hillH, d.lu, d.x, d.mlee]),
    ...Object.values(s.factors),
    s.wallArea, s.cpiPlusOv, s.cpiMinusOv, s.parapet,
    s.ce, s.sgUlsOv, s.sgSlsOv, s.muOv,
    s.Z, s.dist, s.mu, s.t1Ov, s.wallHt,
    ...s.lines.flatMap((l) => [l.qty, l.height, l.unit, l.trib]),
    ...s.comps.flatMap((c) => [c.area, c.weight, c.tp, c.mup, c.rp, c.hi, c.spacing]),
  ];
}

const klOf = (name: string) => KL_ZONES.find((z) => z.name === name)?.kl ?? 1;

export function buildInput(s: State): NzsInput {
  const factors: WindFactors = {
    rho: val(s.factors.rho), cdyn: val(s.factors.cdyn), kceWalls: val(s.factors.kceWalls),
    kceRoof: val(s.factors.kceRoof), kceComp: val(s.factors.kceComp), kci: val(s.factors.kci), kp: val(s.factors.kp),
    cpiPlus: val(s.factors.cpiPlus), cpiMinus: val(s.factors.cpiMinus),
  };
  const dirs: DirectionInput[] = s.dirs.map((d) => ({
    tc: d.tc, md: val(d.md), ms: val(d.ms), hillH: val(d.hillH), lu: val(d.lu), x: val(d.x),
    upwind: d.hill === 'Upwind', mlee: val(d.mlee),
  }));
  const lines: WeightLineInput[] = s.lines.map((l, i) => ({
    qty: opt(l.qty), height: LINE_DEFS[i].basis === 'Len x Ht' ? opt(l.height) : null, unit: opt(l.unit),
    trib: val(l.trib), incl: l.incl === 'Y',
  }));
  const comps: ComponentInput[] = s.comps.map((c) => ({
    name: c.name, surface: c.surface, area: opt(c.area), weight: opt(c.weight), tp: val(c.tp), mup: val(c.mup),
    rp: val(c.rp), hi: opt(c.hi), kl: klOf(c.kl), wind: c.wind === 'Y', seismic: c.seismic === 'Y', spacing: opt(c.spacing),
  }));

  return {
    altitude: val(s.altitude), h: val(s.h), L: val(s.L), B: val(s.B), pitch: val(s.pitch), hn: opt(s.hn),
    il: val(s.il), life: val(s.life), occupancy: s.occupancy, roofUse: s.roofUse,
    G: val(s.G), Q: val(s.Q), rhoC: val(s.rhoC), tPanel: val(s.tPanel), hPanel: val(s.hPanel), lPanel: val(s.lPanel),
    region: s.region, mc: val(s.mc), dirs, factors,
    wallArea: val(s.wallArea), sealed: s.sealed === 'Sealed', cpiPlusOv: opt(s.cpiPlusOv), cpiMinusOv: opt(s.cpiMinusOv),
    parapet: val(s.parapet),
    snowRegion: s.snowRegion, ce: val(s.ce), sgUlsOv: opt(s.sgUlsOv), sgSlsOv: opt(s.sgSlsOv), muOv: opt(s.muOv),
    subsoil: s.subsoil as NzsInput['subsoil'], Z: val(s.Z), dist: val(s.dist), mu: val(s.mu), structure: s.structure,
    t1Ov: opt(s.t1Ov), wallHt: opt(s.wallHt), lines, comps,
  };
}
