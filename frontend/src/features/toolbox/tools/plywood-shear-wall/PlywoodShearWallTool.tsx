// Plywood shear wall, capacity-designed (PDE / CPE) check, laid out like the
// SED_Plywood_Shear_Wall_Check workbook: design inputs, summary of checks, the wall and
// deformed-shape diagrams, then Steps 1 to 7 with the BRANZ equation and a live substitution
// for every line.
//
// Yellow cells are inputs, everything else is calculated. Inputs and the summary of checks
// are together at the top; the step-by-step calculation follows below.

import { Fragment, useMemo, useState, type ReactNode } from 'react';
import { Check, Copy, RotateCcw } from 'lucide-react';

import { gridKeyDown } from '../../gridKeyDown';
import { useToolCheckInputs, useToolState, type ToolProps } from '../../useToolState';
import { Label, NumCell, SelCell, f } from '../../sheetCells';
import { parseNumber } from '../../units';
import '../beam-fea/beam-fea.css';
import { DeformChart, WallChart, deformLegend, wallLegend } from './PlywoodDiagrams';
import {
  isPlywoodError, solvePlywood,
  type CalcRow, type PlywoodInput, type PlywoodResult,
} from './plywoodCalc';
import {
  CPE_ROWS, FIELDS, GEOMETRY_ROWS, LOAD_ROWS, MATERIAL_ROWS, PDE_ROWS,
  defaultValues, type FieldValues, type InputRow,
} from './plywoodFields';
import './plywood-shear-wall.css';

// ---------------------------------------------------------------------------
// State
// ---------------------------------------------------------------------------

interface State { ref: string; values: FieldValues }

const DEFAULT_REF = 'W1 - example wall';
const defaultState = (): State => ({ ref: DEFAULT_REF, values: defaultValues() });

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
      return { ref: typeof saved.ref === 'string' ? saved.ref : base.ref, values };
    }
  } catch {
    // Fall through to the defaults.
  }
  return defaultState();
}

/** Typed numbers only get a row index among themselves, so the arrow keys never skip. */
const NUM_INDEX = new Map(FIELDS.filter((fd) => !fd.options).map((fd, k) => [fd.key, k]));

function firstProblem(values: FieldValues): string | null {
  for (const fd of FIELDS) {
    if (!Number.isFinite(parseNumber(values[fd.key]))) {
      return `Cell ${fd.symbol ? `${fd.symbol} (${fd.label.toLowerCase()})` : fd.label.toLowerCase()} is empty or not a number.`;
    }
  }
  return null;
}

const buildInput = (values: FieldValues): PlywoodInput =>
  Object.fromEntries(FIELDS.map((fd) => [fd.key, parseNumber(values[fd.key])])) as unknown as PlywoodInput;

// ---------------------------------------------------------------------------
// Static text from the workbook
// ---------------------------------------------------------------------------

const CLAUSES: [string, string, string, string][] = [
  ['3.3.1.2.1', 'Horizontal force on each level', 'Eq 3.12', 'Step 1'],
  ['3.3.1.2.2', 'Overturning moment', 'Eq 3.13', 'Step 1'],
  ['3.3.1.2.3', 'Shear flow demand', 'Eq 3.14', 'Step 1'],
  ['3.3.1.2.4', 'Chord forces (tension / compression)', 'Eq 3.15', 'Step 1'],
  ['3.3.1.3.1', 'Fastener (PDE) capacity', 'Eq 3.16', 'Step 2, Step 3'],
  ['3.3.1.3.2', 'Plywood sheathing capacity', 'Eq 3.17', 'Step 4.1'],
  ['3.3.1.3.3', 'Chord tension / compression capacity', 'Eq 3.18, 3.19', 'Step 4.2, 4.3'],
  ['3.3.1.3.4', 'Bearing perpendicular to grain', 'Eq 3.20', 'Step 4.4'],
  ['3.3.1.3.5-6', 'Hold-down, anchor, shear connection', 'manufacturer / 3.16', 'Step 4.5 - 4.9'],
  ['3.3.1.4', 'Wall deformation: six components D1..D6', 'Eq 3.21', 'Step 5'],
  ['3.3.1.4.1-3', 'Flexure D1, D2; panel shear D3; fastener slip D4', 'Eq 3.22 - 3.29', 'Step 5.2'],
  ['3.3.1.4.4-5', 'Anchorage rotation D5; cumulative rotation D6', 'Eq 3.30 - 3.40', 'Step 5.1, 5.2'],
  ['3.3.2.1-3', 'Equivalent stick model: Eeq, Geq, Ktheta', 'Eq 3.41 - 3.43', 'Step 7'],
];

const METHOD_NOTES = [
  'Fastener capacity (Eq 3.16) includes k1.k13.k14.k16.k17 (k16 = 1.1 for plywood).',
  'Plywood shear (Eq 3.17) includes the 2/3 factor and k1.k12.g19, with t = total thickness of all faces.',
  'Chord and bearing capacities use the BRANZ factor sets: tension k1.k4.k6, compression k1.k4.k6.k12, bearing k1.k4.k6.k7 (Eq 3.18 - 3.20).',
  'Chord forces follow Eq 3.15 (T = C = M/l_c). Gravity is optional (switch) because BRANZ Eq 3.15 does not include it; l_c is centre-to-centre of chords.',
  'Deformation uses the six BRANZ components D1 flexure (V), D2 flexure (M), D3 panel shear, D4 fastener slip, D5 anchorage rotation, D6 cumulative rotation (Eq 3.21 - 3.38).',
  'D4 uses Eq 3.25 / 3.28 with n horizontal and m vertical sheathing joints. K_u = 2/3 K_ser at ULS.',
  'D5 uses K_t (hold-down and anchor in series, Eq 3.34), K_c = E90.A_p/(h_c.xi) with stress spread (Eq 3.33 - 3.37) and K_theta (Eq 3.43); theta is checked against M/K_theta.',
  'Foundation sliding is not one of the six BRANZ components and is not in the deformation; the base shear connection is still checked for capacity.',
  'Stick-model properties E_eq, G_eq and K_theta (Eq 3.41 - 3.43) are reported, with a check that Eq 3.42 reproduces D3 + D4.',
];

const ASSUMPTIONS = [
  'Eq 3.13 as printed in the guide is typeset ambiguously. This tool takes M_i = V_i.h_i + M_top, where M_top is the moment delivered to the wall top from levels above (0 for a single or top storey). D1 covers the wall own shear; D2 covers M_top.',
  'Overstrength scaling assumes upper and lower levels also reach overstrength (M_top and Theta scaled by r = V_o/V*).',
  'All strengths, stiffnesses, factors and connector data are placeholders. Mean E and mean G are used for deflections (BRANZ p. 43). Replace with project values.',
  'Fastener slip limit e_lim and overstrength factor lambda_o must come from tests or the applicable standard. Wall yield displacement D_y is estimated by linear scaling.',
  'Not covered: out-of-plane effects, sheathing buckling, openings, plate splice detailing, concrete anchor design (edge distance, strength), serviceability limits.',
];

// ---------------------------------------------------------------------------
// Pieces
// ---------------------------------------------------------------------------

const statusClass = (s: string | undefined) => (s === 'OK' ? 'bf-ok' : s === 'NG' ? 'bf-fail' : 'bf-label');

function InputTable({
  rows, values, result, onChange,
}: {
  rows: InputRow[]; values: FieldValues; result: PlywoodResult | null; onChange: (key: keyof PlywoodInput, v: string) => void;
}) {
  return (
    <div className="sx-scroll"><table className="sx-table bf-table pw-inputs">
      <thead>
        <tr>
          <th className="sx-rownum">#</th><th>Description</th><th>Symbol</th>
          <th className="sx-num">Value</th><th>Unit</th><th>Basis / note</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((row, k) => {
          if (row.kind === 'group') {
            return <tr key={k} className="sx-group"><td colSpan={6}>{row.title}</td></tr>;
          }
          if (row.kind === 'calc') {
            return (
              <tr key={k}>
                <td className="sx-rownum">=</td>
                <Label>{row.label}</Label>
                <td className="sx-sym">{row.symbol}</td>
                <td className="bf-calc">{result ? f(result[row.get]) : '-'}</td>
                <td className="sx-unit">{row.unit}</td>
                <td className="bf-note">{[row.basis, row.note].filter(Boolean).join(' - ')}</td>
              </tr>
            );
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
                <NumCell value={values[fd.key]} row={NUM_INDEX.get(fd.key)} col="pw" onChange={(v) => onChange(fd.key, v)} />
              )}
              <td className="sx-unit">{fd.unit}</td>
              <td className="bf-note">{[fd.basis, fd.note].filter(Boolean).join(' - ')}</td>
            </tr>
          );
        })}
      </tbody>
    </table></div>
  );
}

function StepTable({ rows }: { rows: CalcRow[] }) {
  return (
    <div className="sx-scroll"><table className="sx-table bf-table pw-steps">
      <thead>
        <tr>
          <th>Ref</th><th>Description</th><th>Symbol</th><th>Equation (BRANZ)</th>
          <th>Substitution (live values)</th><th className="sx-num">Result</th><th>Unit</th><th>Note</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r, k) => (
          <tr key={k} className={r.status ? 'pw-check' : undefined}>
            <td className="pw-ref">{r.ref}</td>
            <Label>{r.label}</Label>
            <td className="sx-sym">{r.symbol}</td>
            <td className="pw-eq">{r.eq}</td>
            <td className="pw-sub">{r.sub}</td>
            <td className="bf-calc">{f(r.value)}</td>
            {r.status ? (
              <td className={statusClass(r.status)}>{r.status}</td>
            ) : (
              <td className="sx-unit">{r.unit}</td>
            )}
            <td className="bf-note">{r.note ?? ''}</td>
          </tr>
        ))}
      </tbody>
    </table></div>
  );
}

function Panel({ title, children, note }: { title: ReactNode; children: ReactNode; note?: string }) {
  return (
    <section className="sx-panel bf-full">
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

// ---------------------------------------------------------------------------
// The tool
// ---------------------------------------------------------------------------

export default function PlywoodShearWallTool({ storageKey }: ToolProps) {
  const [state, setState] = useToolState(storageKey, loadState);
  const [copied, setCopied] = useState(false);

  const setValue = (key: keyof PlywoodInput, v: string) =>
    setState((s) => ({ ...s, values: { ...s.values, [key]: v } }));

  const problem = useMemo(() => firstProblem(state.values), [state.values]);
  const input = useMemo(() => buildInput(state.values), [state.values]);
  const outcome = useMemo(
    () => (problem ? { error: problem } : solvePlywood(input)),
    [input, problem],
  );
  const result: PlywoodResult | null = isPlywoodError(outcome) ? null : outcome;
  useToolCheckInputs(state, result !== null);
  const errText = isPlywoodError(outcome) ? outcome.error : '';

  const reset = () => setState(defaultState());

  const copy = async () => {
    if (!result) return;
    const v = result.v;
    const lines = [
      `Plywood shear wall - ${state.ref} (BRANZ capacity-designed PDE / CPE check)`,
      `Overall: ${result.overall}`,
      ...result.summary.map((x) => `${x.no}. ${x.label}: util ${f(x.util)} ${x.status}  [${x.clause}, ${x.step}]`),
      `Demand: V* = ${f(input.V)} kN, v* = ${f(v.vstar)} kN/m, M_i = ${f(v.Mi)} kNm, T* = ${f(v.Tstar)} kN, C* = ${f(v.Cstar)} kN`,
      `Overstrength: v_o = ${f(v.vo)} kN/m, V_o = ${f(v.Vo)} kN, r = ${f(v.r)}, T_o = ${f(v.To)} kN, C_o = ${f(v.Co)} kN`,
      `Deformation: D_design = ${f(v.Dtot)} mm, D_ULS = ${f(v.Itot)} mm (D4 slip ${f(v.I4)} mm), e_n,u = ${f(v.enu)} mm`,
      `Drift capacity D_cap = ${f(v.Dcap)} mm, D_y = ${f(v.Dy)} mm, mu_cap = ${f(v.mucap)}`,
    ];
    try {
      await navigator.clipboard.writeText(lines.join('\n'));
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      // Clipboard can be blocked.
    }
  };

  const failing = result ? result.summary.filter((x) => x.status === 'NG').length : 0;

  return (
    <div onKeyDown={gridKeyDown}>
      <div className="sx-toolbar">
        <label className="sx-field">
          Wall ref
          <input
            className="sx-select"
            style={{ minWidth: 200 }}
            value={state.ref}
            spellCheck={false}
            onChange={(e) => setState((s) => ({ ...s, ref: e.target.value }))}
          />
        </label>
        <span className="sx-panel-actions" style={{ marginLeft: 'auto' }}>
          <button type="button" className="sx-btn" onClick={copy} disabled={!result} title="Copy the results as text">
            {copied ? <Check size={13} /> : <Copy size={13} />}
            {copied ? 'Copied' : 'Copy results'}
          </button>
          <button type="button" className="sx-btn" onClick={reset} title="Back to the example wall">
            <RotateCcw size={13} />
            Reset
          </button>
        </span>
      </div>
      <p className={`sx-note ${result ? '' : 'sx-error'}`} role="status" style={{ border: '1px solid var(--sx-grid)', borderTop: 0 }}>
        {result
          ? `${result.overall}${failing ? ` - ${failing} check${failing === 1 ? '' : 's'} not met` : ''}. Units: kN, mm, MPa. Capacity-designed to BRANZ Multi-Storey LTF Engineering Design 3.3.1.2 - 3.3.2.3; all material and connector data are placeholders to replace.`
          : errText}
      </p>

      {/* ---------------- top: inputs left, checks and diagrams right ---------------- */}
      <div className="pw-top">
        <div className="sx-stack">
          <section className="sx-panel">
            <h3 className="sx-panel-title">1  Design inputs - wall geometry</h3>
            <InputTable rows={GEOMETRY_ROWS} values={state.values} result={result} onChange={setValue} />
          </section>
          <section className="sx-panel">
            <h3 className="sx-panel-title">2  Design inputs - loads and drift</h3>
            <InputTable rows={LOAD_ROWS} values={state.values} result={result} onChange={setValue} />
          </section>
          <section className="sx-panel">
            <h3 className="sx-panel-title">3  Design inputs - materials, modification and capacity factors</h3>
            <InputTable rows={MATERIAL_ROWS} values={state.values} result={result} onChange={setValue} />
          </section>
        </div>

        <div className="sx-stack">
          <section className="sx-panel">
            <h3 className="sx-panel-title">Summary of checks</h3>
            {result ? (
              <>
                <div className="sx-scroll"><table className="sx-table bf-table pw-summary">
                  <thead>
                    <tr>
                      <th className="sx-rownum">#</th><th>Check</th><th>BRANZ clause / equation (step)</th>
                      <th className="sx-num">Util.</th><th>Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {result.summary.map((x) => (
                      <tr key={x.no}>
                        <td className="sx-rownum">{x.no}</td>
                        <Label>{x.label}</Label>
                        <td className="bf-note">{x.clause} ({x.step})</td>
                        <td className="bf-calc">{f(x.util)}</td>
                        <td className={statusClass(x.status)}>{x.status}</td>
                      </tr>
                    ))}
                  </tbody>
                </table></div>
                <p className={`bf-pass-bar ${result.allOk ? 'bf-ok' : 'bf-fail'}`}>OVERALL RESULT: {result.overall}</p>
              </>
            ) : (
              <p className="sx-note sx-error">{errText}</p>
            )}
          </section>

          <section className="sx-panel">
            <h3 className="sx-panel-title">
              Wall frame, mid-studs and applied loads
              <span className="bf-chart-title">{state.ref}</span>
            </h3>
            {result ? <WallChart input={input} result={result} /> : <p className="sx-note sx-error">{errText}</p>}
            {result && <Legend items={wallLegend(input, result)} />}
          </section>

          <section className="sx-panel">
            <h3 className="sx-panel-title">
              Deformed shape: D1 to D6 and overall (ULS)
              <span className="bf-chart-title">{state.ref}</span>
            </h3>
            {result ? <DeformChart input={input} result={result} /> : <p className="sx-note sx-error">{errText}</p>}
            {result && <Legend items={deformLegend(input, result)} />}
            <p className="sx-note">
              Each component is drawn magnified so that none exceeds 10 % of the wall height (factor in brackets);
              the green and red outlines are the overall shape at design level and ULS, magnified by the factor in input 63.
            </p>
          </section>
        </div>
      </div>

      <div className="bf-two">
        <section className="sx-panel">
          <h3 className="sx-panel-title">4  Design inputs - PDE sheathing fasteners</h3>
          <InputTable rows={PDE_ROWS} values={state.values} result={result} onChange={setValue} />
        </section>
        <section className="sx-panel">
          <h3 className="sx-panel-title">5  Design inputs - CPE connectors and options</h3>
          <InputTable rows={CPE_ROWS} values={state.values} result={result} onChange={setValue} />
        </section>
      </div>

      {result && (
        <>
          <Panel title="Step 1  Wall demand (BRANZ 3.3.1.2)">
            <StepTable rows={result.step1} />
          </Panel>
          <Panel title="Step 2  Design of PDE (sheathing fasteners) at design level (BRANZ 3.3.1.3.1)">
            <StepTable rows={result.step2} />
          </Panel>
          <Panel title="Step 3  Overstrength shear flow and CPE demands">
            <StepTable rows={result.step3} />
          </Panel>
          <Panel
            title="Step 4  Capacity-protected elements: design capacity against overstrength demand (BRANZ 3.3.1.3.2 - 3.3.1.3.6)"
          >
            <StepTable rows={result.step4} />
          </Panel>
          <Panel title="Step 5.1  Stiffness and rotation parameters (BRANZ 3.3.1.4)">
            <StepTable rows={result.step51} />
          </Panel>

          <Panel
            title="Step 5.2  Six deformation components  D = D1 + D2 + D3 + D4 + D5 + D6  (Eq 3.21)"
            note="Scale G: components 1, 2, 3 and 6 are scaled by r = V_o/V*; D4 additionally by K_ser/K_u = 1.5 (BRANZ: K_u = 2/3 K_ser for elastic ULS components); D5 is recomputed at T_o, C_o. The ULS demand column: D4 is the fastener slip needed to reach the ULS drift demand (inelastic, only the fasteners yield); all other components stay elastic (capacity protected)."
          >
            <div className="sx-scroll"><table className="sx-table bf-table pw-steps">
              <thead>
                <tr>
                  <th>Ref</th><th>Component (top-of-wall displacement)</th><th>Equation (BRANZ)</th>
                  <th>Substitution (design level, live values)</th>
                  <th className="sx-num">D design (K_ser) mm</th><th className="sx-num">Scale to ULS</th>
                  <th className="sx-num">D ULS elastic mm</th><th className="sx-num">D ULS demand mm</th>
                  <th className="sx-num">Share of ULS</th>
                </tr>
              </thead>
              <tbody>
                {[...result.deform, result.deformTotal].map((d, k) => {
                  const total = k === result.deform.length;
                  return (
                    <tr key={d.label} className={total ? 'pw-check' : undefined}>
                      <td className="pw-ref">{d.ref}</td>
                      <Label>{d.label}</Label>
                      <td className="pw-eq">{d.eq}</td>
                      <td className="pw-sub">{d.sub}</td>
                      <td className="bf-calc">{f(d.design)}</td>
                      <td className="bf-calc">{f(d.scale)}</td>
                      <td className="bf-calc">{f(d.uls)}</td>
                      <td className="bf-calc">{f(d.demand)}</td>
                      <td className="bf-calc">{f(d.share)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table></div>
          </Panel>

          <Panel title="Step 6  Fastener (PDE) deformation demand and ductility checks">
            <StepTable rows={result.step6} />
          </Panel>
          <Panel title="Step 7  Equivalent stick model properties (BRANZ 3.3.2.1 - 3.3.2.3, for numerical modelling)">
            <StepTable rows={result.step7} />
          </Panel>

          <Panel title="BRANZ clause map (Multi-Storey Light Timber-Framed Buildings in NZ - Engineering Design, 3.3.1.2 to 3.3.2.3, pp 39-51)">
            <div className="sx-scroll"><table className="sx-table bf-table pw-clauses">
              <thead><tr><th>Clause</th><th>Content</th><th>Equations</th><th>Implemented in</th></tr></thead>
              <tbody>
                {CLAUSES.map((c) => (
                  <tr key={c[0]}>
                    <td className="bf-label">{c[0]}</td><td>{c[1]}</td><td>{c[2]}</td><td>{c[3]}</td>
                  </tr>
                ))}
              </tbody>
            </table></div>
          </Panel>

          <Panel title="Method notes and assumptions to confirm">
            <Fragment>
              <ol className="pw-notes">{METHOD_NOTES.map((t) => (<li key={t}>{t}</li>))}</ol>
              <h4 className="sx-panel-title" style={{ borderTop: '1px solid var(--sx-grid)' }}>Assumptions to confirm</h4>
              <ol className="pw-notes" style={{ listStyleType: 'lower-alpha' }}>
                {ASSUMPTIONS.map((t) => (<li key={t}>{t}</li>))}
              </ol>
            </Fragment>
          </Panel>
        </>
      )}
    </div>
  );
}
