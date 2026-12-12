// Seismic load distribution calculator, laid out like Seismic_Load_Distribution_AS-NZS1170_4_v5.xlsm:
// site and system inputs, levels, building outline, member type library, one flat list of lateral
// members (with a level number), then storey forces, drift, member shears and end loads per level.
//
// Yellow cells are inputs, everything else is calculated. The plan of the selected level sits top
// right; plans of all levels are together in one panel in the lower part of the page.

import { useMemo, useState } from 'react';
import { Check, Copy, Plus, RotateCcw, X } from 'lucide-react';

import { gridKeyDown } from '../../gridKeyDown';
import { ToolCheckToolbar, useToolCheckControls } from '../../ToolCheckToolbar';
import { useToolCheckInputs, useToolState, type ToolProps } from '../../useToolState';
import { FieldGrid, Label, NumCell, SelCell, f, isBad, type Field } from '../../sheetCells';
import { parseNumber } from '../../units';
import '../beam-fea/beam-fea.css';
import { PlanChart, PlanLegend } from './SeismicPlans';
import {
  FAMILIES, LIBRARY_ROWS, SITE_CLASSES, defaultLibrary, type Family, type LibraryRow,
} from './seismicLibrary';
import {
  MAX_LEVELS, MAX_MEMBERS, MAX_VERTICES, solveSeismic,
  type DirOverride, type SeismicInput, type SeismicResult,
} from './seismicSolver';
import './seismic-distribution.css';

// ---------------------------------------------------------------------------
// State
// ---------------------------------------------------------------------------

interface LevelRow { name: string; h: string; G: string; Q: string; psi: string; clad: string }
interface VertexRow { x: string; y: string }
interface MemberRow {
  id: string; type: string; level: string; active: string;
  x1: string; y1: string; x2: string; y2: string; k: string; g: string; gc: string;
}
interface Overrides { mu: string; sp: string; kt: string; t1: string }

interface State {
  project: string; Z: string; kp: string; siteClass: string; ea: string; comb: string; driftLimit: string;
  typeX: string; typeY: string; overX: Overrides; overY: Overrides;
  levels: LevelRow[]; outline: VertexRow[]; library: LibraryRow[]; members: MemberRow[];
  selected: number;
}

const WALL = 'RC wall - limited ductile';
const CBF = 'Steel CBF (concentrically braced)';
const COL = 'RC column (cantilever)';

const emptyLevel = (): LevelRow => ({ name: '', h: '', G: '', Q: '', psi: '', clad: '' });
const emptyVertex = (): VertexRow => ({ x: '', y: '' });
const noOver = (): Overrides => ({ mu: '', sp: '', kt: '', t1: '' });

/** [id, type, level, x1, y1, x2, y2, G, Gc] - the example building of the workbook. */
const EXAMPLE: [string, string, number, number, number, number | null, number | null, number | null, number | null][] = [
  ['W1', WALL, 1, 4, 1, 10, 0, 120, 150], ['W2', WALL, 1, 19, 0, 25, 0, 120, 150],
  ['W3', WALL, 1, 4, 24, 10, 24, 120, 150], ['W4', WALL, 1, 19, 11, 25, 12, 120, 150],
  ['B1', CBF, 1, 0, 3, 0, 9, 80, 100], ['B2', CBF, 1, 0, 15, 0, 21, 80, 100],
  ['B3', CBF, 1, 30, 3, 30, 9, 80, 100], ['B4', CBF, 1, 14, 15, 14, 21, 80, 100],
  ['C1', COL, 1, 14, 12, null, null, null, null], ['C2', COL, 1, 0, 12, null, null, null, null],
  ['W1', WALL, 2, 4, 0, 10, 0, 120, 150], ['W2', WALL, 2, 19, 0, 25, 0, 120, 150],
  ['W3', WALL, 2, 4, 24, 10, 24, 120, 150], ['W4', WALL, 2, 19, 12, 25, 12, 120, 150],
  ['B1', CBF, 2, 0, 3, 0, 9, 80, 100], ['B2', CBF, 2, 0, 15, 0, 21, 80, 100],
  ['B3', CBF, 2, 30, 3, 30, 9, 80, 100], ['B4', CBF, 2, 14, 15, 14, 21, 80, 100],
  ['W1', WALL, 3, 4, 0, 10, 0, 60, 75], ['W3', WALL, 3, 4, 24, 10, 24, 60, 75],
  ['W4', WALL, 3, 19, 12, 25, 12, 60, 75], ['B1', CBF, 3, 0, 3, 0, 9, 40, 50],
  ['B3', CBF, 3, 30, 3, 30, 9, 40, 50], ['B4', CBF, 3, 14, 15, 14, 21, 40, 50],
  ['B1', CBF, 4, 0, 3, 0, 9, 10, 15], ['B2', CBF, 4, 30, 3, 30, 9, 10, 15],
  ['B3', CBF, 4, 14, 15, 14, 21, 10, 15], ['B4', WALL, 4, 0, 0, 5, 0, 10, 15],
  ['B5', WALL, 4, 0, 25, 5, 25, 10, 15],
];

const s = (v: number | null) => (v === null ? '' : String(v));

const defaultState = (): State => ({
  project: 'Example L-shaped building', Z: '0.08', kp: '1', siteClass: 'Ce', ea: '0.1', comb: '0.3', driftLimit: '1.5',
  typeX: WALL, typeY: CBF, overX: noOver(), overY: noOver(),
  levels: [
    { name: 'Level 1', h: '3.5', G: '4', Q: '3', psi: '0.3', clad: '4' },
    { name: 'Level 2', h: '7', G: '4', Q: '3', psi: '0.3', clad: '4' },
    { name: 'Level 3', h: '10.5', G: '3', Q: '3', psi: '0.3', clad: '2' },
    { name: 'Roof', h: '14', G: '1', Q: '0.25', psi: '0', clad: '2' },
    ...Array.from({ length: MAX_LEVELS - 4 }, emptyLevel),
  ],
  outline: [
    [0, 0], [30, 0], [30, 12], [14, 12], [14, 24], [0, 24],
  ].map(([x, y]) => ({ x: String(x), y: String(y) })).concat(
    Array.from({ length: MAX_VERTICES - 6 }, emptyVertex),
  ),
  library: defaultLibrary(),
  members: EXAMPLE.map(([id, type, level, x1, y1, x2, y2, g, gc]): MemberRow => ({
    id, type, level: String(level), active: '1', x1: String(x1), y1: String(y1), x2: s(x2), y2: s(y2), k: '', g: s(g), gc: s(gc),
  })),
  selected: 1,
});

const blankMember = (): MemberRow => ({
  id: '', type: WALL, level: '1', active: '1', x1: '', y1: '', x2: '', y2: '', k: '', g: '', gc: '',
});

function loadState(storageKey: string): State {
  try {
    const raw = window.localStorage.getItem(storageKey);
    if (raw) {
      const saved = JSON.parse(raw) as Partial<State>;
      const base = defaultState();
      const m: State = { ...base, ...saved };
      if (!Array.isArray(m.levels) || m.levels.length !== MAX_LEVELS) m.levels = base.levels;
      if (!Array.isArray(m.outline) || m.outline.length !== MAX_VERTICES) m.outline = base.outline;
      if (!Array.isArray(m.library) || m.library.length !== LIBRARY_ROWS) m.library = base.library;
      if (!Array.isArray(m.members) || m.members.length > MAX_MEMBERS) m.members = base.members;
      if (!(m.selected >= 1 && m.selected <= MAX_LEVELS)) m.selected = 1;
      return m;
    }
  } catch {
    // Fall through to the defaults.
  }
  return defaultState();
}

// ---------------------------------------------------------------------------
// State -> solver input
// ---------------------------------------------------------------------------

const nv = (t: string) => parseNumber(t); // NaN when blank
const val = (t: string) => { const v = parseNumber(t); return Number.isFinite(v) ? v : 0; };
const over = (o: Overrides): DirOverride => ({ mu: nv(o.mu), sp: nv(o.sp), kt: nv(o.kt), t1: nv(o.t1) });

/** Leading outline rows that have both X and Y; the sheet needs consecutive rows with no gaps. */
function outlineOf(rows: VertexRow[]): [number, number][] {
  const out: [number, number][] = [];
  for (const r of rows) {
    const x = nv(r.x), y = nv(r.y);
    if (!Number.isFinite(x) || !Number.isFinite(y)) break;
    out.push([x, y]);
  }
  return out;
}

function numericStrings(st: State): string[] {
  return [
    st.Z, st.kp, st.ea, st.comb, st.driftLimit,
    ...Object.values(st.overX), ...Object.values(st.overY),
    ...st.levels.flatMap((l) => [l.h, l.G, l.Q, l.psi, l.clad]),
    ...st.outline.flatMap((p) => [p.x, p.y]),
    ...st.library.flatMap((r) => [r.k, r.n, r.kt, r.mu, r.sp]),
    ...st.members.flatMap((m) => [m.level, m.x1, m.y1, m.x2, m.y2, m.k, m.g, m.gc]),
  ];
}

function buildInput(st: State): SeismicInput {
  return {
    Z: val(st.Z), kp: val(st.kp), siteClass: st.siteClass, ea: val(st.ea), comb: val(st.comb), driftLimit: val(st.driftLimit),
    typeX: st.typeX, typeY: st.typeY, overX: over(st.overX), overY: over(st.overY),
    levels: st.levels.map((l) => ({ name: l.name, h: val(l.h), G: val(l.G), Q: val(l.Q), psi: val(l.psi), clad: val(l.clad) })),
    outline: outlineOf(st.outline),
    library: st.library.filter((r) => r.name.trim() !== '').map((r) => ({
      name: r.name, family: (FAMILIES.includes(r.family as Family) ? r.family : 'Wall') as Family,
      k: val(r.k), n: Number.isFinite(nv(r.n)) ? nv(r.n) : 1, kt: Number.isFinite(nv(r.kt)) ? nv(r.kt) : 0.05,
      mu: Number.isFinite(nv(r.mu)) ? nv(r.mu) : 1, sp: Number.isFinite(nv(r.sp)) ? nv(r.sp) : 1,
    })),
    members: st.members.map((m) => ({
      id: m.id.trim(), type: m.type, level: nv(m.level), active: m.active === '1',
      x1: nv(m.x1), y1: nv(m.y1), x2: nv(m.x2), y2: nv(m.y2), kOverride: nv(m.k), g: nv(m.g), gc: nv(m.gc),
    })),
  };
}

function TextCell({ value, onChange, width }: { value: string; onChange: (v: string) => void; width?: number }) {
  return (
    <td className="sx-edit">
      <input
        className="sx-cell sx-cell-text"
        style={width ? { minWidth: width } : undefined}
        value={value}
        spellCheck={false}
        onChange={(e) => onChange(e.target.value)}
        onFocus={(e) => e.target.select()}
      />
    </td>
  );
}

// ---------------------------------------------------------------------------
// The tool
// ---------------------------------------------------------------------------

export default function SeismicDistributionTool({ storageKey }: ToolProps) {
  const [state, setState] = useToolState(storageKey, loadState);
  const [copied, setCopied] = useState(false);

  const set = (patch: Partial<State>) => setState((st) => ({ ...st, ...patch }));
  const setLevel = (i: number, patch: Partial<LevelRow>) =>
    setState((st) => ({ ...st, levels: st.levels.map((l, k) => (k === i ? { ...l, ...patch } : l)) }));
  const setVertex = (i: number, patch: Partial<VertexRow>) =>
    setState((st) => ({ ...st, outline: st.outline.map((p, k) => (k === i ? { ...p, ...patch } : p)) }));
  const setLib = (i: number, patch: Partial<LibraryRow>) =>
    setState((st) => ({ ...st, library: st.library.map((r, k) => (k === i ? { ...r, ...patch } : r)) }));
  const setMember = (i: number, patch: Partial<MemberRow>) =>
    setState((st) => ({ ...st, members: st.members.map((m, k) => (k === i ? { ...m, ...patch } : m)) }));
  const addMember = () =>
    setState((st) => (st.members.length >= MAX_MEMBERS ? st : {
      ...st,
      members: [...st.members, { ...blankMember(), level: String(st.selected), type: st.library.find((r) => r.name)?.name ?? '' }],
    }));
  const removeMember = (i: number) =>
    setState((st) => ({ ...st, members: st.members.filter((_, k) => k !== i) }));
  const setOver = (dir: 'overX' | 'overY', key: keyof Overrides, v: string) =>
    setState((st) => ({ ...st, [dir]: { ...st[dir], [key]: v } }));

  const hasBad = useMemo(() => numericStrings(state).some(isBad), [state]);
  const input = useMemo(() => buildInput(state), [state]);
  const result: SeismicResult | null = useMemo(() => (hasBad ? null : solveSeismic(input)), [input, hasBad]);
  const check = useToolCheckControls();
  const checkTitle = check ? check.targetReference || check.projectName : state.project;
  useToolCheckInputs(state, result !== null);

  const typeNames = useMemo(() => state.library.map((r) => r.name).filter((n) => n.trim() !== ''), [state.library]);
  const activeLevels = result ? result.levels.filter((l) => l.active) : [];
  const sel = Math.min(Math.max(state.selected, 1), MAX_LEVELS);
  const lv = result ? result.levels[sel - 1] : null;
  const selMembers = result ? result.members.filter((m) => m.active && m.level === sel) : [];
  const xList = selMembers.filter((m) => m.point || Math.abs(m.cos) >= Math.abs(m.sin));
  const yList = selMembers.filter((m) => m.point || Math.abs(m.sin) > Math.abs(m.cos));
  const lines = selMembers.filter((m) => !m.point);

  const reset = () => setState(defaultState());

  const copy = async () => {
    if (!result) return;
    const text = [
      `Seismic load distribution${checkTitle ? ` - ${checkTitle}` : ''}`,
      `Wt = ${f(result.Wt)} kN, T1 = ${f(result.X.T1)} / ${f(result.Y.T1)} s, V = ${f(result.X.V)} / ${f(result.Y.V)} kN (X / Y)`,
      ...activeLevels.map((l) =>
        `${l.name}: Fx ${f(l.Fx)} kN, Fy ${f(l.Fy)} kN, Vx ${f(l.Vx)} kN, Vy ${f(l.Vy)} kN, CR (${f(l.xR)}, ${f(l.yR)}) m, ULS drift ${f(Math.max(l.uX, l.uY) * 100)} % ${l.check}`),
      `Level ${lv?.name ?? sel} member design shears:`,
      ...selMembers.map((m) => `${m.id} (${m.type}): ${f(m.design1)} kN${m.point ? ` / ${f(m.design2)} kN orthogonal` : ''}`),
    ].join('\n');
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      // Clipboard can be blocked.
    }
  };

  const text = (key: 'project', label: string): Field => ({
    label, cell: <TextCell value={state[key]} onChange={(v) => set({ [key]: v })} />,
  });
  const num = (key: 'Z' | 'kp' | 'ea' | 'comb' | 'driftLimit', label: string, title?: string): Field => ({
    label, title, cell: <NumCell value={state[key]} onChange={(v) => set({ [key]: v })} />,
  });
  const ov = (dir: 'overX' | 'overY', key: keyof Overrides, label: string): Field => ({
    label, cell: <NumCell value={state[dir][key]} onChange={(v) => setOver(dir, key, v)} placeholder="library" />,
  });

  const present = new Set<string>(selMembers.map((m) => m.family));
  const warnText = result ? (result.warnings.length ? result.warnings.join(' ') : 'OK - no input warnings') : '';
  const levelOptions = (result ? activeLevels : []).map((l) => l.index);

  return (
    <>
      <ToolCheckToolbar actions={<>
        <button type="button" className="sx-btn" onClick={copy} disabled={!result} title="Copy the results as text">
          {copied ? <Check size={13} /> : <Copy size={13} />}
          {copied ? 'Copied' : 'Copy results'}
        </button>
        <button type="button" className="sx-btn" onClick={reset} title="Back to the example building">
          <RotateCcw size={13} />
          Reset
        </button>
      </>}>
        <label className="sx-field">
          Level shown in plan and lists
          <select className="sx-select" value={sel} onChange={(e) => set({ selected: Number(e.target.value) })}>
            {(levelOptions.length ? levelOptions : [1]).map((i) => (
              <option key={i} value={i}>{i} - {state.levels[i - 1]?.name || `Level ${i}`}</option>
            ))}
          </select>
        </label>
      </ToolCheckToolbar>
      <p
        className={`sx-note ${result && !result.warnings.length ? '' : 'sx-error'}`}
        role="status"
        style={{ border: '1px solid var(--sx-grid)', borderTop: 0 }}
      >
        {result
          ? `Input check: ${warnText}. Units: kN, m, mm; K in kN/mm; G, Q in kPa; cladding in kN/m.`
          : 'Some cells are not numbers - fix the highlighted cells.'}
      </p>

      {/* ---------------- top: inputs left, plan right ---------------- */}
      <div className="sd-top" onKeyDown={gridKeyDown}>
        <div className="sx-stack">
          <section className="sx-panel">
            <h3 className="sx-panel-title">1  General and site</h3>
            <FieldGrid
              fields={[
                ...(!check ? [text('project', 'Project / description')] : []),
                num('Z', 'Hazard factor Z', 'AS 1170.4 Table 3.2 - enter the value for your site'),
                num('kp', 'Probability factor kp', 'Table 3.1 (1/500 yr = 1.0)'),
                { label: 'Site sub-soil class', cell: <SelCell value={state.siteClass} options={[...SITE_CLASSES]} onChange={(v) => set({ siteClass: v })} /> },
                num('ea', 'Accidental eccentricity ratio', '+/-0.1b about the centre of mass; b = plan dimension perpendicular to the force'),
                num('comb', 'Orthogonal combination factor', '100% + 30% rule; 0 = each direction alone'),
                num('driftLimit', 'Interstorey drift limit (% of storey height)', 'AS 1170.4 cl 5.4 limit - verify against the Standard'),
              ]}
            />
          </section>

          <section className="sx-panel">
            <h3 className="sx-panel-title">2  Structural system per direction (sets mu, Sp, kt)</h3>
            <FieldGrid
              fields={[
                { label: 'X-direction system type', cell: <SelCell value={state.typeX} options={typeNames.includes(state.typeX) ? typeNames : [state.typeX, ...typeNames]} onChange={(v) => set({ typeX: v })} /> },
                { label: 'Y-direction system type', cell: <SelCell value={state.typeY} options={typeNames.includes(state.typeY) ? typeNames : [state.typeY, ...typeNames]} onChange={(v) => set({ typeY: v })} /> },
                ov('overX', 'mu', 'X override: ductility mu'), ov('overY', 'mu', 'Y override: ductility mu'),
                ov('overX', 'sp', 'X override: performance factor Sp'), ov('overY', 'sp', 'Y override: performance factor Sp'),
                ov('overX', 'kt', 'X override: period coefficient kt'), ov('overY', 'kt', 'Y override: period coefficient kt'),
                ov('overX', 't1', 'X override: period T1 (s)'), ov('overY', 't1', 'Y override: period T1 (s)'),
              ]}
            />
            <p className="sx-note">
              Leave overrides blank to use the library. Mixed systems: use the lowest ductility.
            </p>
          </section>
        </div>

        <div className="sx-stack">
          <section className="sx-panel">
            <h3 className="sx-panel-title">
              Plan - lateral members in the storey below this level
              <span className="bf-chart-title">{lv ? `${sel} - ${lv.name || `Level ${sel}`}` : ''}</span>
            </h3>
            {result && lv?.active
              ? <PlanChart result={result} level={sel} outline={input.outline} />
              : <p className="sx-note sx-error">{result ? 'This level has no height - choose another level.' : 'Fix the highlighted cells.'}</p>}
            <PlanLegend present={present} />
            {result && lv?.active && (
              <div className="sx-scroll"><table className="sx-table bf-table">
                <tbody>
                  <tr><Label>Storey shear Vx / Vy (kN)</Label><td className="bf-calc">{f(lv.Vx)} / {f(lv.Vy)}</td><Label>Active members</Label><td className="bf-calc">{lv.count}</td></tr>
                  <tr><Label>Centre of mass (m)</Label><td className="bf-calc">{f(result.Cx)}, {f(result.Cy)}</td><Label>Centre of rigidity (m)</Label><td className="bf-calc">{lv.stable ? `${f(lv.xR)}, ${f(lv.yR)}` : '-'}</td></tr>
                  <tr><Label>Accidental ecc. X / Y (m)</Label><td className="bf-calc">{f(result.eaX)} / {f(result.eaY)}</td><Label>Torsional stiffness (kN·m²/mm)</Label><td className="bf-calc">{f(lv.Kt)}</td></tr>
                </tbody>
              </table></div>
            )}
          </section>
        </div>
      </div>

      {/* ---------------- levels, outline ---------------- */}
      <div className="bf-two" onKeyDown={gridKeyDown}>
        <section className="sx-panel">
          <h3 className="sx-panel-title">3  Levels (bottom to top, up to 12; leave the height blank for unused levels)</h3>
          <div className="sx-scroll"><table className="sx-table bf-table">
            <thead>
              <tr>
                <th className="sx-rownum">No.</th><th>Level name</th><th>h above base (m)</th><th>Dead G (kPa)</th>
                <th>Live Q (kPa)</th><th>psi_E</th><th>Cladding (kN/m)</th><th className="sx-num">W_i (kN)</th>
              </tr>
            </thead>
            <tbody>
              {state.levels.map((l, i) => (
                <tr key={i}>
                  <td className="sx-rownum">{i + 1}</td>
                  <TextCell value={l.name} onChange={(v) => setLevel(i, { name: v })} />
                  <NumCell value={l.h} row={i} col="lh" onChange={(v) => setLevel(i, { h: v })} />
                  <NumCell value={l.G} row={i} col="lg" onChange={(v) => setLevel(i, { G: v })} />
                  <NumCell value={l.Q} row={i} col="lq" onChange={(v) => setLevel(i, { Q: v })} />
                  <NumCell value={l.psi} row={i} col="lp" onChange={(v) => setLevel(i, { psi: v })} />
                  <NumCell value={l.clad} row={i} col="lc" onChange={(v) => setLevel(i, { clad: v })} />
                  <td className="bf-calc">{result && result.levels[i].active ? f(result.levels[i].W) : ''}</td>
                </tr>
              ))}
            </tbody>
          </table></div>
          <p className="sx-note">
            W_i = plan area × (G + psi_E × Q) + perimeter × cladding load. Level i carries the shear of the storey BELOW
            it; in the member list, Level = i for the members in that storey. The same outline applies at every level.
          </p>
        </section>

        <section className="sx-panel">
          <h3 className="sx-panel-title">4  Building outline - vertices in order (3 to 20; closed automatically)</h3>
          <div className="sx-scroll"><table className="sx-table bf-table">
            <thead><tr><th className="sx-rownum">Vertex</th><th>X (m)</th><th>Y (m)</th></tr></thead>
            <tbody>
              {state.outline.map((p, i) => (
                <tr key={i}>
                  <td className="sx-rownum">V{String(i + 1).padStart(2, '0')}</td>
                  <NumCell value={p.x} row={i} col="vx" onChange={(v) => setVertex(i, { x: v })} />
                  <NumCell value={p.y} row={i} col="vy" onChange={(v) => setVertex(i, { y: v })} />
                </tr>
              ))}
            </tbody>
          </table></div>
          <p className="sx-note">
            Enter consecutive rows with no gaps; each vertex joins the next and the last populated vertex closes to
            the first. Concave outlines are allowed. Use one X-Y system (metres) for the outline and all members.
            {result && ` Plan area ${f(result.area)} m², perimeter ${f(result.perimeter)} m.`}
          </p>
        </section>
      </div>

      {/* ---------------- library ---------------- */}
      <section className="sx-panel bf-full" onKeyDown={gridKeyDown}>
        <h3 className="sx-panel-title">5  Lateral member type library (preset types plus free rows for your own)</h3>
        <div className="sx-scroll"><table className="sx-table bf-table">
          <thead>
            <tr>
              <th className="sx-rownum">No.</th><th>Type name</th><th>Plot family</th><th>k (kN/mm per m^n)</th>
              <th>n</th><th>kt</th><th>mu</th><th>Sp</th>
            </tr>
          </thead>
          <tbody>
            {state.library.map((r, i) => (
              <tr key={i}>
                <td className="sx-rownum">{i + 1}</td>
                <TextCell value={r.name} width={220} onChange={(v) => setLib(i, { name: v })} />
                <SelCell value={r.family} options={[...FAMILIES]} onChange={(v) => setLib(i, { family: v })} />
                <NumCell value={r.k} row={i} col="lk" onChange={(v) => setLib(i, { k: v })} />
                <NumCell value={r.n} row={i} col="ln" onChange={(v) => setLib(i, { n: v })} />
                <NumCell value={r.kt} row={i} col="lkt" onChange={(v) => setLib(i, { kt: v })} />
                <NumCell value={r.mu} row={i} col="lmu" onChange={(v) => setLib(i, { mu: v })} />
                <NumCell value={r.sp} row={i} col="lsp" onChange={(v) => setLib(i, { sp: v })} />
              </tr>
            ))}
          </tbody>
        </table></div>
        <p className="sx-note">
          Wall / Frame / Brace plot as a line from start to end point; Column plots as a point. K = k × L^n (Column:
          L = 1). k and n are indicative relative values - replace them or use the K override per member. Check kt, mu
          and Sp against AS 1170.4 cl 6.2 / Table 6.5; new types appear in the member type list and on the plans by family.
        </p>
      </section>

      {/* ---------------- members ---------------- */}
      <section className="sx-panel bf-full" onKeyDown={gridKeyDown}>
        <h3 className="sx-panel-title">
          6  Lateral force resisting members - one list for all levels ({state.members.length} of {MAX_MEMBERS})
          <span className="sx-panel-actions" style={{ marginLeft: 'auto' }}>
            <button type="button" className="sx-btn" onClick={addMember} disabled={state.members.length >= MAX_MEMBERS}>
              <Plus size={13} /> Add member
            </button>
          </span>
        </h3>
        <div className="sx-scroll"><table className="sx-table bf-table sd-members">
          <thead>
            <tr>
              <th className="sx-rownum">No.</th><th>Member ID</th><th>Type (library)</th><th>Level no.</th><th>Active</th>
              <th>Start X (m)</th><th>Start Y (m)</th><th>End X (m)</th><th>End Y (m)</th><th>K override (kN/mm)</th>
              <th>Dead G on member (kN)</th><th>G+psiE.Q on member (kN)</th>
              <th>Family</th><th className="sx-num">L (m)</th><th>Status</th><th />
            </tr>
          </thead>
          <tbody>
            {state.members.map((m, i) => {
              const r = result?.members[i];
              const point = r?.family === 'Column';
              return (
                <tr key={i} className={r && !r.active ? 'bf-inactive' : undefined}>
                  <td className="sx-rownum">{i + 1}</td>
                  <TextCell value={m.id} width={48} onChange={(v) => setMember(i, { id: v })} />
                  <SelCell
                    className="sd-type" value={m.type}
                    options={typeNames.includes(m.type) ? typeNames : [m.type, ...typeNames]}
                    onChange={(v) => setMember(i, { type: v })}
                  />
                  <NumCell value={m.level} row={i} col="ml" onChange={(v) => setMember(i, { level: v })} />
                  <SelCell value={m.active} options={['1', '0']} onChange={(v) => setMember(i, { active: v })} />
                  <NumCell value={m.x1} row={i} col="mx1" onChange={(v) => setMember(i, { x1: v })} />
                  <NumCell value={m.y1} row={i} col="my1" onChange={(v) => setMember(i, { y1: v })} />
                  <NumCell value={m.x2} row={i} col="mx2" disabled={point} onChange={(v) => setMember(i, { x2: v })} />
                  <NumCell value={m.y2} row={i} col="my2" disabled={point} onChange={(v) => setMember(i, { y2: v })} />
                  <NumCell value={m.k} row={i} col="mk" onChange={(v) => setMember(i, { k: v })} />
                  <NumCell value={m.g} row={i} col="mg" onChange={(v) => setMember(i, { g: v })} />
                  <NumCell value={m.gc} row={i} col="mgc" onChange={(v) => setMember(i, { gc: v })} />
                  <td className="bf-label">{r?.family ?? ''}</td>
                  <td className="bf-calc">{r && r.active ? (r.point ? 'point' : f(r.L)) : ''}</td>
                  <td className={r?.status === 'OK' ? 'bf-ok' : r?.status === 'Inactive' ? 'bf-label' : 'bf-fail'}>{r?.status ?? ''}</td>
                  <td>
                    <button type="button" className="sx-btn sd-del" onClick={() => removeMember(i)} title="Delete this member" aria-label={`Delete member ${i + 1}`}>
                      <X size={12} />
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table></div>
        <p className="sx-note">
          Walls / frames / braces: Start and End points. Columns: Start point only. Level = level number from section 3
          (the storey BELOW that level). Active = 1 includes the member. Gravity (G, G+psiE.Q) is optional: it is used
          only for the uplift / downward end loads and is summed down members with the same ID. X- or Y-direction is
          taken from the geometry; Status must read OK. Capacity: {MAX_MEMBERS} members, {MAX_LEVELS} levels.
        </p>
      </section>

      {result && lv && (
        <>
          {/* ---------------- results ---------------- */}
          <div className="bf-two">
            <section className="sx-panel">
              <h3 className="sx-panel-title">7  Results - building</h3>
              <div className="sx-scroll"><table className="sx-table bf-table">
                <tbody>
                  {([
                    ['Plan area (m²)', result.area], ['Plan perimeter (m)', result.perimeter],
                    ['Building height hn (m)', result.hn], ['Seismic weight Wt (kN)', result.Wt],
                    ['Seismic mass Wt/g (t)', result.Wt / 9.81], ['Centre of mass xM (m)', result.Cx],
                    ['Centre of mass yM (m)', result.Cy], ['b for X-force (y-extent, m)', result.bX],
                    ['b for Y-force (x-extent, m)', result.bY], ['Accidental ecc. 0.1b, X-force (m)', result.eaX],
                    ['Accidental ecc. 0.1b, Y-force (m)', result.eaY],
                  ] as [string, number][]).map(([label, v]) => (
                    <tr key={label}><Label>{label}</Label><td className="bf-calc">{f(v)}</td></tr>
                  ))}
                </tbody>
              </table></div>
            </section>

            <section className="sx-panel">
              <h3 className="sx-panel-title">Results - seismic action (equivalent static)</h3>
              <div className="sx-scroll"><table className="sx-table bf-table">
                <thead><tr><th>Item</th><th className="sx-num">X-dir</th><th className="sx-num">Y-dir</th></tr></thead>
                <tbody>
                  <tr><Label>System type</Label><td className="bf-note">{result.X.typeName}</td><td className="bf-note">{result.Y.typeName}</td></tr>
                  {([
                    ['Period T1 (s)', 'T1'], ['Ch(T1)', 'Ch'], ['kp.Z', 'kpZ'], ['Ductility mu', 'mu'],
                    ['Performance factor Sp', 'sp'], ['Cd(T1)', 'Cd'], ['Base shear V (kN)', 'V'],
                    ['Vertical distribution k', 'k'],
                  ] as [string, 'T1' | 'Ch' | 'kpZ' | 'mu' | 'sp' | 'Cd' | 'V' | 'k'][]).map(([label, key]) => (
                    <tr key={label}><Label>{label}</Label><td className="bf-calc">{f(result.X[key])}</td><td className="bf-calc">{f(result.Y[key])}</td></tr>
                  ))}
                </tbody>
              </table></div>
            </section>
          </div>

          <section className="sx-panel bf-full">
            <h3 className="sx-panel-title">8  Storey forces, centres of rigidity and member count (click a row to show its plan)</h3>
            <div className="sx-scroll"><table className="sx-table bf-table">
              <thead>
                <tr>
                  <th className="sx-rownum">No.</th><th>Level</th><th className="sx-num">h (m)</th><th className="sx-num">W_i (kN)</th>
                  <th className="sx-num">Fx_i (kN)</th><th className="sx-num">Vx below (kN)</th>
                  <th className="sx-num">Fy_i (kN)</th><th className="sx-num">Vy below (kN)</th>
                  <th className="sx-num">xR (m)</th><th className="sx-num">yR (m)</th><th className="sx-num">Members</th>
                </tr>
              </thead>
              <tbody>
                {activeLevels.map((l) => (
                  <tr key={l.index} className={['bf-pick', l.index === sel ? 'bf-selected' : ''].join(' ')} onClick={() => set({ selected: l.index })}>
                    <td className="sx-rownum">{l.index}</td>
                    <td className="bf-label">{l.name}</td>
                    {[l.h, l.W, l.Fx, l.Vx, l.Fy, l.Vy, l.xR, l.yR, l.count].map((v, k) => (<td key={k} className="bf-calc">{f(v)}</td>))}
                  </tr>
                ))}
                <tr>
                  <td /><td className="bf-label">Total</td><td /><td className="bf-calc">{f(result.Wt)}</td>
                  <td className="bf-calc">{f(activeLevels.reduce((a, l) => a + l.Fx, 0))}</td><td />
                  <td className="bf-calc">{f(activeLevels.reduce((a, l) => a + l.Fy, 0))}</td><td /><td /><td /><td />
                </tr>
              </tbody>
            </table></div>
          </section>

          <section className="sx-panel bf-full">
            <h3 className="sx-panel-title">9  Diaphragm drift estimate (worst outline vertex, incl. rotation, accidental torsion and 100%+30%)</h3>
            <div className="sx-scroll"><table className="sx-table bf-table">
              <thead>
                <tr>
                  <th className="sx-rownum">No.</th><th>Level</th><th className="sx-num">H (m)</th>
                  <th className="sx-num">Elastic drift X (mm)</th><th className="sx-num">Elastic drift Y (mm)</th>
                  <th className="sx-num">Rotation (mrad)</th><th className="sx-num">ULS ratio X (%)</th>
                  <th className="sx-num">ULS ratio Y (%)</th><th className="sx-num">Limit (%)</th><th>Check</th><th>Worst vertex X / Y</th>
                </tr>
              </thead>
              <tbody>
                {activeLevels.map((l) => (
                  <tr key={l.index}>
                    <td className="sx-rownum">{l.index}</td>
                    <td className="bf-label">{l.name}</td>
                    {[l.H, l.dX, l.dY, l.rot, l.uX * 100, l.uY * 100, result.limit * 100].map((v, k) => (<td key={k} className="bf-calc">{f(v)}</td>))}
                    <td className={l.check === 'OK' ? 'bf-ok' : 'bf-fail'}>{l.check}</td>
                    <td className="bf-label">{l.vertX ? `V${String(l.vertX).padStart(2, '0')}` : '-'} / {l.vertY ? `V${String(l.vertY).padStart(2, '0')}` : '-'}</td>
                  </tr>
                ))}
              </tbody>
            </table></div>
            <p className="sx-note">
              Drift is only meaningful if the member stiffnesses K are real (cracked / effective) lateral stiffnesses; the
              library k and n are relative placeholders. ULS = elastic × mu/Sp; the limit is to be verified against the
              Standard. Not included: P-delta, diaphragm flexibility, vertical actions, minimum-force provisions, parts and components.
            </p>
          </section>

          {/* ---------------- member lists for the selected level ---------------- */}
          <section className="sx-panel bf-full">
            <h3 className="sx-panel-title">
              10  X-direction members (axis closer to X; columns: X component)
              <span className="bf-chart-title">{sel} - {lv.name}</span>
            </h3>
            <MemberTable list={xList} dir="X" storeyShear={lv.Vx} />
          </section>
          <section className="sx-panel bf-full">
            <h3 className="sx-panel-title">
              Y-direction members (axis closer to Y; columns: Y component)
              <span className="bf-chart-title">{sel} - {lv.name}</span>
            </h3>
            <MemberTable list={yList} dir="Y" storeyShear={lv.Vy} />
          </section>
          <section className="sx-panel bf-full">
            <h3 className="sx-panel-title">
              11  End loads - walls / frames / braces (the couple reverses with the load)
              <span className="bf-chart-title">{sel} - {lv.name}</span>
            </h3>
            <div className="sx-scroll"><table className="sx-table bf-table">
              <thead>
                <tr>
                  <th>ID</th><th>Type</th><th className="sx-num">L (m)</th><th className="sx-num">Overturning M at storey base (kN·m)</th>
                  <th className="sx-num">Couple T = M/L (kN)</th><th className="sx-num">Dead load G, cumulative (kN)</th>
                  <th className="sx-num">Gravity G+psiE.Q, cumulative (kN)</th><th className="sx-num">Each end: DOWN (kN)</th>
                  <th className="sx-num">Each end: UPLIFT (kN)</th>
                </tr>
              </thead>
              <tbody>
                {lines.map((m) => (
                  <tr key={m.row}>
                    <td className="bf-label">{m.id}</td><td className="bf-label">{m.type}</td>
                    {[m.L, m.M, m.T, m.G, m.Gc, m.down, m.up].map((v, k) => (<td key={k} className="bf-calc">{f(v)}</td>))}
                  </tr>
                ))}
              </tbody>
            </table></div>
            <p className="sx-note">
              M = sum of (design shear × storey height) for this storey and those above, members with the same ID.
              DOWN = (G+psiE.Q)/2 + M/L. UPLIFT = M/L - 0.9 G/2 (0 = no net uplift). Frames: bay width used as the lever
              arm (approximate); columns have no end couple.
            </p>
          </section>

          {/* ---------------- plans of all levels ---------------- */}
          <section className="sx-panel bf-full">
            <h3 className="sx-panel-title">Plans of all levels (click a plan to select its level)</h3>
            <div className="sd-plans">
              {activeLevels.map((l) => (
                <div key={l.index} className={l.index === sel ? 'sd-plan-selected' : undefined} onClick={() => set({ selected: l.index })}>
                  <p className="sd-plan-title">{l.index} - {l.name} (Vx {f(l.Vx)} kN, Vy {f(l.Vy)} kN)</p>
                  <PlanChart result={result} level={l.index} outline={input.outline} compact />
                </div>
              ))}
            </div>
            <PlanLegend present={new Set<string>(result.members.filter((m) => m.active).map((m) => m.family))} />
          </section>

          <section className="sx-panel bf-full">
            <h3 className="sx-panel-title">Method and limitations</h3>
            <p className="sx-note">
              V = kp.Z.Ch(T1).Sp/mu × Wt (cl 6.2); T1 = 1.25 kt hn^0.75; F_i = V W_i h_i^k / Σ(W_j h_j^k), k = 1 (T1 ≤ 0.5 s)
              to 2 (T1 ≥ 2.5 s). Rigid diaphragm at each level; mass uniform over plan. Each storey is solved separately with
              its own members: 3-DOF diaphragm stiffness (X, Y, rotation) about the centre of mass, loaded by that storey's
              shear with ±0.1b accidental eccentricity and the 100%+30% combination. Member stiffness acts along its axis
              (start to end): wall / frame / brace K = k × L^n; column (point) K = k in X and Y. Design shear = envelope of
              the ±0.1b cases plus the orthogonal combination; walls / frames / braces: shear along the member axis;
              columns: X component (X list) and Y component (Y list). Share = axis-projected design shear / storey shear.
              The Ch(T) coefficients follow AS 1170.4-2007 Table 6.4 as published in software documentation and are not
              checked against the Standard; AS 1170.4:2024 is current. mu, Sp and kt are indicative (Table 6.5).
              AS/NZS 1170.4 covers earthquake actions in Australia - New Zealand buildings are normally designed to
              NZS 1170.5 (different spectra, near-fault factor, ductility treatment). Check against an independent
              analysis before use in design.
            </p>
          </section>
        </>
      )}
    </>
  );
}

function MemberTable({
  list, dir, storeyShear,
}: { list: SeismicResult['members']; dir: 'X' | 'Y'; storeyShear: number }) {
  return (
    <div className="sx-scroll"><table className="sx-table bf-table">
      <thead>
        <tr>
          <th>ID</th><th>Type</th><th className="sx-num">Start x (m)</th><th className="sx-num">Start y (m)</th>
          <th className="sx-num">End x (m)</th><th className="sx-num">End y (m)</th><th className="sx-num">L (m)</th>
          <th className="sx-num">K (kN/mm)</th><th className="sx-num">Design shear (kN)</th>
          <th className="sx-num">Share of V{dir.toLowerCase()}</th><th className="sx-num">Effect of accidental torsion</th>
        </tr>
      </thead>
      <tbody>
        {list.map((m) => {
          const design = dir === 'Y' && m.point ? m.design2 : m.design1;
          const noAcc = dir === 'Y' && m.point ? m.noAcc2 : m.noAcc1;
          const proj = m.point ? 1 : Math.abs(dir === 'X' ? m.cos : m.sin);
          const share = storeyShear > 0 ? (design * proj) / storeyShear : 0;
          return (
            <tr key={m.row}>
              <td className="bf-label">{m.id}</td><td className="bf-label">{m.type}</td>
              <td className="bf-calc">{f(m.x1)}</td><td className="bf-calc">{f(m.y1)}</td>
              <td className="bf-calc">{m.point ? '-' : f(m.x2)}</td><td className="bf-calc">{m.point ? '-' : f(m.y2)}</td>
              <td className="bf-calc">{m.point ? '-' : f(m.L)}</td><td className="bf-calc">{f(m.K)}</td>
              <td className="bf-calc">{f(design)}</td><td className="bf-calc">{f(share)}</td>
              <td className="bf-calc">{noAcc > 0 ? f(design / noAcc - 1) : '0'}</td>
            </tr>
          );
        })}
      </tbody>
    </table></div>
  );
}
