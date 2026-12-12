// 2D portal frame calculator, laid out like the Portal_Frame_2D workbook: geometry and
// supports, four members with steel sections, point and distributed loads on members,
// load cases and combinations, reactions, member forces, deflections.
//
// Yellow cells are inputs, everything else is calculated. The frame, loads and
// reactions chart sits top right; the moment, shear, axial and deflected-shape
// diagrams are together in one panel in the lower part of the page.

import { useMemo, useState } from 'react';
import { Check, Copy, RotateCcw } from 'lucide-react';

import { gridKeyDown } from '../../gridKeyDown';
import { useToolCheckInputs, useToolState, type ToolProps } from '../../useToolState';
import { FieldGrid, Label, NumCell, SelCell, f, isBad, type Field } from '../../sheetCells';
import { parseNumber } from '../../units';
import '../beam-fea/beam-fea.css';
import { FrameChart, FrameDiagram } from './PortalDiagrams';
import { DEFAULT_SECTION, SECTION_FAMILIES, findSection, sectionNames, type SectionFamily } from './portalSections';
import {
  CASE_NAMES, DIRECTIONS, isPortalError, solvePortal,
  type CaseDef, type Direction, type PortalInput, type PortalResult,
} from './portalSolver';
import './portal-frame.css';

// ---------------------------------------------------------------------------
// State
// ---------------------------------------------------------------------------

interface MemberRow { type: string; sec: string; axis: string; E: string; A: string; I: string }
interface PointRow { member: string; kase: string; dir: Direction; a: string; p: string }
interface DistRow { member: string; kase: string; dir: Direction; a: string; b: string; wa: string; wb: string }
interface ComboRow { name: string; f: string[] }

interface State {
  span: string; h1: string; h2: string; xa: string; ya: string;
  supL: string; supR: string; scale: string;
  members: MemberRow[];
  points: PointRow[];
  dists: DistRow[];
  combos: ComboRow[];
  selected: number;
}

const MEMBER_NAMES = ['1  Left column', '2  Left rafter', '3  Right rafter', '4  Right column'];
const POINT_DIRS: Direction[] = ['Grav', 'Glob X', 'Loc X', 'Loc Y'];
const N_POINTS = 8;
const N_DISTS = 10;
const MANUAL = 'Manual';
const TYPES = [...SECTION_FAMILIES, MANUAL];

const COMBO_DEFAULTS: ComboRow[] = [
  { name: 'ULS-1  1.35G', f: ['1.35', '0', '0', '0', '0'] },
  { name: 'ULS-2  1.2G+1.5Q', f: ['1.2', '1.5', '0', '0', '0'] },
  { name: 'ULS-3  1.2G+W+0.4Q', f: ['1.2', '0.4', '1', '0', '0'] },
  { name: 'ULS-4  G+E+0.3Q', f: ['1', '0.3', '0', '1', '0'] },
  { name: 'ULS-5  G+0.4Q+F (fire)', f: ['1', '0.4', '0', '0', '1'] },
  { name: 'SLS  G+Q', f: ['1', '1', '0', '0', '0'] },
];

const emptyPoint = (): PointRow => ({ member: '', kase: CASE_NAMES[0], dir: 'Grav', a: '', p: '' });
const emptyDist = (): DistRow => ({ member: '', kase: CASE_NAMES[0], dir: 'Grav', a: '', b: '', wa: '', wb: '' });

const defaultState = (): State => {
  const pfc = (): MemberRow => ({ type: 'PFC', sec: '230PFC', axis: 'x-x', E: '200', A: '9500', I: '450' });
  const pt = (member: string, kase: string, dir: Direction, a: string, p: string): PointRow => ({ member, kase, dir, a, p });
  const ds = (member: string, kase: string, dir: Direction, a: string, b: string, wa: string, wb: string): DistRow =>
    ({ member, kase, dir, a, b, wa, wb });
  return {
    span: '12', h1: '5', h2: '5', xa: '6', ya: '5',
    supL: 'Pinned', supR: 'Pinned', scale: '0',
    members: [pfc(), pfc(), pfc(), pfc()],
    points: [
      pt('2', 'Dead (G)', 'Grav', '3', '5'),
      pt('3', 'Live (Q)', 'Grav', '3', '10'),
      pt('1', 'Wind (W)', 'Glob X', '4', '8'),
      pt('2', 'Seismic (E)', 'Glob X', '0', '12'),
      pt('3', 'Fire (F)', 'Grav', '2', '3'),
      ...Array.from({ length: N_POINTS - 5 }, emptyPoint),
    ],
    dists: [
      ds('2', 'Dead (G)', 'Grav-plan', '0', '', '0.6', '0.6'),
      ds('3', 'Dead (G)', 'Grav-plan', '0', '', '0.6', '0.6'),
      ds('2', 'Live (Q)', 'Grav-plan', '0', '', '1', '1'),
      ds('3', 'Live (Q)', 'Grav-plan', '1', '5', '0.5', '1.5'),
      ds('1', 'Wind (W)', 'Loc Y', '0', '', '-1.2', '-1.5'),
      ds('2', 'Wind (W)', 'Loc Y', '0', '', '0.9', '0.6'),
      ds('3', 'Wind (W)', 'Loc Y', '0', '', '0.5', '0.5'),
      ds('4', 'Wind (W)', 'Loc Y', '0', '', '0.6', '0.6'),
      ds('2', 'Fire (F)', 'Grav-plan', '0', '', '0.25', '0.25'),
      ds('3', 'Fire (F)', 'Grav-plan', '0', '', '0.25', '0.25'),
    ],
    combos: COMBO_DEFAULTS.map((c) => ({ name: c.name, f: [...c.f] })),
    selected: 8,
  };
};

const sectionAxes = (type: string) => (type === MANUAL ? ['x-x'] : ['x-x', 'y-y']);

/** Keep the drop-down choices consistent after any change. */
function normalizeMember(m: MemberRow): MemberRow {
  if (m.type === MANUAL) return m;
  const family = m.type as SectionFamily;
  if (!SECTION_FAMILIES.includes(family)) return { ...m, type: MANUAL };
  const next = { ...m };
  if (!sectionNames(family).includes(next.sec)) next.sec = DEFAULT_SECTION[family];
  if (!sectionAxes(next.type).includes(next.axis)) next.axis = 'x-x';
  return next;
}

function loadState(storageKey: string): State {
  try {
    const raw = window.localStorage.getItem(storageKey);
    if (raw) {
      const saved = JSON.parse(raw) as Partial<State>;
      const base = defaultState();
      const merged: State = { ...base, ...saved };
      if (!Array.isArray(merged.members) || merged.members.length !== 4) merged.members = base.members;
      if (!Array.isArray(merged.points) || merged.points.length !== N_POINTS) merged.points = base.points;
      if (!Array.isArray(merged.dists) || merged.dists.length !== N_DISTS) merged.dists = base.dists;
      if (!Array.isArray(merged.combos) || merged.combos.length !== COMBO_DEFAULTS.length) merged.combos = base.combos;
      merged.members = merged.members.map(normalizeMember);
      if (!(merged.selected >= 0 && merged.selected < CASE_NAMES.length + COMBO_DEFAULTS.length)) {
        merged.selected = base.selected;
      }
      return merged;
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

function numericStrings(s: State): string[] {
  return [
    s.span, s.h1, s.h2, s.xa, s.ya, s.scale,
    ...s.members.flatMap((m) => (m.type === MANUAL ? [m.E, m.A, m.I] : [m.E])),
    ...s.points.flatMap((p) => [p.a, p.p]),
    ...s.dists.flatMap((d) => [d.a, d.b, d.wa, d.wb]),
    ...s.combos.flatMap((c) => c.f),
  ];
}

/** Area (mm2) and I (10^6 mm4) used for a member row, or an error text. */
function memberProps(m: MemberRow): { A: number; I: number; note?: string } {
  if (m.type === MANUAL) return { A: val(m.A), I: val(m.I) };
  const sec = findSection(m.type, m.sec);
  if (!sec) return { A: 0, I: 0, note: 'select' };
  return { A: sec.A, I: (m.axis === 'y-y' ? sec.Iy : sec.Ix) / 1e6 };
}

const caseIndex = (name: string) => CASE_NAMES.indexOf(name as (typeof CASE_NAMES)[number]);

function allCases(s: State): CaseDef[] {
  return [
    ...CASE_NAMES.map((name, i): CaseDef => ({
      name, kind: 'Case', factors: CASE_NAMES.map((_, j) => (i === j ? 1 : 0)),
    })),
    ...s.combos.map((c): CaseDef => ({ name: c.name, kind: 'Combo', factors: c.f.map(val) })),
  ];
}

function buildInput(s: State): PortalInput {
  return {
    span: val(s.span), h1: val(s.h1), h2: val(s.h2), xa: val(s.xa), ya: val(s.ya),
    fixL: s.supL === 'Fixed', fixR: s.supR === 'Fixed',
    members: s.members.map((m) => {
      const p = memberProps(m);
      return { E: val(m.E), A: p.A, I: p.I };
    }),
    points: s.points.map((p, i) => ({
      row: i + 1, member: Number(p.member) || 0, caseIdx: caseIndex(p.kase), dir: p.dir, a: val(p.a), p: val(p.p),
    })),
    dists: s.dists.map((d, i) => ({
      row: i + 1, member: Number(d.member) || 0, caseIdx: caseIndex(d.kase), dir: d.dir,
      a: val(d.a), b: d.b.trim() === '' ? null : val(d.b), wa: val(d.wa), wb: val(d.wb),
    })),
    cases: allCases(s),
    selected: s.selected,
    deflScale: val(s.scale),
  };
}

// ---------------------------------------------------------------------------
// The tool
// ---------------------------------------------------------------------------

export default function PortalFrameTool({ storageKey }: ToolProps) {
  const [state, setState] = useToolState(storageKey, loadState);
  const [copied, setCopied] = useState(false);

  const set = (patch: Partial<State>) => setState((s) => ({ ...s, ...patch }));
  const setMember = (i: number, patch: Partial<MemberRow>) =>
    setState((s) => ({
      ...s, members: s.members.map((m, k) => (k === i ? normalizeMember({ ...m, ...patch }) : m)),
    }));
  const setPoint = (i: number, patch: Partial<PointRow>) =>
    setState((s) => ({ ...s, points: s.points.map((p, k) => (k === i ? { ...p, ...patch } : p)) }));
  const setDist = (i: number, patch: Partial<DistRow>) =>
    setState((s) => ({ ...s, dists: s.dists.map((d, k) => (k === i ? { ...d, ...patch } : d)) }));
  const setCombo = (i: number, j: number, v: string) =>
    setState((s) => ({
      ...s, combos: s.combos.map((c, k) => (k === i ? { ...c, f: c.f.map((x, m) => (m === j ? v : x)) } : c)),
    }));

  const hasBad = useMemo(() => numericStrings(state).some(isBad), [state]);
  const input = useMemo(() => buildInput(state), [state]);
  const outcome = useMemo(
    () => (hasBad ? { error: 'Some cells are not numbers - fix the highlighted cells.' } : solvePortal(input)),
    [input, hasBad],
  );
  const result: PortalResult | null = isPortalError(outcome) ? null : outcome;
  useToolCheckInputs(state, result !== null);
  const cases = input.cases;
  const active = cases[Math.min(state.selected, cases.length - 1)];
  const res = result ? result.cases[result.chosen] : null;

  // member lengths from the geometry, for the load checks
  const lengths = useMemo(() => {
    const { span, h1, h2, xa, ya } = input;
    const nx = [0, 0, xa, span, span];
    const ny = [0, h1, ya, h2, 0];
    return [0, 1, 2, 3].map((m) => Math.hypot(nx[m + 1] - nx[m], ny[m + 1] - ny[m]));
  }, [input]);

  const reset = () => setState(defaultState());

  const copy = async () => {
    if (!result || !res) return;
    const lines = [
      `Portal frame - ${active.name}`,
      ...['Left', 'Right'].map((side, i) =>
        `${side} base reaction: Rx = ${f(res.reactions[i].rx)} kN, Ry = ${f(res.reactions[i].ry)} kN, M = ${f(res.reactions[i].m)} kNm`),
      ...res.extremes.map((e, m) =>
        `Member ${m + 1}: M+ ${f(e.mMax)} @ ${f(e.xMax)} m, M- ${f(e.mMin)} @ ${f(e.xMin)} m, |V| ${f(e.vMax)} kN, N ${f(e.nMin)} to ${f(e.nMax)} kN, v max ${f(e.defl)} mm`),
      `Max |M| = ${f(res.maxM)} kNm; equilibrium residual = ${res.residual.map((v) => f(v)).join(', ')}`,
    ];
    try {
      await navigator.clipboard.writeText(lines.join('\n'));
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      // Clipboard can be blocked.
    }
  };

  const num = (key: 'span' | 'h1' | 'h2' | 'xa' | 'ya' | 'scale', label: string, title?: string): Field => ({
    label, title,
    cell: <NumCell value={state[key]} onChange={(v) => set({ [key]: v } as Partial<State>)} />,
  });

  const caseNames = cases.map((c) => c.name);
  const errText = isPortalError(outcome) ? outcome.error : '';
  const selIndex = result ? result.chosen : state.selected;

  return (
    <>
      <div className="sx-toolbar">
        <label className="sx-field">
          Active case / combination
          <select
            className="sx-select"
            value={selIndex}
            onChange={(e) => set({ selected: Number(e.target.value) })}
          >
            {caseNames.map((n, i) => (
              <option key={n} value={i}>{n}</option>
            ))}
          </select>
        </label>
        <span className="sx-panel-actions" style={{ marginLeft: 'auto' }}>
          <button type="button" className="sx-btn" onClick={copy} disabled={!result} title="Copy the results as text">
            {copied ? <Check size={13} /> : <Copy size={13} />}
            {copied ? 'Copied' : 'Copy results'}
          </button>
          <button type="button" className="sx-btn" onClick={reset} title="Back to the example frame">
            <RotateCcw size={13} />
            Reset
          </button>
        </span>
      </div>
      <p className={`sx-note ${result ? '' : 'sx-error'}`} role="status" style={{ border: '1px solid var(--sx-grid)', borderTop: 0 }}>
        {result ? `${result.status}. Units: kN, m, kNm; E in GPa, A in mm², I in 10⁶ mm⁴.` : errText}
      </p>

      {/* ---------------- top: inputs left, frame chart right ---------------- */}
      <div className="pf-top" onKeyDown={gridKeyDown}>
        <div className="sx-stack">
          <section className="sx-panel">
            <h3 className="sx-panel-title">1  Geometry and supports</h3>
            <FieldGrid
              fields={[
                num('span', 'Span L (m)'),
                { label: 'Left base support', cell: <SelCell value={state.supL} options={['Pinned', 'Fixed']} onChange={(v) => set({ supL: v })} /> },
                num('h1', 'Left column height H1 (m)'),
                { label: 'Right base support', cell: <SelCell value={state.supR} options={['Pinned', 'Fixed']} onChange={(v) => set({ supR: v })} /> },
                num('h2', 'Right column height H2 (m)'),
                num('scale', 'Deflection scale (0 = auto)'),
                num('xa', 'Apex x from left (m)'),
                { label: 'Scale used in diagram', cell: <td className="bf-calc">{result ? f(result.deflScaleUsed) : '-'}</td> },
                num('ya', 'Apex elevation Ya (m)'),
                { label: 'Rafter pitch (°)', cell: <td className="bf-calc">{pitchText(input)}</td> },
              ]}
            />
          </section>

          <section className="sx-panel">
            <h3 className="sx-panel-title">2  Members and sections</h3>
            <div className="sx-scroll"><table className="sx-table bf-table pf-members">
              <thead>
                <tr>
                  <th>Member</th><th>Type</th><th>Section</th><th>Axis</th>
                  <th className="sx-num">E (GPa)</th><th className="sx-num">A (mm²)</th>
                  <th className="sx-num">I (10⁶ mm⁴)</th><th className="sx-num">EI (kNm²)</th>
                  <th className="sx-num">L (m)</th>
                </tr>
              </thead>
              <tbody>
                {state.members.map((m, i) => {
                  const manual = m.type === MANUAL;
                  const p = memberProps(m);
                  return (
                    <tr key={i}>
                      <Label>{MEMBER_NAMES[i]}</Label>
                      <SelCell value={m.type} options={TYPES} onChange={(v) => setMember(i, { type: v })} />
                      {manual ? (
                        <td className="bf-label">-</td>
                      ) : (
                        <SelCell value={m.sec} options={sectionNames(m.type as SectionFamily)} onChange={(v) => setMember(i, { sec: v })} className="pf-sec" />
                      )}
                      <SelCell value={m.axis} options={sectionAxes(m.type)} disabled={manual} onChange={(v) => setMember(i, { axis: v })} />
                      <NumCell value={m.E} row={i} col="mE" onChange={(v) => setMember(i, { E: v })} />
                      {manual ? (
                        <NumCell value={m.A} row={i} col="mA" onChange={(v) => setMember(i, { A: v })} />
                      ) : (
                        <td className="bf-calc">{p.note ?? f(p.A)}</td>
                      )}
                      {manual ? (
                        <NumCell value={m.I} row={i} col="mI" onChange={(v) => setMember(i, { I: v })} />
                      ) : (
                        <td className="bf-calc">{p.note ?? f(p.I)}</td>
                      )}
                      <td className="bf-calc">{f(val(m.E) * p.I)}</td>
                      <td className="bf-calc">{f(lengths[i])}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table></div>
            <p className="sx-note">
              Pick Type, Section and Axis from the drop-downs, or choose Manual and type A and I. x-x is the major axis
              (Ix); angles use principal axes. Verify against manufacturer tables before design use.
            </p>
          </section>
        </div>

        <div className="sx-stack">
          <section className="sx-panel">
            <h3 className="sx-panel-title">
              Frame, loads and reactions
              <span className="bf-chart-title">{active.name}</span>
            </h3>
            {result ? <FrameChart result={result} input={input} active={active} /> : <p className="sx-note sx-error">{errText}</p>}
            <div className="sx-legend">
              <span style={{ color: '#c02814' }}>● point loads</span>
              <span style={{ color: '#f06e00' }}>● distributed loads</span>
              <span style={{ color: '#008032' }}>● reactions</span>
              <span>loads shown factored for the active case</span>
            </div>
          </section>
        </div>
      </div>

      {/* ---------------- loads ---------------- */}
      <section className="sx-panel bf-full" onKeyDown={gridKeyDown}>
        <h3 className="sx-panel-title">3  Point loads on members</h3>
        <div className="sx-scroll"><table className="sx-table bf-table">
          <thead><tr><th className="sx-rownum">No.</th><th>Member</th><th>Load case</th><th>Direction</th><th>a (m)</th><th>P (kN)</th><th>Check</th></tr></thead>
          <tbody>
            {state.points.map((p, i) => {
              const check = pointCheck(p, lengths);
              return (
                <tr key={i}>
                  <td className="sx-rownum">{i + 1}</td>
                  <SelCell value={p.member} options={['', '1', '2', '3', '4']} onChange={(v) => setPoint(i, { member: v })} />
                  <SelCell value={p.kase} options={[...CASE_NAMES]} onChange={(v) => setPoint(i, { kase: v })} />
                  <SelCell value={p.dir} options={POINT_DIRS} onChange={(v) => setPoint(i, { dir: v as Direction })} />
                  <NumCell value={p.a} row={i} col="pa" onChange={(v) => setPoint(i, { a: v })} />
                  <NumCell value={p.p} row={i} col="pp" onChange={(v) => setPoint(i, { p: v })} />
                  <td className={check === 'OK' ? 'bf-ok' : check ? 'bf-fail' : 'bf-label'}>{check}</td>
                </tr>
              );
            })}
          </tbody>
        </table></div>
      </section>

      <section className="sx-panel bf-full" onKeyDown={gridKeyDown}>
        <h3 className="sx-panel-title">4  Distributed loads - non-uniform (trapezoidal: w_a at a, w_b at b)</h3>
        <div className="sx-scroll"><table className="sx-table bf-table">
          <thead>
            <tr>
              <th className="sx-rownum">No.</th><th>Member</th><th>Load case</th><th>Direction</th>
              <th>a (m)</th><th>b (m, blank = end)</th><th>w_a (kN/m)</th><th>w_b (kN/m)</th>
              <th className="sx-num">L (m)</th><th>Check</th>
            </tr>
          </thead>
          <tbody>
            {state.dists.map((d, i) => {
              const check = distCheck(d, lengths);
              const mem = Number(d.member);
              return (
                <tr key={i}>
                  <td className="sx-rownum">{i + 1}</td>
                  <SelCell value={d.member} options={['', '1', '2', '3', '4']} onChange={(v) => setDist(i, { member: v })} />
                  <SelCell value={d.kase} options={[...CASE_NAMES]} onChange={(v) => setDist(i, { kase: v })} />
                  <SelCell value={d.dir} options={[...DIRECTIONS]} onChange={(v) => setDist(i, { dir: v as Direction })} />
                  <NumCell value={d.a} row={i} col="da" onChange={(v) => setDist(i, { a: v })} />
                  <NumCell value={d.b} row={i} col="db" onChange={(v) => setDist(i, { b: v })} />
                  <NumCell value={d.wa} row={i} col="dwa" onChange={(v) => setDist(i, { wa: v })} />
                  <NumCell value={d.wb} row={i} col="dwb" onChange={(v) => setDist(i, { wb: v })} />
                  <td className="bf-calc">{mem >= 1 && mem <= 4 ? f(lengths[mem - 1]) : ''}</td>
                  <td className={check === 'OK' ? 'bf-ok' : check ? 'bf-fail' : 'bf-label'}>{check}</td>
                </tr>
              );
            })}
          </tbody>
        </table></div>
        <p className="sx-note">
          DIRECTION CODES (positive value = …) Grav: downward. Grav-plan: downward, per m of horizontal plan (distributed
          loads only). Glob X: to the right (+X). Loc X: along the member, node i to node j. Loc Y: outward normal (left
          of node i to j); wall pressure = negative. a, b: distance from the start (node i) of the member. Load rows with
          zero magnitude are ignored. Members: 1 = nodes 1-2 (left column), 2 = 2-3, 3 = 3-4, 4 = 4-5 (right column).
        </p>
      </section>

      <section className="sx-panel bf-full" onKeyDown={gridKeyDown}>
        <h3 className="sx-panel-title">5  Load cases and combination factors (click a row to analyse it)</h3>
        <div className="sx-scroll"><table className="sx-table bf-table">
          <thead>
            <tr>
              <th>Case / combination</th>
              {CASE_NAMES.map((n) => (<th key={n}>{n.replace(/ \(.\)/, '')}</th>))}
              <th>Kind</th>
            </tr>
          </thead>
          <tbody>
            {cases.map((c, i) => {
              const isCombo = c.kind === 'Combo';
              const ci = i - CASE_NAMES.length;
              return (
                <tr
                  key={c.name}
                  className={['bf-pick', i === selIndex ? 'bf-selected' : ''].join(' ')}
                  onClick={() => set({ selected: i })}
                >
                  <td className="bf-label" style={{ minWidth: 150 }}>{c.name}</td>
                  {c.factors.map((fv, j) =>
                    isCombo ? (
                      <NumCell key={j} value={state.combos[ci].f[j]} row={ci} col={`cf${j}`} onChange={(v) => setCombo(ci, j, v)} />
                    ) : (
                      <td key={j} className="bf-calc">{f(fv)}</td>
                    ),
                  )}
                  <td className="bf-label">{c.kind}</td>
                </tr>
              );
            })}
          </tbody>
        </table></div>
        <p className="sx-note">
          Single cases have unit factors; combination factors are examples - edit to suit and check them against
          AS/NZS 1170.0 and the project criteria.
        </p>
      </section>

      {result && res && (
        <>
          {/* ---------------- results ---------------- */}
          <div className="bf-two">
            <section className="sx-panel">
              <h3 className="sx-panel-title">6  Results - {active.name}</h3>
              <div className="sx-scroll"><table className="sx-table bf-table">
                <thead><tr><th>Support reactions (by support on frame)</th><th className="sx-num">Rx (kN)</th><th className="sx-num">Ry (kN)</th><th className="sx-num">M (kNm)</th></tr></thead>
                <tbody>
                  {res.reactions.map((r, i) => (
                    <tr key={i}>
                      <td className="bf-label">Node {i === 0 ? 1 : 5} ({i === 0 ? state.supL : state.supR})</td>
                      <td className="bf-calc">{f(r.rx)}</td><td className="bf-calc">{f(r.ry)}</td><td className="bf-calc">{f(r.m)}</td>
                    </tr>
                  ))}
                  <tr><td className="bf-label">Sum of reactions</td>{res.sums.map((v, i) => (<td key={i} className="bf-calc">{f(v)}</td>))}</tr>
                  <tr><td className="bf-label">Sum of applied loads</td>{res.applied.map((v, i) => (<td key={i} className="bf-calc">{f(v)}</td>))}</tr>
                  <tr><td className="bf-label">Residual (check = 0)</td>{res.residual.map((v, i) => (<td key={i} className="bf-calc">{Math.abs(v) < 1e-9 ? '0' : f(v)}</td>))}</tr>
                </tbody>
              </table></div>
              <div className="sx-scroll"><table className="sx-table bf-table">
                <thead><tr><th>Node</th><th className="sx-num">x (m)</th><th className="sx-num">y (m)</th><th className="sx-num">ux (mm)</th><th className="sx-num">uy (mm)</th><th className="sx-num">θ (mrad)</th></tr></thead>
                <tbody>
                  {res.disp.map((d, i) => (
                    <tr key={i}>
                      <td className="bf-label">{i + 1}</td>
                      <td className="bf-calc">{f(result.model.nx[i])}</td><td className="bf-calc">{f(result.model.ny[i])}</td>
                      <td className="bf-calc">{f(d.ux)}</td><td className="bf-calc">{f(d.uy)}</td><td className="bf-calc">{f(d.th)}</td>
                    </tr>
                  ))}
                </tbody>
              </table></div>
            </section>

            <section className="sx-panel">
              <h3 className="sx-panel-title">Member forces - {active.name}</h3>
              <div className="sx-scroll"><table className="sx-table bf-table">
                <thead>
                  <tr><th>Member end forces (kN, kNm)</th><th className="sx-num">N at i</th><th className="sx-num">V at i</th><th className="sx-num">M at i</th><th className="sx-num">N at j</th><th className="sx-num">V at j</th><th className="sx-num">M at j</th></tr>
                </thead>
                <tbody>
                  {res.endForces.map((e, m) => (
                    <tr key={m}>
                      <td className="bf-label">{MEMBER_NAMES[m]}</td>
                      {[e.Ni, e.Vi, e.Mi, e.Nj, e.Vj, e.Mj].map((v, k) => (<td key={k} className="bf-calc">{f(v)}</td>))}
                    </tr>
                  ))}
                </tbody>
              </table></div>
              <div className="sx-scroll"><table className="sx-table bf-table">
                <thead>
                  <tr><th>Member extremes (20 stations)</th><th className="sx-num">M max (+)</th><th className="sx-num">at x (m)</th><th className="sx-num">M min (-)</th><th className="sx-num">at x (m)</th><th className="sx-num">|V| max</th><th className="sx-num">N max</th><th className="sx-num">N min</th><th className="sx-num">v max (mm)</th></tr>
                </thead>
                <tbody>
                  {res.extremes.map((e, m) => (
                    <tr key={m}>
                      <td className="bf-label">{MEMBER_NAMES[m]}</td>
                      {[e.mMax, e.xMax, e.mMin, e.xMin, e.vMax, e.nMax, e.nMin, e.defl].map((v, k) => (<td key={k} className="bf-calc">{f(v)}</td>))}
                    </tr>
                  ))}
                </tbody>
              </table></div>
              <p className="sx-note">
                Conventions: reactions +X right, +Y up, +M anticlockwise; the residual row is the global equilibrium check
                (moments about node 1). Local x runs node i to j; N tension +; V positive when the force left of a section
                acts along +y local; M sagging +, plotted on the tension side. v = deflection normal to the member.
              </p>
            </section>
          </div>

          {/* ---------------- diagrams: one place, lower part ---------------- */}
          <section className="sx-panel bf-full">
            <h3 className="sx-panel-title">
              Internal force and deflection diagrams
              <span className="bf-chart-title">{active.name}</span>
            </h3>
            <div className="pf-diagrams">
              <FrameDiagram result={result} kind="M" />
              <FrameDiagram result={result} kind="V" />
              <FrameDiagram result={result} kind="N" />
              <FrameDiagram result={result} kind="D" />
            </div>
          </section>

          {/* ---------------- summary of all cases ---------------- */}
          <section className="sx-panel bf-full">
            <h3 className="sx-panel-title">7  Summary of all cases and combinations (click a row to draw it)</h3>
            <div className="sx-scroll"><table className="sx-table bf-table">
              <thead>
                <tr>
                  <th>Case</th>
                  <th className="sx-num">Rx left</th><th className="sx-num">Ry left</th><th className="sx-num">M left</th>
                  <th className="sx-num">Rx right</th><th className="sx-num">Ry right</th><th className="sx-num">M right</th>
                  <th className="sx-num">|M| max (kNm)</th>
                </tr>
              </thead>
              <tbody>
                {result.cases.map((c, i) => (
                  <tr key={cases[i].name} className={['bf-pick', i === result.chosen ? 'bf-selected' : ''].join(' ')} onClick={() => set({ selected: i })}>
                    <td className="bf-label">{cases[i].name}</td>
                    {[c.reactions[0].rx, c.reactions[0].ry, c.reactions[0].m, c.reactions[1].rx, c.reactions[1].ry, c.reactions[1].m, c.maxM].map((v, k) => (
                      <td key={k} className="bf-calc">{Math.abs(v) < 1e-9 ? '0' : f(v)}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table></div>
            <p className="sx-note">
              METHOD: first-order linear-elastic 2D beam-column elements (no shear deformation, no P-delta), rigid joints;
              loads are converted to consistent nodal loads (3-point Gauss), the 15-dof system is solved by Gaussian
              elimination, internal forces follow from equilibrium (20 stations per member) and deflections from integrating
              M/EI. Fire is a user-defined load case. Check against an independent analysis before use in design.
            </p>
          </section>
        </>
      )}
    </>
  );
}

function pitchText(input: PortalInput): string {
  const { span, h1, h2, xa, ya } = input;
  if (!(span > 0) || !(xa > 0) || !(xa < span)) return '-';
  const left = (Math.atan2(ya - h1, xa) * 180) / Math.PI;
  const right = (Math.atan2(ya - h2, span - xa) * 180) / Math.PI;
  return `${f(left)} / ${f(-right)}`;
}

function pointCheck(p: PointRow, lengths: number[]): string {
  if (val(p.p) === 0) return '';
  const m = Number(p.member);
  if (!(m >= 1 && m <= 4)) return 'Member?';
  const a = val(p.a);
  return a < 0 || a > lengths[m - 1] + 1e-6 ? 'Check a' : 'OK';
}

function distCheck(d: DistRow, lengths: number[]): string {
  if (val(d.wa) === 0 && val(d.wb) === 0) return '';
  const m = Number(d.member);
  if (!(m >= 1 && m <= 4)) return 'Member?';
  const L = lengths[m - 1];
  const a = val(d.a);
  const b = d.b.trim() === '' ? L : Math.min(val(d.b), L);
  return a < 0 || a >= L || b <= a ? 'Check a,b' : 'OK';
}
