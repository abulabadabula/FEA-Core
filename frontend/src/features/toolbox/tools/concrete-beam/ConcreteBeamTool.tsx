// Concrete beam design to NZS 3101:Part 1:2006, laid out like the
// Concrete_Beam_Calc_NZS3101_rev workbook: inputs (section 4), design summary (section 2),
// the cross-section and elevation drawings, then sections 5 to 13 with the clause reference
// and a live substitution for every line.
//
// Yellow cells are inputs, everything else is calculated. Inputs and the summary of checks
// are together at the top; the step-by-step calculation follows below.

import { Fragment, useMemo, useState, type ReactNode } from 'react';
import { Check, Copy, RotateCcw } from 'lucide-react';

import { gridKeyDown } from '../../gridKeyDown';
import { useToolState, type ToolProps } from '../../useToolState';
import { Label, NumCell, SelCell, f } from '../../sheetCells';
import { parseNumber } from '../../units';
import '../beam-fea/beam-fea.css';
import { ElevationChart, SectionChart, sectionLegend } from './ConcreteBeamDiagrams';
import {
  isBeamError, isGroup, solveBeam,
  type BeamInput, type BeamResult, type CalcRow, type Check as CheckStatus, type ClauseStatus, type SheetRow,
} from './concreteBeamCalc';
import {
  ACTION_ROWS, DESIGN_BASIS, FIELDS, GEOMETRY_ROWS, MATERIAL_ROWS, OTHER_ROWS, TEXT_KEYS,
  defaultValues, type FieldValues, type InputRow,
} from './concreteBeamFields';
import './concrete-beam.css';

// ---------------------------------------------------------------------------
// State
// ---------------------------------------------------------------------------

interface Info { location: string; jobNo: string; by: string; checkedBy: string; date: string }
interface State { ref: string; info: Info; values: FieldValues }

const DEFAULT_REF = 'Concrete Edge Beam EB2';
const emptyInfo = (): Info => ({ location: '', jobNo: '', by: '', checkedBy: '', date: '' });
const defaultState = (): State => ({ ref: DEFAULT_REF, info: emptyInfo(), values: defaultValues() });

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
      const info = { ...base.info };
      if (saved.info && typeof saved.info === 'object') {
        (Object.keys(info) as (keyof Info)[]).forEach((k) => {
          const v = (saved.info as unknown as Record<string, unknown>)[k];
          if (typeof v === 'string') info[k] = v;
        });
      }
      return { ref: typeof saved.ref === 'string' ? saved.ref : base.ref, info, values };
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
    if (TEXT_KEYS.includes(fd.key)) continue;
    if (!Number.isFinite(parseNumber(values[fd.key]))) {
      return `Cell ${fd.symbol ? `${fd.symbol} (${fd.label.toLowerCase()})` : fd.label.toLowerCase()} is empty or not a number.`;
    }
  }
  return null;
}

const buildInput = (values: FieldValues): BeamInput =>
  Object.fromEntries(
    FIELDS.map((fd) => [fd.key, TEXT_KEYS.includes(fd.key) ? values[fd.key] : parseNumber(values[fd.key])]),
  ) as unknown as BeamInput;

// ---------------------------------------------------------------------------
// Static text from the workbook
// ---------------------------------------------------------------------------

const NOTES = [
  'Cell colours: yellow fill = input; the calculated columns follow the workbook formulas line by line (section numbers 5 to 13 and row numbers match the sheet).',
  'Clause status: ✓ = clause number cross-checked against a published NZS 3101:2006 implementation (CSI ETABS design manual); ? = carried over from the original sheet or cited from memory - confirm against the licensed standard.',
  'Earthquake action E is entered as the point load P. In the ULS it is combined as G + ψE Q + E; in the SLS deflection and crack checks it is included only when kP = 1.',
  'Design shear is taken at the support (conservative). Tension bars are the bottom bars for a simple beam and the top bars for a cantilever; d is measured to the centroid of the tension steel including an optional 2nd layer.',
  'The flexural ductility checks 8.13 and 8.14 are informative only: they apply to ductile plastic regions, not to a nominally ductile or elastic beam.',
];

const NOT_COVERED =
  "Capacity design / overstrength for ductile plastic hinges (NZS 3101 2.6.5, Ch. 9.4), fire resistance (NZBC Clause C), shear at distance d from the support face, durability cover and minimum f'c tables (Section 3), and stirrup grade (R250 is not an AS/NZS 4671 grade; 300E is current). Check separately.";

// ---------------------------------------------------------------------------
// Pieces
// ---------------------------------------------------------------------------

const statusClass = (s: CheckStatus | undefined) =>
  s === 'OK' || s === 'Not req.' ? 'bf-ok' : s === 'NOT OK' || s === 'Exceeds' ? 'bf-fail' : 'cb-muted';

const cell = (v: number | string | null | undefined) =>
  v === null || v === undefined || v === '' ? '' : typeof v === 'number' ? f(v) : v;

const ClauseMark = ({ st }: { st: ClauseStatus }) => (
  <td className={`cb-st ${st === '✓' ? 'cb-confirmed' : ''}`} title={st === '✓' ? 'Clause cross-checked' : st === '?' ? 'Confirm against the licensed standard' : undefined}>{st}</td>
);

function InputTable({
  rows, values, onChange,
}: { rows: InputRow[]; values: FieldValues; onChange: (key: keyof BeamInput, v: string) => void }) {
  return (
    <div className="sx-scroll"><table className="sx-table bf-table cb-inputs">
      <thead>
        <tr>
          <th className="sx-rownum">#</th><th>Description</th><th>Symbol</th>
          <th className="sx-num">Value</th><th>Unit</th><th>Clause reference</th><th title="Clause status">Cl.</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((row, k) => {
          if (row.kind === 'group') {
            return <tr key={k} className="sx-group"><td colSpan={7}>{row.title}</td></tr>;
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
                <NumCell value={values[fd.key]} row={NUM_INDEX.get(fd.key)} col="cb" onChange={(v) => onChange(fd.key, v)} />
              )}
              <td className="sx-unit">{fd.unit}</td>
              <td className="bf-note">{fd.basis}</td>
              <ClauseMark st={fd.st} />
            </tr>
          );
        })}
      </tbody>
    </table></div>
  );
}

function StepTable({ rows }: { rows: SheetRow[] }) {
  return (
    <div className="sx-scroll"><table className="sx-table bf-table cb-steps">
      <thead>
        <tr>
          <th>No.</th><th>Subject / process</th><th>Expression</th><th>Substitution (live values)</th>
          <th className="sx-num">Value</th><th>Unit</th><th className="sx-num">Limit / demand</th><th>Check</th>
          <th>Clause reference (NZS 3101:2006 unless stated)</th><th title="Clause status">Cl.</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r, k) => {
          if (isGroup(r)) {
            return <tr key={k} className="sx-group"><td colSpan={10}>{r.group}</td></tr>;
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
              <ClauseMark st={row.st} />
            </tr>
          );
        })}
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

function TextCell({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return (
    <td className="sx-edit">
      <input className="sx-cell sx-cell-text cb-text" value={value} spellCheck={false} onChange={(e) => onChange(e.target.value)} />
    </td>
  );
}

// ---------------------------------------------------------------------------
// The tool
// ---------------------------------------------------------------------------

export default function ConcreteBeamTool({ storageKey }: ToolProps) {
  const [state, setState] = useToolState(storageKey, loadState);
  const [copied, setCopied] = useState(false);

  const setValue = (key: keyof BeamInput, v: string) =>
    setState((s) => ({ ...s, values: { ...s.values, [key]: v } }));
  const setInfo = (key: keyof Info, v: string) =>
    setState((s) => ({ ...s, info: { ...s.info, [key]: v } }));

  const problem = useMemo(() => firstProblem(state.values), [state.values]);
  const input = useMemo(() => buildInput(state.values), [state.values]);
  const outcome = useMemo(
    () => (problem ? { error: problem } : solveBeam(input)),
    [input, problem],
  );
  const result: BeamResult | null = isBeamError(outcome) ? null : outcome;
  const errText = isBeamError(outcome) ? outcome.error : '';

  const reset = () => setState(defaultState());

  const copy = async () => {
    if (!result) return;
    const v = result.v;
    const lines = [
      `Concrete beam - ${state.ref} (NZS 3101:Part 1:2006)`,
      `Overall: ${result.overall}`,
      ...result.summary.map((x) => `${x.no}. ${x.label}: ${x.value === null ? 'N/A' : f(Number(x.value))} ${x.unit} ${x.check}  [${x.clause}]`),
      `Section: B = ${f(input.B)} mm, D = ${f(input.D)} mm, d = ${f(v.d)} mm, As = ${f(v.As)} mm², cover c = ${f(input.c)} mm, bar spacing ${f(v.spacing)} mm c/c`,
      `Actions: M* = ${f(v.Mstar)} kN·m, V* = ${f(v.Vstar)} kN`,
      `Strength: φMn = ${f(v.phiMn)} kN·m, φVn = ${f(v.phiVn)} kN`,
      `Serviceability: Δ1 = ${f(v.delta1)} mm (limit ${f(v.limS)}), Δtotal = ${f(v.dTot)} mm (limit ${f(v.limT)}), w = ${f(v.wCr)} mm`,
      `Development: Ld = ${f(v.Ld)} mm, Ldh = ${f(v.Ldh)} mm`,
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
          Beam ref
          <input
            className="sx-select"
            style={{ minWidth: 220 }}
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
          <button type="button" className="sx-btn" onClick={reset} title="Back to the example beam">
            <RotateCcw size={13} />
            Reset
          </button>
        </span>
      </div>
      <p className={`sx-note ${result ? '' : 'sx-error'}`} role="status" style={{ border: '1px solid var(--sx-grid)', borderTop: 0 }}>
        {result
          ? `${result.overall}${failing ? ` - ${failing} check${failing === 1 ? '' : 's'} not met` : ''}. Units: mm, MPa, kN, kN·m (spans in m). NZBC B1 / B2, NZS 3101:Part 1:2006 (incl. A1-A3), AS/NZS 1170.0; clause status ✓ / ? as in the workbook.`
          : errText}
      </p>

      {/* ---------------- top: inputs left, checks and diagrams right ---------------- */}
      <div className="cb-top">
        <div className="sx-stack">
          <section className="sx-panel">
            <h3 className="sx-panel-title">1  Project information</h3>
            <div className="sx-scroll"><table className="sx-table bf-table bf-fixed">
              <colgroup><col style={{ width: '22%' }} /><col style={{ width: '28%' }} /><col style={{ width: '22%' }} /><col style={{ width: '28%' }} /></colgroup>
              <tbody>
                <tr>
                  <Label>Job name</Label><TextCell value={state.ref} onChange={(v) => setState((s) => ({ ...s, ref: v }))} />
                  <Label>Location</Label><TextCell value={state.info.location} onChange={(v) => setInfo('location', v)} />
                </tr>
                <tr>
                  <Label>Job No.</Label><TextCell value={state.info.jobNo} onChange={(v) => setInfo('jobNo', v)} />
                  <Label>Date</Label><TextCell value={state.info.date} onChange={(v) => setInfo('date', v)} />
                </tr>
                <tr>
                  <Label>Calculated by</Label><TextCell value={state.info.by} onChange={(v) => setInfo('by', v)} />
                  <Label>Checked by</Label><TextCell value={state.info.checkedBy} onChange={(v) => setInfo('checkedBy', v)} />
                </tr>
              </tbody>
            </table></div>
          </section>
          <section className="sx-panel">
            <h3 className="sx-panel-title">4  Input data - materials</h3>
            <InputTable rows={MATERIAL_ROWS} values={state.values} onChange={setValue} />
          </section>
          <section className="sx-panel">
            <h3 className="sx-panel-title">4  Input data - member geometry and reinforcement</h3>
            <InputTable rows={GEOMETRY_ROWS} values={state.values} onChange={setValue} />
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
                      <th>Unit</th><th>Check</th><th>Clause reference</th><th title="Clause status">Cl.</th>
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
                        <ClauseMark st={x.st} />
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
              Drawn to scale from the inputs. Bars are spread evenly between the stirrup legs as in the workbook spacing
              formula (6.19); the cross marks the centroid of the tension steel (ȳ from the tension face, d from the
              compression face).
            </p>
          </section>

          <section className="sx-panel">
            <h3 className="sx-panel-title">
              Elevation: loads and stirrup spacing
              <span className="bf-chart-title">{state.ref}</span>
            </h3>
            {result ? <ElevationChart input={input} result={result} /> : <p className="sx-note sx-error">{errText}</p>}
          </section>
        </div>
      </div>

      <div className="bf-two">
        <section className="sx-panel">
          <h3 className="sx-panel-title">4  Input data - actions</h3>
          <InputTable rows={ACTION_ROWS} values={state.values} onChange={setValue} />
        </section>
        <section className="sx-panel">
          <h3 className="sx-panel-title">4  Input data - other design inputs</h3>
          <InputTable rows={OTHER_ROWS} values={state.values} onChange={setValue} />
        </section>
      </div>

      {result && (
        <>
          <Panel title="3  Design basis">
            <div className="sx-scroll"><table className="sx-table bf-table cb-steps">
              <thead><tr><th>No.</th><th>Subject / process</th><th>Expression</th><th>Clause reference</th><th title="Clause status">Cl.</th></tr></thead>
              <tbody>
                {DESIGN_BASIS.map((d) => (
                  <tr key={d[0]}>
                    <td className="cb-ref">{d[0]}</td><Label>{d[1]}</Label><td>{d[2]}</td><td className="bf-note">{d[3]}</td>
                    <ClauseMark st={d[4] as ClauseStatus} />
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
