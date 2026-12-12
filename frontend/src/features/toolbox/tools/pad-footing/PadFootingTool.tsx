// Pad footing to NZBC B1 (B1/VM2 geotechnical, B1/VM1 -> NZS 3101 structural, AS/NZS 1170 actions),
// laid out like the Pad_Footing_NZ_B1_Design_Revised workbook: design inputs, design summary,
// plan and sections, actions and combinations, bearing / sliding, flexure, shear and punching per
// combination, shear and moment diagrams, settlement and the B1 document cross-check.
//
// Yellow cells are inputs, everything else is calculated. Inputs and the summary of checks are
// together at the top; the detailed results follow below.

import { useMemo, useState, type ReactNode } from 'react';
import { Check, Copy, RotateCcw } from 'lucide-react';

import { gridKeyDown } from '../../gridKeyDown';
import { useToolCheckInputs, useToolState, type ToolProps } from '../../useToolState';
import { Label, NumCell, SelCell, f } from '../../sheetCells';
import { parseNumber } from '../../units';
import '../beam-fea/beam-fea.css';
import {
  DiagramChart, PlanChart, SectionChart, planLegend, sectionLegend,
} from './PadFootingDiagrams';
import { COMBO_NAMES, SLS_NAME, isPadError, solvePad, type CodeBasis, type PadInput, type PadResult } from './padFootingCalc';
import {
  ACTION_COLS, ACTION_ROWS, COMBO_ROWS, CONCRETE_ROWS, FIELDS, GEOMETRY_ROWS, REPORT_ROWS, SETTLE_ROWS, SOIL_ROWS,
  buildInput, defaultHeader, defaultValues,
  type FieldValues, type Header, type InputRow,
} from './padFootingFields';
import './pad-footing.css';

// ---------------------------------------------------------------------------
// State
// ---------------------------------------------------------------------------

interface State { header: Header; values: FieldValues }

const defaultState = (): State => ({ header: defaultHeader(), values: defaultValues() });

function blankActions(): State {
  const state = defaultState();
  for (const row of ACTION_ROWS) {
    ACTION_COLS.forEach((_, index) => { state.values[`${row.key}${index}`] = ''; });
  }
  return state;
}

const BASES: CodeBasis[] = ['B1/VM2', 'B1/VM4'];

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
        const b = (saved.header as unknown as Record<string, unknown>).basis;
        if (typeof b === 'string' && (BASES as string[]).includes(b)) header.basis = b as CodeBasis;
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
  FIELDS.filter((fd) => !fd.options && fd.no > 0).map((fd, k) => [fd.key, k]),
);

function firstProblem(values: FieldValues): string | null {
  for (const fd of FIELDS) {
    if (fd.options) continue;
    if (fd.optional && values[fd.key].trim() === '') continue;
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
  'Geotechnical: B1/VM2 (2nd edition, effective 28 Jul 2025, replaces B1/VM4) effective-area bearing strength with shape, depth and inclination factors, sliding and the B/6 reaction limit. Biaxial horizontal load is interpolated between the two orthogonal inclination cases by direction cosines (engineering judgement - B1/VM2 gives only the two cases). The surcharge is ignored in q\' (B1/VM2 2.1.1.7).',
  'Structure: NZS 3101:2006 via B1/VM1. Pad bending, shear and punching use the net soil pressure from column loads only (pad weight and earth load are carried directly by the soil); the linear pressure model is valid only while the kern index is <= 1. Punching uses the base moments including H.h, which is conservative. Section checks use the mean effective depth for punching and the layer depth for each direction.',
  'Anchorage uses the basic development length max(0.5 fy db / sqrt(f\'c), 0.04 fy db, 200) scaled by As,req / As,prov, with no refinement factors - confirm against NZS 3101 8.6. Cover, durability exposure class and minimum steel need confirming for the project.',
  'Settlement is a preliminary 2V:1H layer compression estimate to the investigated depth, not a B1/VM2 prescribed method. It needs a confirmed stiffness, an agreed total limit and an independently assessed neighbouring footing before it can pass. Expansive soil movement, creep, consolidation and earthquake settlement are outside it.',
  'The ULS checks use the soil strength and groundwater inputs of section 1.2; the geotechnical report values (qsls, ultimate and dependable caps) are checked independently and both must be met.',
];

// ---------------------------------------------------------------------------
// Pieces
// ---------------------------------------------------------------------------

const statusClass = (s: string | undefined) => (s === 'OK' || s === 'CHECKED ASSUMPTIONS' || s === 'WITHIN REPORT' ? 'bf-ok' : s === 'FAIL' ? 'bf-fail' : 'bf-label');
const overClass = (u: number) => (u > 1 ? 'bf-calc pf-over' : 'bf-calc');

function InputTable({
  rows, values, onChange,
}: { rows: InputRow[]; values: FieldValues; onChange: (key: string, v: string) => void }) {
  return (
    <div className="sx-scroll"><table className="sx-table bf-table pf-inputs">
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
                <NumCell value={values[fd.key]} row={NUM_INDEX.get(fd.key)} col="pf" onChange={(v) => onChange(fd.key, v)} />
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

function Panel({ title, children, note, className }: { title: ReactNode; children: ReactNode; note?: string; className?: string }) {
  return (
    <section className={`sx-panel ${className ?? 'bf-full'}`}>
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

/** One result row across the load combinations. */
interface ComboLine {
  label: string; unit?: string; note?: string; head?: boolean; sls?: boolean;
  get: (i: number) => number | string;
  cls?: (i: number) => string;
}

function ComboTable({ lines, withSls = false }: { lines: ComboLine[]; withSls?: boolean }) {
  const cols = withSls ? [...COMBO_NAMES, SLS_NAME] : [...COMBO_NAMES];
  return (
    <div className="sx-scroll"><table className="sx-table bf-table pf-results">
      <thead>
        <tr>
          <th>Quantity</th><th>Unit</th>
          {cols.map((n) => (<th key={n} className="sx-num">{n}</th>))}
          <th>Note</th>
        </tr>
      </thead>
      <tbody>
        {lines.map((ln) => (
          <tr key={ln.label} className={ln.head ? 'pf-subhead' : undefined}>
            <Label>{ln.label}</Label>
            <td className="sx-unit">{ln.unit ?? ''}</td>
            {cols.map((_, i) => {
              if (i === 8 && !ln.sls) return <td key={i} className="bf-calc" />;
              const v = ln.get(i);
              return (
                <td key={i} className={ln.cls ? ln.cls(i) : typeof v === 'string' ? statusClass(v) : 'bf-calc'}>
                  {typeof v === 'string' ? v : f(v)}
                </td>
              );
            })}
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

export default function PadFootingTool({ storageKey, agentReaction }: ToolProps) {
  const initialState = agentReaction ? blankActions : loadState;
  const [state, setState] = useToolState(storageKey, initialState, !agentReaction);
  const [copied, setCopied] = useState(false);
  const [loadCategory, setLoadCategory] = useState('');

  const setValue = (key: string, v: string) =>
    setState((s) => ({ ...s, values: { ...s.values, [key]: v } }));
  const setHeader = (key: keyof Header, v: string) =>
    setState((s) => ({ ...s, header: { ...s.header, [key]: v } }));

  const problem = useMemo(() => firstProblem(state.values), [state.values]);
  const input: PadInput = useMemo(() => buildInput(state.values, state.header), [state.values, state.header]);
  const outcome = useMemo(
    () => (problem ? { error: problem } : solvePad(input)),
    [input, problem],
  );
  const result: PadResult | null = isPadError(outcome) ? null : outcome;
  useToolCheckInputs(state, result !== null);
  const errText = isPadError(outcome) ? outcome.error : '';

  const reset = () => setState(agentReaction ? blankActions() : defaultState());
  const h = state.header;
  const vm4 = h.basis === 'B1/VM4';

  const copy = async () => {
    if (!result) return;
    const lines = [
      `Pad footing - ${h.project}${h.jobNo ? `, job ${h.jobNo}` : ''}, ${h.date}, Rev ${h.rev} (${h.basis}, NZS 3101)`,
      result.overall,
      `Pad ${f(input.B)} x ${f(input.L)} x ${f(input.h)} m; X bars HD${f(input.dbx)}@${f(input.sx)}, Y bars HD${f(input.dby)}@${f(input.sy)}; drawings show combination ${result.plotIndex + 1}`,
      ...result.summary.map((r) => `${r.check}: ${r.demand === null ? '' : `${f(r.demand)} / ${f(r.capacity)} ${r.unit}, `}utilisation ${f(r.util)} ${r.status}`),
      vm4 ? 'Settlement: not covered by B1/VM4 (ULS only)' : `Settlement (5 m, preliminary): ${f(result.settle.total)} mm - ${result.settle.status}`,
    ];
    try {
      await navigator.clipboard.writeText(lines.join('\n'));
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      // Clipboard can be blocked.
    }
  };

  const failing = result ? result.summary.filter((r) => r.status !== 'OK').length : 0;
  const pi = result?.plotIndex ?? 0;

  return (
    <div onKeyDown={gridKeyDown}>
      {agentReaction && <section className="space-y-2 rounded border p-3" aria-label="Imported reaction">
        <p>{agentReaction.nodeId} · {agentReaction.caseId} · {agentReaction.component} = {agentReaction.forceN} N</p>
        {agentReaction.quality === 'warning' && <p>Review the analysis quality warning before using this result.</p>}
        <p>Positive vertical reactions become positive compression in the footing input. Review the soil and geometry, and enter the remaining column actions explicitly.</p>
        <label>
          Load category
          <select className="mx-2 rounded border px-2" value={loadCategory}
            onChange={event => setLoadCategory(event.target.value)}>
            <option value="">Choose a category</option>
            <option value="N0">Permanent (G)</option>
            <option value="N1">Imposed (Q)</option>
            <option value="N2">Wind</option>
            <option value="N3">Earthquake</option>
          </select>
        </label>
        <button type="button" className="sx-btn" disabled={!loadCategory}
          onClick={() => setValue(loadCategory, String(agentReaction.forceN / 1000))}>Use reaction</button>
      </section>}
      <div className="sx-toolbar">
        <label className="sx-field">
          Project
          <input className="sx-select pf-title-field" style={{ minWidth: 150 }} value={h.project} spellCheck={false}
            onChange={(e) => setHeader('project', e.target.value)} />
        </label>
        <label className="sx-field">
          Job no.
          <input className="sx-select pf-title-field" value={h.jobNo} spellCheck={false}
            onChange={(e) => setHeader('jobNo', e.target.value)} />
        </label>
        <label className="sx-field">
          Date
          <input className="sx-select pf-title-field" value={h.date} spellCheck={false}
            onChange={(e) => setHeader('date', e.target.value)} />
        </label>
        <label className="sx-field">
          Rev
          <input className="sx-select" style={{ width: 48 }} value={h.rev} spellCheck={false}
            onChange={(e) => setHeader('rev', e.target.value)} />
        </label>
        <label className="sx-field">
          Geotechnical code basis
          <select className="sx-select" value={h.basis} onChange={(e) => setHeader('basis', e.target.value)}>
            <option value="B1/VM2">B1/VM2 2nd ed. (current)</option>
            <option value="B1/VM4">B1/VM4 1st ed. Amd 21 (archived)</option>
          </select>
        </label>
        <span className="sx-panel-actions" style={{ marginLeft: 'auto' }}>
          <button type="button" className="sx-btn" onClick={copy} disabled={!result} title="Copy the results as text">
            {copied ? <Check size={13} /> : <Copy size={13} />}
            {copied ? 'Copied' : 'Copy results'}
          </button>
          <button type="button" className="sx-btn" onClick={reset} title="Back to the workbook values">
            <RotateCcw size={13} />
            Reset
          </button>
        </span>
      </div>
      <p className={`sx-note pf-banner ${result ? '' : 'sx-error'}`} role="status">
        {result
          ? `${result.overall}${failing ? ` - ${failing} check${failing === 1 ? '' : 's'} not met` : ''}. Units: kN, m, kPa, mm, MPa. Actions to AS/NZS 1170.0 (B1/VM1); geotechnical strength to ${h.basis}; concrete to NZS 3101:2006.`
          : errText}
      </p>
      {vm4 && (
        <p className="sx-note sx-error pf-banner" role="note">
          B1/VM4 (first edition, Amendment 21) was effective until 31 July 2026 and has been replaced by B1/VM2 (second edition). It cannot be used
          for new building consent applications. It is offered here for checking existing designs only: its ULS bearing and sliding equations and
          strength reduction ranges (bearing 0.45-0.60, EQ overstrength 0.80-0.90, sliding 0.80-0.90) are the same as those used here, and it
          does not cover serviceability deformations, so the settlement review does not gate the result in this mode.
        </p>
      )}

      {/* ---------------- top: inputs left, checks and drawings right ---------------- */}
      <div className="pf-top">
        <div className="sx-stack">
          <section className="sx-panel">
            <h3 className="sx-panel-title">1  Geometry</h3>
            <InputTable rows={GEOMETRY_ROWS} values={state.values} onChange={setValue} />
          </section>
          <section className="sx-panel">
            <h3 className="sx-panel-title">2  Soil, earth load and geotechnical strength</h3>
            <InputTable rows={SOIL_ROWS} values={state.values} onChange={setValue} />
          </section>
          <section className="sx-panel">
            <h3 className="sx-panel-title">3  Concrete and reinforcement</h3>
            <InputTable rows={CONCRETE_ROWS} values={state.values} onChange={setValue} />
          </section>
          <section className="sx-panel">
            <h3 className="sx-panel-title">4  Load combination parameters</h3>
            <InputTable rows={COMBO_ROWS} values={state.values} onChange={setValue} />
          </section>
          <section className="sx-panel">
            <h3 className="sx-panel-title">5  Superstructure actions at the top of the pad (column base)</h3>
            <div className="sx-scroll"><table className="sx-table bf-table pf-actions">
              <thead>
                <tr>
                  <th>Action</th><th>Unit</th>
                  {ACTION_COLS.map((c) => (<th key={c} className="sx-num">{c}</th>))}
                  <th>Note</th>
                </tr>
              </thead>
              <tbody>
                {ACTION_ROWS.map((row, r) => (
                  <tr key={row.key}>
                    <Label>{`${row.label} (${row.symbol})`}</Label>
                    <td className="sx-unit">{row.unit}</td>
                    {ACTION_COLS.map((_, c) => (
                      <NumCell
                        key={c} value={state.values[`${row.key}${c}`]} row={r} col={`pf-a${c}`}
                        onChange={(v) => setValue(`${row.key}${c}`, v)}
                      />
                    ))}
                    <td className="bf-note">{row.note}</td>
                  </tr>
                ))}
              </tbody>
            </table></div>
            <p className="sx-note">
              x to the right, y up the plan. +Mx raises soil pressure on the +y edge, +My on the +x edge; +Hx / +Hy act on the column at the top of the pad and
              overturn it about the base (lever = h). Wind and earthquake inputs are applied with both signs (combinations 3-8).
            </p>
          </section>
        </div>

        <div className="sx-stack">
          <section className="sx-panel">
            <h3 className="sx-panel-title">Design summary: utilisation = demand / capacity (governing combination for each check)</h3>
            {result ? (
              <>
                <div className="sx-scroll"><table className="sx-table bf-table pf-summary">
                  <thead>
                    <tr>
                      <th>Check</th><th>Ref.</th><th className="sx-num">Demand</th><th className="sx-num">Capacity</th>
                      <th className="sx-num">Util.</th><th>Comb.</th><th>Unit</th><th>Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {result.summary.map((r) => (
                      <tr key={r.key}>
                        <Label>{r.check}</Label>
                        <td className="bf-note">{r.ref}</td>
                        <td className="bf-calc">{r.demand === null ? '' : f(r.demand)}</td>
                        <td className="bf-calc">{r.capacity === null ? '' : f(r.capacity)}</td>
                        <td className={overClass(r.util)}>{f(r.util)}</td>
                        <td className="bf-calc">{r.comb}</td>
                        <td className="sx-unit">{r.unit}</td>
                        <td className={statusClass(r.status)}>{r.status}</td>
                      </tr>
                    ))}
                    {!vm4 && (
                      <>
                        <tr>
                          <Label>SLS compression, first {f(input.Hcomp)} m below base (preliminary)</Label>
                          <td className="bf-note">9.4</td>
                          <td className="bf-calc">{f(result.settle.total)}</td>
                          <td className="bf-calc">{Number.isFinite(input.limitTotal) ? f(input.limitTotal) : 'n.a.'}</td>
                          <td className="bf-calc">{result.settle.total !== null && input.limitTotal > 0 ? f(result.settle.total / input.limitTotal) : 'n.a.'}</td>
                          <td className="bf-calc">G+Q</td><td className="sx-unit">mm</td>
                          <td className={statusClass(result.settle.totalCheck)}>{result.settle.totalCheck}</td>
                        </tr>
                        <tr>
                          <Label>Differential settlement over {f(input.distance)} m</Label>
                          <td className="bf-note">B1/VM2 C.2.1.2</td>
                          <td className="bf-calc">{f(result.settle.diff)}</td>
                          <td className="bf-calc">{f(input.diffCriterion)}</td>
                          <td className="bf-calc">{result.settle.diff !== null ? f(result.settle.diff / input.diffCriterion) : 'n.a.'}</td>
                          <td className="bf-calc">G+Q</td><td className="sx-unit">mm</td>
                          <td className={statusClass(result.settle.diffCheck)}>{result.settle.diffCheck}</td>
                        </tr>
                        <tr>
                          <Label>Settlement model and outstanding site review</Label>
                          <td className="bf-note">9.2</td>
                          <td className="bf-calc">{f(result.settle.zoneBottom)}</td>
                          <td className="bf-calc">{f(input.Dinv)}</td>
                          <td className="bf-calc" /><td className="bf-calc" /><td className="sx-unit">m bgl</td>
                          <td className={statusClass(result.settle.status)}>{result.settle.status}</td>
                        </tr>
                      </>
                    )}
                  </tbody>
                </table></div>
                <p className={`bf-pass-bar ${result.allOk ? 'bf-ok' : 'bf-fail'}`}>
                  {`OVERALL: ${result.overall} - governing utilisation ${f(result.uOverall)} (geotechnical ${f(result.uGeo)}, structural ${f(result.uStructAll)})`}
                </p>
                <p className="sx-note">
                  {`Pad ${f(input.B)} x ${f(input.L)} x ${f(input.h)} m; bars X: HD${f(input.dbx)}@${f(input.sx)}, bars Y: HD${f(input.dby)}@${f(input.sy)}; φbc = ${f(input.phiBc)}; drawings show combination ${pi + 1} (${COMBO_NAMES[pi]}).`}
                </p>
              </>
            ) : (
              <p className="sx-note sx-error">{errText}</p>
            )}
          </section>

          <section className="sx-panel">
            <h3 className="sx-panel-title">
              Plan
              <span className="bf-chart-title">{h.project}</span>
            </h3>
            {result ? <PlanChart input={input} result={result} /> : <p className="sx-note sx-error">{errText}</p>}
            {result && <Legend items={planLegend(input, result)} />}
          </section>

          <section className="sx-panel">
            <h3 className="sx-panel-title">Section X-X<span className="bf-chart-title">{h.project}</span></h3>
            {result ? <SectionChart input={input} result={result} dir="X" /> : <p className="sx-note sx-error">{errText}</p>}
            {result && <Legend items={sectionLegend(input, 'X')} />}
          </section>

          <section className="sx-panel">
            <h3 className="sx-panel-title">Section Y-Y<span className="bf-chart-title">{h.project}</span></h3>
            {result ? <SectionChart input={input} result={result} dir="Y" /> : <p className="sx-note sx-error">{errText}</p>}
            {result && <Legend items={sectionLegend(input, 'Y')} />}
          </section>
        </div>
      </div>

      {result && (
        <>
          <Panel
            title="6  Earth load, load combinations and actions at the underside of the pad"
            note="Pad weight, earth load over the pad (excluding the column footprint) and the surcharge are added to the column actions. Overall uplift (V <= 0) is not covered. Base moments include H.h."
          >
            <div className="sx-scroll"><table className="sx-table bf-table pf-results">
              <tbody>
                {([
                  ['Plan area A', result.A, 'm²'], ['Column footprint Ac', result.Ac, 'm²'], ['Fill depth over pad Df - h', result.fill, 'm'],
                  ['of which above water table', result.hsd, 'm'], ['of which below water table', result.hsw, 'm'],
                  ['Pad self weight (permanent) Wp', result.Wp, 'kN'], ['Earth load over pad, excl. column (permanent) Ws', result.Ws, 'kN'],
                  ['Surcharge on soil over pad (imposed) Wq', result.Wq, 'kN'], ['Water pressure at underside of pad uf', result.uf, 'kPa'],
                ] as [string, number, string][]).map(([label, v, unit]) => (
                  <tr key={label}><Label>{label}</Label><td className="bf-calc">{f(v)}</td><td className="sx-unit">{unit}</td></tr>
                ))}
              </tbody>
            </table></div>
            <ComboTable
              withSls
              lines={[
                { label: 'Permanent action factor fG', get: (i) => result.fG[i], sls: true },
                { label: 'Imposed action factor fQ', get: (i) => result.fQ[i], sls: true },
                { label: 'Imposed factor in unfactored loads uQ', get: (i) => result.uQ[i], sls: true, note: 'B1/VM2 2.2.4.3 uses unfactored loads in inclination factors' },
                { label: 'φ for bearing / passive φbc', get: (i) => result.phiBc[i], sls: true },
                { label: 'φ for flexure', get: (i) => result.phiF[i], sls: true },
                { label: 'φ for shear', get: (i) => result.phiS[i], sls: true },
                { label: 'Design vertical load V', unit: 'kN', get: (i) => result.V[i], sls: true, note: 'excl. uplift' },
                { label: 'Unfactored vertical load Vuf', unit: 'kN', get: (i) => result.Vuf[i], sls: true },
                { label: 'Design horizontal load Hx', unit: 'kN', get: (i) => result.Hx[i], sls: true },
                { label: 'Design horizontal load Hy', unit: 'kN', get: (i) => result.Hy[i], sls: true },
                { label: 'Moment about X at underside Mx,b', unit: 'kNm', get: (i) => result.Mxb[i], sls: true, note: 'Mx + Hy.h' },
                { label: 'Moment about Y at underside My,b', unit: 'kNm', get: (i) => result.Myb[i], sls: true, note: 'My + Hx.h' },
                { label: 'Net column vertical load Nu', unit: 'kN', get: (i) => result.Nu[i], sls: true, note: 'for pad bending / shear' },
                { label: 'Eccentricity of V in X, ex', unit: 'm', get: (i) => result.ex[i], sls: true, note: 'My,b / V' },
                { label: 'Eccentricity of V in Y, ey', unit: 'm', get: (i) => result.ey[i], sls: true, note: 'Mx,b / V' },
              ]}
            />
          </Panel>

          <Panel
            title="7  Contact pressure, linear full-contact model (total, with pad and earth)"
            note="The linear pressure model used for the pad bending is valid only if the kern index is <= 1 (full contact). The SLS column is used for the report allowable pressure and settlement."
          >
            <ComboTable
              withSls
              lines={[
                { label: 'Mean pressure p0', unit: 'kPa', get: (i) => result.p0[i], sls: true },
                { label: 'Corner 1 (+x,+y) p1', unit: 'kPa', get: (i) => result.pc[i][0], sls: true },
                { label: 'Corner 2 (-x,+y) p2', unit: 'kPa', get: (i) => result.pc[i][1], sls: true },
                { label: 'Corner 3 (-x,-y) p3', unit: 'kPa', get: (i) => result.pc[i][2], sls: true },
                { label: 'Corner 4 (+x,-y) p4', unit: 'kPa', get: (i) => result.pc[i][3], sls: true },
                { label: 'Maximum pressure pmax', unit: 'kPa', get: (i) => result.pmax[i], sls: true },
                { label: 'Minimum pressure pmin', unit: 'kPa', get: (i) => result.pmin[i], sls: true, note: 'negative = loss of contact' },
                { label: 'Kern index 6|ex|/B + 6|ey|/L', get: (i) => result.kern[i], sls: true, cls: (i) => overClass(result.kern[i]), note: '<= 1 = full contact' },
              ]}
            />
          </Panel>

          <Panel
            title={`8  Earth bearing strength and sliding (${h.basis}, ULS, eccentric both ways)`}
            note={`${result.drainedFlag ? 'Drained' : 'Undrained'} analysis: φ' design = ${f(result.phiD)}°, c' = ${f(result.cD)} kPa, su = ${f(result.suD)} kPa, Nq = ${f(result.Nq)}, Nc = ${f(result.Nc)}, Nγ = ${f(result.Ng)}, q' = ${f(result.qEff)} kPa, Γ = ${f(result.Gam)} kN/m³.`}
          >
            <ComboTable
              lines={[
                { label: "Effective breadth in X, B'", unit: 'm', get: (i) => result.Beff[i], note: "B - 2|ex|" },
                { label: "Effective length in Y, L'", unit: 'm', get: (i) => result.Leff[i], note: "L - 2|ey|" },
                { label: "Effective area A'", unit: 'm²', get: (i) => result.Aeff[i] },
                { label: "Aspect ratio B'/L'", get: (i) => result.aspect[i] },
                { label: 'Shape λcs', get: (i) => result.lcs[i] },
                { label: 'Shape λqs', get: (i) => result.lqs[i] },
                { label: 'Shape λγs', get: (i) => result.lgs[i] },
                { label: "Df / B'", get: (i) => result.DfB[i] },
                { label: 'Depth λqd', get: (i) => result.lqd[i] },
                { label: 'Depth λcd', get: (i) => result.lcd[i] },
                { label: 'Design horizontal load H', unit: 'kN', get: (i) => result.H[i] },
                { label: 'Unfactored horizontal load Huf', unit: 'kN', get: (i) => result.Huf[i] },
                { label: "Huf / (Vuf + A'c'cotφ')", get: (i) => result.hRatio[i] },
                { label: 'Inclination λqi', get: (i) => result.lqi[i] },
                { label: 'Inclination λγi', get: (i) => result.lgi[i] },
                { label: 'Inclination λci', get: (i) => result.lci[i] },
                { label: 'Ultimate bearing strength qu', unit: 'kPa', get: (i) => result.qu[i] },
                { label: 'Design bearing strength φbc·qu', unit: 'kPa', get: (i) => result.qdbs[i] },
                { label: "Design bearing pressure V / A'", unit: 'kPa', get: (i) => result.qd[i] },
                { label: 'Bearing  qd / qdbs', get: (i) => result.uBear[i], cls: (i) => overClass(result.uBear[i]) },
                { label: "Eccentricity limit  max(B/3B', L/3L')", get: (i) => result.uEcc[i], cls: (i) => overClass(result.uEcc[i]), note: 'B1/VM2 2.1.1.8: reaction >= B/6 from the edge' },
                { label: 'Ultimate base shear strength S', unit: 'kN', get: (i) => result.S[i], note: "c'A' + V' tanδ' (δ' = φ' cast in situ); A' su undrained" },
                { label: 'Design sliding resistance φsl S + φpp Pp', unit: 'kN', get: (i) => result.Rsl[i] },
                { label: 'Sliding  H / Rsl', get: (i) => result.uSlide[i], cls: (i) => overClass(result.uSlide[i]) },
                { label: 'Kern index (full-contact validity)', get: (i) => result.uKern[i], cls: (i) => overClass(result.uKern[i]) },
              ]}
            />
          </Panel>

          {([['X', result.fx, result.sx], ['Y', result.fy, result.sy]] as const).map(([dir, fl, sh]) => (
            <Panel
              key={dir}
              title={`9${dir === 'X' ? 'a' : 'b'}  ${dir} direction (bars parallel to ${dir}): bending at the column face, development and one-way shear (NZS 3101)`}
              note={`Span ${f(fl.span)} m, strip width ${f(fl.strip)} m, column ${f(fl.col)} m, cantilever a = ${f(fl.a)} m, d = ${f(fl.d)} mm, As,prov = ${f(fl.AsProv)} mm²/m (${fl.nBars} bars), As,min = ${f(fl.AsMin)} mm²/m, stress block a = ${f(fl.stress)} mm, φMn basis Mn = ${f(fl.Mn)} kNm/m. Development: Ldb = ${f(fl.Ldb)} mm, Ld = ${f(fl.Ld)} mm required, ${f(fl.Lav)} mm available (utilisation ${f(fl.uAnch)}). One-way shear: vb = ${f(sh.vb)} MPa, kd = ${f(sh.kd)}, vc = ${f(sh.vc)} MPa.`}
            >
              <ComboTable
                lines={[
                  { label: 'Net pressure at column face, + side', unit: 'kPa', get: (i) => fl.pfPlus[i] },
                  { label: 'Net pressure at pad edge, + side', unit: 'kPa', get: (i) => fl.pePlus[i] },
                  { label: 'Moment at + face', unit: 'kNm', get: (i) => fl.Mplus[i], note: 'bw.a²(pf + 2pe)/6; tension at bottom' },
                  { label: 'Moment at - face', unit: 'kNm', get: (i) => fl.Mminus[i] },
                  { label: 'Design moment M* (larger face)', unit: 'kNm', get: (i) => fl.Mstar[i] },
                  { label: 'Design moment per metre m*', unit: 'kNm/m', get: (i) => fl.mstar[i] },
                  { label: 'Design flexural strength φMn', unit: 'kNm/m', get: (i) => fl.phiMn[i] },
                  { label: "Kn = m* / (φ α1 f'c b d²)", get: (i) => fl.Kn[i] },
                  { label: 'Required reinforcement As,req', unit: 'mm²/m', get: (i) => fl.AsReq[i], note: 'bending, but not less than As,min' },
                  { label: 'Flexure  m* / φMn', get: (i) => fl.uM[i], cls: (i) => overClass(fl.uM[i]) },
                  { label: 'Steel  As,req / As,prov', get: (i) => fl.uAs[i], cls: (i) => overClass(fl.uAs[i]) },
                  { label: 'Section depth  Kn / Kn,lim', get: (i) => fl.uKn[i], cls: (i) => overClass(fl.uKn[i]), note: '> 1: increase thickness' },
                  { label: 'Shear at + critical section (d from face)', unit: 'kN', get: (i) => sh.Vplus[i] },
                  { label: 'Shear at - critical section', unit: 'kN', get: (i) => sh.Vminus[i] },
                  { label: 'Design shear force V*', unit: 'kN', get: (i) => sh.Vstar[i] },
                  { label: 'Design shear strength φ vc bw d', unit: 'kN', get: (i) => sh.phiVc[i] },
                  { label: 'Shear  V* / φVc', get: (i) => sh.util[i], cls: (i) => overClass(sh.util[i]) },
                ]}
              />
            </Panel>
          ))}

          <Panel
            title="10  Punching shear: critical section d/2 from the column face (NZS 3101 12.7)"
            note={`b1 = ${f(result.pun.b1)} mm, b2 = ${f(result.pun.b2)} mm, bo = ${f(result.pun.bo)} mm, βc = ${f(result.pun.betaC)}, vc = ${f(result.pun.vc)} MPa, γvx = ${f(result.pun.gx)}, γvy = ${f(result.pun.gy)}. ${result.pun.inside ? '' : 'The critical perimeter reaches the pad edge - punching is not critical and one-way shear governs.'}`}
          >
            <ComboTable
              lines={[
                { label: 'Design punching force (net soil reaction inside section)', unit: 'kN', get: (i) => result.pun.Vp[i] },
                { label: 'Design shear stress v*', unit: 'MPa', get: (i) => result.pun.vStar[i], note: 'V*/(bo d) + γvx My c/Jx + γvy Mx c/Jy (base moments incl. H.h: conservative)' },
                { label: 'Design strength φ vc', unit: 'MPa', get: (i) => result.pun.phiVc[i] },
                { label: 'Punching  v* / φvc', get: (i) => result.pun.util[i], cls: (i) => overClass(result.pun.util[i]) },
                { label: 'Governing structural utilisation', get: (i) => result.uStruct[i], cls: (i) => overClass(result.uStruct[i]), note: 'bending, steel, one-way shear, punching' },
              ]}
            />
          </Panel>

          <section className="sx-panel bf-full">
            <h3 className="sx-panel-title">
              Diagrams: net shear force and bending moment along the pad axes - combination {pi + 1} ({COMBO_NAMES[pi]})
            </h3>
            <div className="pf-band">
              <DiagramChart d={result.diagrams.x} quantity="V" span={input.B} col={input.cx} title="Shear V along X (kN)" />
              <DiagramChart d={result.diagrams.x} quantity="M" span={input.B} col={input.cx} title="Moment M along X (kNm)" />
            </div>
            <div className="pf-band">
              <DiagramChart d={result.diagrams.y} quantity="V" span={input.L} col={input.cy} title="Shear V along Y (kN)" />
              <DiagramChart d={result.diagrams.y} quantity="M" span={input.L} col={input.cy} title="Moment M along Y (kNm)" />
            </div>
            <p className="sx-note">
              Net design pressure from the column loads only, over the full strip width. The moment diagram includes the column moment at the column centre.
              The design sections are at the column faces (bending) and at d from the face (shear).
            </p>
          </section>

          <div className="bf-two">
            <section className="sx-panel">
              <h3 className="sx-panel-title">11  Report bearing limits</h3>
              <InputTable rows={REPORT_ROWS} values={state.values} onChange={setValue} />
              <div className="sx-scroll"><table className="sx-table bf-table pf-results">
                <tbody>
                  <tr><Label>Report dependable bearing capacity</Label><td className="bf-calc">{f(result.qDep)}</td><td className="sx-unit">kPa</td></tr>
                  <tr><Label>Maximum ULS effective-area demand</Label><td className="bf-calc">{f(result.qdMax)}</td><td className="sx-unit">kPa</td></tr>
                  <tr><Label>Report ULS capacity utilisation</Label><td className={overClass(result.uReport)}>{f(result.uReport)}</td><td className="sx-unit">-</td></tr>
                  <tr><Label>Report ULS bearing check</Label><td className={statusClass(result.reportOk)}>{result.reportOk}</td><td /></tr>
                </tbody>
              </table></div>
            </section>
            <section className="sx-panel">
              <h3 className="sx-panel-title">12  B1 document cross-check</h3>
              <div className="sx-scroll"><table className="sx-table bf-table pf-results">
                <thead><tr><th>Document</th><th>Use in this tool</th></tr></thead>
                <tbody>
                  <tr><Label>B1/VM1</Label><td className="bf-note">AS/NZS 1170.0 combinations and NZS 3101:2006 for the concrete pad (sections 6-10)</td></tr>
                  <tr><Label>B1/VM2 2nd edition</Label><td className="bf-note">Geotechnical bearing, sliding, B/6 reaction limit (section 8); SLS guidance C.2.1 (section 13). Current from 28 Jul 2025</td></tr>
                  <tr><Label>B1/VM4 1st edition Amd 21</Label><td className="bf-note">Archived, effective until 31 Jul 2026. Same ULS bearing and sliding method; no SLS provisions. Select it above to check an existing design only</td></tr>
                  <tr><Label>B1/AS1</Label><td className="bf-note">Good ground (ultimate 300 kPa, i.e. 100 kPa allowable at FoS 3) and NZS 3604 / NZS 4229 solutions for standard houses. A specifically designed pad is checked against the geotechnical report limits instead. Check the definitions against the current edition</td></tr>
                  <tr><Label>B1/AS2</Label><td className="bf-note">Timber barriers: no provisions for pad footings, not used</td></tr>
                </tbody>
              </table></div>
            </section>
          </div>

          {!vm4 && (
            <>
              <Panel title="13  SLS settlement - first compression depth below the pad underside (preliminary)" className="bf-full">
                <InputTable rows={SETTLE_ROWS} values={state.values} onChange={setValue} />
                <div className="sx-scroll"><table className="sx-table bf-table pf-results">
                  <thead>
                    <tr>
                      <th>Layer</th><th className="sx-num">z top (m)</th><th className="sx-num">z bot (m)</th><th className="sx-num">Depth bgl (m)</th>
                      <th className="sx-num">Iavg</th><th className="sx-num">Stress (kPa)</th><th className="sx-num">ds (mm)</th>
                      <th className="sx-num">Sum s (mm)</th><th className="sx-num">Peak ds (mm)</th>
                    </tr>
                  </thead>
                  <tbody>
                    {result.settle.layers.map((l) => (
                      <tr key={l.no}>
                        <Label>{String(l.no)}</Label>
                        <td className="bf-calc">{f(l.zTop)}</td><td className="bf-calc">{f(l.zBot)}</td><td className="bf-calc">{f(l.depthBgl)}</td>
                        <td className="bf-calc">{f(l.iAvg)}</td><td className="bf-calc">{f(l.stress)}</td><td className="bf-calc">{f(l.ds)}</td>
                        <td className="bf-calc">{f(l.sum)}</td><td className="bf-calc">{f(l.peak)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table></div>
                <div className="sx-scroll"><table className="sx-table bf-table pf-results">
                  <tbody>
                    {([
                      ['Constrained modulus M', result.settle.Mmod, 'kPa'],
                      ['Hydrostatic uplift at base u', result.settle.u, 'kPa'],
                      ['Pre-excavation effective overburden', result.settle.sigma0, 'kPa'],
                      ['SLS mean effective base pressure', result.settle.qMeanEff, 'kPa'],
                      ['SLS maximum effective contact pressure', result.settle.qMaxEff, 'kPa'],
                      ['Net mean pressure increase qnet', result.settle.qnet, 'kPa'],
                      ['Net peak pressure (sensitivity)', result.settle.qnetPeak, 'kPa'],
                      ['SLS minimum gross contact pressure', result.settle.pminSls, 'kPa'],
                      ['Compression, mean-load estimate', result.settle.total, 'mm'],
                      ['Uniform-peak-load sensitivity', result.settle.peakTotal, 'mm'],
                      ['Stress ratio remaining at the cutoff', result.settle.stressRatio, '-'],
                    ] as [string, number | null, string][]).map(([label, v, unit]) => (
                      <tr key={label}><Label>{label}</Label><td className="bf-calc">{f(v)}</td><td className="sx-unit">{unit}</td></tr>
                    ))}
                    <tr><Label>Input status</Label><td className={statusClass(result.settle.valid ? 'OK' : 'FAIL')}>{result.settle.valid ? 'VALID' : 'REVIEW INPUTS'}</td><td /></tr>
                    <tr><Label>Total settlement check</Label><td className={statusClass(result.settle.totalCheck)}>{result.settle.totalCheck}</td><td /></tr>
                    <tr><Label>Differential settlement check</Label><td className={statusClass(result.settle.diffCheck)}>{result.settle.diffCheck}</td><td /></tr>
                    <tr><Label>Investigation depth coverage</Label><td className={statusClass(result.settle.coverage)}>{result.settle.coverage}</td><td /></tr>
                    <tr><Label>Settlement design review status</Label><td className={statusClass(result.settle.status)}>{result.settle.status}</td><td /></tr>
                  </tbody>
                </table></div>
                <p className="sx-note">
                  Uniform net load with 2V:1H stress spread; the exact depth-average influence is integrated through each layer and the layers share the report
                  modulus. Method reference only, not NZ compliance: FHWA GEC6 (2002) Eq. 5-17. Stress remaining at the cutoff means deeper compression is excluded.
                </p>
              </Panel>
            </>
          )}

          <Panel title="Notes and assumptions to confirm">
            <ol className="pf-notes">{NOTES.map((t) => (<li key={t}>{t}</li>))}</ol>
          </Panel>
        </>
      )}
    </div>
  );
}
