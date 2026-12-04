// NZS 1170 load calculations for a single rectangular building with a flat or low-pitched
// roof (pitch < 10 deg). A port of the calculation sheets of NZS1170_Load_Methodology.xlsm:
//   3_Wind_Overall, 4_Wind_Components, 4A_Wind_Elements (walls, interior walls, roof zones),
//   5_Snow, 6_Seismic_Overall, 7_Seismic_Parts and 8_Combinations.
// Pure functions: numbers in, numbers out. `null` for an optional input means "use the default
// the workbook links to"; the value that was used is returned so the page can show it.
//
// Not ported (see the Notes tab): the plan-outline / edge schedule, parapet, hoarding, free-standing
// wall and canopy sheets (4B and 4A sections F-H) and the VBA diagrams.

import {
  CH0, COMPASS, CPE_WINDWARD, CPH_TABLE, KL_ROOF_CORNER, KL_ROOF_EDGE, KL_WALL_EDGE_HIGH,
  KL_WALL_EDGE_LOW, KL_WALL_SMALL, MZCAT_HEIGHTS, MZCAT_TABLE, PSI_TABLE, RETURN_PERIOD_FACTOR,
  ROOF_ZONES, SEISMIC, SIDE_WALL_ZONES, SNOW, SNOW_REGIONS, STRUCTURE_TYPES, SUBSOIL_CLASSES,
  TERRAIN_CATEGORIES, WIND_REGIONS, areaReduction, chEsm, leewardCpe, parapetKr, returnPeriods,
  vrRegionA2011, workingLifeCategory, type Psi, type ReturnPeriods, type SubsoilClass,
} from './nzsTables.ts';

// ---------------------------------------------------------------------------
// Input
// ---------------------------------------------------------------------------

export interface DirectionInput {
  tc: string; md: number; ms: number; hillH: number; lu: number; x: number; upwind: boolean; mlee: number;
}

export interface WindFactors {
  rho: number; cdyn: number; kceWalls: number; kceRoof: number; kceComp: number; kci: number; kp: number;
  cpiPlus: number; cpiMinus: number;
}

export interface ComponentInput {
  name: string; surface: 'Wall' | 'Roof';
  /** Tributary area (m2); null = the default of the row (wall panel area for row 1). */
  area: number | null;
  /** Weight (kPa); null = the default of the row (wall self-weight for rows 1 and 2). */
  weight: number | null;
  tp: number; mup: number; rp: number;
  /** Height of attachment hi (m); null = hn. */
  hi: number | null;
  kl: number; wind: boolean; seismic: boolean; spacing: number | null;
}

export type Basis = 'Area' | 'Len x Ht' | 'Length' | 'Number' | 'Lump sum';

export interface WeightLineInput {
  qty: number | null; height: number | null; unit: number | null; trib: number; incl: boolean;
}

export interface NzsInput {
  altitude: number; h: number; L: number; B: number; pitch: number; hn: number | null;
  il: number; life: number; occupancy: string; roofUse: string;
  G: number; Q: number; rhoC: number; tPanel: number; hPanel: number; lPanel: number;
  region: string; mc: number; dirs: DirectionInput[]; factors: WindFactors;
  wallArea: number; sealed: boolean; cpiPlusOv: number | null; cpiMinusOv: number | null; parapet: number;
  snowRegion: string; ce: number; sgUlsOv: number | null; sgSlsOv: number | null; muOv: number | null;
  subsoil: SubsoilClass; Z: number; dist: number; mu: number; structure: string;
  t1Ov: number | null; wallHt: number | null;
  lines: WeightLineInput[]; comps: ComponentInput[];
}

// The seismic weight schedule (workbook sheet 2, section O). Names, groups, bases and the links to
// other inputs are fixed; quantities, unit weights, factors and the Y/N flag are inputs.
export type LinkQty = 'roofArea' | 'wallRest';
export type LinkUnit = 'G' | 'wall' | 'negWall' | 'psiQ';
export interface LineDef {
  name: string; group: LineGroup; basis: Basis; note: string;
  qty?: LinkQty; unit?: LinkUnit; heightInput?: boolean;
}
export type LineGroup = 'Roof' | 'External wall' | 'Internal wall' | 'Equipment' | 'Other' | 'Imposed';
export const LINE_GROUPS: LineGroup[] = ['Roof', 'External wall', 'Internal wall', 'Equipment', 'Other', 'Imposed'];

export const LINE_DEFS: LineDef[] = [
  { name: 'Roof cladding, purlins and services', group: 'Roof', basis: 'Area', qty: 'roofArea', unit: 'G', note: 'Roof dead load G (Gravity tab)' },
  { name: 'Roof structure - rafters, trusses, steel beams', group: 'Roof', basis: 'Area', qty: 'roofArea', note: 'Assumed 0.15 kPa. Set Y once the roof framing is sized' },
  { name: 'Ceiling lining, battens and insulation', group: 'Roof', basis: 'Area', qty: 'roofArea', note: 'Assumed 0.30 kPa. Set Y if not already in G' },
  { name: 'Roof-mounted solar (PV) array', group: 'Roof', basis: 'Area', note: 'Enter array plan area (m2). Assumed 0.15 kPa incl. frames and ballast' },
  { name: 'External wall - precast concrete panels', group: 'External wall', basis: 'Len x Ht', qty: 'wallRest', unit: 'wall', note: 'Length = perimeter less timber and glazing walls' },
  { name: 'External wall - timber-framed', group: 'External wall', basis: 'Len x Ht', note: 'Enter wall length (m); deducted from the concrete length. Assumed 0.45 kPa' },
  { name: 'External wall - glazing / curtain wall', group: 'External wall', basis: 'Len x Ht', note: 'Enter wall length (m); deducted from the concrete length. Assumed 0.50 kPa' },
  { name: 'Less: openings cut from concrete panels', group: 'External wall', basis: 'Area', unit: 'negWall', note: 'Enter total opening area (m2); unit weight is the panel weight, negative' },
  { name: 'Windows, glazed doors and door leaves in openings', group: 'External wall', basis: 'Area', note: 'Enter glazing + frame area (m2). Assumed 0.40 kPa' },
  { name: 'Internal partitions - lightweight', group: 'Internal wall', basis: 'Len x Ht', note: 'Enter partition length (m). Assumed 0.35 kPa. Reduce Trib. if they stop below the roof' },
  { name: 'Internal walls - heavy (blockwork / concrete)', group: 'Internal wall', basis: 'Len x Ht', note: 'Enter wall length (m). Assumed 2.5 kPa (about 190 mm blockwork)' },
  { name: 'Rooftop plant / HVAC units (each)', group: 'Equipment', basis: 'Number', note: 'Enter number of units. Assumed 5 kN each' },
  { name: 'Water tanks / hot-water cylinders (full, each)', group: 'Equipment', basis: 'Number', note: 'Enter number. Assumed 3 kN each - use the full operating weight' },
  { name: 'Ductwork, pipework and distributed services', group: 'Equipment', basis: 'Area', qty: 'roofArea', note: 'Assumed 0.10 kPa. Set Y if services are not already in G or the ceiling line' },
  { name: 'Fixed machinery / other equipment (each)', group: 'Equipment', basis: 'Number', note: 'Enter number and weight of each item from supplier data' },
  { name: 'Parapet (roof edge)', group: 'Other', basis: 'Len x Ht', unit: 'wall', heightInput: true, note: 'Enter parapet length (m); height in column Height; weight as concrete panel' },
  { name: 'Canopy / awning', group: 'Other', basis: 'Area', note: 'Enter plan area (m2). Assumed 0.30 kPa' },
  { name: 'Fixed fit-out, racking, mezzanine, etc.', group: 'Other', basis: 'Lump sum', note: 'Enter total weight (kN)' },
  { name: 'Other item 1 (spare)', group: 'Other', basis: 'Lump sum', note: 'Enter weight (kN) and describe here' },
  { name: 'Other item 2 (spare)', group: 'Other', basis: 'Lump sum', note: 'Enter weight (kN) and describe here' },
  { name: 'Roof imposed action  psiE.Q.A', group: 'Imposed', basis: 'Area', qty: 'roofArea', unit: 'psiQ', note: 'psiE = 0 for roofs (B1/VM1 2.6.3.1)' },
  { name: 'Other imposed - storage / floor (psiE.Q.A, kN)', group: 'Imposed', basis: 'Lump sum', note: 'Enter psiE.Q.A (kN), e.g. psiE = 0.6 for storage areas' },
];

// ---------------------------------------------------------------------------
// Result
// ---------------------------------------------------------------------------

export interface CriteriaResult {
  lifeCategory: string; rp: ReturnPeriods;
  windUlsText: string; windSlsText: string; snowText: string; eqText: string;
}

export interface DirectionResult {
  name: string; mzcat: number; f: number; l1: number; mh: number; mt: number;
  vUls: number; vSls: number | null;
}

export interface WallRow {
  name: string; zone: string; cpe: number; area: number; ka: number; kce: number; kl: number;
  cshp: number; pUls: number; pSls: number | null;
}

export interface RoofRow {
  name: string; range: string; applies: boolean; cpA: number; cpB: number; ka: number; kce: number;
  cshpA: number; cshpB: number;
  pUlsA: number; pUlsB: number; pSlsA: number | null; pSlsB: number | null;
}

export interface WindCase {
  title: string; b: number; d: number; hOverD: number; dOverB: number; t: number;
  walls: WallRow[]; roof: RoofRow[];
  forceUls: number; forceSls: number | null;
}

export interface ComponentWind {
  name: string; surface: string; wind: boolean; area: number; ka: number; kl: number;
  cpOut: number; cpIn: number; cshpOut: number; cshpIn: number;
  pOutUls: number | null; pInUls: number | null; pOutSls: number | null; pInSls: number | null;
}

export interface CladdingRow {
  name: string; cpe: number; ka: number; kl: number; cpeKl: number;
  extUls: number; extSls: number | null;
  netUlsPlus: number; netUlsMinus: number; netSlsPlus: number | null; netSlsMinus: number | null;
  basis: string;
}

export interface InteriorRow {
  name: string; cpiSpace: number; cpiOther: number; net: number; pUls: number; pSls: number | null; basis: string;
}

export interface LocalRoofRow {
  name: string; cpe: number; area: number; ka: number; kl: number; kr: number; klEff: number;
  cpeKl: number; pUls: number; pSls: number | null; note: string;
}

export interface WindResult {
  region: string; vrUls: number; vrSls: number | null; vrUlsRegionA2011: number;
  heightUsed: number; dirs: DirectionResult[];
  vdesUls: number; vdesSls: number | null; qUls: number; qSls: number | null;
  cases: [WindCase, WindCase];
  forceUls: number; forceSls: number | null; upliftUls: number; downUls: number;
  aWall: number; aRoof: number;
  envelope: { name: string; suction: number; pressure: number }[];
  roofSuction: number; roofPressure: number; leewardGov: number;
  components: ComponentWind[];
  cladding: CladdingRow[]; interior: InteriorRow[]; localRoof: LocalRoofRow[];
  cladOut: number; cladIn: number;
}

export interface SnowResult {
  region: string; kpUls: number; kpSls: number; applicability: string;
  sgUlsRaw: number; sgUls: number; sgSls: number; mu: number; ce: number;
  sUls: number; sSls: number; loadCases: string; concentrated: number;
  lineLoads: { name: string; spacing: number; areaUls: number; lineUls: number; lineSls: number }[];
}

export interface SeismicColumn {
  R: number; ch: number; zr: number; n: number; c: number; mu: number; kmu: number; sp: number;
  cd: number; cdMin: number; cdDesign: number;
}

export interface SeismicLineResult {
  qty: number; height: number | null; unit: number; weight: number;
}

export interface PartResult {
  name: string; seismic: boolean; wp: number; hi: number; tp: number; mup: number; rp: number;
  chi: number; ci: number; cph: number; cp: number; cpCphRp: number;
  fph: number | null; pressure: number | null; weightKpa: number; area: number;
}

export interface SeismicResult {
  ru: number; rs: number | null; subsoil: SubsoilClass; z: number; ch0: number; zRu: number; zRs: number | null;
  kt: number; t1Approx: number; t1: number; tForKmu: number;
  uls: SeismicColumn; sls: SeismicColumn | null;
  groups: { group: string; weight: number; share: number }[];
  lines: SeismicLineResult[];
  wt: number; vUls: number; vSls: number | null; ft: number; f1: number;
  eccPerpL: number; eccPerpB: number; driftUls: number; driftSls: number;
  governing: 'EARTHQUAKE' | 'WIND'; windForce: number; scheduleCheck: string;
  spectrum: { t: number; ch: number; c: number; cd: number }[];
  c0: number; parts: PartResult[];
}

export interface GravityResult {
  wallWeight: number; panelArea: number; roofArea: number; perimeter: number;
  rows: { name: string; surface: string; area: number; weightKpa: number; weight: number; spacing: number | null;
    lineG: number | null; lineQ: number | null }[];
}

export interface ComboResult {
  psiFloor: Psi; psiRoof: Psi;
  roof: { label: string; value: number; note?: string }[];
  roofDown: number; roofUplift: number; roofUpliftFixing: number;
  panel: { name: string; wind: number; windIn: number; eq: number; governing: number; by: string };
}

export interface CheckRow { text: string; result: string; ok: boolean; comment: string }

export interface NzsResult {
  hn: number; criteria: CriteriaResult;
  gravity: GravityResult; wind: WindResult; snow: SnowResult; seismic: SeismicResult;
  combos: ComboResult; checks: CheckRow[];
}

export interface NzsError { error: string }
export const isNzsError = (v: NzsResult | NzsError): v is NzsError => 'error' in v;

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));
const apoe = (r: number | null) => (r === null ? 'n/a' : `1/${r}`);

/** Wall self-weight in kPa from panel thickness (mm) and concrete density (kN/m3). */
export const panelWeight = (tMm: number, rhoC: number) => (tMm / 1000) * rhoC;

function vrFor(region: (typeof WIND_REGIONS)[number], r: number | null): number | null {
  if (r === null) return null;
  if (r === 500) return region.v500;
  if (r === 25) return region.v25;
  return region.a - region.b * r ** -0.1;
}

function interpolateTable(table: [number, number][], x: number): number {
  const v = clamp(x, table[0][0], table[table.length - 1][0]);
  for (let i = 1; i < table.length; i++) {
    const [x0, y0] = table[i - 1];
    const [x1, y1] = table[i];
    if (v <= x1) return x1 === x0 ? y1 : y0 + ((y1 - y0) * (v - x0)) / (x1 - x0);
  }
  return table[table.length - 1][1];
}

/** N(T,D) near-fault factor (NZS 1170.5 Cl 3.1.6), only for R > 0.75. */
function nearFault(r: number, t: number, distKm: number): number {
  if (r <= 0.75 || distKm > 20) return 1;
  const nMax = t <= 1.5 ? 1 : t >= 5 ? 1.72 : t <= 4 ? 0.24 * t + 0.64 : 0.12 * t + 1.12;
  return distKm <= 2 ? nMax : 1 + ((nMax - 1) * (20 - distKm)) / 18;
}

function kMu(cls: SubsoilClass, mu: number, tK: number): number {
  if (cls === 'E') return tK >= 1 || mu < 1.5 ? mu : (mu - 1.5) * tK + 1.5;
  return tK >= 0.7 ? mu : ((mu - 1) * tK) / 0.7 + 1;
}

const spUls = (mu: number) => Math.max(0.7, 1.3 - 0.3 * mu);

function cdColumn(
  cls: SubsoilClass, z: number, r: number, mu: number, sp: number, t: number, dist: number, tK: number,
): SeismicColumn {
  const ch = chEsm(cls, t);
  const zr = Math.min(z * r, SEISMIC.maxZR);
  const n = nearFault(r, t, dist);
  const c = ch * zr * n;
  const kmu = kMu(cls, mu, tK);
  const cd = (c * sp) / kmu;
  const cdMin = Math.max((z / 20 + 0.02) * r, 0.03 * r);
  return { R: r, ch, zr, n, c, mu, kmu, sp, cd, cdMin, cdDesign: Math.max(cd, cdMin) };
}

// ---------------------------------------------------------------------------
// Main calculation
// ---------------------------------------------------------------------------

export function computeLoads(inp: NzsInput): NzsResult | NzsError {
  const { h, L, B } = inp;
  if (!(h > 0) || !(L > 0) || !(B > 0)) return { error: 'Enter positive values for h, L and B (Site & criteria tab).' };
  if (![1, 2, 3, 4].includes(inp.il)) return { error: 'Importance level must be 1, 2, 3 or 4.' };
  if (!(inp.life > 0)) return { error: 'Enter a design working life above zero.' };

  const lifeCat = workingLifeCategory(inp.life);
  const rp = returnPeriods(lifeCat, inp.il);
  if (!rp) return { error: 'AS/NZS 1170.0 Table 3.3: importance level 4 with a 100 year life needs a special study.' };

  const region = WIND_REGIONS.find((r) => r.id === inp.region);
  if (!region) return { error: 'Select a wind region.' };
  if (RETURN_PERIOD_FACTOR[rp.eq] === undefined) return { error: 'No NZS 1170.5 return period factor for this importance level.' };
  if (!SUBSOIL_CLASSES.includes(inp.subsoil)) return { error: 'Select a subsoil class.' };

  const hn = inp.hn ?? h;
  const roofArea = L * B;
  const perimeter = 2 * (L + B);
  const wallW = panelWeight(inp.tPanel, inp.rhoC);
  const panelArea = inp.lPanel * inp.hPanel;
  const fac = inp.factors;
  const psiFloor = PSI_TABLE[inp.occupancy] ?? PSI_TABLE.Offices;
  const psiRoof = PSI_TABLE[inp.roofUse] ?? PSI_TABLE['All other roofs'];

  const criteria: CriteriaResult = {
    lifeCategory: lifeCat, rp,
    windUlsText: apoe(rp.wind), windSlsText: apoe(rp.sls1), snowText: apoe(rp.snow), eqText: apoe(rp.eq),
  };

  // ---- Wind: overall --------------------------------------------------------
  const vrUls = vrFor(region, rp.wind) as number;
  const vrSls = vrFor(region, rp.sls1);

  const zH = clamp(h, 3, 200);
  let idx = 0;
  MZCAT_HEIGHTS.forEach((hh, i) => { if (hh <= zH) idx = i; });
  const next = Math.min(idx + 1, MZCAT_HEIGHTS.length - 1);
  const frac = next === idx ? 0 : (zH - MZCAT_HEIGHTS[idx]) / (MZCAT_HEIGHTS[next] - MZCAT_HEIGHTS[idx]);

  const dirs: DirectionResult[] = inp.dirs.map((d, i) => {
    const col = Math.max(0, TERRAIN_CATEGORIES.indexOf(d.tc as (typeof TERRAIN_CATEGORIES)[number]));
    const mz = MZCAT_TABLE[idx][col] + frac * (MZCAT_TABLE[next][col] - MZCAT_TABLE[idx][col]);
    const f = d.lu > 0 ? d.hillH / (2 * d.lu) : 0;
    const l1 = Math.max(0.36 * d.lu, 0.4 * d.hillH);
    const l2 = (d.upwind ? 4 : 10) * l1;
    let mh = 1;
    if (!(d.hillH <= 0 || l2 <= 0 || f < 0.05)) {
      mh = f <= 0.45
        ? 1 + (d.hillH / (3.5 * (h + l1))) * Math.max(0, 1 - Math.abs(d.x) / l2)
        : 1 + 0.71 * Math.max(0, 1 - Math.abs(d.x) / l2);
    }
    const mt = mh * d.mlee * (inp.altitude > 500 ? 1 + 0.00015 * inp.altitude : 1);
    const k = mz * d.ms * mt;
    return {
      name: COMPASS[i], mzcat: mz, f, l1, mh, mt,
      vUls: vrUls * inp.mc * d.md * k,
      vSls: vrSls === null ? null : vrSls * inp.mc * d.md * k,
    };
  });

  const vdesUls = Math.max(...dirs.map((d) => d.vUls));
  const vdesSls = vrSls === null ? null : Math.max(...dirs.map((d) => d.vSls as number));
  const qUls = (0.5 * fac.rho * vdesUls ** 2) / 1000;
  const qSls = vdesSls === null ? null : (0.5 * fac.rho * vdesSls ** 2) / 1000;
  const press = (q: number | null, cshp: number) => (q === null ? null : q * cshp * fac.cdyn);

  const windCase = (title: string, b: number, d: number): WindCase => {
    const hOverD = h / d;
    const dOverB = d / b;
    const t = clamp((hOverD - 0.5) / 0.5, 0, 1);

    const wallRow = (name: string, zone: string, cpe: number, area: number): WallRow => {
      const ka = areaReduction(area);
      const cshp = cpe * ka * fac.kceWalls * 1 * fac.kp;
      return { name, zone, cpe, area, ka, kce: fac.kceWalls, kl: 1, cshp, pUls: qUls * cshp * fac.cdyn, pSls: press(qSls, cshp) };
    };
    const walls = [
      wallRow('Windward wall', 'general', CPE_WINDWARD, b * h),
      wallRow('Leeward wall', 'general', leewardCpe(dOverB), b * h),
      ...SIDE_WALL_ZONES.map((z) => wallRow('Side wall', z.name, z.cpe, d * h)),
    ];

    const kaRoof = areaReduction(b * d);
    const roof: RoofRow[] = ROOF_ZONES.map((z) => {
      const cpA = z.lowA + t * (z.highA - z.lowA);
      const cpB = z.lowB + t * (z.highB - z.lowB);
      const cshpA = cpA * kaRoof * fac.kceRoof;
      const cshpB = cpB * kaRoof * fac.kceRoof;
      const to = z.to >= 99 ? 'end' : Math.min(z.to * h, d).toFixed(1);
      return {
        name: z.name, range: `${(z.from * h).toFixed(1)} - ${to}`, applies: z.from * h < d,
        cpA, cpB, ka: kaRoof, kce: fac.kceRoof, cshpA, cshpB,
        pUlsA: qUls * (cshpA - fac.cpiPlus) * fac.cdyn,
        pUlsB: qUls * (cshpB - fac.cpiMinus) * fac.cdyn,
        pSlsA: qSls === null ? null : qSls * (cshpA - fac.cpiPlus) * fac.cdyn,
        pSlsB: qSls === null ? null : qSls * (cshpB - fac.cpiMinus) * fac.cdyn,
      };
    });

    const area = b * h;
    return {
      title, b, d, hOverD, dOverB, t, walls, roof,
      forceUls: (walls[0].pUls - walls[1].pUls) * area,
      forceSls: walls[0].pSls === null || walls[1].pSls === null ? null : (walls[0].pSls - walls[1].pSls) * area,
    };
  };

  const case1 = windCase('Case 1 - wind normal to the long wall (b = L, d = B)', L, B);
  const case2 = windCase('Case 2 - wind normal to the short wall (b = B, d = L)', B, L);
  const bothCases = [case1, case2];

  const forceUls = Math.max(case1.forceUls, case2.forceUls);
  const forceSls = case1.forceSls === null || case2.forceSls === null ? null : Math.max(case1.forceSls, case2.forceSls);
  // Like the workbook, the governing roof pressures take all five zones of both wind cases, including a
  // zone that does not exist for the building (flagged "n/a"). That is conservative for downward pressure.
  const allRoof = bothCases.flatMap((c) => c.roof);
  const upliftUls = Math.min(...allRoof.map((r) => r.pUlsA));
  const downUls = Math.max(...allRoof.map((r) => r.pUlsB));

  // ---- Wind: components --------------------------------------------------------
  const aWall = Math.min(0.2 * B, 0.2 * L, h);
  const aRoof = h / B < 0.2 && h / L < 0.2 ? 2 * h : Math.min(0.2 * B, 0.2 * L);
  const leewardGov = Math.min(case1.walls[1].cpe, case2.walls[1].cpe);

  // Roof zone envelope over both wind cases (all zones, as the workbook does).
  const envelope = ROOF_ZONES.map((z, i) => {
    const rows = bothCases.map((c) => c.roof[i]);
    return {
      name: z.name,
      suction: Math.min(...rows.map((r) => r.cpA)),
      pressure: Math.max(...rows.map((r) => r.cpB)),
    };
  });
  const roofSuction = Math.min(...envelope.map((e) => e.suction));
  const roofPressure = Math.max(...envelope.map((e) => e.pressure));
  const sideCpe = SIDE_WALL_ZONES[0].cpe;

  const components: ComponentWind[] = inp.comps.map((c) => {
    const area = c.area ?? (c === inp.comps[0] ? panelArea : 0);
    const ka = areaReduction(area);
    const wall = c.surface === 'Wall';
    const cpOut = wall ? sideCpe : roofSuction;
    const cpIn = wall ? CPE_WINDWARD : roofPressure;
    const cshpOut = cpOut * ka * c.kl * fac.kceComp * fac.kp - fac.cpiPlus * fac.kci;
    const cshpIn = cpIn * ka * c.kl * fac.kceComp * fac.kp - fac.cpiMinus * fac.kci;
    const on = c.wind;
    return {
      name: c.name, surface: c.surface, wind: on, area, ka, kl: c.kl, cpOut, cpIn, cshpOut, cshpIn,
      pOutUls: on ? press(qUls, cshpOut) : null, pInUls: on ? press(qUls, cshpIn) : null,
      pOutSls: on ? press(qSls, cshpOut) : null, pInSls: on ? press(qSls, cshpIn) : null,
    };
  });

  // Wall cladding (4A section C)
  const kaWall = areaReduction(inp.wallArea);
  // The two local-zone rows are for areas of at most 0.25a2, so they use Ka = 1.
  const clad = (name: string, cpe: number, kl: number, basis: string, ka = kaWall): CladdingRow => {
    const cpeKl = cpe < 0 ? Math.max(-3, cpe * kl) : cpe * kl;
    const ext = cpeKl * ka * fac.kceComp * fac.kp;
    const net = (cpi: number) => ext - cpi * fac.kci;
    return {
      name, cpe, ka, kl, cpeKl,
      extUls: qUls * ext * fac.cdyn, extSls: press(qSls, ext),
      netUlsPlus: qUls * net(fac.cpiPlus) * fac.cdyn, netUlsMinus: qUls * net(fac.cpiMinus) * fac.cdyn,
      netSlsPlus: press(qSls, net(fac.cpiPlus)), netSlsMinus: press(qSls, net(fac.cpiMinus)), basis,
    };
  };
  const ratio = h / Math.min(L, B);
  const cladding: CladdingRow[] = [
    clad('Windward wall - general', CPE_WINDWARD, 1, 'Table 5.2(A)'),
    clad('Windward wall - small areas (WA1, A <= 0.25a2)', CPE_WINDWARD, KL_WALL_SMALL, 'Table 5.6 WA1', 1),
    clad('Leeward wall (governing of both directions)', leewardGov, 1, 'Table 5.2(B)'),
    ...SIDE_WALL_ZONES.map((z) => clad(`Side wall ${z.name}`, z.cpe, 1, 'Table 5.2(C)')),
    clad('Side wall near windward edge - local (A <= 0.25a2)', sideCpe, ratio < 1 ? KL_WALL_EDGE_LOW : KL_WALL_EDGE_HIGH, 'Table 5.6 local zone', 1),
  ];
  const cladOut = Math.min(...cladding.flatMap((r) => [r.netUlsPlus, r.netUlsMinus]));
  const cladIn = Math.max(...cladding.flatMap((r) => [r.netUlsPlus, r.netUlsMinus]));

  // Interior walls (4A section D)
  const cpiSpPlus = inp.cpiPlusOv ?? fac.cpiPlus;
  const cpiSpMinus = inp.cpiMinusOv ?? fac.cpiMinus;
  const intRow = (name: string, space: number, other: number, notSealed: number, basis: string): InteriorRow => {
    const net = inp.sealed ? space - other : notSealed;
    return { name, cpiSpace: space, cpiOther: other, net, pUls: qUls * net * fac.cdyn, pSls: press(qSls, net), basis };
  };
  const interior: InteriorRow[] = [
    intRow('Pressure case: space at Cp,i (+)', cpiSpPlus, -0.2, 0.3,
      inp.sealed ? 'Sealed wall: Cp,i(space) - (-0.2)' : 'Not sealed: +/-0.3 (Cl 5.3.4 Note 2)'),
    intRow('Suction case: space at Cp,i (-)', cpiSpMinus, 0.2, -0.3,
      inp.sealed ? 'Sealed wall: Cp,i(space) - (+0.2)' : 'Not sealed: +/-0.3 (Cl 5.3.4 Note 2)'),
  ];

  // Roof local zones (4A section E)
  const kr = parapetKr(inp.parapet / h);
  const roofLocal = (name: string, area: number, kl: number, useKr: boolean, note: string): LocalRoofRow => {
    const krUsed = useKr ? kr : 1;
    const klEff = Math.max(1, kl * krUsed);
    const cpeKl = Math.max(-3, roofSuction * klEff);
    const ka = areaReduction(area);
    const net = cpeKl * ka * fac.kceComp * fac.kp - fac.cpiPlus * fac.kci;
    return { name, cpe: roofSuction, area, ka, kl, kr: krUsed, klEff, cpeKl, pUls: qUls * net * fac.cdyn, pSls: press(qSls, net), note };
  };
  const localRoof: LocalRoofRow[] = [
    roofLocal('Roof edge strip RA1 (A <= a2, within a of the upwind edge)', aRoof ** 2, 1.5, true, 'Kl 1.5, reduced by Kr of the parapet'),
    roofLocal('Roof edge RA2 (A <= 0.25a2, within 0.5a of the upwind edge)', 0.25 * aRoof ** 2, KL_ROOF_EDGE, true, 'Kl 2.0, reduced by Kr of the parapet'),
    roofLocal('Roof corner RC1 (A <= 0.25a2, within a of two edges)', 0.25 * aRoof ** 2, KL_ROOF_CORNER, false, 'Kl 3.0, flat roofs only (no Kr)'),
  ];

  const wind: WindResult = {
    region: region.id, vrUls, vrSls, vrUlsRegionA2011: vrRegionA2011(rp.wind), heightUsed: zH, dirs,
    vdesUls, vdesSls, qUls, qSls, cases: [case1, case2], forceUls, forceSls, upliftUls, downUls,
    aWall, aRoof, envelope, roofSuction, roofPressure, leewardGov, components, cladding, interior,
    localRoof, cladOut, cladIn,
  };

  // ---- Gravity -----------------------------------------------------------------
  const gravity: GravityResult = {
    wallWeight: wallW, panelArea, roofArea, perimeter,
    rows: inp.comps.map((c, i) => {
      const area = c.area ?? (i === 0 ? panelArea : 0);
      const w = c.weight ?? (i < 2 ? wallW : 0);
      return {
        name: c.name, surface: c.surface, area, weightKpa: w, weight: area * w, spacing: c.spacing,
        lineG: c.spacing === null ? null : w * c.spacing,
        lineQ: c.spacing === null || c.surface !== 'Roof' ? null : inp.Q * c.spacing,
      };
    }),
  };

  // ---- Snow --------------------------------------------------------------------
  const snow = computeSnow(inp, rp);

  // ---- Seismic -----------------------------------------------------------------
  const seismic = computeSeismic(inp, {
    rp, hn, roofArea, perimeter, wallW, panelArea, forceUls, psiRoofE: SEISMIC.psiERoof, parts: inp.comps,
  });

  // ---- Combinations (AS/NZS 1170.0 Cl 4.2) ----------------------------------------
  const G = inp.G;
  const Q = inp.Q;
  const roofItems = [
    { label: '1.35G', value: 1.35 * G },
    { label: '1.2G + 1.5Q', value: 1.2 * G + 1.5 * Q },
    { label: '1.2G + Wu(down) + psi_c.Q', value: 1.2 * G + Math.max(downUls, 0) + psiRoof.psiC * Q },
    { label: '1.2G + Su + psi_c.Q', value: 1.2 * G + snow.sUls + psiRoof.psiC * Q },
  ];
  const roofDown = Math.max(...roofItems.map((r) => r.value));
  const roofUplift = 0.9 * G + Math.min(upliftUls, 0);
  const roofFix = components
    .filter((c) => c.surface === 'Roof' && c.wind && c.pOutUls !== null)
    .map((c) => c.pOutUls as number);
  const roofUpliftFixing = 0.9 * G + (roofFix.length ? Math.min(...roofFix) : 0);

  const p0 = components[0];
  const e0 = seismic.parts[0];
  const windOut = p0?.pOutUls === null || p0?.pOutUls === undefined ? 0 : Math.abs(p0.pOutUls);
  const windIn = p0?.pInUls === null || p0?.pInUls === undefined ? 0 : Math.abs(p0.pInUls);
  const eqP = e0?.pressure ?? 0;
  const panelGov = Math.max(windOut, windIn, eqP);

  const combos: ComboResult = {
    psiFloor, psiRoof,
    roof: [...roofItems],
    roofDown, roofUplift, roofUpliftFixing,
    panel: {
      name: p0?.name ?? '-', wind: windOut, windIn, eq: eqP, governing: panelGov,
      by: eqP >= Math.max(windOut, windIn) ? 'EARTHQUAKE' : 'WIND',
    },
  };

  // ---- Model validity checks (Master Summary section H) ---------------------------
  const hdMax = Math.max(case1.hOverD, case2.hOverD);
  const snowKpOk = rp.snow === 150 && (rp.sls1 === 25 || rp.sls1 === null);
  const checks: CheckRow[] = [
    { text: 'Roof pitch < 10 deg (Cp,e tables used)', ok: inp.pitch < 10, result: inp.pitch < 10 ? 'OK' : 'CHECK', comment: 'Pitch >= 10 deg: use Tables 5.2(B), 5.3(A)/(B) directly' },
    { text: 'Building height <= 25 m (Ms table, Cdyn = 1.0)', ok: h <= 25, result: h <= 25 ? 'OK' : 'CHECK', comment: 'Taller: dynamic response / Ms limits' },
    { text: 'h/d <= 0.5 in both wind cases (no interpolation)', ok: hdMax <= 0.5, result: hdMax <= 0.5 ? 'OK' : hdMax <= 1 ? 'INTERPOLATED' : 'CHECK', comment: 'Roof Cp,e interpolated between h/d = 0.5 and 1.0; confirm values above 1.0' },
    { text: 'Site altitude <= 500 m (Mt altitude factor not applied)', ok: inp.altitude <= 500, result: inp.altitude <= 500 ? 'OK' : 'FACTOR APPLIED', comment: 'Above 500 m the factor (1 + 0.00015E) is applied' },
    { text: 'Z.Ru <= 0.7', ok: inp.Z * seismic.ru <= SEISMIC.maxZR, result: inp.Z * seismic.ru <= SEISMIC.maxZR ? 'OK' : 'CAPPED', comment: 'Cap applied automatically' },
    { text: 'Snow region applicability', ok: snow.region === 'None' || snow.applicability.startsWith('Yes'), result: snow.applicability, comment: 'See Snow tab' },
    { text: 'Snow kp tabulated for the selected APoE', ok: snowKpOk, result: snowKpOk ? 'OK' : 'NOT TABULATED', comment: 'Only 1/150 (ULS) and 1/25 (SLS1) are tabulated; otherwise enter sg by hand' },
    { text: 'Wind edition accepted by the BCA', ok: false, result: 'VERIFY', comment: 'B1/VM1 2nd ed. cites AS/NZS 1170.2:2011 (regions A6/A7/W). This tool uses the 2021 regions NZ1-NZ4' },
  ];

  return { hn, criteria, gravity, wind, snow, seismic, combos, checks };
}

// ---------------------------------------------------------------------------
// Snow
// ---------------------------------------------------------------------------

function computeSnow(inp: NzsInput, rp: ReturnPeriods): SnowResult {
  const kpUls = rp.snow === 150 ? SNOW.kpUls150 : 0;
  const kpSls = rp.sls1 === 25 ? SNOW.kpSls25 : 0;
  const reg = SNOW_REGIONS.find((r) => r.id === inp.snowRegion);
  const idx = ['N4', 'N5'].includes(inp.snowRegion) ? 4 : reg ? 1 : 0;
  const E = inp.altitude;

  let applicability = 'No snow region: sg = 0';
  if (reg) {
    applicability = E < reg.hMin ? 'Below h_min: sg = 0' : E < reg.hMax ? 'Yes - Cl 5.4.3' : 'ALPINE: use Cl 5.3';
  } else if (idx === 4) {
    applicability = 'N4/N5: enter sg (Cl 5.4.3)';
  }

  const inBand = !!reg && E >= reg.hMin && E < reg.hMax;
  const sgUlsRaw = inp.sgUlsOv !== null ? inp.sgUlsOv : inBand ? (kpUls * reg.k * (E - reg.h0)) / 1000 : 0;
  const sgUls = idx === 4 ? Math.max(sgUlsRaw, SNOW.minSgN4N5) : sgUlsRaw;
  const sgSls = inp.sgSlsOv !== null ? inp.sgSlsOv : inBand ? (kpSls * reg.k * (E - reg.h0)) / 1000 : 0;

  const a = inp.pitch;
  const mu = inp.muOv !== null ? inp.muOv : a <= 30 ? SNOW.mu1 : a < 60 ? (SNOW.mu1 * (60 - a)) / 30 : 0;
  const sUls = mu * inp.ce * sgUls;
  const sSls = mu * inp.ce * sgSls;

  return {
    region: inp.snowRegion, kpUls, kpSls, applicability, sgUlsRaw, sgUls, sgSls, mu, ce: inp.ce, sUls, sSls,
    loadCases: sgUls < SNOW.balancedOnlyBelow ? 'Balanced distributed load only' : 'Balanced + unbalanced / drift cases (Sections 6-7)',
    concentrated: 1.1,
    lineLoads: inp.comps
      .filter((c) => c.surface === 'Roof')
      .map((c) => {
        const sp = c.spacing ?? 1;
        return { name: c.name, spacing: sp, areaUls: sUls, lineUls: sUls * sp, lineSls: sSls * sp };
      }),
  };
}

// ---------------------------------------------------------------------------
// Seismic
// ---------------------------------------------------------------------------

interface SeismicCtx {
  rp: ReturnPeriods; hn: number; roofArea: number; perimeter: number; wallW: number; panelArea: number;
  forceUls: number; psiRoofE: number; parts: ComponentInput[];
}

function computeSeismic(inp: NzsInput, ctx: SeismicCtx): SeismicResult {
  const { rp, hn } = ctx;
  const ru = RETURN_PERIOD_FACTOR[rp.eq];
  const rs = rp.sls1 === null ? null : (RETURN_PERIOD_FACTOR[rp.sls1] ?? null);
  const cls = inp.subsoil;
  const z = inp.Z;
  const ch0 = CH0[cls];
  const zRu = Math.min(z * ru, SEISMIC.maxZR);
  const zRs = rs === null ? null : Math.min(z * rs, SEISMIC.maxZR);

  const kt = (STRUCTURE_TYPES.find((s) => s.name === inp.structure) ?? STRUCTURE_TYPES[3]).kt;
  const t1Approx = 1.25 * kt * hn ** 0.75;
  const t1 = inp.t1Ov !== null && inp.t1Ov > 0 ? inp.t1Ov : t1Approx;
  const tK = Math.max(t1, SEISMIC.minKmuPeriod);

  const uls = cdColumn(cls, z, ru, inp.mu, spUls(inp.mu), t1, inp.dist, tK);
  const sls = rs === null ? null : cdColumn(cls, z, rs, Math.min(inp.mu, 1.25), SEISMIC.spSls, t1, inp.dist, tK);

  // Seismic weight schedule
  const wallRest = ctx.perimeter - (inp.lines[5]?.qty ?? 0) - (inp.lines[6]?.qty ?? 0);
  const wallHt = inp.wallHt ?? inp.h;
  const psiQ = ctx.psiRoofE * inp.Q;
  const lines: SeismicLineResult[] = LINE_DEFS.map((def, i) => {
    const li = inp.lines[i];
    const qty = li.qty ?? (def.qty === 'roofArea' ? ctx.roofArea : def.qty === 'wallRest' ? wallRest : 0);
    const unitDefault = def.unit === 'G' ? inp.G : def.unit === 'wall' ? ctx.wallW
      : def.unit === 'negWall' ? -ctx.wallW : def.unit === 'psiQ' ? psiQ : 0;
    const unit = li.unit ?? unitDefault;
    const height = def.basis === 'Len x Ht' ? (li.height ?? wallHt) : null;
    let weight = 0;
    if (li.incl) {
      if (def.basis === 'Area' || def.basis === 'Length' || def.basis === 'Number') weight = qty * unit * li.trib;
      else if (def.basis === 'Len x Ht') weight = qty * (height as number) * unit * li.trib;
      else weight = qty * li.trib;
    }
    return { qty, height, unit, weight };
  });

  const groupSum = (g: string) => lines.reduce((s, l, i) => s + (LINE_DEFS[i].group === g ? l.weight : 0), 0);
  const wt = lines.reduce((s, l) => s + l.weight, 0);
  const groups = LINE_GROUPS.map((g) => ({ group: g, weight: groupSum(g), share: wt === 0 ? 0 : groupSum(g) / wt }));
  const scheduleCheck = wallRest < 0 ? 'CHECK: wall lengths exceed the perimeter' : 'OK';

  const vUls = uls.cdDesign * wt;
  const vSls = sls === null ? null : sls.cdDesign * wt;
  const ft = t1 > 0.4 ? 0.08 * vUls : 0;

  // Design spectrum, ULS (sheet 6 section G)
  const spectrum = [0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1, 1.5, 2, 2.5, 3].map((t) => {
    const tt = Math.max(t, 0.001);
    const ch = chEsm(cls, tt);
    const c = ch * zRu * nearFault(ru, tt, inp.dist);
    const kmu = kMu(cls, inp.mu, Math.max(t, SEISMIC.minKmuPeriod));
    return { t, ch, c, cd: Math.max((c * uls.sp) / kmu, uls.cdMin) };
  });

  // Parts and components (NZS 1170.5 Section 8)
  const c0 = ch0 * zRu;
  const parts: PartResult[] = ctx.parts.map((c, i) => {
    const area = c.area ?? (i === 0 ? ctx.panelArea : 0);
    const weightKpa = c.weight ?? (i < 2 ? ctx.wallW : 0);
    const hi = c.hi ?? hn;
    const wp = area * weightKpa;
    const chi = hi < 12 || hi < 0.2 * hn ? Math.min(1 + hi / 6, 1 + (10 * hi) / hn) : 3;
    const ci = c.tp <= 0.75 ? 2 : c.tp >= 1.5 ? 0.5 : 2 * (1.75 - c.tp);
    const cph = interpolateTable(CPH_TABLE, c.mup);
    const cp = c0 * chi * ci;
    const cpCphRp = Math.min(SEISMIC.maxPartCoeff, cp * cph * c.rp);
    return {
      name: c.name, seismic: c.seismic, wp, hi, tp: c.tp, mup: c.mup, rp: c.rp, chi, ci, cph, cp, cpCphRp,
      fph: c.seismic ? cpCphRp * wp : null, pressure: c.seismic ? cpCphRp * weightKpa : null, weightKpa, area,
    };
  });

  return {
    ru, rs, subsoil: cls, z, ch0, zRu, zRs, kt, t1Approx, t1, tForKmu: tK, uls, sls, groups, lines, wt, vUls, vSls, ft,
    f1: vUls, eccPerpL: 0.1 * inp.B, eccPerpB: 0.1 * inp.L,
    driftUls: SEISMIC.driftUls * inp.h * 1000, driftSls: SEISMIC.driftSls * inp.h * 1000,
    governing: vUls >= ctx.forceUls ? 'EARTHQUAKE' : 'WIND', windForce: ctx.forceUls, scheduleCheck, spectrum, c0, parts,
  };
}
