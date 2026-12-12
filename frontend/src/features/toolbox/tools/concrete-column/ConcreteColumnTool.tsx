// Concrete column design to NZS 3101:Part 1:2006: biaxial N-M capacity with the section
// diagram and the 3D N-M interaction diagram. Laid out like the concrete beam tool: inputs and
// the design summary at the top, drawings beside them, then the numbered calculation steps.
//
// Yellow cells are inputs, everything else is calculated.

import { Fragment, useMemo, useState, type ReactNode } from 'react';
import { Check, Copy, RotateCcw } from 'lucide-react';

import { gridKeyDown } from '../../gridKeyDown';
import { useToolCheckInputs, useToolState, type ToolProps } from '../../useToolState';
import { Label, NumCell, f } from '../../sheetCells';
import { parseNumber } from '../../units';
import '../beam-fea/beam-fea.css';
import '../concrete-beam/concrete-beam.css';
import { SectionChart, sectionLegend } from './ConcreteColumnDiagrams';
import { NMChart3D, type NMChartData, type NMChartPoint } from './NMChart3D';
import {
  isColumnError, isGroup, solveColumn,
  type CalcRow, type Check as CheckStatus, type ColumnInput, type ColumnResult, type SheetRow,
} from './concreteColumnCalc';
import {
  ACTION_ROWS, DESIGN_BASIS, DESIGN_ROWS, FIELDS, MATERIAL_ROWS, SECTION_ROWS,
  defaultValues, type FieldValues, type InputRow,
} from './concreteColumnFields';
import './concrete-column.css';

// ---------------------------------------------------------------------------
// State
// ---------------------------------------------------------------------------

interface State { ref: string; values: FieldValues; surface: 'design' | 'nominal' }

const DEFAULT_REF = 'Column C1';
const defaultState = (): State => ({ ref: DEFAULT_REF, values: defaultValues(), surface: 'design' });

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
          if (typeof v === 'string') values[fd.key] = v;
        });
      }
      return {
        ref: typeof saved.ref === 'string' ? saved.ref : base.ref,
        values,
        surface: saved.surface === 'nominal' ? 'nominal' : 'design',
      };
    }
  } catch {
    // Fall through to the defaults.
  }
  return defaultState();
}

const NUM_INDEX = new Map(FIELDS.map((fd, k) => [fd.key, k]));

function firstProblem(values: FieldValues): string | null {
  for (const fd of FIELDS) {
    if (!Number.isFinite(parseNumber(values[fd.key]))) {
      return `Cell ${fd.symbol ? `${fd.symbol} (${fd.label.toLowerCase()})` : fd.label.toLowerCase()} is empty or not a number.`;
    }
  }
  return null;
}

const buildInput = (values: FieldValues): ColumnInput =>
  Object.fromEntries(FIELDS.map((fd) => [fd.key, parseNumber(values[fd.key])])) as unknown as ColumnInput;

// ---------------------------------------------------------------------------
// Static text
// ---------------------------------------------------------------------------

const NOTES = [
  'Yellow cells are inputs; every calculated line shows its expression and a live substitution. Clause numbers are indicative: confirm them against the licensed NZS 3101:2006.',
  'The capacity method is plane sections with an equivalent rectangular stress block and elastic-plastic steel. The two uniaxial N-M curves come from the neutral axis sweep; concrete displaced by compression bars is deducted so the curves end at N0.',
  'The 3D surface joins the two uniaxial curves at each axial level by the straight line Mx/Mux + My/Muy = 1, which lies inside the true biaxial surface (conservative). The design check uses the same contour.',
  'Design values are the nominal curves scaled by φ, with the axial force cut off at φ·k·N0. Moments are entered as magnitudes and include any second-order and minimum-eccentricity allowance.',
  'x is along the width b and y along the depth h. Mx acts about the x-axis and is resisted over the depth h; My acts about the y-axis and is resisted over the width b.',
  'Only the first quadrant of the surface is drawn; the section is symmetric, so the other quadrants mirror it.',
];

const NOT_COVERED =
  'Slenderness and moment magnification (NZS 3101 Ch. 10), shear and torsion, confinement and anti-buckling ties for ductile plastic regions (Ch. 10, 9.4), capacity design and overstrength actions, lap and development lengths, fire resistance (NZBC Clause C), and durability cover and minimum f\'c tables (Section 3). Check separately. Stirrup size, spacing and grade are drawn but not used in the capacity.';

// ---------------------------------------------------------------------------
// Pieces
// ---------------------------------------------------------------------------

const statusClass = (s: CheckStatus | undefined) =>
  s === 'OK' ? 'bf-ok' : s === 'NOT OK' ? 'bf-fail' : 'cb-muted';

const cell = (v: number | string | null | undefined) =>
  v === null || v === undefined || v === '' ? '' : typeof v === 'number' ? f(v) : v;

function InputTable({
  rows, values, onChange,
}: { rows: InputRow[]; values: FieldValues; onChange: (key: keyof ColumnInput, v: string) => void }) {
  return (
    <div className="sx-scroll"><table className="sx-table bf-table cb-inputs">
      <thead>
        <tr>
          <th className="sx-rownum">#</th><th>Description</th><th>Symbol</th>
          <th className="sx-num">Value</th><th>Unit</th><th>Clause reference</th>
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
              <NumCell value={values[fd.key]} row={NUM_INDEX.get(fd.key)} col="cc" onChange={(v) => onChange(fd.key, v)} />
              <td className="sx-unit">{fd.unit}</td>
              <td className="bf-note">{fd.basis}</td>
            </tr>
          );
        })}
      </tbody>
    </table></div>
  );
}

const StepCols = () => (
  <colgroup>
    {[4, 18, 17, 20, 8, 5, 8, 7, 13].map((w, k) => (<col key={k} style={{ width: `${w}%` }} />))}
  </colgroup>
);

function StepTable({ rows }: { rows: SheetRow[] }) {
  return (
    <div className="sx-scroll"><table className="sx-table bf-table cb-steps">
      <StepCols />
      <thead>
        <tr>
          <th>No.</th><th>Subject / process</th><th>Expression</th><th>Substitution (live values)</th>
          <th className="sx-num">Value</th><th>Unit</th><th className="sx-num">Limit / demand</th><th>Check</th>
          <th>Clause reference (NZS 3101:2006 unless stated)</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r, k) => {
          if (isGroup(r)) {
            return <tr key={k} className="sx-group"><td colSpan={9}>{r.group}</td></tr>;
          }
          const row: CalcRow = r;
          return (
            <tr key={k}>
              <td className="cb-ref">{row.ref}</td>
              <Label>{row.label}</Label>
              <td className="cb-expr">{row.expr}</td>
              <td className="cb-sub">{row.sub}</td>
              <td className="bf-calc">{cell(row.value)}</td>
              <td className="sx-unit">{row.unit}</td>
              <td className="bf-calc">{cell(row.limit)}</td>
              <td className={statusClass(row.check)}>{row.check ?? ''}</td>
              <td className="bf-note cb-clause">{row.clause}</td>
            </tr>
          );
        })}
      </tbody>
    </table></div>
  );
}

function Panel({ title, children }: { title: ReactNode; children: ReactNode }) {
  return (
    <section className="sx-panel bf-full">
      <h3 className="sx-panel-title">{title}</h3>
      {children}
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

/** Control points as drawn: nominal, or φ-scaled with the axial cap in place of N0. */
function chartPoints(result: ColumnResult, phi: number, mode: State['surface']): NMChartPoint[] {
  if (mode === 'nominal') return result.controlPoints.map((p) => ({ name: p.name, short: p.short, N: p.N, Mx: p.Mx, My: p.My }));
  return result.controlPoints.map((p) =>
    p.short === 'N0'
      ? { name: 'Axial cap', short: 'φNmax', N: result.v.phiNnMax, Mx: 0, My: 0 }
      : { name: p.name, short: p.short, N: p.N * phi, Mx: p.Mx * phi, My: p.My * phi });
}

// ---------------------------------------------------------------------------
// The tool
// ---------------------------------------------------------------------------

export default function ConcreteColumnTool({ storageKey }: ToolProps) {
  const [state, setState] = useToolState(storageKey, loadState);
  const [copied, setCopied] = useState(false);

  const setValue = (key: keyof ColumnInput, v: string) =>
    setState((s) => ({ ...s, values: { ...s.values, [key]: v } }));

  const problem = useMemo(() => firstProblem(state.values), [state.values]);
  const input = useMemo(() => buildInput(state.values), [state.values]);
  const outcome = useMemo(
    () => (problem ? { error: problem } : solveColumn(input)),
    [input, problem],
  );
  const result: ColumnResult | null = isColumnError(outcome) ? null : outcome;
  useToolCheckInputs(state, result !== null);
  const errText = isColumnError(outcome) ? outcome.error : '';

  const chart: NMChartData | null = useMemo(() => {
    if (!result) return null;
    const design = state.surface === 'design';
    return {
      surface: design ? result.surfaceDesign : result.surfaceNominal,
      curveX: design ? result.designX : result.nominalX,
      curveY: design ? result.designY : result.nominalY,
      controlPoints: chartPoints(result, input.phi, state.surface),
      design: { N: result.design.N, Mx: result.design.Mx, My: result.design.My, ok: result.design.ok },
    };
  }, [result, input.phi, state.surface]);

  const reset = () => setState(defaultState());

  const copy = async () => {
    if (!result) return;
    const v = result.v;
    const lines = [
      `Concrete column - ${state.ref} (NZS 3101:Part 1:2006)`,
      `Overall: ${result.overall}`,
      ...result.summary.map((x) => `${x.no}. ${x.label}: ${x.value === null ? 'N/A' : typeof x.value === 'number' ? f(x.value) : x.value} ${x.unit} ${x.check}  [${x.clause}]`),
      `Section: b = ${f(input.b)} mm, h = ${f(input.h)} mm, cover c = ${f(input.c)} mm, ${result.bars.length} bars, Ast = ${f(v.Ast)} mm², ρ = ${f(v.rho)} %`,
      `Axial: N0 = ${f(v.N0)} kN, φNn,max = ${f(v.phiNnMax)} kN, Nt = ${f(v.Nt)} kN`,
      `Balanced: Nb = ${f(v.NbX)} kN, Mb,x = ${f(v.MbX)} kN·m; Nb = ${f(v.NbY)} kN, Mb,y = ${f(v.MbY)} kN·m`,
      `At N* = ${f(input.Nstar)} kN: φMux = ${f(v.phiMux)} kN·m, φMuy = ${f(v.phiMuy)} kN·m; Mx* = ${f(input.Mxstar)}, My* = ${f(input.Mystar)}; ratio = ${f(v.ratio)}`,
    ];
    try {
      await navigator.clipboard.writeText(lines.join('\n'));
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      // Clipboard can be blocked.
    }
  };

  const failing = result ? result.summary.filter((x) => x.check === 'NOT OK').length : 0;

  return (
    <div onKeyDown={gridKeyDown}>
      <div className="sx-toolbar">
        <label className="sx-field">
          Column ref
          <input
            className="sx-select"
            style={{ minWidth: 220 }}
            value={state.ref}
            spellCheck={false}
            onChange={(e) => setState((s) => ({ ...s, ref: e.target.value }))}
          />
        </label>
        <label className="sx-field">
          3D surface
          <select
            className="sx-select"
            value={state.surface}
            onChange={(e) => setState((s) => ({ ...s, surface: e.target.value === 'nominal' ? 'nominal' : 'design' }))}
          >
            <option value="design">Design (φ applied, axial cap)</option>
            <option value="nominal">Nominal</option>
          </select>
        </label>
        <span className="sx-panel-actions" style={{ marginLeft: 'auto' }}>
          <button type="button" className="sx-btn" onClick={copy} disabled={!result} title="Copy the results as text">
            {copied ? <Check size={13} /> : <Copy size={13} />}
            {copied ? 'Copied' : 'Copy results'}
          </button>
          <button type="button" className="sx-btn" onClick={reset} title="Back to the example column">
            <RotateCcw size={13} />
            Reset
          </button>
        </span>
      </div>
      <p className={`sx-note ${result ? '' : 'sx-error'}`} role="status" style={{ border: '1px solid var(--sx-grid)', borderTop: 0 }}>
        {result
          ? `${result.overall}${failing ? ` - ${failing} check${failing === 1 ? '' : 's'} not met` : ''}. Units: mm, MPa, kN, kN·m. NZBC B1, NZS 3101:Part 1:2006 (incl. A1-A3), AS/NZS 1170.0`
          : errText}
      </p>

      {/* ---------------- top: inputs left, summary and drawings right ---------------- */}
      <div className="cb-top">
        <div className="sx-stack">
          <section className="sx-panel">
            <h3 className="sx-panel-title">1  Input data - materials</h3>
            <InputTable rows={MATERIAL_ROWS} values={state.values} onChange={setValue} />
          </section>
          <section className="sx-panel">
            <h3 className="sx-panel-title">1  Input data - section and reinforcement</h3>
            <InputTable rows={SECTION_ROWS} values={state.values} onChange={setValue} />
          </section>
          <section className="sx-panel">
            <h3 className="sx-panel-title">1  Input data - design parameters</h3>
            <InputTable rows={DESIGN_ROWS} values={state.values} onChange={setValue} />
          </section>
          <section className="sx-panel">
            <h3 className="sx-panel-title">1  Input data - design actions</h3>
            <InputTable rows={ACTION_ROWS} values={state.values} onChange={setValue} />
          </section>
        </div>

        <div className="sx-stack">
          <section className="sx-panel">
            <h3 className="sx-panel-title">2  Design summary</h3>
            {result ? (
              <>
                <div className="sx-scroll"><table className="sx-table bf-table cb-summary">
                  <thead>
                    <tr>
                      <th className="sx-rownum">#</th><th>Check</th><th>Expression</th><th className="sx-num">Value</th>
                      <th>Unit</th><th>Check</th><th>Clause reference</th>
                    </tr>
                  </thead>
                  <tbody>
                    {result.summary.map((x) => (
                      <tr key={x.no}>
                        <td className="sx-rownum">{x.no}</td>
                        <Label>{x.label}</Label>
                        <td className="bf-note">{x.expr}</td>
                        <td className="bf-calc">{x.value === null ? 'N/A' : cell(x.value)}</td>
                        <td className="sx-unit">{x.unit}</td>
                        <td className={statusClass(x.check)}>{x.check}</td>
                        <td className="bf-note">{x.clause}</td>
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
              Section: reinforcement, stirrups, cover and bar spacing
              <span className="bf-chart-title">{state.ref}</span>
            </h3>
            {result ? <SectionChart input={input} result={result} /> : <p className="sx-note sx-error">{errText}</p>}
            {result && <Legend items={sectionLegend(input, result)} />}
            <p className="sx-note">
              Drawn to scale from the inputs. Bars are spread evenly between the corner bars; the hoop and extra legs
              sit at the cover to stirrup.
            </p>
          </section>
        </div>
      </div>

      <Panel
        title={(
          <>
            3D N-M interaction diagram ({state.surface === 'design' ? 'design' : 'nominal'})
            <span className="bf-chart-title">{state.ref}</span>
          </>
        )}
      >
        {chart ? <NMChart3D data={chart} /> : <p className="sx-note sx-error">{errText}</p>}
        {chart && (
          <Legend
            items={[
              { color: '#d32f2f', text: 'Mx-N curve (y = 0)' },
              { color: '#1565c0', text: 'My-N curve (x = 0)' },
              { color: '#ff6f00', text: 'Control points' },
              { color: result?.design.ok ? '#2e7d32' : '#c62828', text: `Design action N*, Mx*, My* (${result?.design.ok ? 'inside' : 'outside'} the surface)` },
            ]}
          />
        )}
        <p className="sx-note">
          Surface colour follows N. The surface is the straight-line contour Mx/Mux + My/Muy = 1 at each axial level.
          Drag to orbit, scroll to zoom, right-drag to pan.
        </p>
      </Panel>

      {result && (
        <>
          <Panel title="Control points">
            <div className="sx-scroll"><table className="sx-table bf-table cb-steps">
              <colgroup>{[18, 10, 10, 10, 10, 10, 10, 22].map((w, k) => (<col key={k} style={{ width: `${w}%` }} />))}</colgroup>
              <thead>
                <tr>
                  <th>Control point</th>
                  <th className="sx-num">Nn (kN)</th><th className="sx-num">Mnx (kN·m)</th><th className="sx-num">Mny (kN·m)</th>
                  <th className="sx-num">φNn (kN)</th><th className="sx-num">φMnx (kN·m)</th><th className="sx-num">φMny (kN·m)</th>
                  <th>Description</th>
                </tr>
              </thead>
              <tbody>
                {result.controlPoints.map((p) => {
                  const cap = p.short === 'N0';
                  return (
                    <tr key={p.short}>
                      <Label>{p.name}</Label>
                      <td className="bf-calc">{f(p.N)}</td>
                      <td className="bf-calc">{f(p.Mx)}</td>
                      <td className="bf-calc">{f(p.My)}</td>
                      <td className="bf-calc">{f(cap ? result.v.phiNnMax : p.N * input.phi)}</td>
                      <td className="bf-calc">{f(p.Mx * input.phi)}</td>
                      <td className="bf-calc">{f(p.My * input.phi)}</td>
                      <td className="bf-note">{p.desc}{cap ? '; design value is the capped φNn,max' : ''}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table></div>
          </Panel>

          <Panel title="3  Design basis">
            <div className="sx-scroll"><table className="sx-table bf-table cb-steps">
              <colgroup>{[4, 18, 38, 40].map((w, k) => (<col key={k} style={{ width: `${w}%` }} />))}</colgroup>
              <thead><tr><th>No.</th><th>Subject / process</th><th>Expression</th><th>Clause reference</th></tr></thead>
              <tbody>
                {DESIGN_BASIS.map((d) => (
                  <tr key={d[0]}>
                    <td className="cb-ref">{d[0]}</td><Label>{d[1]}</Label><td>{d[2]}</td><td className="bf-note">{d[3]}</td>
                  </tr>
                ))}
              </tbody>
            </table></div>
          </Panel>

          {result.sections.map((sec) => (
            <Panel key={sec.id} title={sec.title}>
              <StepTable rows={sec.rows} />
            </Panel>
          ))}

          <Panel title="Method notes and items not covered">
            <Fragment>
              <ol className="cb-notes">{NOTES.map((t) => (<li key={t}>{t}</li>))}</ol>
              <h4 className="sx-panel-title" style={{ borderTop: '1px solid var(--sx-grid)' }}>Not covered by this tool</h4>
              <p className="cb-notes" style={{ paddingLeft: 8 }}>{NOT_COVERED}</p>
            </Fragment>
          </Panel>
        </>
      )}
    </div>
  );
}
