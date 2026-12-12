// Cantilever concrete-encased timber pole retaining wall, designed by retained height, laid out like
// the Timber_Pole_RTW_Design_By_Height_v2 workbook: design inputs, scope checks, design at the
// selected height with drawings, the result table of minimum sizes by height (pole Ø, hole Ø, hole
// depth, rails), embedment and rail detail, derived parameters, capacities and notes.
//
// Yellow cells are inputs, everything else is calculated.

import { useMemo, useRef, useState, type ReactNode } from 'react';
import { WallReportButton } from './WallReportButton';
import { Check, Copy, RotateCcw } from 'lucide-react';

import { gridKeyDown } from '../../gridKeyDown';
import { ToolCheckToolbar, useToolCheckControls } from '../../ToolCheckToolbar';
import { useToolCheckInputs, useToolState, type ToolProps } from '../../useToolState';
import { Label, NumCell, SelCell, f } from '../../sheetCells';
import { parseNumber } from '../../units';
import '../beam-fea/beam-fea.css';
import {
  ActionsChart, ElevationChart, HeightChart, PlanChart, SectionChart,
  actionsLegend, heightLegendA, heightLegendB, sectionLegend,
} from './TimberPoleDiagrams';
import {
  guideCheck, isTimberPoleError, solveTimberPole, type TimberPoleResult,
} from './timberPoleCalc';
import {
  DURATION_COLS, DURATION_ROWS, FACTOR_COLS, FACTOR_ROWS, FIELDS, FOUNDING_ROWS, GEOMETRY_ROWS,
  LOADING_ROWS, MODIFIER_COLS, MODIFIER_ROWS, PASSIVE_COLS, PASSIVE_ROWS, POLE_ROWS, RAIL_ROWS, SEARCH_ROWS,
  buildInput, defaultHeader, defaultInput, defaultValues,
  type FieldValues, type Header, type InputRow, type MultiRow,
} from './timberPoleFields';
import './timber-pole-wall.css';

// ---------------------------------------------------------------------------
// State
// ---------------------------------------------------------------------------

interface State { header: Header; values: FieldValues }

const defaultState = (): State => ({ header: defaultHeader(), values: defaultValues() });

function loadState(storageKey: string): State {
  try {
    const raw = window.localStorage.getItem(storageKey);
    if (raw) {
      const saved = JSON.parse(raw) as Partial<State>;
      const base = defaultState();
      const values = { ...base.values };
      if (saved.values && typeof saved.values === 'object') {
        FIELDS.forEach((fd) => {
          const v = (saved.values as Record<string, unknown>)[fd.key];
          if (typeof v === 'string') values[fd.key] = fd.options && !fd.options.includes(v) ? fd.def : v;
        });
      }
      const header = { ...base.header };
      if (saved.header && typeof saved.header === 'object') {
        (['project', 'jobNo', 'date', 'rev'] as const).forEach((k) => {
          const v = (saved.header as unknown as Record<string, unknown>)[k];
          if (typeof v === 'string') header[k] = v;
        });
      }
      return { header, values };
    }
  } catch {
    // Fall through to the defaults.
  }
  return defaultState();
}

/** Typed numbers only get a row index among themselves, so the arrow keys never skip. */
const NUM_INDEX = new Map(
  FIELDS.filter((fd) => !fd.options).map((fd, k) => [fd.key, k]),
);

function firstProblem(values: FieldValues): string | null {
  for (const fd of FIELDS) {
    if (fd.options) continue;
    if (!Number.isFinite(parseNumber(values[fd.key]))) {
      return `Cell ${fd.symbol ? `${fd.symbol} (${fd.label.toLowerCase()})` : fd.label.toLowerCase()} is empty or not a number.`;
    }
  }
  return null;
}

// ---------------------------------------------------------------------------
// Static text
// ---------------------------------------------------------------------------

const NOTES = [
  "Method: SESOC 'Timber Pole Retaining Walls Design Guide' v1.2 (July 2025), an LRFD pressure-block model. The rotation depth Zo and the embedment Le come from horizontal-force and moment equilibrium (App. D.1-D.4), the pole actions at ground level and at the depth of zero shear Zbm from D.5, and the timber capacity from NZS 1720.1:2022 (§9). Both equilibrium problems are solved by bisection with the workbook's brackets and iteration counts. With Sp = 1.2 m and H = 2.5 m the tool reproduces the guide's App. F example (check block).",
  "Size selection: for each height the pole Ø is the smallest listed size that carries the factored static and seismic demand in bending (at GL and below GL, including taper and Cc) and in shear (at GL). The hole Ø is the smallest size (in the hole increment) that is ≥ the base hole Ø (Sp/6), and ≥ the pole Ø + 2 × annulus; it only changes the analysis when Sp > 3.5·Dc (effective pressure width EPW = min(3.5·Dc, Sp)), so pass 2 re-analyses each height with the final hole Ø. Hole depth = the embedment Le rounded up to 0.1 m; add any concrete base below the pole.",
  "Guide scope (§3): good ground (B1/VM4); homogeneous soils; cantilever, no anchors; H ≤ 3.0 m; Dp ≤ 450 mm; Sp ≤ 6 × Dc; level ground in front for ≥ 8 Dc and retained slope ≤ φ'bf/2 for ≥ 3H behind; no heavy traffic / crane surcharge; not displacement-sensitive; kh ≤ 0.30. Geotechnical input is required for the soil parameters, groundwater, liquefaction, global stability and wall movement (§3, §5.6). Drainage behind the wall and lagging detailing are outside this tool. Driven (non-concrete) poles are not covered.",
  'NZ Building Code: the guide is an alternative solution to B1 (guide §1.4) following the principles of B1/VM1 (AS/NZS 1170.0 limit-state design) with its own factors (App. B v1.2). Take PGA from NZS 1170.5 and use kh ≈ (0.5-0.7) × PGA. B2 durability: embedded poles are normally H5 treated; choose the hazard class of the rails per NZS 3640 / NZS 3602 for their exposure. Building Act Schedule 1 exemption 20 (≤ 1.5 m retained, no surcharge) removes the consent requirement only - the Building Code still applies.',
  "Assumptions: (a) PRM5 = 1.0, λ6 = 1.0 (App. A.6). (b) Blocks 2 and 4 are trapezoids between end pressures clipped at ≥ 0. (c) Kp / Kpe (Mylonakis 2007) use level ground in front; the block 2 active coefficient uses Ωret. (d) c' = 0: the static case is treated as cohesionless (Zt = 0, Φp = 0.75) as in App. F. (e) Seismic: cohesive founding = undrained (su, γf, Zt); cohesionless = drained; no groundwater in the seismic case. (f) Water (static only): hw ≤ H/3 behind the wall, water at GL in front. (g) The seismic shear capacity uses fspd (guide §9.2 shows fbpd, taken as a typo). (h) Adopted Le = max(static, seismic, 0.75H cohesive / 1.0H cohesionless). (i) The selected-height detail (section 5) uses the base hole Ø.",
  "Rails: designed for the factored pressure at the base of the wall over the tributary height (conservative for upper rails, which may be single even where 2 are shown). Sawn defaults are NZS 3603:1993 Table 2.2 radiata SG8 dry (f'b 14 MPa, f's 3.8 MPa, E 8000 MPa); φ = 0.8 and k1 as for the pole; round rails use the pole strength and factors with an ASSUMED E = 8000 MPa. Verify all rail values against NZS 1720.1:2022 and the supplier. The deflection limit L/200 with creep j2 = 2 is a designer's choice, not a code value.",
  'Square post option: sawn b×b posts are searched from the first size in the increment (13 sizes). Z = b³/6 and shear area Av = 2/3·b² (NZS 1720.1 rectangular section); prismatic, so taper is ignored. Strengths, modification factors, φ and k1 are the same as for round poles - enter the characteristic stresses and k21-k23 for the sawn post grade and treatment used (the round-pole defaults include peeling / steaming factors that may not apply). The soil model uses the round concrete hole Ø, so the hole is sized to enclose the diagonal: Dc ≥ b·√2 + 2 × annulus. The guide scope is written for round poles; check square-post use with the guide author / engineer.',
  'Design aid for a competent (CPEng) structural engineer; it does not replace engineering judgement, geotechnical advice or the guide itself. Pole specification (knots, trimming, moisture) and construction issues are in guide App. E.4. The drawings show the selected height with the same sizing procedure as the table; the pressure diagram is the unfactored static active pressure.',
];

// ---------------------------------------------------------------------------
// Pieces
// ---------------------------------------------------------------------------

const statusClass = (s: string | undefined) => (s === 'OK' || s === 'ALL OK' ? 'bf-ok' : s === 'NG' || s === 'CHECK' || s === 'REVIEW' ? 'bf-fail' : 'bf-label');
const overClass = (u: number) => (u > 1.0001 ? 'bf-calc tp-over' : 'bf-calc');

function InputTable({
  rows, values, onChange,
}: { rows: InputRow[]; values: FieldValues; onChange: (key: string, v: string) => void }) {
  return (
    <div className="sx-scroll"><table className="sx-table bf-table tp-inputs">
      <thead>
        <tr>
          <th className="sx-rownum">#</th><th>Description</th><th>Symbol</th>
          <th className="sx-num">Value</th><th>Unit</th><th>Note</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((row, k) => {
          if (row.kind === 'group') {
            return <tr key={k} className="sx-group"><td colSpan={6}>{row.title}</td></tr>;
          }
          const fd = row.field;
          return (
            <tr key={k}>
              <td className="sx-rownum">{fd.no}</td>
              <Label>{fd.label}</Label>
              <td className="sx-sym">{fd.symbol}</td>
              {fd.options ? (
                <SelCell value={values[fd.key]} options={fd.options} onChange={(v) => onChange(fd.key, v)} />
              ) : (
                <NumCell value={values[fd.key]} row={NUM_INDEX.get(fd.key)} col="tp" onChange={(v) => onChange(fd.key, v)} />
              )}
              <td className="sx-unit">{fd.unit}</td>
              <td className="bf-note">{fd.note ?? ''}</td>
            </tr>
          );
        })}
      </tbody>
    </table></div>
  );
}

function MultiTable({
  title, cols, rows, values, onChange, note,
}: { title: string; cols: string[]; rows: MultiRow[]; values: FieldValues; onChange: (key: string, v: string) => void; note?: string }) {
  return (
    <div className="sx-scroll"><table className="sx-table bf-table tp-inputs">
      <thead>
        <tr><th>{title}</th><th>Symbol</th>{cols.map((c) => (<th key={c} className="sx-num">{c}</th>))}</tr>
      </thead>
      <tbody>
        {rows.map((row) => (
          <tr key={row.label}>
            <Label>{row.label}</Label>
            <td className="sx-sym">{row.symbol}</td>
            {row.keys.map((key) => (
              <NumCell key={key} value={values[key]} row={NUM_INDEX.get(key)} col="tp" onChange={(v) => onChange(key, v)} />
            ))}
          </tr>
        ))}
      </tbody>
    </table>{note && <p className="sx-note">{note}</p>}</div>
  );
}

function Panel({ title, children, note }: { title: ReactNode; children: ReactNode; note?: string }) {
  return (
    <section className="sx-panel">
      <h3 className="sx-panel-title">{title}</h3>
      {children}
      {note && <p className="sx-note">{note}</p>}
    </section>
  );
}

function Legend({ items }: { items: { color: string; text: string }[] }) {
  return (
    <div className="sx-legend">
      {items.map((it) => (<span key={it.text} style={{ color: it.color }}>● {it.text}</span>))}
    </div>
  );
}

/** Two-column (static / seismic) result lines. */
interface PairLine { label: string; unit?: string; s: ReactNode; e: ReactNode; note?: string }
function PairTable({ lines, cols = ['Static', 'Seismic'] }: { lines: PairLine[]; cols?: string[] }) {
  return (
    <div className="sx-scroll"><table className="sx-table bf-table tp-results">
      <thead><tr><th>Quantity</th><th>Unit</th><th className="sx-num">{cols[0]}</th><th className="sx-num">{cols[1]}</th><th>Note</th></tr></thead>
      <tbody>
        {lines.map((ln) => (
          <tr key={ln.label}>
            <Label>{ln.label}</Label>
            <td className="sx-unit">{ln.unit ?? ''}</td>
            <td className="bf-calc">{ln.s}</td>
            <td className="bf-calc">{ln.e}</td>
            <td className="bf-note">{ln.note ?? ''}</td>
          </tr>
        ))}
      </tbody>
    </table></div>
  );
}

// ---------------------------------------------------------------------------
// The tool
// ---------------------------------------------------------------------------

export default function TimberPoleWallTool({ storageKey }: ToolProps) {
  const wall = useRef<HTMLDivElement>(null);
  const [state, setState] = useToolState(storageKey, loadState, true);
  const [copied, setCopied] = useState(false);

  const setValue = (key: string, v: string) =>
    setState((s) => ({ ...s, values: { ...s.values, [key]: v } }));
  const setHeader = (key: keyof Header, v: string) =>
    setState((s) => ({ ...s, header: { ...s.header, [key]: v } }));

  const problem = useMemo(() => firstProblem(state.values), [state.values]);
  const outcome = useMemo(
    () => (problem ? { error: problem } : solveTimberPole(buildInput(state.values))),
    [state.values, problem],
  );
  const result: TimberPoleResult | null = isTimberPoleError(outcome) ? null : outcome;
  const check = useToolCheckControls();
  useToolCheckInputs(state, result !== null);
  const errText = isTimberPoleError(outcome) ? outcome.error : '';
  const guide = useMemo(() => guideCheck(defaultInput()), []);

  const h = state.header;
  const checkTitle = check ? check.targetReference || check.projectName : h.project;
  const reset = () => setState(defaultState());
  const sel = result?.selected;

  const copy = async () => {
    if (!result) return;
    const inp = result.input;
    const lines = [
      `Timber pole retaining wall${checkTitle ? ` - ${checkTitle}` : ''}${h.jobNo ? `, job ${h.jobNo}` : ''}, ${h.date}, Rev ${h.rev} (SESOC guide v1.2, NZS 1720.1:2022)`,
      `Sp ${f(inp.Sp)} m c/c; ${inp.soil} founding soil; kh ${f(inp.kh)}; scope check ${result.scope.overall}; ${result.badHeights} height(s) NG or CHECK`,
      'H (m) | pole (mm) | hole (mm) | Le (m) | length (m) | rails | governing utilisation | status',
      ...result.rows.map((r) => `${f(r.H)} | ${r.poleMin ?? 'NG'} | ${r.holeMin} | ${f(r.Le)} | ${f(r.poleLength)} | ${r.rails.label} | ${f(r.uGov)} | ${r.status}`),
    ];
    try {
      await navigator.clipboard.writeText(lines.join('\n'));
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      // Clipboard can be blocked.
    }
  };

  const d = result?.derived;
  const detail = result?.detail;

  return (
    <div ref={wall} onKeyDown={gridKeyDown}>
      <ToolCheckToolbar actions={<>
        <WallReportButton root={wall} result={result} header={{ ...h, project: check
          ? [check.projectName, check.targetReference].filter(Boolean).join(' · ')
          : h.project }} />
        <button type="button" className="sx-btn" onClick={copy} disabled={!result} title="Copy the result table as text">
          {copied ? <Check size={13} /> : <Copy size={13} />}
          {copied ? 'Copied' : 'Copy results'}
        </button>
        <button type="button" className="sx-btn" onClick={reset} title="Back to the workbook values">
          <RotateCcw size={13} />
          Reset
        </button>
      </>}>
        <label className="sx-field">
          Job no.
          <input className="sx-select tp-title-field" value={h.jobNo} spellCheck={false}
            onChange={(e) => setHeader('jobNo', e.target.value)} />
        </label>
        <label className="sx-field">
          Date
          <input className="sx-select tp-title-field" value={h.date} spellCheck={false}
            onChange={(e) => setHeader('date', e.target.value)} />
        </label>
        <label className="sx-field">
          Rev
          <input className="sx-select" style={{ width: 48 }} value={h.rev} spellCheck={false}
            onChange={(e) => setHeader('rev', e.target.value)} />
        </label>
      </ToolCheckToolbar>
      <p className={`sx-note tp-banner ${result ? '' : 'sx-error'}`} role="status">
        {result
          ? `Scope check: ${result.scope.overall}${result.badHeights ? ` - ${result.badHeights} of 15 heights NG or CHECK` : ' - all 15 heights OK'}. Units: kN, m, kPa, mm, MPa. SESOC Design Guide v1.2 (Jul 2025); timber to NZS 1720.1:2022; actions per NZBC B1/VM1 (AS/NZS 1170.0 / 1170.5), good ground (B1/VM4).`
          : errText}
      </p>

      {/* ---------------- top: inputs left, design at the selected height and drawings right ---------------- */}
      <div className="tp-top">
        <div className="sx-stack">
          <Panel title="1  Geometry, founding soil and backfill">
            <InputTable rows={GEOMETRY_ROWS} values={state.values} onChange={setValue} />
            <InputTable rows={FOUNDING_ROWS} values={state.values} onChange={setValue} />
          </Panel>
          <Panel title="2  Loading and groundwater">
            <InputTable rows={LOADING_ROWS} values={state.values} onChange={setValue} />
          </Panel>
          <Panel title="3  Timber pole, section in concrete and design factors">
            <InputTable rows={POLE_ROWS} values={state.values} onChange={setValue} />
            <MultiTable title="Modification factors (App. A.8)" cols={MODIFIER_COLS} rows={MODIFIER_ROWS} values={state.values} onChange={setValue} />
            <MultiTable title="Load duration" cols={DURATION_COLS} rows={DURATION_ROWS} values={state.values} onChange={setValue} />
            <MultiTable title="Design factors (guide App. B)" cols={FACTOR_COLS} rows={FACTOR_ROWS} values={state.values} onChange={setValue} />
            <MultiTable
              title="Passive modifiers (App. A.6)" cols={PASSIVE_COLS} rows={PASSIVE_ROWS} values={state.values} onChange={setValue}
              note="The founding soil case picks the column: cohesionless = drained cohesionless, cohesive = drained cohesive (c' > 0), undrained = seismic cohesive."
            />
          </Panel>
          <Panel title="4  Horizontal timber rails between poles">
            <InputTable rows={RAIL_ROWS} values={state.values} onChange={setValue} />
          </Panel>
          <Panel title="5  Size search lists and result table settings">
            <InputTable rows={SEARCH_ROWS} values={state.values} onChange={setValue} />
          </Panel>
        </div>

        <div className="sx-stack">
          <Panel title={sel ? `Design at the selected height H = ${f(sel.H)} m` : 'Design at the selected height'}>
            {result && sel ? (
              <>
                <div className="sx-scroll"><table className="sx-table bf-table tp-summary">
                  <tbody>
                    <tr><Label>{d?.square ? 'Timber post b min' : 'Timber pole Ø min at GL'}</Label><td className={sel.poleMin === null ? 'bf-fail' : 'bf-calc'}>{sel.poleMin === null ? 'NG' : `${sel.poleMin} mm`}</td>
                      <Label>Concrete hole Ø min</Label><td className="bf-calc">{sel.holeMin} mm</td></tr>
                    <tr><Label>Hole depth Le</Label><td className="bf-calc">{f(sel.Le)} m</td>
                      <Label>Pole length H + Le</Label><td className="bf-calc">{f(sel.poleLength)} m</td></tr>
                    <tr><Label>Rails (lowest)</Label><td className="bf-calc">{sel.rails.label}</td>
                      <Label>Governing utilisation</Label><td className={overClass(sel.uGov)}>{f(sel.uGov)}</td></tr>
                    <tr><Label>Pole bending / shear</Label><td className="bf-calc">{f(sel.uBend)} / {f(sel.uShear)}</td>
                      <Label>Rails</Label><td className="bf-calc">{f(sel.uRails)}</td></tr>
                    <tr><Label>M* static / seismic</Label><td className="bf-calc">{f(sel.MstarS)} / {f(sel.MstarE)} kNm</td>
                      <Label>V* max</Label><td className="bf-calc">{f(sel.Vmax)} kN</td></tr>
                    <tr><Label>Status</Label><td className={statusClass(sel.status)}>{sel.status}</td>
                      <Label>Scope check</Label><td className={statusClass(result.scope.overall)}>{result.scope.overall}</td></tr>
                  </tbody>
                </table></div>
                <p className="sx-note">Same sizing procedure as the result table, applied to the selected height (input in section 5).</p>
              </>
            ) : (
              <p className="sx-note sx-error">{errText}</p>
            )}
          </Panel>

          <Panel title="Scope checks (guide §3)">
            {result ? (
              <div className="sx-scroll"><table className="sx-table bf-table tp-summary">
                <tbody>
                  {result.scope.checks.map((c) => (
                    <tr key={c.id}><Label>{c.label}</Label><td className={statusClass(c.status)}>{c.status}</td></tr>
                  ))}
                  <tr><Label>OVERALL SCOPE CHECK</Label><td className={statusClass(result.scope.overall)}>{result.scope.overall}</td></tr>
                </tbody>
              </table></div>
            ) : <p className="sx-note sx-error">{errText}</p>}
          </Panel>

          <Panel title={<>Section through a pole<span className="bf-chart-title">{checkTitle}</span></>}>
            {result ? <SectionChart result={result} /> : <p className="sx-note sx-error">{errText}</p>}
            {result && <Legend items={sectionLegend()} />}
          </Panel>
          <Panel title={<>Elevation along the wall<span className="bf-chart-title">{checkTitle}</span></>}>
            {result ? <ElevationChart result={result} /> : <p className="sx-note sx-error">{errText}</p>}
          </Panel>
          <Panel title={<>Plan<span className="bf-chart-title">{checkTitle}</span></>}>
            {result ? <PlanChart result={result} /> : <p className="sx-note sx-error">{errText}</p>}
          </Panel>
          <Panel title="Factored shear and moment along the pole">
            {result ? <ActionsChart result={result} /> : <p className="sx-note sx-error">{errText}</p>}
            {result && <Legend items={actionsLegend()} />}
          </Panel>
        </div>
      </div>

      {/* ---------------- results by height ---------------- */}
      {result && (
        <>
          <section className="sx-panel bf-full">
            <h3 className="sx-panel-title">6  Result - minimum sizes by retaining height (pole Ø, hole Ø, hole depth, rails)</h3>
            <div className="sx-scroll"><table className="sx-table bf-table tp-results">
              <thead>
                <tr>
                  <th className="sx-num">H (m)</th><th className="sx-num">{d?.square ? 'Post b min (mm)' : 'Pole Ø min (mm)'}</th>
                  <th className="sx-num">Hole Ø min (mm)</th><th className="sx-num">Hole depth Le (m)</th><th className="sx-num">Pole length H+Le (m)</th>
                  <th>Rail size (lowest)</th><th className="sx-num">M* static (kNm)</th><th className="sx-num">M* seismic (kNm)</th><th className="sx-num">V* max (kN)</th>
                  <th className="sx-num">Pole bending</th><th className="sx-num">Pole shear</th><th className="sx-num">Rails</th><th className="sx-num">Governing</th><th>Status</th>
                </tr>
              </thead>
              <tbody>
                {result.rows.map((r) => (
                  <tr key={r.H}>
                    <td className="bf-calc">{f(r.H)}</td>
                    <td className={r.poleMin === null ? 'bf-fail' : 'bf-calc'}>{r.poleMin === null ? 'NG' : r.poleMin}</td>
                    <td className="bf-calc">{r.holeMin}</td>
                    <td className="bf-calc">{f(r.Le)}</td>
                    <td className="bf-calc">{f(r.poleLength)}</td>
                    <td className="bf-calc">{r.rails.label}</td>
                    <td className="bf-calc">{f(r.MstarS)}</td>
                    <td className="bf-calc">{f(r.MstarE)}</td>
                    <td className="bf-calc">{f(r.Vmax)}</td>
                    <td className={overClass(r.uBend)}>{f(r.uBend)}</td>
                    <td className={overClass(r.uShear)}>{f(r.uShear)}</td>
                    <td className={overClass(r.uRails)}>{f(r.uRails)}</td>
                    <td className={overClass(r.uGov)}>{f(r.uGov)}</td>
                    <td className={statusClass(r.status)}>{r.status}</td>
                  </tr>
                ))}
              </tbody>
            </table></div>
            <p className="sx-note">
              NG: no listed size satisfies the check. CHECK: an equilibrium solver did not converge or the pass-2 hole grew beyond the pass-1 hole, so the row cannot be relied on.
              Pole utilisation is the larger of the static and seismic checks at the final sizes. Hole depth = max(static Le, seismic Le, 0.75H cohesive / 1.0H cohesionless) rounded up to 0.1 m.
            </p>
            <div className="tp-band">
              <div><HeightChart result={result} /><Legend items={[...heightLegendA(), ...heightLegendB()]} /></div>
            </div>
          </section>

          <section className="sx-panel bf-full">
            <h3 className="sx-panel-title">7  Detail - embedment (concrete pole lateral) and design actions on the pole</h3>
            <div className="sx-scroll"><table className="sx-table bf-table tp-results">
              <thead>
                <tr>
                  <th className="sx-num">H (m)</th><th className="sx-num">Le static (m)</th><th className="sx-num">Le seismic (m)</th><th className="sx-num">Min. rule (m)</th><th className="sx-num">Le adopted (m)</th>
                  <th className="sx-num">Zbm static (m)</th><th className="sx-num">Zbm seismic (m)</th>
                  <th className="sx-num">M*p GL static</th><th className="sx-num">M*pz static</th><th className="sx-num">M*p GL seismic</th><th className="sx-num">M*pz seismic</th>
                  <th className="sx-num">V* static (kN)</th><th className="sx-num">V* seismic (kN)</th><th>Solver</th>
                </tr>
              </thead>
              <tbody>
                {result.rows.map((r) => (
                  <tr key={r.H}>
                    <td className="bf-calc">{f(r.H)}</td>
                    <td className="bf-calc">{f(r.embed.LeS)}</td><td className="bf-calc">{f(r.embed.LeE)}</td>
                    <td className="bf-calc">{f(r.embed.minRule)}</td><td className="bf-calc">{f(r.embed.LeAdopted)}</td>
                    <td className="bf-calc">{f(r.embed.ZbmS)}</td><td className="bf-calc">{f(r.embed.ZbmE)}</td>
                    <td className="bf-calc">{f(r.embed.MglS)}</td><td className="bf-calc">{f(r.embed.MpzS)}</td>
                    <td className="bf-calc">{f(r.embed.MglE)}</td><td className="bf-calc">{f(r.embed.MpzE)}</td>
                    <td className="bf-calc">{f(r.embed.VS)}</td><td className="bf-calc">{f(r.embed.VE)}</td>
                    <td className={statusClass(r.solverOk ? 'OK' : 'CHECK')}>{r.solverOk ? 'OK' : 'CHECK'}</td>
                  </tr>
                ))}
              </tbody>
            </table></div>
            <p className="sx-note">
              Le = embedment of the pole in the concrete-filled hole below ground level (equilibrium of foundation rotation, guide App. D). M*p = moment at ground level;
              M*pz = maximum moment below ground (at Zbm). Values are for the pass-2 hole Ø of table 6.
            </p>
          </section>

          <section className="sx-panel bf-full">
            <h3 className="sx-panel-title">8  Detail - timber rail check (lowest rail at the base of the wall)</h3>
            <div className="sx-scroll"><table className="sx-table bf-table tp-results">
              <thead>
                <tr>
                  <th className="sx-num">H (m)</th><th>Rail size</th><th className="sx-num">p* static (kPa)</th><th className="sx-num">p* seismic (kPa)</th>
                  <th className="sx-num">M* static (kNm)</th><th className="sx-num">M* seism. (kNm)</th><th className="sx-num">V* static (kN)</th><th className="sx-num">V* seism. (kN)</th>
                  <th className="sx-num">Bending static</th><th className="sx-num">Bending seismic</th><th className="sx-num">Shear (max)</th>
                  <th className="sx-num">δ total (mm)</th><th className="sx-num">δ / limit</th><th>Status</th>
                </tr>
              </thead>
              <tbody>
                {result.rows.map((r) => (
                  <tr key={r.H}>
                    <td className="bf-calc">{f(r.H)}</td><td className="bf-calc">{r.rails.label}</td>
                    <td className="bf-calc">{f(r.rails.pS)}</td><td className="bf-calc">{f(r.rails.pE)}</td>
                    <td className="bf-calc">{f(r.rails.Ms)}</td><td className="bf-calc">{f(r.rails.Me)}</td>
                    <td className="bf-calc">{f(r.rails.Vs)}</td><td className="bf-calc">{f(r.rails.Ve)}</td>
                    <td className={overClass(r.rails.uBendS)}>{f(r.rails.uBendS)}</td>
                    <td className={overClass(r.rails.uBendE)}>{f(r.rails.uBendE)}</td>
                    <td className={overClass(r.rails.uShear)}>{f(r.rails.uShear)}</td>
                    <td className="bf-calc">{f(r.rails.delta)}</td>
                    <td className={overClass(r.rails.uDefl)}>{f(r.rails.uDefl)}</td>
                    <td className={statusClass(r.rails.status)}>{r.rails.status}</td>
                  </tr>
                ))}
              </tbody>
            </table></div>
            <p className="sx-note">
              {state.values.roundRails === 'Yes'
                ? 'Round timber rails (service pipe bridge): the smallest listed Ø that passes. '
                : `Sawn rails ${state.values.railH}×${state.values.railT} mm, 1 or 2 per level, span = Sp. Two rails share the load (capacity and stiffness × 2, no composite action). `}
              Lowest rail: pressure at depth H including surcharge, water and the αa / αq factors, over the tributary height; span L = Sp; M = w·L²/c.
              Deflection = unfactored static pressure × (1 + j2) against the limit L/{state.values.deflLimit} = {f(result.capacities.rail.limit)} mm.
            </p>
          </section>

          <div className="tp-two">
            <Panel title="5  Detail at the selected height (embedment and pole actions, base hole Ø)">
              {detail && d && (
                <>
                  <p className="sx-note">{`Selected H = ${f(detail.H)} m; Dc = ${detail.Dc} mm`}</p>
                  <PairTable lines={[
                    { label: 'Depth to rotation point, Zo', unit: 'm', s: f(detail.S.Zo), e: f(detail.E.Zo) },
                    { label: 'Min. embedment from equilibrium, Le,min', unit: 'm', s: f(detail.S.Le), e: f(detail.E.Le) },
                    { label: 'Minimum per App. A.1 (0.75H / 1.0H)', unit: 'm', s: f(detail.minApp), e: f(detail.minApp) },
                    { label: 'Adopted embedment Le = max of all', unit: 'm', s: f(detail.LeAdopted), e: f(detail.LeAdopted) },
                    { label: 'Depth of max. moment (zero shear), Zbm', unit: 'm', s: f(detail.S.Zbm), e: f(detail.E.Zbm) },
                    { label: 'Design shear at GL, V*p', unit: 'kN', s: f(detail.S.Vgl), e: f(detail.E.Vgl) },
                    { label: 'Design moment at GL, M*p', unit: 'kNm', s: f(detail.S.Mgl), e: f(detail.E.Mgl) },
                    { label: 'Max. design moment below GL, M*pz', unit: 'kNm', s: f(detail.S.Mpz), e: f(detail.E.Mpz) },
                    { label: 'Solver convergence', s: detail.S.ok ? 'OK' : 'CHECK', e: detail.E.ok ? 'OK' : 'CHECK' },
                  ]} />
                  <PairTable cols={['Value', '']} lines={[
                    { label: 'Guide §8.7 rule of thumb (low seismicity)', unit: 'm', s: f(detail.ruleOfThumb), e: '' },
                    { label: 'Adopted Le + 25% (seismic displacement, §6.3)', unit: 'm', s: f(detail.LePlus25), e: '' },
                    { label: 'Embedment-to-height ratio Le / H', s: f(detail.LeOverH), e: '' },
                  ]} />
                  <p className="sx-note">
                    Guide §6.3: a 25% increase in embedment cuts permanent seismic displacement by roughly half - consider it in higher seismicity zones or where displacement matters.
                    Embedment is the equilibrium minimum, not displacement-controlled.
                  </p>
                </>
              )}
            </Panel>

            <Panel title="3  Derived parameters">
              {d && (
                <PairTable lines={[
                  { label: 'Analysis type', s: d.S.type, e: d.E.type },
                  { label: 'β = −Ωw (wall angle from vertical)', unit: 'deg', s: f(d.S.beta + 0), e: f(d.E.beta + 0) },
                  { label: 'θ = atan(kh)', unit: 'deg', s: f(d.S.theta), e: f(d.E.theta) },
                  { label: 'Kah / Kaeh – backfill (block 1)', s: f(d.S.Ka1), e: f(d.E.Ka1) },
                  { label: 'Kaqh / Kaqeh – surcharge (block 3)', s: f(d.S.Kaq), e: f(d.E.Kaq) },
                  { label: 'Kah / Kaeh – founding soil behind pole (block 2)', s: f(d.S.Ka2), e: f(d.E.Ka2) },
                  { label: 'Kah / Kaeh – founding soil in front (block 4)', s: f(d.S.Ka4), e: f(d.E.Ka4) },
                  { label: 'Kph / Kpeh – passive, founding soil (blocks 5, 6)', s: f(d.S.Kp), e: f(d.E.Kp) },
                  { label: 'γf-w effective founding γ', unit: 'kN/m³', s: f(d.S.gammaFw), e: f(d.E.gammaFw) },
                  { label: 'hw / H applied', s: f(d.S.hwRatio), e: f(d.E.hwRatio) },
                  { label: "Cohesion term c' or su", unit: 'kPa', s: f(d.S.c), e: f(d.E.c) },
                  { label: 'Zt effective', unit: 'm', s: f(d.S.Zt), e: f(d.E.Zt) },
                  { label: 'λ5 taper ratio, block 5', s: f(d.S.lam5), e: f(d.E.lam5) },
                  { label: 'PRM6 pressure reduction, block 6', s: f(d.S.prm6), e: f(d.E.prm6) },
                  { label: 'Φp passive reduction factor', s: f(d.S.phiP), e: f(d.E.phiP) },
                  { label: 'ω* = αD·ωD + αL·ωL', unit: 'kPa', s: f(d.S.omega), e: f(d.E.omega) },
                  { label: 'Minimum embedment factor × H (App. A.1)', s: f(d.S.minEmbed), e: f(d.E.minEmbed) },
                  { label: 'Dc1 – base hole Ø: size ≥ max(first, Sp/6)', unit: 'mm', s: f(d.Dc1), e: f(d.Dc1) },
                ]} />
              )}
            </Panel>
          </div>

          <div className="tp-two">
            <Panel title="4  Timber section capacities by size">
              <p className="sx-note">
                {`fbpd = k21·k22·k23·fbp = ${f(result.capacities.fbpd)} MPa; fspd = k21·k22·k23·fsp = ${f(result.capacities.fspd)} MPa. φ·k1 included.`}
              </p>
              <div className="sx-scroll"><table className="sx-table bf-table tp-results">
                <thead>
                  <tr>
                    <th className="sx-num">{d?.square ? 'Post b (mm)' : 'Pole Ø (mm)'}</th><th className="sx-num">Zp (10⁶ mm³)</th>
                    <th className="sx-num">ΦMn static (kNm)</th><th className="sx-num">ΦMn seism. (kNm)</th>
                    <th className="sx-num">ΦVn static (kN)</th><th className="sx-num">ΦVn seism. (kN)</th>
                  </tr>
                </thead>
                <tbody>
                  {result.capacities.poles.map((p) => (
                    <tr key={p.size}>
                      <td className="bf-calc">{p.size}</td><td className="bf-calc">{f(p.Zp)}</td>
                      <td className="bf-calc">{f(p.MnS)}</td><td className="bf-calc">{f(p.MnE)}</td>
                      <td className="bf-calc">{f(p.VnS)}</td><td className="bf-calc">{f(p.VnE)}</td>
                    </tr>
                  ))}
                </tbody>
              </table></div>
            </Panel>
            <Panel title="Rails - section capacities">
              <PairTable lines={[
                { label: `Base sawn rail ${result.capacities.rail.label} (n = 1): section modulus Z`, unit: '10³ mm³', s: f(result.capacities.rail.Z), e: f(result.capacities.rail.Z) },
                { label: 'Second moment of area I', unit: '10⁶ mm⁴', s: f(result.capacities.rail.I), e: f(result.capacities.rail.I) },
                { label: 'Shear area Av = 2/3·h·t', unit: '10³ mm²', s: f(result.capacities.rail.Av), e: f(result.capacities.rail.Av) },
                { label: "Design bending / shear strength f'b,d | f's,d", unit: 'MPa', s: f(result.capacities.rail.fbd), e: f(result.capacities.rail.fsd) },
                { label: 'ΦMn rail = φ·k1·f′b,d·Z', unit: 'kNm', s: f(result.capacities.rail.MnS), e: f(result.capacities.rail.MnE) },
                { label: 'ΦVn rail = φ·k1·f′s,d·Av', unit: 'kN', s: f(result.capacities.rail.VnS), e: f(result.capacities.rail.VnE) },
                { label: 'Tributary height (sawn)', unit: 'mm', s: f(result.capacities.rail.trib), e: f(result.capacities.rail.trib) },
                { label: 'Moment coefficient c (M = w·L²/c) | shear coefficient k', s: f(result.capacities.rail.cM), e: f(result.capacities.rail.cV) },
                { label: 'Deflection coefficient | limit', unit: 'mm', s: f(result.capacities.rail.cD), e: f(result.capacities.rail.limit) },
              ]} cols={['Static | first', 'Seismic | second']} />
              <div className="sx-scroll"><table className="sx-table bf-table tp-results">
                <thead>
                  <tr><th className="sx-num">Round Ø (mm)</th><th className="sx-num">Z (10³ mm³)</th><th className="sx-num">I (10⁶ mm⁴)</th><th className="sx-num">ΦMn st.</th><th className="sx-num">ΦMn se.</th><th className="sx-num">ΦVn st.</th><th className="sx-num">ΦVn se.</th></tr>
                </thead>
                <tbody>
                  {result.capacities.roundRails.map((r) => (
                    <tr key={r.size}>
                      <td className="bf-calc">{r.size}</td><td className="bf-calc">{f(r.Z)}</td><td className="bf-calc">{f(r.I)}</td>
                      <td className="bf-calc">{f(r.MnS)}</td><td className="bf-calc">{f(r.MnE)}</td>
                      <td className="bf-calc">{f(r.VnS)}</td><td className="bf-calc">{f(r.VnE)}</td>
                    </tr>
                  ))}
                </tbody>
              </table></div>
            </Panel>
          </div>

          <Panel title="Check against the guide App. F worked example (Sp = 1.2 m, H = 2.5 m, default inputs)">
            <div className="sx-scroll"><table className="sx-table bf-table tp-results">
              <thead><tr><th>Quantity</th><th>Unit</th><th className="sx-num">Guide</th><th className="sx-num">Tool</th><th className="sx-num">Δ</th></tr></thead>
              <tbody>
                {guide.map((g) => (
                  <tr key={g.label}>
                    <Label>{g.label}</Label><td className="sx-unit">{g.unit}</td>
                    <td className="bf-calc">{f(g.guide)}</td><td className="bf-calc">{f(g.value)}</td><td className="bf-calc">{f(g.value - g.guide)}</td>
                  </tr>
                ))}
              </tbody>
            </table></div>
            <p className="sx-note">
              The guide values are typed from SESOC v1.2 App. F (pp. 63-64). This check always uses the workbook's default inputs with Sp = 1.2 m and H = 2.5 m, so it does not depend on the current inputs.
              The differences are rounding in the guide.
            </p>
          </Panel>
        </>
      )}

      <Panel title="9  Notes, assumptions and references">
        <ol className="tp-notes">
          {NOTES.map((n) => (<li key={n.slice(0, 24)}>{n}</li>))}
        </ol>
      </Panel>
    </div>
  );
}
