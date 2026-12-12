// Timber beam design to NZS AS 1720.1:2022 (New Zealand): inputs on the left, result summary
// and drawings on the right, the internal force diagrams together below, then the step tables
// with equation and live substitution, and the editable grade table.
//
// Yellow cells are inputs, everything else is calculated.

import { useMemo, useState, type ReactNode } from 'react';
import { Check, Copy, RotateCcw } from 'lucide-react';

import { gridKeyDown } from '../../gridKeyDown';
import { useToolCheckInputs, useToolState, type ToolProps } from '../../useToolState';
import { Label, NumCell, SelCell, f } from '../../sheetCells';
import '../beam-fea/beam-fea.css';
import { ElevationChart, ForceCharts, SectionChart } from './TimberBeamDiagrams';
import { isBeamError, solveTimberBeam, type BeamResult, type CalcRow, type Outcome } from './timberBeamCalc';
import {
  FIELDS, GRADE_COLS, GROUPS, defaultGrades, defaultPoints, defaultValues, resolveInput,
  type FieldKey, type FieldValues, type GradeCol, type GradeRow, type Group, type PointRow,
} from './timberBeamFields';
import './timber-beam.css';

interface State {
  project: string; ref: string; values: FieldValues; points: PointRow[]; grades: GradeRow[];
  view: string; slsView: string;
}

const defaultState = (): State => ({
  project: 'Example - lintel beam', ref: 'B-01',
  values: defaultValues(), points: defaultPoints(), grades: defaultGrades(),
  view: 'env', slsView: 'S1',
});

const str = (v: unknown, fallback: string) => (typeof v === 'string' ? v : fallback);

/** Saved cells are merged over the defaults, so older saves keep working if fields are added. */
function loadState(storageKey: string): State {
  const base = defaultState();
  try {
    const raw = window.localStorage.getItem(storageKey);
    if (!raw) return base;
    const saved = JSON.parse(raw) as Partial<State>;
    FIELDS.forEach((fd) => { base.values[fd.key] = str(saved.values?.[fd.key], base.values[fd.key]); });
    base.points = base.points.map((p, i) => ({
      x: str(saved.points?.[i]?.x, p.x), g: str(saved.points?.[i]?.g, p.g), q: str(saved.points?.[i]?.q, p.q),
    }));
    base.grades = base.grades.map((g) => {
      const old = saved.grades?.find((s) => s.name === g.name);
      const out = { ...g };
      GRADE_COLS.forEach((c) => { out[c] = str(old?.[c], g[c]); });
      return out;
    });
    return {
      ...base,
      project: str(saved.project, base.project), ref: str(saved.ref, base.ref),
      view: str(saved.view, base.view), slsView: str(saved.slsView, base.slsView),
    };
  } catch {
    return base;
  }
}

/** Row index among typed cells only, so the arrow keys never skip. */
const NUM_INDEX = new Map(FIELDS.filter((fd) => !fd.options).map((fd, k) => [fd.key, k]));

const GRADE_HEAD: Record<GradeCol, string> = {
  fb: "f'b (MPa)", fs: "f's (MPa)", fsj: "f'sj (MPa)", fp: "f'p (MPa)",
  E: 'E (MPa)', Elb: 'E_lb (MPa)', rho: 'Density (kg/m3)', phi: 'phi',
};

const NOTES = [
  'Design format: M* <= phi k1 k4 k6 k9 k11 k12 f\'b Z; V* <= phi k1 k4 k6 f\'s (2/3)bd; R* <= phi k1 k4 k6 k7 f\'p b l_b.',
  'Analysis: linear elastic finite elements, supports pinned vertically. Q (and the Q part of point loads) is patterned span by span; Qc is moved along the beam.',
  'Effective span: clear span plus half of min(bearing length, d) at each end.',
  'Shear is taken at the support centre-line with no reduction for loads close to the support.',
  'Stability: S1 by edge restraint, rho_b from Appendix E, k12 from Cl 3.2.4. Supports are assumed to restrain the beam against twisting. For cantilevers without intermediate restraint the length is taken as 2L.',
  'k7 is applied only to bearings 75 mm or more from the end of the member.',
  'Notches: fracture check 6M*/(b d_n^2) + g40 V*/(b d_n) <= phi k1 k4 k6 f\'sj, plus shear and bending on the net section, using the envelope M* and V* at the notch root.',
];

const VERIFY = [
  'Grade table: SG8 f\'b, f\'s, f\'p, E and E_lb match a published NZ design example. Confirm every other grade, all densities and all LVL values (manufacturer data).',
  'The notch fracture expression itself, g40 (default is the square-cut form 9.0/d^0.33) and f\'sj (default set equal to f\'s). For an in-span notch in tension the bending term usually governs and is very severe.',
  'The S1 expressions for tension-edge and continuous restraint, the k7 and k9 tables, and the clause numbers.',
  'k1, k4, k6, k9, k11 and phi for your application, and the deflection limits for the element.',
  'Not covered: axial load with bending, bending about the minor axis, connections and hold-downs, vibration, fire, seismic capacity design.',
];

const statusClass = (s: string) => (s === 'OK' ? 'bf-ok' : s === 'NG' ? 'bf-fail' : 'bf-label');

function Panel({ title, children, note }: { title: ReactNode; children: ReactNode; note?: string }) {
  return (
    <section className="sx-panel bf-full">
      <h3 className="sx-panel-title">{title}</h3>
      {children}
      {note && <p className="sx-note">{note}</p>}
    </section>
  );
}

function InputTable({ group, values, grades, onChange }: {
  group: Group; values: FieldValues; grades: GradeRow[]; onChange: (key: FieldKey, v: string) => void;
}) {
  return (
    <div className="sx-scroll"><table className="sx-table bf-table tb-inputs">
      <thead>
        <tr><th>Description</th><th>Symbol</th><th className="sx-num">Value</th><th>Unit</th><th>Note</th></tr>
      </thead>
      <tbody>
        {group.fields.map((fd) => (
          <tr key={fd.key}>
            <Label>{fd.label}</Label>
            <td className="sx-sym">{fd.symbol}</td>
            {fd.key === 'spans' ? (
              <td className="sx-edit">
                <input
                  className="sx-cell" value={values.spans} spellCheck={false} data-r={NUM_INDEX.get('spans')} data-c="tb"
                  onChange={(e) => onChange('spans', e.target.value)} onFocus={(e) => e.target.select()}
                />
              </td>
            ) : fd.options ? (
              <SelCell
                value={values[fd.key]}
                options={fd.options === 'grade' ? grades.map((g) => g.name) : fd.options}
                onChange={(v) => onChange(fd.key, v)}
              />
            ) : (
              <NumCell
                value={values[fd.key]} row={NUM_INDEX.get(fd.key)} col="tb"
                placeholder={fd.optional ? 'auto' : undefined}
                onChange={(v) => onChange(fd.key, v)}
              />
            )}
            <td className="sx-unit">{fd.unit}</td>
            <td className="bf-note">{fd.note ?? ''}</td>
          </tr>
        ))}
      </tbody>
    </table></div>
  );
}

function StepTable({ rows }: { rows: CalcRow[] }) {
  return (
    <div className="sx-scroll"><table className="sx-table bf-table tb-steps">
      <thead>
        <tr>
          <th>Ref</th><th>Description</th><th>Symbol</th><th>Equation</th>
          <th>Substitution (live values)</th><th className="sx-num">Result</th><th>Unit / status</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.ref}>
            <td className="tb-ref">{r.ref}</td>
            <Label>{r.label}</Label>
            <td className="sx-sym">{r.symbol}</td>
            <td className="tb-eq">{r.eq}</td>
            <td className="tb-sub">{r.sub}</td>
            <td className="bf-calc">{f(r.value)}</td>
            {r.status ? <td className={statusClass(r.status)}>{r.status}</td> : <td className="sx-unit">{r.unit}</td>}
          </tr>
        ))}
      </tbody>
    </table></div>
  );
}

function Charts({ result, view, slsView, onView, onSls }: {
  result: BeamResult; view: string; slsView: string; onView: (v: string) => void; onSls: (v: string) => void;
}) {
  const index = result.uls.findIndex((c) => c.id === view);
  const chosen = index >= 0 ? result.uls[index] : result.ulsEnv;
  const sls = result.sls.find((c) => c.id === slsView) ?? result.sls[0];
  return (
    <Panel
      title="Internal force diagrams"
      note="Dashed lines are the design capacities of the chosen combination (shown when close enough to the demand to plot). The envelope has no single k1, so pick a combination to see them."
    >
      <div className="sx-toolbar">
        <label className="sx-field">
          Shear and moment
          <select className="sx-select" value={index >= 0 ? view : 'env'} onChange={(e) => onView(e.target.value)}>
            <option value="env">Envelope of all ultimate combinations</option>
            {result.uls.map((c) => <option key={c.id} value={c.id}>{c.id}: {c.label} (k1 = {c.k1})</option>)}
          </select>
        </label>
        <label className="sx-field">
          Deflection
          <select className="sx-select" value={sls.id} onChange={(e) => onSls(e.target.value)}>
            {result.sls.map((c) => <option key={c.id} value={c.id}>{c.id}: {c.label}</option>)}
          </select>
        </label>
      </div>
      <ForceCharts result={result} view={chosen} capacityIndex={index >= 0 ? index : null} deflection={sls} />
    </Panel>
  );
}

export default function TimberBeamTool({ storageKey }: ToolProps) {
  const [state, setState] = useToolState(storageKey, loadState);
  const [copied, setCopied] = useState(false);

  const setValue = (key: FieldKey, v: string) => setState((s) => ({ ...s, values: { ...s.values, [key]: v } }));
  const setPoint = (i: number, key: keyof PointRow, v: string) =>
    setState((s) => ({ ...s, points: s.points.map((p, k) => (k === i ? { ...p, [key]: v } : p)) }));
  const setGrade = (i: number, key: GradeCol, v: string) =>
    setState((s) => ({ ...s, grades: s.grades.map((g, k) => (k === i ? { ...g, [key]: v } : g)) }));

  const resolved = useMemo(() => resolveInput(state.values, state.points, state.grades), [state.values, state.points, state.grades]);
  const outcome: Outcome = useMemo(
    () => (resolved.input ? solveTimberBeam(resolved.input) : { error: resolved.error }),
    [resolved],
  );
  const result = isBeamError(outcome) ? null : outcome;
  useToolCheckInputs(state, result !== null);
  const input = result ? resolved.input ?? null : null;
  const errText = isBeamError(outcome) ? outcome.error : '';
  const failing = result ? result.summary.filter((x) => x.status === 'NG').length : 0;

  const copy = async () => {
    if (!result || !input) return;
    const lines = [
      `Timber beam ${state.ref} (${state.project}), NZS AS 1720.1:2022`,
      `${input.ncom} x ${f(input.b)} x ${f(input.d)} ${input.gradeName}; effective spans ${result.segments.map((s) => f(s.L)).join(', ')} m`,
      `Overall: ${result.overall}`,
      ...result.summary.map((x) => `${x.no}. ${x.label}: ${f(x.demand)} / ${f(x.capacity)} ${x.unit} = ${f(x.util)} ${x.status} (${x.where})`),
      ...result.warnings.map((w) => `Note: ${w}`),
    ];
    try {
      await navigator.clipboard.writeText(lines.join('\n'));
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      // Clipboard can be blocked.
    }
  };

  return (
    <div onKeyDown={gridKeyDown}>
      <div className="sx-toolbar">
        <label className="sx-field">
          Project
          <input className="sx-select" style={{ minWidth: 220 }} value={state.project} spellCheck={false}
            onChange={(e) => setState((s) => ({ ...s, project: e.target.value }))} />
        </label>
        <label className="sx-field">
          Beam ref
          <input className="sx-select" style={{ minWidth: 100 }} value={state.ref} spellCheck={false}
            onChange={(e) => setState((s) => ({ ...s, ref: e.target.value }))} />
        </label>
        <span className="sx-panel-actions" style={{ marginLeft: 'auto' }}>
          <button type="button" className="sx-btn" onClick={copy} disabled={!result} title="Copy the results as text">
            {copied ? <Check size={13} /> : <Copy size={13} />}
            {copied ? 'Copied' : 'Copy results'}
          </button>
          <button type="button" className="sx-btn" onClick={() => setState(defaultState())} title="Back to the example beam and default grades">
            <RotateCcw size={13} />
            Reset
          </button>
        </span>
      </div>
      <p className={`sx-note ${result ? '' : 'sx-error'}`} role="status" style={{ border: '1px solid var(--sx-grid)', borderTop: 0 }}>
        {result
          ? `${result.overall}${failing ? ` - ${failing} check${failing === 1 ? '' : 's'} not met` : ''}. Units: kN, m, mm, MPa. NZS AS 1720.1:2022 with New Zealand grades. A calculation aid: verify properties and factors against the Standard.`
          : errText}
      </p>

      <div className="tb-top">
        <div className="sx-stack">
          {GROUPS.map((group) => (
            <section className="sx-panel" key={group.title}>
              <h3 className="sx-panel-title">{group.title}</h3>
              <InputTable group={group} values={state.values} grades={state.grades} onChange={setValue} />
              {group.title.startsWith('4') && (
                <div className="sx-scroll"><table className="sx-table bf-table">
                  <thead><tr><th>Point load</th><th className="sx-num">x from left (m)</th><th className="sx-num">G (kN)</th><th className="sx-num">Q (kN)</th></tr></thead>
                  <tbody>
                    {state.points.map((p, i) => (
                      <tr key={i}>
                        <Label>{`P${i + 1}`}</Label>
                        {(['x', 'g', 'q'] as const).map((key) => (
                          <NumCell key={key} value={p[key]} row={200 + i} col={`p-${key}`} onChange={(v) => setPoint(i, key, v)} />
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table></div>
              )}
            </section>
          ))}
        </div>

        <div className="sx-stack">
          <section className="sx-panel">
            <h3 className="sx-panel-title">
              Geometry, spans and forces
              <span className="bf-chart-title">{state.ref}</span>
            </h3>
            {result && input ? <ElevationChart input={input} result={result} /> : <p className="sx-note sx-error">{errText}</p>}
            {result && (
              <p className="sx-note">Loads are unfactored; R* is the largest ultimate reaction. Crosses / hatching mark lateral restraint.</p>
            )}
          </section>

          <section className="sx-panel">
            <h3 className="sx-panel-title">Result summary</h3>
            {result ? (
              <>
                <div className="sx-scroll"><table className="sx-table bf-table tb-summary">
                  <thead>
                    <tr>
                      <th className="sx-rownum">#</th><th>Check</th><th>Ref</th><th className="sx-num">Demand</th>
                      <th className="sx-num">Capacity</th><th>Unit</th><th className="sx-num">Util.</th><th>Status</th><th>Governing</th>
                    </tr>
                  </thead>
                  <tbody>
                    {result.summary.map((x) => (
                      <tr key={x.no}>
                        <td className="sx-rownum">{x.no}</td>
                        <Label>{x.label}</Label>
                        <td className="bf-note">{x.clause}</td>
                        <td className="bf-calc">{f(x.demand)}</td>
                        <td className="bf-calc">{f(x.capacity)}</td>
                        <td className="sx-unit">{x.unit}</td>
                        <td className="bf-calc">{f(x.util)}</td>
                        <td className={statusClass(x.status)}>{x.status}</td>
                        <td className="bf-note">{x.where}</td>
                      </tr>
                    ))}
                  </tbody>
                </table></div>
                <p className={`bf-pass-bar ${result.allOk ? 'bf-ok' : 'bf-fail'}`}>OVERALL RESULT: {result.overall}</p>
                {result.warnings.length > 0 && (
                  <ul className="tb-notes">{result.warnings.map((w) => <li key={w}>{w}</li>)}</ul>
                )}
              </>
            ) : (
              <p className="sx-note sx-error">{errText}</p>
            )}
          </section>

          <section className="sx-panel">
            <h3 className="sx-panel-title">Cross-section</h3>
            {result && input ? <SectionChart input={input} result={result} /> : <p className="sx-note sx-error">{errText}</p>}
          </section>
        </div>
      </div>

      {result && (
        <>
          <Charts
            result={result} view={state.view} slsView={state.slsView}
            onView={(view) => setState((s) => ({ ...s, view }))}
            onSls={(slsView) => setState((s) => ({ ...s, slsView }))}
          />
          <Panel title="Step 1  Section and effective span"><StepTable rows={result.stepSection} /></Panel>
          <Panel title="Step 2  Bending and lateral stability"><StepTable rows={result.stepBending} /></Panel>
          <Panel title="Step 3  Shear"><StepTable rows={result.stepShear} /></Panel>
          <Panel title="Step 4  Bearing at supports"><StepTable rows={result.stepBearing} /></Panel>
          {result.stepNotch.length > 0 && <Panel title="Step 5  Notched sections"><StepTable rows={result.stepNotch} /></Panel>}
          <Panel title="Step 6  Deflection"><StepTable rows={result.stepDefl} /></Panel>
        </>
      )}

      <Panel title="Grade table (editable)">
        <div className="sx-scroll"><table className="sx-table bf-table">
          <thead>
            <tr><th>Grade</th>{GRADE_COLS.map((c) => <th key={c} className="sx-num">{GRADE_HEAD[c]}</th>)}</tr>
          </thead>
          <tbody>
            {state.grades.map((g, i) => (
              <tr key={g.name}>
                <Label>{g.name}</Label>
                {GRADE_COLS.map((c) => (
                  <NumCell key={c} value={g[c]} row={300 + i} col={`g-${c}`} onChange={(v) => setGrade(i, c, v)} />
                ))}
              </tr>
            ))}
          </tbody>
        </table></div>
      </Panel>

      <Panel title="Basis of this tool and items to verify against the Standard">
        <ol className="tb-notes">{NOTES.map((t) => <li key={t}>{t}</li>)}</ol>
        <h4 className="sx-panel-title" style={{ borderTop: '1px solid var(--sx-grid)' }}>Items you must verify before use</h4>
        <ol className="tb-notes">{VERIFY.map((t) => <li key={t}>{t}</li>)}</ol>
      </Panel>
    </div>
  );
}
