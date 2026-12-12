// Timber screw connection, single-shear lap splice to NZS AS 1720.1:2022, laid out like the
// NZS_AS1720_Timber_Screw_Connection workbook: design inputs, result summary, the plan,
// elevation and section drawings, then the step tables (section 6 yield model, 7 capacity,
// 8 detailing, 9 net-section tension) with the equation and a live substitution on every line.
//
// Yellow cells are inputs, everything else is calculated. The lookup tables (grades, duration
// of load, moisture, detailing limits) are editable, as on the workbook's Tables sheet.

import { useMemo, useState, type ReactNode } from 'react';
import { Check, Copy, RotateCcw } from 'lucide-react';

import { gridKeyDown } from '../../gridKeyDown';
import { useToolCheckInputs, useToolState, type ToolProps } from '../../useToolState';
import { Label, NumCell, SelCell, f } from '../../sheetCells';
import '../beam-fea/beam-fea.css';
import { ElevChart, PlanChart, SectionChart, planLegend } from './ScrewDiagrams';
import { isScrewError, solveScrew, type CalcRow, type ScrewInput, type ScrewResult } from './screwCalc';
import {
  ACTION_ROWS, ARRANGEMENT_ROWS, FIELDS, MEMBER_ROWS, NET_ROWS, SCREW_ROWS,
  defaultTables, defaultValues, optionsFor, resolveInput,
  type CalcKey, type FieldKey, type FieldValues, type InputRow, type TablesState,
} from './screwFields';
import './timber-screw-connection.css';

// ---------------------------------------------------------------------------
// State
// ---------------------------------------------------------------------------

interface State { project: string; ref: string; values: FieldValues; tables: TablesState }

const DEFAULT_PROJECT = 'Example - timber lap splice';
const DEFAULT_REF = 'C-01';

const defaultState = (): State => ({
  project: DEFAULT_PROJECT, ref: DEFAULT_REF, values: defaultValues(), tables: defaultTables(),
});

const str = (v: unknown, fallback: string) => (typeof v === 'string' ? v : fallback);

/** Saved cells are merged over the defaults, so older saves keep working if fields are added. */
function mergeTables(saved: unknown, base: TablesState): TablesState {
  if (!saved || typeof saved !== 'object') return base;
  const s = saved as Partial<TablesState>;
  const merge = <T extends { name: string }>(rows: T[] | undefined, def: T[], keys: (keyof T)[]): T[] =>
    def.map((d, k) => {
      const r = rows?.[k];
      if (!r || r.name !== d.name) return d;
      const out = { ...d };
      keys.forEach((key) => { out[key] = str(r[key], String(d[key])) as T[keyof T]; });
      return out;
    });
  return {
    grades: merge(s.grades, base.grades, ['ft', 'rho']),
    duration: merge(s.duration, base.duration, ['k1']),
    moisture: merge(s.moisture, base.moisture, ['km']),
    limits: base.limits.map((d, k) => {
      const r = s.limits?.[k];
      return r && r.key === d.key ? { ...d, np: str(r.np, d.np), pd: str(r.pd, d.pd) } : d;
    }),
    pen: str(s.pen, base.pen),
  };
}

function loadState(storageKey: string): State {
  try {
    const raw = window.localStorage.getItem(storageKey);
    if (raw) {
      const saved = JSON.parse(raw) as Partial<State>;
      const base = defaultState();
      const tables = mergeTables(saved.tables, base.tables);
      const values = { ...base.values };
      if (saved.values && typeof saved.values === 'object') {
        FIELDS.forEach((fd) => {
          const v = (saved.values as Record<string, unknown>)[fd.key];
          if (typeof v !== 'string') return;
          values[fd.key] = fd.select && !optionsFor(fd.select, tables).includes(v) ? fd.def : v;
        });
      }
      return { project: str(saved.project, base.project), ref: str(saved.ref, base.ref), values, tables };
    }
  } catch {
    // Fall through to the defaults.
  }
  return defaultState();
}

/** Typed numbers only get a row index among themselves, so the arrow keys never skip. */
const NUM_INDEX = new Map(FIELDS.filter((fd) => !fd.select).map((fd, k) => [fd.key, k]));

// ---------------------------------------------------------------------------
// Static text from the workbook
// ---------------------------------------------------------------------------

const METHOD_NOTES = [
  'Scope: single-shear timber-to-timber screwed lap splice, axial action parallel to grain, screws perpendicular to the member faces.',
  'Design format follows NZS AS 1720.1:2022: N* <= N_d with N_d = phi . k1 . k_m . n_ef . Q_k, plus a net-section tension check on each member.',
  'Q_k per screw: the Standard\'s Section 4 joint capacities are tabulated and copyrighted, so they are not reproduced. By default Q_k is computed with a Johansen / European-yield-model calculation (six failure modes, no rope effect).',
  'If you have the Standard\'s tabulated Q_k for your screw gauge, joint group and thickness, type it in the optional override (input 16); it replaces the yield-model value.',
  'n_ef = n_y . n_x^k_ef reduces the capacity of long rows. k_ef = 0.9 is a conservative default; 1.0 means no reduction.',
  'Embedment strength f_h uses an EC5-type expression from the characteristic density, with the pre-drilled and not pre-drilled forms.',
];

const VERIFY = [
  'Capacity factor phi (Table 2.1) for the application category - the defaults of 0.70 are placeholders.',
  'Duration-of-load factor k1 table and moisture / joint factors (lookup tables).',
  "Characteristic f't and density rho_k for your actual grade / product (NZ-grown radiata values in the 2022 edition differ from NZS 3603).",
  'Minimum spacings, end and edge distances for screws, and minimum penetration (lookup tables).',
  'Row-efficiency exponent k_ef (default 0.9, conservative) and the clause references.',
  'Seismic design (Chapter ZZ9 PDE / capacity-protected elements, overstrength) is NOT covered.',
];

const NOT_COVERED =
  'Not covered: withdrawal / axial screw loading, inclined screws, double shear and steel-to-timber joints, load at an angle to grain, block / row shear and splitting, member buckling, fire (AS/NZS 1720.4). This is a calculation aid; results must be checked and signed off by a suitably qualified engineer (CPEng).';

// ---------------------------------------------------------------------------
// Pieces
// ---------------------------------------------------------------------------

const statusClass = (s: string | undefined) => (s === 'OK' ? 'bf-ok' : s === 'NG' ? 'bf-fail' : 'bf-label');

function InputTable({
  rows, values, tables, input, result, onChange,
}: {
  rows: InputRow[]; values: FieldValues; tables: TablesState;
  input: ScrewInput | null; result: ScrewResult | null; onChange: (key: FieldKey, v: string) => void;
}) {
  const calcValue = (get: CalcKey): number | null => {
    if (get === 'k1' || get === 'ftA' || get === 'rhoA' || get === 'ftB' || get === 'rhoB' || get === 'km') {
      return input ? input[get] : null;
    }
    return result ? result[get] : null;
  };
  return (
    <div className="sx-scroll"><table className="sx-table bf-table ts-inputs">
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
                <td className="bf-calc">{f(calcValue(row.get))}</td>
                <td className="sx-unit">{row.unit}</td>
                <td className="bf-note">{row.basis}</td>
              </tr>
            );
          }
          const fd = row.field;
          return (
            <tr key={k}>
              <td className="sx-rownum">{fd.no}</td>
              <Label>{fd.label}</Label>
              <td className="sx-sym">{fd.symbol}</td>
              {fd.select ? (
                <SelCell value={values[fd.key]} options={optionsFor(fd.select, tables)} onChange={(v) => onChange(fd.key, v)} />
              ) : (
                <NumCell
                  value={values[fd.key]}
                  row={NUM_INDEX.get(fd.key)}
                  col="ts"
                  placeholder={fd.optional ? 'blank' : undefined}
                  onChange={(v) => onChange(fd.key, v)}
                />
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

function StepTable({ rows }: { rows: CalcRow[] }) {
  return (
    <div className="sx-scroll"><table className="sx-table bf-table ts-steps">
      <thead>
        <tr>
          <th>Ref</th><th>Description</th><th>Symbol</th><th>Equation</th>
          <th>Substitution (live values)</th><th className="sx-num">Result</th><th>Unit</th><th>Note</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.ref} className={r.status ? 'ts-check' : undefined}>
            <td className="ts-ref">{r.ref}</td>
            <Label>{r.label}</Label>
            <td className="sx-sym">{r.symbol}</td>
            <td className="ts-eq">{r.eq}</td>
            <td className="ts-sub">{r.sub}</td>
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

export default function TimberScrewConnectionTool({ storageKey }: ToolProps) {
  const [state, setState] = useToolState(storageKey, loadState);
  const [copied, setCopied] = useState(false);

  const setValue = (key: FieldKey, v: string) =>
    setState((s) => ({ ...s, values: { ...s.values, [key]: v } }));

  const setGrade = (k: number, key: 'ft' | 'rho', v: string) =>
    setState((s) => ({ ...s, tables: { ...s.tables, grades: s.tables.grades.map((g, i) => (i === k ? { ...g, [key]: v } : g)) } }));
  const setDuration = (k: number, v: string) =>
    setState((s) => ({ ...s, tables: { ...s.tables, duration: s.tables.duration.map((g, i) => (i === k ? { ...g, k1: v } : g)) } }));
  const setMoisture = (k: number, v: string) =>
    setState((s) => ({ ...s, tables: { ...s.tables, moisture: s.tables.moisture.map((g, i) => (i === k ? { ...g, km: v } : g)) } }));
  const setLimit = (k: number, key: 'np' | 'pd', v: string) =>
    setState((s) => ({ ...s, tables: { ...s.tables, limits: s.tables.limits.map((g, i) => (i === k ? { ...g, [key]: v } : g)) } }));
  const setPen = (v: string) => setState((s) => ({ ...s, tables: { ...s.tables, pen: v } }));

  const resolved = useMemo(() => resolveInput(state.values, state.tables), [state.values, state.tables]);
  const input: ScrewInput | null = 'error' in resolved ? null : resolved;
  const outcome = useMemo(
    () => (input ? solveScrew(input) : { error: (resolved as { error: string }).error }),
    [input, resolved],
  );
  const result: ScrewResult | null = isScrewError(outcome) ? null : outcome;
  useToolCheckInputs(state, result !== null);
  const errText = isScrewError(outcome) ? outcome.error : '';

  const reset = () => setState(defaultState());

  const copy = async () => {
    if (!result || !input) return;
    const lines = [
      `Timber screw connection - ${state.ref} (${state.project}), NZS AS 1720.1:2022 format`,
      `Overall: ${result.overall}`,
      ...result.summary.map((x) => `${x.no}. ${x.label}: util ${f(x.util)} ${x.status}  [${x.clause}]`),
      `Action: N* = ${f(input.N)} kN; screws ${input.nx} x ${input.ny} d${f(input.d)} x ${f(input.L)} mm @ ${f(input.sx)} / ${f(input.sy)} mm, n_ef = ${f(result.nEf)}`,
      `Per screw: F_v,k = ${f(result.Fvk)} kN (mode ${result.governing}), Q_k used = ${f(result.Qk)} kN`,
      `Group: N_d = ${f(result.Nd)} kN (phi ${f(input.phiJ)}, k1 ${f(input.k1)}, k_m ${f(input.km)})`,
      `Members: N_dt,A = ${f(result.NdtA)} kN, N_dt,B = ${f(result.NdtB)} kN`,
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
  const tableRow = (k: number) => 100 + k;

  return (
    <div onKeyDown={gridKeyDown}>
      <div className="sx-toolbar">
        <label className="sx-field">
          Project
          <input
            className="sx-select"
            style={{ minWidth: 220 }}
            value={state.project}
            spellCheck={false}
            onChange={(e) => setState((s) => ({ ...s, project: e.target.value }))}
          />
        </label>
        <label className="sx-field">
          Connection ref
          <input
            className="sx-select"
            style={{ minWidth: 100 }}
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
          <button type="button" className="sx-btn" onClick={reset} title="Back to the example connection and default tables">
            <RotateCcw size={13} />
            Reset
          </button>
        </span>
      </div>
      <p className={`sx-note ${result ? '' : 'sx-error'}`} role="status" style={{ border: '1px solid var(--sx-grid)', borderTop: 0 }}>
        {result
          ? `${result.overall}${failing ? ` - ${failing} check${failing === 1 ? '' : 's'} not met` : ''}. Units: kN, mm, MPa. Single-shear timber screw lap splice, NZS AS 1720.1:2022 design format; Q_k from the Johansen yield model. Phi, k-factors, grades and detailing limits are indicative placeholders: verify against the Standard.`
          : errText}
      </p>

      {/* ---------------- top: inputs left, summary and drawings right ---------------- */}
      <div className="ts-top">
        <div className="sx-stack">
          <section className="sx-panel">
            <h3 className="sx-panel-title">1  Design action and capacity factors</h3>
            <InputTable rows={ACTION_ROWS} values={state.values} tables={state.tables} input={input} result={result} onChange={setValue} />
          </section>
          <section className="sx-panel">
            <h3 className="sx-panel-title">2  Timber members</h3>
            <InputTable rows={MEMBER_ROWS} values={state.values} tables={state.tables} input={input} result={result} onChange={setValue} />
          </section>
          <section className="sx-panel">
            <h3 className="sx-panel-title">3  Screw</h3>
            <InputTable rows={SCREW_ROWS} values={state.values} tables={state.tables} input={input} result={result} onChange={setValue} />
          </section>
          <section className="sx-panel">
            <h3 className="sx-panel-title">4  Screw arrangement</h3>
            <InputTable rows={ARRANGEMENT_ROWS} values={state.values} tables={state.tables} input={input} result={result} onChange={setValue} />
          </section>
          <section className="sx-panel">
            <h3 className="sx-panel-title">5  Net-section tension factors</h3>
            <InputTable rows={NET_ROWS} values={state.values} tables={state.tables} input={input} result={result} onChange={setValue} />
          </section>
        </div>

        <div className="sx-stack">
          <section className="sx-panel">
            <h3 className="sx-panel-title">Result summary</h3>
            {result ? (
              <>
                <div className="sx-scroll"><table className="sx-table bf-table ts-summary">
                  <thead>
                    <tr>
                      <th className="sx-rownum">#</th><th>Check</th><th>Section</th>
                      <th className="sx-num">Util.</th><th>Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {result.summary.map((x) => (
                      <tr key={x.no}>
                        <td className="sx-rownum">{x.no}</td>
                        <Label>{x.label}</Label>
                        <td className="bf-note">{x.clause}</td>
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
              Plan of the lap splice
              <span className="bf-chart-title">{state.ref}</span>
            </h3>
            {result && input ? <PlanChart input={input} result={result} /> : <p className="sx-note sx-error">{errText}</p>}
            {result && input && <Legend items={planLegend(input, result)} />}
          </section>

          <section className="sx-panel">
            <h3 className="sx-panel-title">
              Elevation: headside member B, pointside member A
              <span className="bf-chart-title">{state.ref}</span>
            </h3>
            {result && input ? <ElevChart input={input} result={result} /> : <p className="sx-note sx-error">{errText}</p>}
          </section>

          <section className="sx-panel">
            <h3 className="sx-panel-title">
              Section across the grain
              <span className="bf-chart-title">{state.ref}</span>
            </h3>
            {result && input ? <SectionChart input={input} result={result} /> : <p className="sx-note sx-error">{errText}</p>}
          </section>
        </div>
      </div>

      {result && input && (
        <>
          <Panel title="Step 2  Design action and factors">
            <StepTable rows={result.step2} />
          </Panel>
          <Panel title="Step 3  Member properties from the lookup tables">
            <StepTable rows={result.step3} />
          </Panel>
          <Panel title="Step 4  Screw yield moment">
            <StepTable rows={result.step4} />
          </Panel>
          <Panel title="Step 5  Screw arrangement">
            <StepTable rows={result.step5} />
          </Panel>
          <Panel
            title="Step 6  Lateral capacity per screw: single-shear yield model (Johansen), characteristic"
            note="Failure modes follow the European yield model for single shear: (a) and (b) embedment of the headside or pointside member, (c) rigid rotation, (d) and (e) one plastic hinge, (f) two plastic hinges. The governing capacity is the minimum; no rope (withdrawal) contribution is included."
          >
            <StepTable rows={result.step6} />
            <div className="sx-scroll"><table className="sx-table bf-table ts-modes">
              <thead><tr><th>Mode</th><th>Description</th><th className="sx-num">F (kN)</th><th>Governs</th></tr></thead>
              <tbody>
                {result.modes.map((m) => (
                  <tr key={m.id} className={m.governs ? 'ts-governs' : undefined}>
                    <td className="bf-label">{m.id}</td>
                    <td>{m.label}</td>
                    <td className="bf-calc">{f(m.value)}</td>
                    <td className={m.governs ? 'bf-ok' : 'bf-label'}>{m.governs ? 'governs' : ''}</td>
                  </tr>
                ))}
              </tbody>
            </table></div>
          </Panel>
          <Panel title="Step 7  Connection design capacity  N_d = phi . k1 . k_m . n_ef . Q_k">
            <StepTable rows={result.step7} />
          </Panel>
          <Panel title="Step 8  Detailing checks (spacing, end and edge distance, penetration)">
            <div className="sx-scroll"><table className="sx-table bf-table ts-steps">
              <thead>
                <tr>
                  <th>Check</th><th>Symbol</th><th className="sx-num">Provided (mm)</th>
                  <th className="sx-num">Required (mm)</th><th>Status</th>
                </tr>
              </thead>
              <tbody>
                {result.detail.map((r) => (
                  <tr key={r.label}>
                    <Label>{r.label}</Label>
                    <td className="sx-sym">{r.symbol}</td>
                    <td className="bf-calc">{f(r.provided)}</td>
                    <td className="bf-calc">{f(r.required)}</td>
                    <td className={statusClass(r.status)}>{r.status}</td>
                  </tr>
                ))}
              </tbody>
            </table></div>
          </Panel>
          <Panel
            title="Step 9  Net-section tension of members (at the screw line)  N_dt = phi_m . k1 . k_o . f't . A_net"
            note={NOT_COVERED}
          >
            <StepTable rows={result.step9} />
          </Panel>
        </>
      )}

      {/* ---------------- lookup tables (editable, workbook Tables sheet) ---------------- */}
      <Panel
        title="Lookup tables (editable)"
        note="INDICATIVE placeholder values: replace with the values in NZS AS 1720.1:2022 (and the supplier / grading certificate) before relying on any result. Spacing along / across grain defaults follow the AS 1720.1 fastener-spacing rules for directly driven / pre-drilled fasteners (20d / 10d, 10d / 3d); end / edge distances and penetration are indicative - verify against the clause."
      >
        <div className="bf-two" style={{ marginTop: 0 }}>
          <div className="sx-scroll"><table className="sx-table bf-table ts-tables">
            <thead><tr><th>Grade / material</th><th className="sx-num">f't char. tension (MPa)</th><th className="sx-num">Char. density rho_k (kg/m3)</th></tr></thead>
            <tbody>
              {state.tables.grades.map((g, k) => (
                <tr key={g.name}>
                  <Label>{g.name}</Label>
                  <NumCell value={g.ft} row={tableRow(k)} col="t-ft" onChange={(v) => setGrade(k, 'ft', v)} />
                  <NumCell value={g.rho} row={tableRow(k)} col="t-rho" onChange={(v) => setGrade(k, 'rho', v)} />
                </tr>
              ))}
            </tbody>
          </table></div>
          <div className="sx-scroll"><table className="sx-table bf-table ts-tables">
            <thead><tr><th>Duration of load</th><th className="sx-num">k1</th></tr></thead>
            <tbody>
              {state.tables.duration.map((g, k) => (
                <tr key={g.name}>
                  <Label>{g.name}</Label>
                  <NumCell value={g.k1} row={tableRow(k)} col="t-k1" onChange={(v) => setDuration(k, v)} />
                </tr>
              ))}
            </tbody>
          </table></div>
        </div>
        <div className="bf-two">
          <div className="sx-scroll"><table className="sx-table bf-table ts-tables">
            <thead><tr><th>Moisture / service condition</th><th className="sx-num">Joint moisture factor</th></tr></thead>
            <tbody>
              {state.tables.moisture.map((g, k) => (
                <tr key={g.name}>
                  <Label>{g.name}</Label>
                  <NumCell value={g.km} row={tableRow(k)} col="t-km" onChange={(v) => setMoisture(k, v)} />
                </tr>
              ))}
            </tbody>
          </table></div>
          <div className="sx-scroll"><table className="sx-table bf-table ts-tables">
            <thead><tr><th>Detailing limit (multiples of screw dia. d)</th><th className="sx-num">Not pre-drilled (x d)</th><th className="sx-num">Pre-drilled (x d)</th></tr></thead>
            <tbody>
              {state.tables.limits.map((g, k) => (
                <tr key={g.key}>
                  <Label>{g.label}</Label>
                  <NumCell value={g.np} row={tableRow(k)} col="t-np" onChange={(v) => setLimit(k, 'np', v)} />
                  <NumCell value={g.pd} row={tableRow(k)} col="t-pd" onChange={(v) => setLimit(k, 'pd', v)} />
                </tr>
              ))}
              <tr>
                <Label>Min. pointside penetration (both)</Label>
                <NumCell value={state.tables.pen} row={tableRow(state.tables.limits.length)} col="t-np" onChange={setPen} />
                <td className="bf-note">same for both</td>
              </tr>
            </tbody>
          </table></div>
        </div>
      </Panel>

      <Panel title="Basis of this tool and items to verify against the Standard">
        <ol className="ts-notes">{METHOD_NOTES.map((t) => (<li key={t}>{t}</li>))}</ol>
        <h4 className="sx-panel-title" style={{ borderTop: '1px solid var(--sx-grid)' }}>Items you must verify before use</h4>
        <ol className="ts-notes">{VERIFY.map((t) => (<li key={t}>{t}</li>))}</ol>
      </Panel>
    </div>
  );
}
