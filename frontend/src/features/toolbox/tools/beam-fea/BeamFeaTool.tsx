// 1D beam FEA calculator, laid out like the Beam_FEA_NZ workbook: spans and
// cantilevers, timber / concrete / steel sections, point and distributed loads,
// NZ load combinations, reactions, V / M / deflection and code checks.
//
// Yellow cells are inputs, everything else is calculated. The geometry and
// loads chart sits top right; the shear, moment and deflection diagrams are
// stacked together in one figure in the lower part of the page.

import { useMemo, useState } from 'react';
import { Check, Copy, RotateCcw } from 'lucide-react';

import { gridKeyDown } from '../../gridKeyDown';
import { useToolCheckInputs, useToolState, type ToolProps } from '../../useToolState';
import { FieldGrid, Label, NumCell, SelCell, f, isBad, type Field } from '../../sheetCells';
import { parseNumber } from '../../units';
import { ForceDiagrams, GeometryChart } from './BeamDiagrams';
import {
  ACTION_KINDS, isBeamError, solveBeam,
  type ActionKind, type BeamInput, type BeamResult, type Material, type RCSide,
} from './beamSolver';
import { CONCRETE_GRADES, STEEL_GRADES, TIMBER, concreteName } from './materials';
import { DEFAULT_DESIGNATION, steelNames, type SteelFamily } from './steelSections';
import './beam-fea.css';

// ---------------------------------------------------------------------------
// State
// ---------------------------------------------------------------------------

interface PointRow { x: string; p: string; kind: ActionKind }
interface DistRow { kind: ActionKind; x1: string; x2: string; w1: string; w2: string }
interface ComboRow { id: string; state: 'ULS' | 'SLS'; g: string; q: string; e: string; w: string; s: string }

interface State {
  lc1: string; sp: [string, string, string]; lc2: string;
  fix: [boolean, boolean, boolean, boolean];

  material: Material; sub: string;
  eOv: string; gOv: string; k2: string; gf: string; qf: string; limSp: string; limCt: string;
  selfW: boolean;

  sType: string; des: string; axis: string;
  b: string; h: string; t: string; cA: string; cI: string; cZ: string; fyOv: string;

  cover: string; fyl: string; fyt: string;
  b1n: string; b1d: string; b2n: string; b2d: string; tn: string; td: string; rn: string; rd: string;
  legs: string; tdia: string; tsp: string; wlim: string;

  k1: string; kOth: string; k8: string;

  points: PointRow[]; dists: DistRow[]; combos: ComboRow[];
  selected: string;
}

const COMBO_DEFAULTS: ComboRow[] = [
  { id: 'ULS-G', state: 'ULS', g: '1.35', q: '0', e: '0', w: '0', s: '0' },
  { id: 'ULS-GQ', state: 'ULS', g: '1.2', q: '1.5', e: '0', w: '0', s: '0' },
  { id: 'ULS-EQ+', state: 'ULS', g: '1', q: '', e: '1', w: '0', s: '0' },
  { id: 'ULS-EQ-', state: 'ULS', g: '1', q: '', e: '-1', w: '0', s: '0' },
  { id: 'ULS-W', state: 'ULS', g: '1.2', q: '', e: '0', w: '1', s: '0' },
  { id: 'ULS-W0.9', state: 'ULS', g: '0.9', q: '0', e: '0', w: '1', s: '0' },
  { id: 'ULS-SN', state: 'ULS', g: '1.2', q: '', e: '0', w: '0', s: '1' },
  { id: 'SLS-GQ', state: 'SLS', g: '1', q: '1', e: '0', w: '0', s: '0' },
  { id: 'SLS-G', state: 'SLS', g: '1', q: '0', e: '0', w: '0', s: '0' },
  { id: 'SLS-W', state: 'SLS', g: '1', q: '', e: '0', w: '1', s: '0' },
  { id: 'SLS-EQ+', state: 'SLS', g: '1', q: '', e: '1', w: '0', s: '0' },
  { id: 'SLS-EQ-', state: 'SLS', g: '1', q: '', e: '-1', w: '0', s: '0' },
  { id: 'SLS-SN', state: 'SLS', g: '1', q: '', e: '0', w: '0', s: '1' },
];

const defaultState = (): State => ({
  lc1: '0', sp: ['5', '0', '0'], lc2: '0',
  fix: [false, false, false, false],

  material: 'Steel', sub: 'G350',
  eOv: '0', gOv: '0', k2: '1', gf: '1.2', qf: '1.5', limSp: '300', limCt: '200',
  selfW: true,

  sType: 'PFC', des: '230PFC', axis: 'x-x',
  b: '90', h: '300', t: '0', cA: '0', cI: '0', cZ: '0', fyOv: '0',

  cover: '40', fyl: '500', fyt: '500',
  b1n: '4', b1d: '24', b2n: '0', b2d: '0', tn: '2', td: '16', rn: '0', rd: '0',
  legs: '2', tdia: '10', tsp: '150', wlim: '0.3',

  k1: '0.8', kOth: '1', k8: '1',

  points: [
    { x: '2', p: '4', kind: 'Dead' },
    { x: '3.5', p: '2', kind: 'Dead' },
    { x: '2', p: '1', kind: 'Dead' },
    ...Array.from({ length: 5 }, (): PointRow => ({ x: '', p: '', kind: 'Live' })),
    ...Array.from({ length: 2 }, (): PointRow => ({ x: '', p: '', kind: 'EQ' })),
  ],
  dists: [
    { kind: 'Dead', x1: '1.5', x2: '4', w1: '6', w2: '' },
    { kind: 'Dead', x1: '2', x2: '3', w1: '5', w2: '6' },
    { kind: 'Dead', x1: '0', x2: '2', w1: '3', w2: '' },
    ...Array.from({ length: 5 }, (): DistRow => ({ kind: 'Live', x1: '', x2: '', w1: '', w2: '' })),
    ...Array.from({ length: 2 }, (): DistRow => ({ kind: 'EQ', x1: '', x2: '', w1: '', w2: '' })),
  ],
  combos: COMBO_DEFAULTS.map((c) => ({ ...c })),
  selected: 'ULS-GQ',
});

const SECTION_TYPES: Record<Material, string[]> = {
  Timber: ['Rectangular'],
  Concrete: ['Rectangular', 'Circular'],
  Steel: ['UB', 'UC', 'PFC', 'EA', 'RHS / SHS', 'CHS', 'Custom A / I / Z'],
};

const subList = (material: Material): string[] =>
  material === 'Timber'
    ? TIMBER.map((t) => t.name)
    : material === 'Concrete'
      ? CONCRETE_GRADES.map(concreteName)
      : STEEL_GRADES;

const isRolled = (type: string) => ['UB', 'UC', 'PFC', 'EA'].includes(type);

function axisList(material: Material, type: string): string[] {
  if (material === 'Timber' || (material === 'Steel' && ['UB', 'UC', 'PFC', 'RHS / SHS'].includes(type))) {
    return ['x-x', 'y-y'];
  }
  if (material === 'Steel' && type === 'EA') return ['x-x', 'u-u', 'v-v'];
  return ['x-x'];
}

/** Keep the drop-down choices consistent after any change. */
function normalize(s: State): State {
  const next = { ...s };
  if (!subList(next.material).includes(next.sub)) next.sub = subList(next.material)[0];
  if (!SECTION_TYPES[next.material].includes(next.sType)) next.sType = SECTION_TYPES[next.material][0];
  if (next.material === 'Steel' && isRolled(next.sType)) {
    const names = steelNames(next.sType as SteelFamily);
    if (!names.includes(next.des)) next.des = DEFAULT_DESIGNATION[next.sType as SteelFamily];
  }
  if (!axisList(next.material, next.sType).includes(next.axis)) next.axis = 'x-x';
  return next;
}

function loadState(storageKey: string): State {
  try {
    const raw = window.localStorage.getItem(storageKey);
    if (raw) {
      const saved = JSON.parse(raw) as Partial<State>;
      const base = defaultState();
      const merged: State = { ...base, ...saved };
      if (!Array.isArray(merged.points) || merged.points.length !== 10) merged.points = base.points;
      if (!Array.isArray(merged.dists) || merged.dists.length !== 10) merged.dists = base.dists;
      if (!Array.isArray(merged.combos) || merged.combos.length !== COMBO_DEFAULTS.length) merged.combos = base.combos;
      return normalize(merged);
    }
  } catch {
    // Fall through to the defaults.
  }
  return defaultState();
}

// ---------------------------------------------------------------------------
// State -> solver input
// ---------------------------------------------------------------------------

const val = (text: string) => {
  const v = parseNumber(text);
  return Number.isFinite(v) ? v : 0;
};
const opt = (text: string) => {
  const v = parseNumber(text);
  return Number.isFinite(v) ? v : null;
};

function numericStrings(s: State): string[] {
  return [
    s.lc1, ...s.sp, s.lc2, s.eOv, s.gOv, s.k2, s.gf, s.qf, s.limSp, s.limCt,
    s.b, s.h, s.t, s.cA, s.cI, s.cZ, s.fyOv,
    s.cover, s.fyl, s.fyt, s.b1n, s.b1d, s.b2n, s.b2d, s.tn, s.td, s.rn, s.rd,
    s.legs, s.tdia, s.tsp, s.wlim, s.k1, s.kOth, s.k8,
    ...s.points.flatMap((p) => [p.x, p.p]),
    ...s.dists.flatMap((d) => [d.x1, d.x2, d.w1, d.w2]),
    ...s.combos.flatMap((c) => [c.g, c.q, c.e, c.w, c.s]),
  ];
}

function buildInput(s: State): BeamInput {
  const combos = s.combos.map((c) =>
    c.id === 'ULS-GQ'
      ? { ...c, g: s.gf, q: s.qf }
      : c,
  );
  return {
    leftCant: val(s.lc1),
    spans: s.sp.map(val),
    rightCant: val(s.lc2),
    fixed: [...s.fix],
    material: s.material, sub: s.sub,
    eOverride: val(s.eOv), gammaOverride: val(s.gOv), k2: val(s.k2),
    limSpan: val(s.limSp), limCant: val(s.limCt),
    sectionType: s.sType, designation: s.des, axis: s.axis,
    b: val(s.b), h: val(s.h), t: val(s.t), customA: val(s.cA), customI: val(s.cI), customZ: val(s.cZ),
    fyOverride: val(s.fyOv), selfWeight: s.selfW,
    cover: val(s.cover), fyl: val(s.fyl), fyt: val(s.fyt),
    bot1n: val(s.b1n), bot1d: val(s.b1d), bot2n: val(s.b2n), bot2d: val(s.b2d),
    topn: val(s.tn), topd: val(s.td), ringn: val(s.rn), ringd: val(s.rd),
    legs: val(s.legs), tdia: val(s.tdia), tspacing: val(s.tsp), crackLimit: val(s.wlim),
    k1: val(s.k1), k8: val(s.k8), kOther: val(s.kOth),
    points: s.points.map((p) => ({ x: opt(p.x), p: val(p.p), kind: p.kind })),
    dists: s.dists.map((d) => ({
      kind: d.kind, x1: val(d.x1), x2: val(d.x2), w1: val(d.w1), w2: opt(d.w2),
    })),
    combos: combos.map((c) => ({
      id: c.id, state: c.state, g: opt(c.g), q: opt(c.q), e: val(c.e), w: val(c.w), s: val(c.s),
    })),
    selected: s.selected,
  };
}

// ---------------------------------------------------------------------------
// The tool
// ---------------------------------------------------------------------------

export default function BeamFeaTool({ storageKey }: ToolProps) {
  const [state, setState] = useToolState(storageKey, loadState);
  const [copied, setCopied] = useState(false);

  const set = (patch: Partial<State>) => setState((s) => normalize({ ...s, ...patch }));
  const setPoint = (i: number, patch: Partial<PointRow>) =>
    setState((s) => ({ ...s, points: s.points.map((p, k) => (k === i ? { ...p, ...patch } : p)) }));
  const setDist = (i: number, patch: Partial<DistRow>) =>
    setState((s) => ({ ...s, dists: s.dists.map((d, k) => (k === i ? { ...d, ...patch } : d)) }));
  const setCombo = (i: number, patch: Partial<ComboRow>) =>
    setState((s) => ({ ...s, combos: s.combos.map((c, k) => (k === i ? { ...c, ...patch } : c)) }));

  const hasBad = useMemo(() => numericStrings(state).some(isBad), [state]);
  const outcome = useMemo(
    () => (hasBad ? { error: 'Some cells are not numbers - fix the highlighted cells.' } : solveBeam(buildInput(state))),
    [state, hasBad],
  );
  const result: BeamResult | null = isBeamError(outcome) ? null : outcome;
  useToolCheckInputs(state, result !== null);

  const { material, sType } = state;
  const spans = state.sp.map(val).filter((v) => v > 0);
  const supportX: number[] = [val(state.lc1)];
  spans.forEach((sp, i) => supportX.push(supportX[i] + sp));

  // ---- section fields follow material and section type
  const steel = material === 'Steel';
  const timber = material === 'Timber';
  const concrete = material === 'Concrete';
  const circular = concrete && sType === 'Circular';
  const rolled = steel && isRolled(sType);
  const hollow = steel && (sType === 'RHS / SHS' || sType === 'CHS');
  const custom = steel && sType.startsWith('Custom');
  const axes = axisList(material, sType);

  const num = (key: keyof State, label: string, title?: string, disabled?: boolean): Field => ({
    label, title,
    cell: (
      <NumCell
        value={String(state[key])}
        disabled={disabled}
        onChange={(v) => set({ [key]: v } as Partial<State>)}
      />
    ),
  });

  const sectionFields: Field[] = [
    { label: 'Section type', cell: <SelCell value={sType} options={SECTION_TYPES[material]} onChange={(v) => set({ sType: v })} /> },
    rolled
      ? { label: 'Designation', cell: <SelCell value={state.des} options={steelNames(sType as SteelFamily)} onChange={(v) => set({ des: v })} /> }
      : { label: 'Bending axis', cell: <SelCell value={state.axis} options={axes} onChange={(v) => set({ axis: v })} /> },
  ];
  if (rolled) sectionFields.push({ label: 'Bending axis', cell: <SelCell value={state.axis} options={axes} onChange={(v) => set({ axis: v })} /> });
  if (timber || (concrete && !circular) || (hollow && sType !== 'CHS')) sectionFields.push(num('b', 'b  width (mm)'));
  if (timber || concrete || hollow) sectionFields.push(num('h', circular || sType === 'CHS' ? 'D  diameter (mm)' : 'h  depth (mm)'));
  if (hollow) sectionFields.push(num('t', 't  wall thickness (mm)'));
  if (custom) {
    sectionFields.push(num('cA', 'A  area (mm²)'), num('cI', 'I  (10⁶ mm⁴)'), num('cZ', 'Z  (10³ mm³)'));
  }
  if (steel) sectionFields.push(num('fyOv', 'fy override (MPa, 0 = auto)', '0 uses the grade and thickness'));
  if (timber) {
    sectionFields.push(
      num('k1', 'k1  duration of load', 'NZS 3603 cl 2.4.4'),
      num('k8', 'k8  stability / size factor'),
      num('kOth', 'k-other  (k4, k5, k6, k9 ...)'),
    );
  }
  if (concrete) {
    sectionFields.push(
      num('cover', 'Cover to stirrup (mm)'),
      num('fyl', 'fy  longitudinal (MPa)'),
      num('fyt', 'fyt  transverse (MPa)'),
      num('tdia', 'Transverse bar dia (mm)'),
      num('tsp', 'Transverse spacing s (mm)'),
    );
    if (!circular) sectionFields.push(num('legs', 'Stirrup legs'));
    sectionFields.push(num('wlim', 'Crack width limit (mm)', 'NZS 3101 cl 2.4.4'));
  }

  const barRow = (nKey: keyof State, dKey: keyof State, label: string) => (
    <tr key={label}>
      <Label>{label}</Label>
      <NumCell value={String(state[nKey])} onChange={(v) => set({ [nKey]: v } as Partial<State>)} title="number of bars" />
      <Label>bar diameter (mm)</Label>
      <NumCell value={String(state[dKey])} onChange={(v) => set({ [dKey]: v } as Partial<State>)} />
    </tr>
  );

  const reset = () => setState(defaultState());

  const copy = async () => {
    if (!result) return;
    const sel = result.combos[result.chosen];
    const lines = [
      `Beam FEA - ${result.section.desc}`,
      sel.description,
      ...result.reactions.map((r, i) => `Support ${i + 1} (x = ${f(r.x)} m): R = ${f(r.R)} kN${r.M !== null ? `, M = ${f(r.M)} kNm` : ''}`),
      ...result.governing.map((g) => `${g.label}: ${typeof g.value === 'number' ? f(g.value) : g.value} at x = ${f(g.x)} m`),
      ...result.checks.map((c) => `${c.label}: demand ${f(c.demand)}, capacity ${f(c.capacity)}, ratio ${f(c.util)} ${c.status}`),
      result.overall,
    ];
    try {
      await navigator.clipboard.writeText(lines.join('\n'));
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      // Clipboard can be blocked.
    }
  };

  const activeCombos = result ? result.combos.filter((c) => c.active) : [];
  const pick = (id: string) => set({ selected: id });

  return (
    <>
      <div className="sx-toolbar">
        <label className="sx-field">
          Diagram combination
          <select
            className="sx-select"
            value={result ? result.combos[result.chosen].id : state.selected}
            onChange={(e) => pick(e.target.value)}
          >
            {(result ? activeCombos : state.combos).map((c) => (
              <option key={c.id} value={c.id}>{c.id}</option>
            ))}
          </select>
        </label>
        <span className="sx-field">{result ? result.combos[result.chosen].description : ''}</span>
        <span className="sx-panel-actions" style={{ marginLeft: 'auto' }}>
          <button type="button" className="sx-btn" onClick={copy} disabled={!result} title="Copy the results as text">
            {copied ? <Check size={13} /> : <Copy size={13} />}
            {copied ? 'Copied' : 'Copy results'}
          </button>
          <button type="button" className="sx-btn" onClick={reset} title="Back to the example beam">
            <RotateCcw size={13} />
            Reset
          </button>
        </span>
      </div>
      <p className={`sx-note ${result ? '' : 'sx-error'}`} role="status" style={{ border: '1px solid var(--sx-grid)', borderTop: 0 }}>
        {result ? result.status : isBeamError(outcome) ? outcome.error : ''}
      </p>

      {/* ---------------- top: inputs left, geometry chart right ---------------- */}
      <div className="bf-top" onKeyDown={gridKeyDown}>
        <div className="sx-stack">
          <section className="sx-panel">
            <h3 className="sx-panel-title">1  Geometry and supports</h3>
            <FieldGrid
              fields={[
                num('lc1', 'Left cantilever (m)'),
                spanField(state, 0, set),
                spanField(state, 1, set),
                spanField(state, 2, set),
                num('lc2', 'Right cantilever (m)'),
                { label: 'Total length (m)', cell: <td className="bf-calc">{f(supportX[supportX.length - 1] + val(state.lc2))}</td> },
              ]}
            />
            <div className="sx-scroll"><table className="sx-table bf-table">
              <thead>
                <tr><th>Support</th><th className="sx-num">x (m)</th><th>Type</th></tr>
              </thead>
              <tbody>
                {supportX.map((x, i) => (
                  <tr key={i}>
                    <td className="bf-label">Support {i + 1}</td>
                    <td className="bf-calc">{f(x)}</td>
                    <SelCell
                      value={state.fix[i] ? 'Fixed' : 'Pinned'}
                      options={['Pinned', 'Fixed']}
                      onChange={(v) => set({ fix: state.fix.map((fx, k) => (k === i ? v === 'Fixed' : fx)) as State['fix'] })}
                    />
                  </tr>
                ))}
              </tbody>
            </table></div>
          </section>

          <section className="sx-panel">
            <h3 className="sx-panel-title">2  Material and settings</h3>
            <FieldGrid
              fields={[
                { label: 'Material', cell: <SelCell value={material} options={['Timber', 'Concrete', 'Steel']} onChange={(v) => set({ material: v as Material })} /> },
                { label: steel ? 'Steel grade' : concrete ? "Concrete f'c" : 'Timber type', cell: <SelCell value={state.sub} options={subList(material)} onChange={(v) => set({ sub: v })} /> },
                num('eOv', 'E override (MPa, 0 = library)'),
                num('gOv', 'Unit weight override (kN/m³)'),
                { label: 'Self-weight', cell: <SelCell value={state.selfW ? 'Yes' : 'No'} options={['Yes', 'No']} onChange={(v) => set({ selfW: v === 'Yes' })} /> },
                num('k2', 'k2  creep factor (deflection)'),
                num('gf', 'G factor (ULS-GQ)'),
                num('qf', 'Q factor (ULS-GQ)'),
                num('limSp', 'Span limit  L / n'),
                num('limCt', 'Cantilever limit  Lc / n'),
              ]}
            />
          </section>

          <section className="sx-panel">
            <h3 className="sx-panel-title">3  Section</h3>
            <FieldGrid fields={sectionFields} />
            {concrete && (
              <div className="sx-scroll"><table className="sx-table bf-table bf-fixed">
                <colgroup><col style={{ width: '30%' }} /><col style={{ width: '20%' }} /><col style={{ width: '30%' }} /><col style={{ width: '20%' }} /></colgroup>
                <tbody>
                  {barRow('b1n', 'b1d', circular ? 'Bottom bars (unused)' : 'Bottom bars, layer 1')}
                  {!circular && barRow('b2n', 'b2d', 'Bottom bars, layer 2')}
                  {!circular && barRow('tn', 'td', 'Top bars')}
                  {circular && barRow('rn', 'rd', 'Ring bars')}
                </tbody>
              </table></div>
            )}
            {result && (
              <p className="sx-note">
                {result.section.desc}. A = {f(result.section.area)} mm², I = {f(result.section.inertia / 1e6)}×10⁶ mm⁴,
                Z = {f(result.section.zmod / 1e3)}×10³ mm³, EI = {f(result.EI)} kNm², self-weight = {f(result.wSelf)} kN/m.
              </p>
            )}
          </section>
        </div>

        <div className="sx-stack">
          <section className="sx-panel">
            <h3 className="sx-panel-title">
              Geometry, loads and reactions
              <span className="bf-chart-title">{result ? result.combos[result.chosen].description : ''}</span>
            </h3>
            {result ? <GeometryChart result={result} /> : <p className="sx-note sx-error">{isBeamError(outcome) ? outcome.error : ''}</p>}
            <div className="sx-legend">
              <span style={{ color: '#c02814' }}>● point loads</span>
              <span style={{ color: '#f06e00' }}>● distributed loads</span>
              <span style={{ color: '#008032' }}>● self-weight and reactions</span>
              <span>loads shown factored for the selected combination</span>
            </div>
          </section>

          {result && (
            <section className="sx-panel">
              <h3 className="sx-panel-title">Material and section properties</h3>
              <div className="sx-scroll"><table className="sx-table bf-table">
                <tbody>
                  {result.props.map((p) => (
                    <tr key={p.label}>
                      <Label>{p.label}</Label>
                      <td className="bf-calc">{typeof p.value === 'number' ? f(p.value) : p.value}</td>
                      <td className="bf-note">{p.note}</td>
                    </tr>
                  ))}
                  <tr>
                    <Label>Design moment capacity (+ / -) (kNm)</Label>
                    <td className="bf-calc">{f(result.section.mdPos)} / {f(result.section.mdNeg)}</td>
                    <td className="bf-note">phi = {f(result.phi)}</td>
                  </tr>
                  <tr>
                    <Label>Design shear capacity (kN)</Label>
                    <td className="bf-calc">{result.section.vd > 0 ? f(result.section.vd) : 'n/a'}</td>
                    <td className="bf-note">{result.checkNote}</td>
                  </tr>
                </tbody>
              </table></div>
            </section>
          )}
        </div>
      </div>

      {/* ---------------- loads ---------------- */}
      <div className="bf-two" onKeyDown={gridKeyDown}>
        <section className="sx-panel">
          <h3 className="sx-panel-title">4  Point loads (kN, down +)</h3>
          <div className="sx-scroll"><table className="sx-table bf-table">
            <thead><tr><th className="sx-rownum" /><th>x (m)</th><th>P (kN)</th><th>Load case</th></tr></thead>
            <tbody>
              {state.points.map((p, i) => (
                <tr key={i}>
                  <td className="sx-rownum">P{i + 1}</td>
                  <NumCell value={p.x} row={i} col="px" onChange={(v) => setPoint(i, { x: v })} />
                  <NumCell value={p.p} row={i} col="pp" onChange={(v) => setPoint(i, { p: v })} />
                  <SelCell value={p.kind} options={[...ACTION_KINDS]} onChange={(v) => setPoint(i, { kind: v as ActionKind })} />
                </tr>
              ))}
            </tbody>
          </table></div>
        </section>

        <section className="sx-panel">
          <h3 className="sx-panel-title">Distributed loads (kN/m, down +)</h3>
          <div className="sx-scroll"><table className="sx-table bf-table">
            <thead><tr><th className="sx-rownum" /><th>Load case</th><th>x1 (m)</th><th>x2 (m)</th><th>w1</th><th>w2 (blank = w1)</th></tr></thead>
            <tbody>
              {state.dists.map((d, i) => (
                <tr key={i}>
                  <td className="sx-rownum">W{i + 1}</td>
                  <SelCell value={d.kind} options={[...ACTION_KINDS]} onChange={(v) => setDist(i, { kind: v as ActionKind })} />
                  <NumCell value={d.x1} row={i} col="dx1" onChange={(v) => setDist(i, { x1: v })} />
                  <NumCell value={d.x2} row={i} col="dx2" onChange={(v) => setDist(i, { x2: v })} />
                  <NumCell value={d.w1} row={i} col="dw1" onChange={(v) => setDist(i, { w1: v })} />
                  <NumCell value={d.w2} row={i} col="dw2" onChange={(v) => setDist(i, { w2: v })} />
                </tr>
              ))}
            </tbody>
          </table></div>
        </section>
      </div>

      {result && (
        <>
          {/* ---------------- results and checks ---------------- */}
          <div className="bf-two">
            <section className="sx-panel">
              <h3 className="sx-panel-title">5  Results - {result.combos[result.chosen].id}</h3>
              <div className="sx-scroll"><table className="sx-table bf-table">
                <thead><tr><th>Support</th><th className="sx-num">x (m)</th><th className="sx-num">Reaction R (kN)</th><th className="sx-num">Moment (kNm)</th></tr></thead>
                <tbody>
                  {result.reactions.map((r, i) => (
                    <tr key={i}>
                      <td className="bf-label">Support {i + 1}</td>
                      <td className="bf-calc">{f(r.x)}</td>
                      <td className="bf-calc">{f(r.R)}</td>
                      <td className="bf-calc">{r.M === null ? '-' : f(r.M)}</td>
                    </tr>
                  ))}
                </tbody>
              </table></div>
              <div className="sx-scroll"><table className="sx-table bf-table">
                <thead><tr><th>Governing value</th><th className="sx-num">Value</th><th className="sx-num">at x (m)</th></tr></thead>
                <tbody>
                  {result.governing.map((g) => (
                    <tr key={g.label}>
                      <td className="bf-label">{g.label}</td>
                      <td className="bf-calc">{typeof g.value === 'number' ? f(g.value) : g.value}</td>
                      <td className="bf-calc">{f(g.x)}</td>
                    </tr>
                  ))}
                </tbody>
              </table></div>
            </section>

            <section className="sx-panel">
              <h3 className="sx-panel-title">6  Code checks</h3>
              <div className="sx-scroll"><table className="sx-table bf-table">
                <thead><tr><th>Check</th><th className="sx-num">Demand</th><th className="sx-num">Capacity</th><th className="sx-num">Ratio</th><th>Status</th></tr></thead>
                <tbody>
                  {result.checks.map((c) => (
                    <tr key={c.label}>
                      <td className="bf-label">{c.label}</td>
                      <td className="bf-calc">{f(c.demand)}</td>
                      <td className="bf-calc">{f(c.capacity)}</td>
                      <td className="bf-calc">{f(c.util)}</td>
                      <td className={c.status === 'OK' ? 'bf-ok' : c.status === 'FAIL' ? 'bf-fail' : 'bf-label'}>{c.status}</td>
                    </tr>
                  ))}
                  <tr>
                    <td className="bf-label">{result.fcLabel}</td><td className="bf-calc">{f(result.fcValue)}</td>
                    <td className="bf-label">{result.fvLabel}</td><td className="bf-calc" colSpan={2}>{f(result.fvValue)}</td>
                  </tr>
                </tbody>
              </table></div>
              <p className={`bf-pass-bar ${result.pass ? 'bf-ok' : 'bf-fail'}`}>{result.overall}</p>
              <p className="sx-note">{result.envelope}</p>

              {result.rc && (
                <div className="sx-scroll"><table className="sx-table bf-table">
                  <thead>
                    <tr><th>Reinforced concrete (SLS combination {result.rc.comboId})</th><th className="sx-num">Sagging</th><th className="sx-num">Hogging</th></tr>
                  </thead>
                  <tbody>
                    {([
                      ['Ig  gross I (10⁶ mm⁴)', (s: RCSide) => s.Ig / 1e6],
                      ['Icr  cracked I (10⁶ mm⁴)', (s) => s.Icr / 1e6],
                      ['Mcr  cracking moment (kNm)', (s) => s.Mcr],
                      ['Ms  moment at SLS (kNm)', (s) => s.Ms],
                      ['Ie  effective I (10⁶ mm⁴)', (s) => s.Ie / 1e6],
                      ['As  tension steel (mm²)', (s) => s.As],
                      ['d  depth to tension steel (mm)', (s) => s.d],
                      ['kd  cracked NA depth (mm)', (s) => s.kd],
                      ['fs  steel stress at SLS (MPa)', (s) => s.fs],
                      ['ft  gross tension stress (MPa)', (s) => s.ft],
                      ['s  tension bar spacing (mm)', (s) => s.spacing],
                      ['s,max  permitted spacing (mm)', (s) => s.sMax],
                      ['w  est. crack width (mm)', (s) => s.width],
                      ['phi.Mn  design flexure (kNm)', (s) => s.phiMn],
                      ['c  NA depth at Mn (mm)', (s) => s.c],
                      ['et  tension steel strain at Mn', (s) => s.eps],
                    ] as [string, (s: RCSide) => number | null][]).map(([label, get]) => (
                      <tr key={label}>
                        <td className="bf-label">{label}</td>
                        <td className="bf-calc">{f(get(result.rc!.sag))}</td>
                        <td className="bf-calc">{f(get(result.rc!.hog))}</td>
                      </tr>
                    ))}
                    <tr>
                      <td className="bf-label">Crack control status</td>
                      <td className={result.rc.sag.status.startsWith('FAIL') ? 'bf-fail' : 'bf-calc'}>{result.rc.sag.status}</td>
                      <td className={result.rc.hog.status.startsWith('FAIL') ? 'bf-fail' : 'bf-calc'}>{result.rc.hog.status}</td>
                    </tr>
                    <tr>
                      <td className="bf-label">rho bottom steel: prov. | min.</td>
                      <td className="bf-calc">{f(result.rc.rhoProv)}</td>
                      <td className="bf-calc">{f(result.rc.rhoMin)}</td>
                    </tr>
                    <tr>
                      <td className="bf-label">Vc | Vs | phi.Vn (kN)</td>
                      <td className="bf-calc" colSpan={2}>{f(result.rc.Vc)} | {f(result.rc.Vs)} | {f(result.rc.phiVn)}</td>
                    </tr>
                  </tbody>
                </table></div>
              )}
              {result.rc && <p className="sx-note">{result.rc.notes}</p>}
            </section>
          </div>

          {/* ---------------- internal force diagrams: one place, lower part ---------------- */}
          <section className="sx-panel bf-full">
            <h3 className="sx-panel-title">
              Internal force diagrams
              <span className="bf-chart-title">{result.combos[result.chosen].description}</span>
            </h3>
            <ForceDiagrams result={result} />
          </section>

          {/* ---------------- combinations ---------------- */}
          <section className="sx-panel bf-full" onKeyDown={gridKeyDown}>
            <h3 className="sx-panel-title">7  Load combinations (click a row to draw it)</h3>
            <div className="sx-scroll">
              <table className="sx-table bf-table">
                <thead>
                  <tr>
                    <th>ID</th><th>State</th><th>G</th><th>Q / psi</th><th>EQ</th><th>Wind</th><th>Snow</th>
                    <th className="sx-num">|V|max (kN)</th><th className="sx-num">M+ (kNm)</th>
                    <th className="sx-num">|M-| (kNm)</th><th className="sx-num">|d|max (mm)</th>
                  </tr>
                </thead>
                <tbody>
                  {state.combos.map((c, i) => {
                    const r = result.combos[i];
                    const linked = c.id === 'ULS-GQ';
                    return (
                      <tr
                        key={c.id}
                        className={[
                          r.active ? 'bf-pick' : 'bf-inactive',
                          result.combos[result.chosen].id === c.id ? 'bf-selected' : '',
                        ].join(' ')}
                        onClick={() => r.active && pick(c.id)}
                      >
                        <td className="bf-label" style={{ minWidth: 70 }}>{c.id}</td>
                        <td className="bf-label">{c.state}</td>
                        <NumCell value={linked ? state.gf : c.g} disabled={linked} row={i} col="cg" onChange={(v) => setCombo(i, { g: v })} />
                        <NumCell value={linked ? state.qf : c.q} disabled={linked} row={i} col="cq" placeholder="psi" onChange={(v) => setCombo(i, { q: v })} />
                        <NumCell value={c.e} row={i} col="ce" onChange={(v) => setCombo(i, { e: v })} />
                        <NumCell value={c.w} row={i} col="cw" onChange={(v) => setCombo(i, { w: v })} />
                        <NumCell value={c.s} row={i} col="cs" onChange={(v) => setCombo(i, { s: v })} />
                        {r.active ? (
                          r.table.map((v, k) => <td key={k} className="bf-calc">{f(v)}</td>)
                        ) : (
                          <td className="bf-label" colSpan={4}>inactive (no matching load)</td>
                        )}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <p className="sx-note">
              Combinations follow AS/NZS 1170.0 as set up in the workbook. Hazard combinations (EQ, wind, snow) are active only when
              a load with the matching case exists; enter the project Q / psi factor when a live load is present.
              Units: m, kN, kNm, mm, MPa. Loads +ve downward, sagging moment +ve. Results are for checking; verify before design use.
            </p>
          </section>
        </>
      )}
    </>
  );
}

function spanField(state: State, i: 0 | 1 | 2, set: (p: Partial<State>) => void): Field {
  return {
    label: `Span ${i + 1} (m)`,
    cell: (
      <NumCell
        value={state.sp[i]}
        onChange={(v) => set({ sp: state.sp.map((s, k) => (k === i ? v : s)) as State['sp'] })}
      />
    ),
  };
}
