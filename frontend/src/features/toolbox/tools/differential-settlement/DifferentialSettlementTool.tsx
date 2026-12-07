// Differential settlement of a polygonal foundation on layered ground, based on the
// NZ main house polygon-mesh settlement workbook but re-formulated: exact rectangular
// load stresses, sub-layered constrained-modulus summation, a convolution kernel for the
// raft and a pair analysis with tilt, local and gauge-length angular distortion.
//
// Yellow cells are inputs, everything else is calculated. The foundation plan (as
// entered, to scale) and the settlement topography sit on the right and stay in view
// while the tables on the left are edited.

import { useDeferredValue, useEffect, useMemo, useState } from 'react';
import { Check, Copy, Download, Plus, RotateCcw, Trash2 } from 'lucide-react';

import { gridKeyDown } from '../../gridKeyDown';
import { FieldGrid, NumCell, SelCell, f, isBad, type Field } from '../../sheetCells';
import { parseNumber } from '../../units';
import '../beam-fea/beam-fea.css';
import { EnvelopeChart, PlanChart, SettlementMap, type PlanModel } from './SettlementDiagrams';
import {
  isSolveError, solveSettlement,
  type Pair, type PileMethod, type SettlementInput, type SettlementResult,
} from './settlementSolver';
import './differential-settlement.css';

// ---------------------------------------------------------------------------
// State
// ---------------------------------------------------------------------------

interface LayerRow { H: string; M: string }
interface VertRow { x: string; y: string; b: string; d: string; w: string; g: string }
interface StripRow { on: boolean; x1: string; y1: string; x2: string; y2: string; b: string; w: string; df: string }
interface PadRow { on: boolean; x: string; y: string; P: string; bx: string; by: string; df: string }
interface PileRow {
  on: boolean; x: string; y: string; Q: string; L: string; D: string; E: string;
  method: PileMethod; k: string; qref: string; sref: string;
}

interface State {
  total: string; mode: 'AUTO' | 'MANUAL'; manualP: string; raftDepth: string; edgePos: string;
  mesh: string; seg: string; cutoff: string; gauge: string; shaft: string; piles2: string;
  limS: string; limN: string;
  layers: LayerRow[]; verts: VertRow[]; strips: StripRow[]; pads: PadRow[]; piles: PileRow[];
}

const STORAGE_KEY = 'toolbox.differential-settlement.v1';
const MAX = { layers: 12, verts: 30, strips: 20, pads: 20, piles: 20 };
const MAX_POINTS = 3000;
const METHODS: PileMethod[] = ['Stiffness', 'Reference Q-s'];
const EDGE_POS = ['Centred on edge', 'Inside edge'];

const vert = (x: number, y: number): VertRow => ({ x: String(x), y: String(y), b: '0.4', d: '0.4', w: '0', g: '24' });
const strip = (x1: number, y1: number, x2: number, y2: number): StripRow =>
  ({ on: true, x1: String(x1), y1: String(y1), x2: String(x2), y2: String(y2), b: '0.3', w: '10', df: '0' });
const pad = (x: number, y: number, P: number, bx: number, by: number): PadRow =>
  ({ on: true, x: String(x), y: String(y), P: String(P), bx: String(bx), by: String(by), df: '0.5' });
const pile = (x: number, y: number, Q: number, D: number, method: PileMethod): PileRow =>
  ({ on: true, x: String(x), y: String(y), Q: String(Q), L: '4', D: String(D), E: '30000', method, k: '30', qref: '60', sref: '10' });

const defaultState = (): State => ({
  total: '3000', mode: 'AUTO', manualP: '6', raftDepth: '0', edgePos: EDGE_POS[0],
  mesh: '0.5', seg: '1', cutoff: '0', gauge: '3', shaft: '1', piles2: 'Yes',
  limS: '25', limN: '500',
  layers: [[1, 12], [4, 20], [4, 25], [4, 35], [5, 45], [10, 60]].map(([H, M]) => ({ H: String(H), M: String(M) })),
  verts: [vert(0, 0), vert(18, 0), vert(18, 4.5), vert(16, 4.5), vert(16, 15), vert(2, 15), vert(2, 9), vert(0, 9)],
  strips: [strip(2, 9, 9, 9), strip(9, 9, 9, 15), strip(8, 0, 8, 4.5)],
  pads: [pad(3, 5.5, 60, 0.7, 0.7), pad(8, 2.5, 40, 0.7, 0.7), pad(8, 4.5, 30, 0.7, 0.7), pad(6, 9, 40, 0.7, 0.7), pad(9, 9, 25, 1.4, 0.7)],
  piles: [
    pile(10, 4.5, 50, 600, 'Stiffness'), pile(13, 4, 50, 450, 'Stiffness'), pile(10, 6.5, 60, 450, 'Stiffness'),
    pile(13.5, 6.5, 60, 450, 'Stiffness'), pile(10.5, 9.5, 60, 450, 'Reference Q-s'), pile(10.5, 11, 65, 450, 'Reference Q-s'),
  ],
});

function loadState(): State {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (raw) {
      const saved = JSON.parse(raw) as Partial<State>;
      const base = defaultState();
      const merged: State = { ...base, ...saved };
      const arr = (k: keyof Pick<State, 'layers' | 'verts' | 'strips' | 'pads' | 'piles'>) => {
        if (!Array.isArray(merged[k])) (merged as unknown as Record<string, unknown>)[k] = base[k];
      };
      (['layers', 'verts', 'strips', 'pads', 'piles'] as const).forEach(arr);
      if (!EDGE_POS.includes(merged.edgePos)) merged.edgePos = EDGE_POS[0];
      if (merged.mode !== 'MANUAL') merged.mode = 'AUTO';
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
const blank = (text: string) => text.trim() === '';
const pid = (prefix: string, i: number) => `${prefix}-${String(i + 1).padStart(2, '0')}`;

function numericStrings(s: State): string[] {
  return [
    s.total, s.manualP, s.raftDepth, s.mesh, s.seg, s.cutoff, s.gauge, s.shaft, s.limS, s.limN,
    ...s.layers.flatMap((l) => [l.H, l.M]),
    ...s.verts.flatMap((v) => [v.x, v.y, v.b, v.d, v.w, v.g]),
    ...s.strips.filter((r) => r.on).flatMap((r) => [r.x1, r.y1, r.x2, r.y2, r.b, r.w, r.df]),
    ...s.pads.filter((r) => r.on).flatMap((r) => [r.x, r.y, r.P, r.bx, r.by, r.df]),
    ...s.piles.filter((r) => r.on).flatMap((r) => [r.x, r.y, r.Q, r.L, r.D, r.E, ...(r.method === 'Stiffness' ? [r.k] : [r.qref, r.sref])]),
  ];
}

function buildInput(s: State): SettlementInput {
  const used = s.verts.filter((v) => !(blank(v.x) && blank(v.y)));
  return {
    layers: s.layers.filter((l) => !(blank(l.H) && blank(l.M))).map((l) => ({ H: val(l.H), M: val(l.M) })),
    verts: used.map((v) => ({ x: val(v.x), y: val(v.y), b: val(v.b), d: val(v.d), wAdd: val(v.w), gamma: val(v.g) })),
    strips: s.strips.flatMap((r, i) => (r.on
      ? [{ id: pid('STR', i), x1: val(r.x1), y1: val(r.y1), x2: val(r.x2), y2: val(r.y2), b: val(r.b), w: val(r.w), df: val(r.df) }]
      : [])),
    pads: s.pads.flatMap((r, i) => (r.on
      ? [{ id: pid('PAD', i), x: val(r.x), y: val(r.y), P: val(r.P), bx: val(r.bx), by: val(r.by), df: val(r.df) }]
      : [])),
    piles: s.piles.flatMap((r, i) => (r.on
      ? [{
        id: pid('BP', i), x: val(r.x), y: val(r.y), Q: val(r.Q), L: val(r.L), D: val(r.D), E: val(r.E),
        method: r.method, k: val(r.k), qref: val(r.qref), sref: val(r.sref),
      }]
      : [])),
    totalLoad: val(s.total), autoMode: s.mode === 'AUTO', manualPressure: val(s.manualP),
    raftDepth: val(s.raftDepth), edgeInside: s.edgePos === EDGE_POS[1],
    mesh: val(s.mesh), segMax: val(s.seg), cutoff: val(s.cutoff), gauge: val(s.gauge),
    shaftFactor: val(s.shaft), includePiles: s.piles2 === 'Yes', maxPoints: MAX_POINTS,
  };
}

const inv = (beta: number) => (beta > 1e-9 ? `1/${Math.round(1 / beta)}` : '-');

// ---------------------------------------------------------------------------
// Small cells
// ---------------------------------------------------------------------------

function OnCell({ on, onChange }: { on: boolean; onChange: (v: boolean) => void }) {
  return (
    <td className="sx-edit ds-on">
      <input type="checkbox" checked={on} onChange={(e) => onChange(e.target.checked)} aria-label="Include in the analysis" />
    </td>
  );
}

function DelCell({ onClick, disabled }: { onClick: () => void; disabled?: boolean }) {
  return (
    <td className="ds-del">
      <button type="button" className="sx-btn sx-btn-icon" onClick={onClick} disabled={disabled} title="Remove this row">
        <Trash2 size={12} />
      </button>
    </td>
  );
}

const Calc = ({ children, title }: { children: React.ReactNode; title?: string }) => (
  <td className="bf-calc" title={title}>{children}</td>
);

const sy = (id: string, k: string) => `${id}${k}`;

// ---------------------------------------------------------------------------
// The tool
// ---------------------------------------------------------------------------

export default function DifferentialSettlementTool() {
  const [state, setState] = useState<State>(loadState);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
    } catch {
      // Storage can be blocked; the tool works without it.
    }
  }, [state]);

  const set = (patch: Partial<State>) => setState((s) => ({ ...s, ...patch }));
  type ListKey = 'layers' | 'verts' | 'strips' | 'pads' | 'piles';
  const patchRow = <K extends ListKey>(key: K, i: number, patch: Partial<State[K][number]>) =>
    setState((s) => ({ ...s, [key]: (s[key] as unknown[]).map((r, k) => (k === i ? { ...(r as object), ...patch } : r)) }));
  const addRow = (key: ListKey, row: State[ListKey][number]) =>
    setState((s) => (s[key].length >= MAX[key] ? s : { ...s, [key]: [...s[key], row] }));
  const delRow = (key: ListKey, i: number) =>
    setState((s) => ({ ...s, [key]: (s[key] as unknown[]).filter((_, k) => k !== i) }));

  const hasBad = useMemo(() => numericStrings(state).some(isBad), [state]);
  const input = useMemo(() => buildInput(state), [state]);
  const deferred = useDeferredValue(input);
  const busy = deferred !== input;
  const outcome = useMemo(
    () => (hasBad ? { error: 'Some cells are not numbers - fix the highlighted cells.' } : solveSettlement(deferred)),
    [deferred, hasBad],
  );
  const result: SettlementResult | null = isSolveError(outcome) ? null : outcome;
  const errText = isSolveError(outcome) ? outcome.error : '';

  const plan: PlanModel = useMemo(() => ({
    verts: input.verts, strips: input.strips, pads: input.pads, piles: input.piles, edgeInside: input.edgeInside,
  }), [input]);
  // the plan and map must describe the same data as the result they sit beside
  const resultPlan: PlanModel = useMemo(() => ({
    verts: deferred.verts, strips: deferred.strips, pads: deferred.pads, piles: deferred.piles, edgeInside: deferred.edgeInside,
  }), [deferred]);

  const limS = val(state.limS);
  const limN = val(state.limN);

  const reset = () => {
    try { window.localStorage.removeItem(STORAGE_KEY); } catch { /* ignore */ }
    setState(defaultState());
  };

  const copy = async () => {
    if (!result) return;
    const lines = [
      'Differential settlement',
      `Max settlement ${f(result.sMax.s)} mm at ${result.sMax.id} (${f(result.sMax.x)}, ${f(result.sMax.y)}); min ${f(result.sMin.s)} mm at ${result.sMin.id}; range ${f(result.range)} mm`,
      result.local ? `Local angular distortion ${inv(result.local.beta)} (${result.local.a.id} - ${result.local.b.id}, ${f(result.local.ds)} mm over ${f(result.local.dist)} m)` : '',
      result.gauge ? `Angular distortion over >= ${f(result.gaugeLength)} m: ${inv(result.gauge.beta)} (${result.gauge.a.id} - ${result.gauge.b.id}, ${f(result.gauge.ds)} mm over ${f(result.gauge.dist)} m)` : '',
      `Tilt of best-fit plane ${result.tilt.ratio < 1e7 ? `1/${Math.round(result.tilt.ratio)}` : 'none'}; max deviation from the plane ${f(result.tilt.maxDev)} mm`,
      `Net raft pressure ${f(result.raftPressure)} kPa over ${f(result.area)} m²`,
    ].filter(Boolean);
    try {
      await navigator.clipboard.writeText(lines.join('\n'));
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      // Clipboard can be blocked.
    }
  };

  const download = () => {
    if (!result) return;
    const rows = ['id,type,x_m,y_m,settlement_mm', ...result.points.map((p) => `${p.id},${p.kind},${p.x.toFixed(4)},${p.y.toFixed(4)},${p.s.toFixed(4)}`)];
    const url = URL.createObjectURL(new Blob([rows.join('\n')], { type: 'text/csv' }));
    const a = document.createElement('a');
    a.href = url;
    a.download = 'settlement-points.csv';
    a.click();
    URL.revokeObjectURL(url);
  };

  const num = (key: keyof State, label: string, title?: string): Field => ({
    label, title,
    cell: <NumCell value={state[key] as string} onChange={(v) => set({ [key]: v } as Partial<State>)} title={title} />,
  });

  // calculated helpers for the input tables
  const edgeCalc = useMemo(() => {
    const used = state.verts;
    return used.map((v, i) => {
      const nx = used[(i + 1) % used.length];
      const len = Math.hypot(val(nx.x) - val(v.x), val(nx.y) - val(v.y));
      const w = val(v.b) * val(v.d) * val(v.g) + val(v.w);
      return { len, w };
    });
  }, [state.verts]);

  let top = 0;
  const layerCalc = state.layers.map((l) => {
    const t = top;
    top += val(l.H);
    return { top: t, bottom: top };
  });

  const rectangle = () => {
    const xs = state.verts.map((v) => val(v.x)); const ys = state.verts.map((v) => val(v.y));
    const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
    const base = state.verts[0] ?? vert(0, 0);
    set({
      verts: [[x0, y0], [x1, y0], [x1, y1], [x0, y1]].map(([x, y]) => ({ ...base, x: String(x), y: String(y) })),
    });
  };

  const status = result
    ? `${busy ? 'Calculating… ' : ''}Units: kN, m, kPa, mm; M in MPa. ${result.counts.mesh} mesh nodes, ${result.counts.loads} load patches, mesh ${f(result.meshUsed)} m.`
    : errText;

  const pairRow = (p: Pair, k: number) => (
    <tr key={k}>
      <td className="bf-label">{p.a.id}</td><td className="bf-label">{p.b.id}</td>
      <Calc>{f(p.dist)}</Calc><Calc>{f(p.ds)}</Calc><Calc>{(p.beta * 1000).toFixed(2)}</Calc><Calc>{inv(p.beta)}</Calc>
    </tr>
  );

  const okCell = (ok: boolean) => <td className={ok ? 'bf-ok' : 'bf-fail'}>{ok ? 'OK' : 'EXCEEDS'}</td>;

  return (
    <>
      <div className="sx-toolbar">
        <span className="sx-note" style={{ border: 0, padding: 0 }}>
          Preliminary elastic settlement of the main-house foundation: raft, edge beams, wall strips, pads and bridge piles.
        </span>
        <span className="sx-panel-actions" style={{ marginLeft: 'auto' }}>
          <button type="button" className="sx-btn" onClick={download} disabled={!result} title="Download every result point as CSV">
            <Download size={13} />
            Points CSV
          </button>
          <button type="button" className="sx-btn" onClick={copy} disabled={!result} title="Copy the summary as text">
            {copied ? <Check size={13} /> : <Copy size={13} />}
            {copied ? 'Copied' : 'Copy results'}
          </button>
          <button type="button" className="sx-btn" onClick={reset} title="Back to the example house">
            <RotateCcw size={13} />
            Reset
          </button>
        </span>
      </div>
      <p className={`sx-note ${result ? '' : 'sx-error'}`} role="status" style={{ border: '1px solid var(--sx-grid)', borderTop: 0 }}>
        {status}
      </p>
      {result && result.warnings.map((w) => (
        <p key={w} className="sx-note sx-error" role="alert" style={{ border: '1px solid var(--sx-grid)', borderTop: 0 }}>{w}</p>
      ))}

      <div className="ds-top" onKeyDown={gridKeyDown}>
        {/* ---------------- inputs ---------------- */}
        <div className="sx-stack">
          <section className="sx-panel">
            <h3 className="sx-panel-title">1  Loads and analysis settings</h3>
            <FieldGrid
              fields={[
                num('total', 'Total SLS vertical load (kN)', 'Whole main house, every load counted once'),
                {
                  label: 'Raft load allocation',
                  title: 'AUTO: the raft carries the total load less the beam, strip, pad and pile reactions',
                  cell: <SelCell value={state.mode} options={['AUTO', 'MANUAL']} onChange={(v) => set({ mode: v as State['mode'] })} />,
                },
                num('raftDepth', 'Raft / edge beam founding depth (m)'),
                {
                  label: 'Net raft pressure (kPa)',
                  title: 'Used when the allocation is MANUAL',
                  cell: state.mode === 'MANUAL'
                    ? <NumCell value={state.manualP} onChange={(v) => set({ manualP: v })} />
                    : <Calc>{result ? f(result.raftPressure) : '-'}</Calc>,
                },
                {
                  label: 'Edge beam position',
                  title: 'Edge beams are centred on the outline edge or placed inside it',
                  cell: <SelCell value={state.edgePos} options={EDGE_POS} onChange={(v) => set({ edgePos: v })} />,
                },
                num('mesh', 'Mesh spacing (m)', 'Settlement grid; coarsened automatically above 3000 nodes'),
                num('seg', 'Beam / strip segment length (m)'),
                num('cutoff', 'Compressible depth limit (m, 0 = whole profile)'),
                num('gauge', 'Gauge length for angular distortion (m)', 'Pairs of points at least this far apart'),
                num('shaft', 'Pile shaft shortening factor (0 - 1)', 'Share of Q·L/(A·E) added to the ground response'),
                {
                  label: 'Include piles in differentials',
                  cell: <SelCell value={state.piles2} options={['Yes', 'No']} onChange={(v) => set({ piles2: v })} />,
                },
                { label: 'Plan area / perimeter', cell: <Calc>{result ? `${f(result.area)} m² / ${f(result.perimeter)} m` : '-'}</Calc> },
                num('limS', 'Allowable total settlement (mm)'),
                num('limN', 'Allowable angular distortion (1 / n)'),
              ]}
            />
          </section>

          <section className="sx-panel">
            <h3 className="sx-panel-title">
              2  Soil profile
              <span className="sx-panel-actions">
                <button type="button" className="sx-btn" onClick={() => addRow('layers', { H: '5', M: '60' })} disabled={state.layers.length >= MAX.layers}>
                  <Plus size={12} />Layer
                </button>
              </span>
            </h3>
            <div className="sx-scroll"><table className="sx-table bf-table">
              <thead>
                <tr><th>Layer</th><th className="sx-num">Top (m)</th><th className="sx-num">H (m)</th><th className="sx-num">M (MPa)</th><th className="sx-num">Bottom (m)</th><th /></tr>
              </thead>
              <tbody>
                {state.layers.map((l, i) => (
                  <tr key={i}>
                    <td className="bf-label">Layer {i + 1}</td>
                    <Calc>{f(layerCalc[i].top)}</Calc>
                    <NumCell value={l.H} row={i} col="lH" onChange={(v) => patchRow('layers', i, { H: v })} />
                    <NumCell value={l.M} row={i} col="lM" onChange={(v) => patchRow('layers', i, { M: v })} />
                    <Calc>{f(layerCalc[i].bottom)}</Calc>
                    <DelCell onClick={() => delRow('layers', i)} disabled={state.layers.length <= 1} />
                  </tr>
                ))}
              </tbody>
            </table></div>
            <p className="sx-note">
              M is the constrained (oedometer) modulus. Ground levels are measured from the ground surface; example values only.
            </p>
          </section>

          <section className="sx-panel">
            <h3 className="sx-panel-title">
              3  Foundation outline (polygon, 3 - {MAX.verts} vertices, in order)
              <span className="sx-panel-actions">
                <button type="button" className="sx-btn" onClick={rectangle} title="Replace the outline by the bounding rectangle">Rectangle</button>
                <button type="button" className="sx-btn" onClick={() => addRow('verts', { ...(state.verts[state.verts.length - 1] ?? vert(0, 0)), x: '', y: '' })} disabled={state.verts.length >= MAX.verts}>
                  <Plus size={12} />Vertex
                </button>
              </span>
            </h3>
            <div className="sx-scroll"><table className="sx-table bf-table ds-table">
              <thead>
                <tr>
                  <th className="sx-rownum">No.</th><th className="sx-num">X (m)</th><th className="sx-num">Y (m)</th>
                  <th className="sx-num" title="Width of the edge beam leaving this vertex">b (m)</th><th className="sx-num">d (m)</th>
                  <th className="sx-num" title="Additional SLS line load excluding self-weight">Extra (kN/m)</th>
                  <th className="sx-num">γ (kN/m³)</th><th className="sx-num">Edge L (m)</th><th className="sx-num">w (kN/m)</th><th />
                </tr>
              </thead>
              <tbody>
                {state.verts.map((v, i) => (
                  <tr key={i}>
                    <td className="sx-rownum">V{String(i + 1).padStart(2, '0')}</td>
                    <NumCell value={v.x} row={i} col="vx" onChange={(x) => patchRow('verts', i, { x })} />
                    <NumCell value={v.y} row={i} col="vy" onChange={(y) => patchRow('verts', i, { y })} />
                    <NumCell value={v.b} row={i} col="vb" onChange={(b) => patchRow('verts', i, { b })} />
                    <NumCell value={v.d} row={i} col="vd" onChange={(d) => patchRow('verts', i, { d })} />
                    <NumCell value={v.w} row={i} col="vw" onChange={(w) => patchRow('verts', i, { w })} />
                    <NumCell value={v.g} row={i} col="vg" onChange={(g) => patchRow('verts', i, { g })} />
                    <Calc>{blank(v.x) && blank(v.y) ? '' : f(edgeCalc[i]?.len)}</Calc>
                    <Calc>{blank(v.x) && blank(v.y) ? '' : f(edgeCalc[i]?.w)}</Calc>
                    <DelCell onClick={() => delRow('verts', i)} disabled={state.verts.length <= 3} />
                  </tr>
                ))}
              </tbody>
            </table></div>
            <p className="sx-note">
              Each row is a vertex and the edge to the next one (the last closes to the first). The beam size and extra
              line load on a row belong to that outgoing edge; w = b·d·γ + extra. Any simple polygon, convex or concave.
            </p>
          </section>

          <section className="sx-panel">
            <h3 className="sx-panel-title">
              4  Internal wall strips / thickenings
              <span className="sx-panel-actions">
                <button type="button" className="sx-btn" onClick={() => addRow('strips', strip(0, 0, 1, 0))} disabled={state.strips.length >= MAX.strips}>
                  <Plus size={12} />Strip
                </button>
              </span>
            </h3>
            <div className="sx-scroll"><table className="sx-table bf-table ds-table">
              <thead>
                <tr>
                  <th>On</th><th>ID</th><th className="sx-num">X1</th><th className="sx-num">Y1</th><th className="sx-num">X2</th><th className="sx-num">Y2</th>
                  <th className="sx-num">b (m)</th><th className="sx-num">w (kN/m)</th><th className="sx-num">Depth (m)</th><th className="sx-num">L (m)</th><th />
                </tr>
              </thead>
              <tbody>
                {state.strips.map((r, i) => (
                  <tr key={i} className={r.on ? '' : 'bf-inactive'}>
                    <OnCell on={r.on} onChange={(on) => patchRow('strips', i, { on })} />
                    <td className="bf-label">{pid('STR', i)}</td>
                    {(['x1', 'y1', 'x2', 'y2', 'b', 'w', 'df'] as const).map((k) => (
                      <NumCell key={k} value={r[k]} row={i} col={sy('s', k)} disabled={!r.on} onChange={(v) => patchRow('strips', i, { [k]: v })} />
                    ))}
                    <Calc>{f(Math.hypot(val(r.x2) - val(r.x1), val(r.y2) - val(r.y1)))}</Calc>
                    <DelCell onClick={() => delRow('strips', i)} />
                  </tr>
                ))}
              </tbody>
            </table></div>
          </section>

          <section className="sx-panel">
            <h3 className="sx-panel-title">
              5  Pad footings
              <span className="sx-panel-actions">
                <button type="button" className="sx-btn" onClick={() => addRow('pads', pad(0, 0, 40, 0.7, 0.7))} disabled={state.pads.length >= MAX.pads}>
                  <Plus size={12} />Pad
                </button>
              </span>
            </h3>
            <div className="sx-scroll"><table className="sx-table bf-table ds-table">
              <thead>
                <tr>
                  <th>On</th><th>ID</th><th className="sx-num">X (m)</th><th className="sx-num">Y (m)</th><th className="sx-num">P (kN)</th>
                  <th className="sx-num">Bx (m)</th><th className="sx-num">By (m)</th><th className="sx-num">Depth (m)</th>
                  <th className="sx-num">q (kPa)</th><th className="sx-num">s (mm)</th><th />
                </tr>
              </thead>
              <tbody>
                {state.pads.map((r, i) => {
                  const q = val(r.P) / Math.max(val(r.bx) * val(r.by), 1e-9);
                  const res = result?.pads.find((p) => p.id === pid('PAD', i));
                  return (
                    <tr key={i} className={r.on ? '' : 'bf-inactive'}>
                      <OnCell on={r.on} onChange={(on) => patchRow('pads', i, { on })} />
                      <td className="bf-label">{pid('PAD', i)}</td>
                      {(['x', 'y', 'P', 'bx', 'by', 'df'] as const).map((k) => (
                        <NumCell key={k} value={r[k]} row={i} col={sy('p', k)} disabled={!r.on} onChange={(v) => patchRow('pads', i, { [k]: v })} />
                      ))}
                      <Calc>{r.on ? f(q) : ''}</Calc>
                      <Calc>{r.on && res ? f(res.sAvg) : ''}</Calc>
                      <DelCell onClick={() => delRow('pads', i)} />
                    </tr>
                  );
                })}
              </tbody>
            </table></div>
          </section>

          <section className="sx-panel">
            <h3 className="sx-panel-title">
              6  Bridge piles (own response, not a ground load)
              <span className="sx-panel-actions">
                <button type="button" className="sx-btn" onClick={() => addRow('piles', pile(0, 0, 50, 450, 'Stiffness'))} disabled={state.piles.length >= MAX.piles}>
                  <Plus size={12} />Pile
                </button>
              </span>
            </h3>
            <div className="sx-scroll"><table className="sx-table bf-table ds-table ds-piles">
              <thead>
                <tr>
                  <th>On</th><th>ID</th><th className="sx-num">X (m)</th><th className="sx-num">Y (m)</th><th className="sx-num">Q (kN)</th>
                  <th className="sx-num">L (m)</th><th className="sx-num">Ø (mm)</th><th className="sx-num">E (MPa)</th><th>Ground response</th>
                  <th className="sx-num" title="Ground stiffness of the pile head">k (kN/mm)</th><th className="sx-num">Q ref (kN)</th>
                  <th className="sx-num">s ref (mm)</th><th className="sx-num">s (mm)</th><th />
                </tr>
              </thead>
              <tbody>
                {state.piles.map((r, i) => {
                  const res = result?.piles.find((p) => p.id === pid('BP', i));
                  const stiff = r.method === 'Stiffness';
                  return (
                    <tr key={i} className={r.on ? '' : 'bf-inactive'}>
                      <OnCell on={r.on} onChange={(on) => patchRow('piles', i, { on })} />
                      <td className="bf-label">{pid('BP', i)}</td>
                      {(['x', 'y', 'Q', 'L', 'D', 'E'] as const).map((k) => (
                        <NumCell key={k} value={r[k]} row={i} col={sy('b', k)} disabled={!r.on} onChange={(v) => patchRow('piles', i, { [k]: v })} />
                      ))}
                      <SelCell value={r.method} options={METHODS} disabled={!r.on} onChange={(v) => patchRow('piles', i, { method: v as PileMethod })} />
                      <NumCell value={r.k} row={i} col="bk" disabled={!r.on || !stiff} onChange={(v) => patchRow('piles', i, { k: v })} />
                      <NumCell value={r.qref} row={i} col="bq" disabled={!r.on || stiff} onChange={(v) => patchRow('piles', i, { qref: v })} />
                      <NumCell value={r.sref} row={i} col="bs" disabled={!r.on || stiff} onChange={(v) => patchRow('piles', i, { sref: v })} />
                      <Calc>{r.on && res ? f(res.s) : ''}</Calc>
                      <DelCell onClick={() => delRow('piles', i)} />
                    </tr>
                  );
                })}
              </tbody>
            </table></div>
            <p className="sx-note">
              Stiffness: s = Q / k. Reference Q-s: s = s_ref · Q / Q_ref (flagged when Q exceeds Q_ref). Elastic shaft
              shortening ψ·Q·L/(A·E) is added to both. Use pile-test or geotechnical values - the examples are not design data.
            </p>
          </section>
        </div>

        {/* ---------------- diagrams, right ---------------- */}
        <div className="sx-stack ds-sticky">
          <section className="sx-panel">
            <h3 className="sx-panel-title">Foundation plan (as entered, to scale)</h3>
            {input.verts.length >= 3 ? <PlanChart model={plan} result={result} /> : <p className="sx-note sx-error">Enter at least 3 vertices.</p>}
            <div className="sx-legend">
              <span style={{ color: '#1e3a5f' }}>■ outline and edge beams</span>
              <span style={{ color: '#2563eb' }}>■ wall strips</span>
              <span style={{ color: '#f06e00' }}>■ pads</span>
              <span style={{ color: '#c02814' }}>● bridge piles</span>
            </div>
          </section>
          <section className="sx-panel">
            <h3 className="sx-panel-title">
              Settlement topography (mm)
              {result && <span className="bf-chart-title">{`max ${f(result.sMax.s)}  /  min ${f(result.sMin.s)}`}</span>}
            </h3>
            {result ? <SettlementMap model={resultPlan} result={result} /> : <p className="sx-note sx-error">{errText}</p>}
          </section>
        </div>
      </div>

      {result && (
        <>
          {/* ---------------- results ---------------- */}
          <div className="bf-two">
            <section className="sx-panel">
              <h3 className="sx-panel-title">7  Settlement and differential settlement</h3>
              <FieldGrid
                fields={[
                  { label: 'Maximum settlement (mm)', cell: <Calc>{f(result.sMax.s)}</Calc> },
                  { label: 'at', cell: <Calc>{`${result.sMax.id} (${f(result.sMax.x)}, ${f(result.sMax.y)})`}</Calc> },
                  { label: 'Minimum settlement (mm)', cell: <Calc>{f(result.sMin.s)}</Calc> },
                  { label: 'at', cell: <Calc>{`${result.sMin.id} (${f(result.sMin.x)}, ${f(result.sMin.y)})`}</Calc> },
                  { label: 'Global range Δs (mm)', cell: <Calc>{f(result.range)}</Calc> },
                  { label: 'Mean settlement (mm)', cell: <Calc>{f(result.sMean)}</Calc> },
                  { label: 'Local β, adjacent points', title: 'Largest Δs / distance between neighbouring mesh nodes and consecutive beam / strip samples', cell: <Calc>{result.local ? `${(result.local.beta * 1000).toFixed(2)}e-3  (${inv(result.local.beta)})` : '-'}</Calc> },
                  { label: 'between', cell: <Calc>{result.local ? `${result.local.a.id} - ${result.local.b.id}` : '-'}</Calc> },
                  { label: `β over ≥ ${f(result.gaugeLength)} m`, title: 'Largest Δs / distance over all point pairs at least the gauge length apart, connected inside the outline', cell: <Calc>{result.gauge ? `${(result.gauge.beta * 1000).toFixed(2)}e-3  (${inv(result.gauge.beta)})` : '-'}</Calc> },
                  { label: 'between', cell: <Calc>{result.gauge ? `${result.gauge.a.id} - ${result.gauge.b.id}` : '-'}</Calc> },
                  { label: 'Tilt of best-fit plane', title: 'Rigid-body rotation of the mesh settlements', cell: <Calc>{result.tilt.ratio < 1e7 ? `1/${Math.round(result.tilt.ratio)}  (${f(result.tilt.grad)} mm/m)` : 'none'}</Calc> },
                  { label: 'Max deviation from plane (mm)', cell: <Calc>{f(result.tilt.maxDev)}</Calc> },
                ]}
              />
              <div className="sx-scroll"><table className="sx-table bf-table">
                <thead><tr><th>Check</th><th className="sx-num">Value</th><th className="sx-num">Limit</th><th>Status</th></tr></thead>
                <tbody>
                  <tr>
                    <td className="bf-label">Maximum settlement (mm)</td><Calc>{f(result.sMax.s)}</Calc><Calc>{limS > 0 ? f(limS) : '-'}</Calc>
                    {limS > 0 ? okCell(result.sMax.s <= limS) : <td className="bf-label">no limit</td>}
                  </tr>
                  <tr>
                    <td className="bf-label">β over the gauge length</td><Calc>{result.gauge ? inv(result.gauge.beta) : '-'}</Calc><Calc>{limN > 0 ? `1/${f(limN)}` : '-'}</Calc>
                    {limN > 0 && result.gauge ? okCell(result.gauge.beta <= 1 / limN) : <td className="bf-label">no limit</td>}
                  </tr>
                  <tr>
                    <td className="bf-label">Local β</td><Calc>{result.local ? inv(result.local.beta) : '-'}</Calc><Calc>{limN > 0 ? `1/${f(limN)}` : '-'}</Calc>
                    {limN > 0 && result.local ? okCell(result.local.beta <= 1 / limN) : <td className="bf-label">no limit</td>}
                  </tr>
                </tbody>
              </table></div>
              <p className="sx-note">
                Limits are your project criteria, not code values. Local β between 0.5 m neighbours is a mesh-scale measure;
                judge the building against β over the gauge length and the tilt.
              </p>
            </section>

            <section className="sx-panel">
              <h3 className="sx-panel-title">Load allocation</h3>
              <div className="sx-scroll"><table className="sx-table bf-table">
                <thead><tr><th>Item</th><th className="sx-num">Reaction (kN)</th></tr></thead>
                <tbody>
                  <tr><td className="bf-label">Edge beams</td><Calc>{f(result.reactions.edge)}</Calc></tr>
                  <tr><td className="bf-label">Wall strips</td><Calc>{f(result.reactions.strip)}</Calc></tr>
                  <tr><td className="bf-label">Pad footings</td><Calc>{f(result.reactions.pad)}</Calc></tr>
                  <tr><td className="bf-label">Bridge piles</td><Calc>{f(result.reactions.pile)}</Calc></tr>
                  <tr><td className="bf-label">Raft ({result.autoMode ? 'residual' : 'manual'}, {f(result.raftPressure)} kPa)</td><Calc>{f(result.reactions.raft)}</Calc></tr>
                  <tr><td className="bf-label">Total represented</td><Calc>{f(result.reactions.edge + result.reactions.strip + result.reactions.pad + result.reactions.pile + result.reactions.raft)}</Calc></tr>
                  <tr><td className="bf-label">Stated total load</td><Calc>{f(input.totalLoad)}</Calc></tr>
                </tbody>
              </table></div>
              <h3 className="sx-panel-title">Angular distortion against distance</h3>
              <EnvelopeChart result={result} limitN={limN} />
            </section>
          </div>

          <div className="bf-two">
            <section className="sx-panel">
              <h3 className="sx-panel-title">Worst pairs over the gauge length</h3>
              <div className="sx-scroll"><table className="sx-table bf-table">
                <thead><tr><th>Point A</th><th>Point B</th><th className="sx-num">Distance (m)</th><th className="sx-num">Δs (mm)</th><th className="sx-num">β ×10⁻³</th><th className="sx-num">1/β</th></tr></thead>
                <tbody>{result.worst.map(pairRow)}</tbody>
              </table></div>
              <p className="sx-note">Pairs whose straight connection leaves the outline (across a re-entrant corner) are not compared.</p>
            </section>

            <section className="sx-panel">
              <h3 className="sx-panel-title">Bridge piles against the ground beside them</h3>
              <div className="sx-scroll"><table className="sx-table bf-table">
                <thead>
                  <tr><th>Pile</th><th className="sx-num">Q (kN)</th><th className="sx-num">Ground (mm)</th><th className="sx-num">Shaft (mm)</th><th className="sx-num">Pile s (mm)</th><th className="sx-num">Soil beside (mm)</th><th className="sx-num">Pile - soil</th><th>Note</th></tr>
                </thead>
                <tbody>
                  {result.piles.map((p) => (
                    <tr key={p.id}>
                      <td className="bf-label">{p.id}</td>
                      {[p.Q, p.sGround, p.sShaft, p.s, p.sSoil, p.mismatch].map((v, k) => (<Calc key={k}>{f(v)}</Calc>))}
                      <td className="bf-note">{p.note}</td>
                    </tr>
                  ))}
                  {!result.piles.length && <tr><td className="bf-label" colSpan={8}>No active piles</td></tr>}
                </tbody>
              </table></div>
              <p className="sx-note">
                A pile that settles much less than the ground beside it takes load away from the slab edge; check the slab
                structurally for that relative movement.
              </p>
            </section>
          </div>

          <div className="bf-two">
            <ElementTable title="Edge beams (along each outline edge)" rows={result.edges} />
            <ElementTable title="Wall strips (along each strip)" rows={result.strips} />
          </div>

          {result.pads.length > 0 && (
            <section className="sx-panel bf-full">
              <h3 className="sx-panel-title">Pad footings</h3>
              <div className="sx-scroll"><table className="sx-table bf-table">
                <thead><tr><th>Pad</th><th className="sx-num">Net pressure</th><th className="sx-num">Settlement (mm)</th></tr></thead>
                <tbody>
                  {result.pads.map((p) => (
                    <tr key={p.id}><td className="bf-label">{p.id}</td><td className="bf-note">{p.note}</td><Calc>{f(p.sAvg)}</Calc></tr>
                  ))}
                </tbody>
              </table></div>
            </section>
          )}

          <section className="sx-panel bf-full">
            <h3 className="sx-panel-title">Method and limits</h3>
            <p className="sx-note" style={{ borderTop: 0 }}>
              GROUND: layered 1D constrained-modulus summation, s = Σ Δσz·h / M over sub-layers (0.2 m thick at the surface,
              growing with depth) below the founding level of each load; Δσz from the elastic half-space (Boussinesq, uniform
              rectangular loads by the exact Newmark / Love corner solution, point-load form beyond 3.5 load sizes). LOADS: raft
              pressure on a regular grid of cells weighted by their exact area inside the polygon, evaluated as a convolution
              with one influence kernel; edge-beam, strip and pad pressures on rectangles (b-wide, ≤ segment-length long) added
              at each point. DIFFERENTIAL: tilt is a least-squares plane through the mesh nodes; local β uses neighbouring
              nodes and consecutive beam / strip samples; gauge β uses every pair of points at least the gauge length apart
              whose connecting line stays inside the outline. Excludes raft stiffness redistribution, consolidation and creep,
              pile-soil interaction and stress-dependent stiffness. Flexible-load settlements are quoted at the centre of each
              pad. Preliminary only: verify against an independent calculation and geotechnical advice.
            </p>
          </section>
        </>
      )}
    </>
  );
}

function ElementTable({ title, rows }: { title: string; rows: SettlementResult['edges'] }) {
  return (
    <section className="sx-panel">
      <h3 className="sx-panel-title">{title}</h3>
      <div className="sx-scroll"><table className="sx-table bf-table">
        <thead>
          <tr>
            <th>ID</th><th className="sx-num">L (m)</th><th className="sx-num">Min (mm)</th><th className="sx-num">Max (mm)</th>
            <th className="sx-num">Δs (mm)</th><th className="sx-num">Mean (mm)</th><th className="sx-num">Max β along</th><th>Note</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id}>
              <td className="bf-label">{r.id}</td>
              {[r.length, r.sMin, r.sMax, r.ds, r.sAvg].map((v, k) => (<Calc key={k}>{f(v)}</Calc>))}
              <Calc>{inv(r.beta)}</Calc>
              <td className={r.note ? 'bf-fail' : 'bf-label'}>{r.note}</td>
            </tr>
          ))}
          {!rows.length && <tr><td className="bf-label" colSpan={8}>None</td></tr>}
        </tbody>
      </table></div>
    </section>
  );
}
