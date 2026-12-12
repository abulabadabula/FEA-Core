// Raft (waffle) slab on expansive soil, beam-on-springs check, laid out like the
// Raft_Slab_Calc_18_Madison_Place_RevC workbook: design inputs, result summary, bearing checks,
// plan and rib section, section capacities and beam-on-springs results per rib strip, the
// bending moment / shear / deflection diagrams for the four cases, the stiffness sensitivity
// tables and the bounding cantilever check.
//
// Yellow cells are inputs, everything else is calculated. Inputs and the summary of checks are
// together at the top; the detailed results follow below.

import { Fragment, useMemo, useState, type ReactNode } from 'react';
import { Check, Copy, RotateCcw } from 'lucide-react';

import { gridKeyDown } from '../../gridKeyDown';
import { useToolCheckInputs, useToolState, type ToolProps } from '../../useToolState';
import { Label, NumCell, SelCell, f } from '../../sheetCells';
import { parseNumber } from '../../units';
import '../beam-fea/beam-fea.css';
import {
  PlanChart, SectionChart, StripChart, planLegend, sectionLegend,
  type StripQuantity,
} from './RaftSlabDiagrams';
import {
  CASE_NAMES, POINT_ROWS, isRaftError, solveRaft,
  type CaseResult, type RaftInput, type RaftResult,
} from './raftSlabCalc';
import {
  BASIS_ROWS, BUILDING_ROWS, EDGE_ROWS, FIELDS, INTERNAL_ROWS, LOAD_ROWS, REBAR_ROWS, SOLVER_ROWS,
  buildInput, defaultHeader, defaultValues,
  type FieldKey, type FieldValues, type Header, type InputRow,
} from './raftSlabFields';
import './raft-slab.css';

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
        (Object.keys(header) as (keyof Header)[]).forEach((k) => {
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
  FIELDS.filter((fd) => !fd.options && fd.no > 0).map((fd, k) => [fd.key, k]),
);

function firstProblem(values: FieldValues): string | null {
  for (const fd of FIELDS) {
    if (fd.optional && values[fd.key].trim() === '') continue;
    if (!Number.isFinite(parseNumber(values[fd.key]))) {
      return `Cell ${fd.symbol ? `${fd.symbol} (${fd.label.toLowerCase()})` : fd.label.toLowerCase()} is empty or not a number.`;
    }
  }
  return null;
}

// ---------------------------------------------------------------------------
// Static text from the workbook
// ---------------------------------------------------------------------------

const NOTES = [
  'Site class H and ys = 78 mm as supplied. ym = 0.7 ys (centre) / 0.5 ys (edge), e = Hs/8 + ym/36 (centre, not less than s) and e = min(0.2 L, 0.6 + ym/25) (edge), wf = 0.67 (heave decay exponent n = wf / (1 - wf)) are carried over from the original sheet - verify against AS 2870. Each rib strip is a T-section beam on compression-only Winkler springs.',
  'Solver: finite-element beam on springs with the soil surface displaced by the heave profile (ported from the workbook macro RunBEF). Loads 1.0G + 0.5Q (as the reference calc - CONFIRM basis); the end wall load acts at the edge beam; slab / rib weight is a UDL; enter internal wall point loads in the table of internal point loads.',
  'ks = 10 000 kN/m³ is a placeholder from the reference calc - get it from the geotech. Moments, pressures and deflections are sensitive to ks (see the sensitivity tables). Soil pressure is displacement-driven and shown for information. Rib shear is checked beyond the edge-beam zone; web bw.d is the code shear area (the flange helps via rw).',
  'CONFIRM: building width B (= area / L), wall types / lengths (timber vs brick), end-wall loads, floor live load (1.5 vs 2.0 kPa), stirrups. The earlier end-cantilever model is kept as a bounding check (it also supplies the section capacities). Diagrams: sagging +ve, per rib strip, deflection relative to the chord through the strip ends.',
];

// ---------------------------------------------------------------------------
// Pieces
// ---------------------------------------------------------------------------

const statusClass = (s: string | undefined) => (s === 'OK' ? 'bf-ok' : s === 'FAIL' ? 'bf-fail' : 'bf-label');
const overClass = (u: number) => (u > 1 ? 'bf-calc rs-over' : 'bf-calc');

function InputTable({
  rows, values, result, onChange,
}: {
  rows: InputRow[]; values: FieldValues; result: RaftResult | null; onChange: (key: FieldKey, v: string) => void;
}) {
  return (
    <div className="sx-scroll"><table className="sx-table bf-table rs-inputs">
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
                <td className="bf-calc">{result ? f(result.derived[row.get]) : '-'}</td>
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
                <NumCell
                  value={values[fd.key]} row={NUM_INDEX.get(fd.key)} col="rs" placeholder={fd.key === 'Bov' && result ? f(result.derived.B) : undefined}
                  onChange={(v) => onChange(fd.key, v)}
                />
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

/** One result row across the four cases. */
interface CaseLine {
  label: string; unit?: string; note?: string; head?: boolean;
  get: (c: CaseResult, idx: number) => number | string;
  cls?: (c: CaseResult, idx: number) => string;
}

function CaseTable({ cases, lines }: { cases: CaseResult[]; lines: CaseLine[] }) {
  return (
    <div className="sx-scroll"><table className="sx-table bf-table rs-results">
      <thead>
        <tr>
          <th>Quantity</th><th>Unit</th>
          {CASE_NAMES.map((n) => (<th key={n} className="sx-num">{n}</th>))}
          <th>Basis / note</th>
        </tr>
      </thead>
      <tbody>
        {lines.map((ln) => (
          <tr key={ln.label} className={ln.head ? 'rs-subhead' : undefined}>
            <Label>{ln.label}</Label>
            <td className="sx-unit">{ln.unit ?? ''}</td>
            {cases.map((c, k) => {
              const v = ln.get(c, k);
              return (
                <td key={c.name} className={ln.cls ? ln.cls(c, k) : typeof v === 'string' ? statusClass(v) : 'bf-calc'}>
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

export default function RaftSlabTool({ storageKey }: ToolProps) {
  const [state, setState] = useToolState(storageKey, loadState);
  const [copied, setCopied] = useState(false);

  const setValue = (key: FieldKey, v: string) =>
    setState((s) => ({ ...s, values: { ...s.values, [key]: v } }));
  const setHeader = (key: keyof Header, v: string) =>
    setState((s) => ({ ...s, header: { ...s.header, [key]: v } }));

  const problem = useMemo(() => firstProblem(state.values), [state.values]);
  const input: RaftInput = useMemo(() => buildInput(state.values), [state.values]);
  const outcome = useMemo(
    () => (problem ? { error: problem } : solveRaft(input)),
    [input, problem],
  );
  const result: RaftResult | null = isRaftError(outcome) ? null : outcome;
  useToolCheckInputs(state, result !== null);
  const errText = isRaftError(outcome) ? outcome.error : '';

  const reset = () => setState(defaultState());
  const h = state.header;

  const copy = async () => {
    if (!result) return;
    const d = result.derived;
    const lines = [
      `Raft slab - ${h.location}, job ${h.jobNo}, ${h.date}, Rev ${h.rev} (beam-on-springs, expansive soil, site class ${h.siteClass})`,
      result.overall,
      `Loads: q = ${f(d.q)} kPa, k = ${f(d.k)} kPa/m, B = ${f(d.B)} m, EI = ${f(d.EI)} kNm2`,
      ...result.cases.map((c) => `${c.name}: hog ${f(c.utilHog)}, sag ${f(c.utilSag)}, shear ${f(c.utilShear)}, defl ${f(c.utilDefl)}, soil ${f(c.utilSoil)} (info) - ${c.status}`),
      ...result.bearing.map((b) => `${b.item}: ${f(b.pressure)} / ${f(b.cap)} kPa, D/C ${f(b.dc)} ${b.status}`),
    ];
    try {
      await navigator.clipboard.writeText(lines.join('\n'));
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      // Clipboard can be blocked.
    }
  };

  const failing = result
    ? result.cases.filter((c) => c.status !== 'OK').length + result.bearing.filter((b) => b.status !== 'OK').length
    : 0;

  const quantities: StripQuantity[] = ['M', 'V', 'vRel', 'p'];

  return (
    <div onKeyDown={gridKeyDown}>
      <div className="sx-toolbar">
        <label className="sx-field">
          Location
          <input className="sx-select rs-title-field" style={{ minWidth: 150 }} value={h.location} spellCheck={false}
            onChange={(e) => setHeader('location', e.target.value)} />
        </label>
        <label className="sx-field">
          Job no.
          <input className="sx-select rs-title-field" value={h.jobNo} spellCheck={false}
            onChange={(e) => setHeader('jobNo', e.target.value)} />
        </label>
        <label className="sx-field">
          Date
          <input className="sx-select rs-title-field" value={h.date} spellCheck={false}
            onChange={(e) => setHeader('date', e.target.value)} />
        </label>
        <label className="sx-field">
          Rev
          <input className="sx-select" style={{ width: 48 }} value={h.rev} spellCheck={false}
            onChange={(e) => setHeader('rev', e.target.value)} />
        </label>
        <label className="sx-field">
          Site class (geotech report / B1/AS1)
          <input className="sx-select" style={{ width: 56 }} value={h.siteClass} spellCheck={false}
            onChange={(e) => setHeader('siteClass', e.target.value)} />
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
      <p className={`sx-note ${result ? '' : 'sx-error'}`} role="status" style={{ border: '1px solid var(--sx-grid)', borderTop: 0 }}>
        {result
          ? `${result.overall}${failing ? ` - ${failing} check${failing === 1 ? '' : 's'} not met` : ''}. Units: kN, m, kPa, mm, MPa. Design to AS 2870 (heave / mound approach) and NZBC B1/AS1; concrete to NZS 3101; loads to AS/NZS 1170.0 and 1170.1. Each rib strip is a T-section beam on compression-only springs.`
          : errText}
      </p>

      {/* ---------------- top: inputs left, checks and drawings right ---------------- */}
      <div className="rs-top">
        <div className="sx-stack">
          <section className="sx-panel">
            <h3 className="sx-panel-title">1  Design basis, geometry, materials</h3>
            <InputTable rows={BASIS_ROWS} values={state.values} result={result} onChange={setValue} />
          </section>
          <section className="sx-panel">
            <h3 className="sx-panel-title">2  Reinforcement</h3>
            <InputTable rows={REBAR_ROWS} values={state.values} result={result} onChange={setValue} />
          </section>
          <section className="sx-panel">
            <h3 className="sx-panel-title">3  Unit loads</h3>
            <InputTable rows={LOAD_ROWS} values={state.values} result={result} onChange={setValue} />
          </section>
          <section className="sx-panel">
            <h3 className="sx-panel-title">4  Edge line loads</h3>
            <InputTable rows={EDGE_ROWS} values={state.values} result={result} onChange={setValue} />
          </section>
        </div>

        <div className="sx-stack">
          <section className="sx-panel">
            <h3 className="sx-panel-title">Result summary (beam-on-springs): utilisation = demand / capacity</h3>
            {result ? (
              <>
                <div className="sx-scroll"><table className="sx-table bf-table rs-summary">
                  <thead>
                    <tr>
                      <th>Check</th>
                      {CASE_NAMES.map((n) => (<th key={n} className="sx-num">{n}</th>))}
                    </tr>
                  </thead>
                  <tbody>
                    {([
                      ['Hogging flexure (top steel)', (c: CaseResult) => c.utilHog, false],
                      ['Sagging flexure (bottom, T-section)', (c: CaseResult) => c.utilSag, false],
                      ['Rib shear (web bw.d, T-section steel)', (c: CaseResult) => c.utilShear, false],
                      ['Differential deflection', (c: CaseResult) => c.utilDefl, false],
                      [`Soil pressure (info${input.soilInPF === 1 ? ', in pass / fail' : ', not in pass / fail'})`, (c: CaseResult) => c.utilSoil, input.soilInPF !== 1],
                    ] as [string, (c: CaseResult) => number, boolean][]).map(([label, get, info]) => (
                      <tr key={label}>
                        <Label>{label}</Label>
                        {result.cases.map((c) => (
                          <td key={c.name} className={info ? 'bf-calc rs-info' : overClass(get(c))}>{f(get(c))}</td>
                        ))}
                      </tr>
                    ))}
                    <tr>
                      <Label>Case status</Label>
                      {result.cases.map((c) => (<td key={c.name} className={statusClass(c.status)}>{c.status}</td>))}
                    </tr>
                  </tbody>
                </table></div>
                <p className={`bf-pass-bar ${result.allOk ? 'bf-ok' : 'bf-fail'}`}>{result.overall}</p>
              </>
            ) : (
              <p className="sx-note sx-error">{errText}</p>
            )}
          </section>

          <section className="sx-panel">
            <h3 className="sx-panel-title">Bearing pressure checks (ULS 1.2G + 1.5Q vs soil capacity as given)</h3>
            {result ? (
              <div className="sx-scroll"><table className="sx-table bf-table rs-summary">
                <thead>
                  <tr>
                    <th>Item</th><th className="sx-num">Width / side mm</th><th className="sx-num">G kN/m | kN</th>
                    <th className="sx-num">Q kN/m | kN</th><th className="sx-num">ULS kN/m | kN</th>
                    <th className="sx-num">Pressure kPa</th><th className="sx-num">Capacity kPa</th>
                    <th className="sx-num">D/C</th><th>Check</th>
                  </tr>
                </thead>
                <tbody>
                  {result.bearing.map((b) => (
                    <tr key={b.item}>
                      <Label>{b.item}</Label>
                      <td className="bf-calc">{f(b.width)}</td><td className="bf-calc">{f(b.G)}</td>
                      <td className="bf-calc">{f(b.Q)}</td><td className="bf-calc">{f(b.uls)}</td>
                      <td className="bf-calc">{f(b.pressure)}</td><td className="bf-calc">{f(b.cap)}</td>
                      <td className={overClass(b.dc)}>{f(b.dc)}</td>
                      <td className={statusClass(b.status)}>{b.status}</td>
                    </tr>
                  ))}
                </tbody>
              </table></div>
            ) : (
              <p className="sx-note sx-error">{errText}</p>
            )}
          </section>

          <section className="sx-panel">
            <h3 className="sx-panel-title">
              Raft plan and rib strips
              <span className="bf-chart-title">{h.location}</span>
            </h3>
            {result ? <PlanChart input={input} result={result} /> : <p className="sx-note sx-error">{errText}</p>}
            {result && <Legend items={planLegend(input, result)} />}
          </section>

          <section className="sx-panel">
            <h3 className="sx-panel-title">
              Rib T-section and edge beam
              <span className="bf-chart-title">{h.location}</span>
            </h3>
            {result ? <SectionChart input={input} result={result} /> : <p className="sx-note sx-error">{errText}</p>}
            {result && <Legend items={sectionLegend(input)} />}
          </section>
        </div>
      </div>

      <div className="bf-two">
        <section className="sx-panel">
          <h3 className="sx-panel-title">5  Internal bearing wall, strip footing and pads</h3>
          <InputTable rows={INTERNAL_ROWS} values={state.values} result={result} onChange={setValue} />
          <h3 className="sx-panel-title" style={{ borderTop: '1px solid var(--sx-grid)' }}>6  Total building load inputs</h3>
          <InputTable rows={BUILDING_ROWS} values={state.values} result={result} onChange={setValue} />
        </section>
        <section className="sx-panel">
          <h3 className="sx-panel-title">7  Beam-on-springs solver inputs</h3>
          <InputTable rows={SOLVER_ROWS} values={state.values} result={result} onChange={setValue} />
        </section>
      </div>

      <Panel
        title="8  Internal point loads on the strips (unfactored, kN downward) - up to 5 per strip"
        note="Blank rows are ignored. x is measured from the left end of the strip. Factored force = G factor x G + Q factor x Q for the case (centre or edge heave)."
      >
        <div className="sx-scroll"><table className="sx-table bf-table rs-points">
          <thead>
            <tr>
              <th>No.</th><th className="sx-num">Long: x (m)</th><th className="sx-num">G (kN)</th><th className="sx-num">Q (kN)</th>
              <th className="sx-num">Short: x (m)</th><th className="sx-num">G (kN)</th><th className="sx-num">Q (kN)</th>
            </tr>
          </thead>
          <tbody>
            {POINT_ROWS.map((n) => (
              <tr key={n}>
                <Label>{String(n)}</Label>
                {(['lx', 'lG', 'lQ', 'sx', 'sG', 'sQ'] as const).map((c) => {
                  const key = `${c}${n}` as FieldKey;
                  return (
                    <NumCell key={key} value={state.values[key]} row={n - 1} col={`rs-${c}`} onChange={(v) => setValue(key, v)} />
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table></div>
      </Panel>

      {result && (
        <>
          <Panel
            title="Section capacity and beam-on-springs results per rib strip (sagging +ve, hogging -ve)"
            note="Capacities come from the T-section / web section of the rib to NZS 3101 (rows of the bounding check below). Hogging uses the top bar and mesh on the web width b_w; sagging uses the bottom bar and the flange b_f."
          >
            <CaseTable
              cases={result.cases}
              lines={[
                { label: 'Strip length', unit: 'm', get: (c) => c.len, note: 'L (long) / B (short)' },
                { label: 'Design movement ym', unit: 'mm', get: (c) => c.ym, note: '0.7 ys centre; 0.5 ys edge' },
                { label: 'Edge distance e', unit: 'm', get: (c) => c.e, note: 'mound / heave zone width' },
                { label: 'Elements', unit: '-', get: (c) => c.nEl },
                { label: 'Beam stiffness EI', unit: 'kNm²', get: (c) => c.EI, note: 'Ec.(Ieff/Ig).Ig of the T-section' },
                { label: 'Factored end point load P', unit: 'kN', get: (c) => c.Pend, note: 'at each end, b_e / 2 from the end' },
                { label: 'Factored UDL w', unit: 'kN/m', get: (c) => c.wUdl, note: 'slab / rib weight' },
                { label: 'Hogging capacity phiMn (top steel)', unit: 'kNm', get: (c) => c.capHog, note: 'top bar + mesh, web bw' },
                { label: 'Sagging capacity phiMn (bottom, T)', unit: 'kNm', get: (c) => c.capSag, note: 'bottom bar, flange bf' },
                { label: 'Shear capacity phiVn (web bw.d)', unit: 'kN', get: (c) => c.capShear, note: 'T-section steel for rw' },
                { label: 'BEF max hogging moment M-', unit: 'kNm', get: (c) => c.Mneg, note: 'per rib strip' },
                { label: 'BEF max sagging moment M+', unit: 'kNm', get: (c) => c.Mpos, note: 'per rib strip' },
                { label: 'BEF max shear in rib', unit: 'kN', get: (c) => c.Vrib, note: 'beyond edge-beam zone' },
                { label: 'BEF max shear incl. edge-beam zone', unit: 'kN', get: (c) => c.Vall, note: 'info - carried by edge beam' },
                { label: 'BEF differential deflection', unit: 'mm', get: (c) => c.dy, note: 'max(v) - min(v) along strip' },
                { label: 'Deflection limit', unit: 'mm', get: (c) => c.limit, note: 'min(L / den, cap)' },
                { label: 'BEF max soil pressure', unit: 'kPa', get: (c) => c.pmax, note: 'displacement-driven; info' },
                { label: 'Soil capacity (as given)', unit: 'kPa', get: (c) => c.qa },
                { label: 'Hogging  |M-| / phiMn', get: (c) => c.utilHog, cls: (c) => overClass(c.utilHog) },
                { label: 'Sagging  M+ / phiMn', get: (c) => c.utilSag, cls: (c) => overClass(c.utilSag) },
                { label: 'Shear  V / phiVn', get: (c) => c.utilShear, cls: (c) => overClass(c.utilShear) },
                { label: 'Deflection  dy / limit', get: (c) => c.utilDefl, cls: (c) => overClass(c.utilDefl) },
                { label: 'Soil pressure / capacity (info)', get: (c) => c.utilSoil, cls: () => 'bf-calc rs-info', note: input.soilInPF === 1 ? 'included in pass / fail' : 'not in pass / fail' },
                { label: 'Required Av/s for BEF rib shear', unit: 'mm²/mm', get: (c) => c.avs, note: '0 = no stirrups needed' },
                { label: 'Max spacing, 2-leg (chosen / HD10) bar', unit: 'mm', get: (c) => c.spacing, note: '<= 0.5d, <= 600' },
                { label: 'Solver status', get: (c) => (c.solverOk ? 'OK' : 'NOT CONV.'), note: `compression-only iteration (${result.cases.map((c) => c.out.iter).join(' / ')} iterations)` },
                { label: 'Case status', get: (c) => c.status },
              ]}
            />
          </Panel>

          <section className="sx-panel bf-full">
            <h3 className="sx-panel-title">
              Diagrams: bending moment, shear, deflection (and soil pressure) per rib strip - long / short direction, centre / edge heave
            </h3>
            {result.cases.map((c) => (
              <div key={c.name} className="rs-band">
                {quantities.map((qn) => (
                  <StripChart key={qn} c={c} quantity={qn} caption={`${c.name.replace('Centre', 'centre').replace('Edge', 'edge')} heave`} />
                ))}
              </div>
            ))}
            <p className="sx-note">
              Sagging +ve. Deflection is relative to the chord through the two strip ends. Soil pressure is ks.(s - v) where the spring
              is in contact (information only).
            </p>
          </section>

          <Panel
            title="Sensitivity to the Winkler stiffness (multiplier on ks, inputs 7)"
            note="Results are sensitive to the subgrade modulus - confirm ks with the geotechnical engineer."
          >
            <div className="rs-sens" style={{ marginTop: 0, padding: 6 }}>
              {([
                ['Max hogging |M-| (kNm per strip)', 0],
                ['Max sagging M+ (kNm per strip)', 1],
                ['Max rib shear (kN)', 2],
                ['Max soil pressure (kPa)', 3],
              ] as [string, number][]).map(([title, block]) => (
                <div className="sx-scroll" key={title}>
                  <table className="sx-table bf-table">
                    <thead>
                      <tr><th>{title}  |  ks multiplier</th>{CASE_NAMES.map((n) => (<th key={n} className="sx-num">{n}</th>))}</tr>
                    </thead>
                    <tbody>
                      {[input.sens1, input.sens2, input.sens3, input.sens4, input.sens5].map((m, mi) => (
                        <tr key={mi}>
                          <Label>{`x ${f(m)}  (ks = ${f(m * input.ks)})`}</Label>
                          {result.sens[block][mi].map((v, ci) => (<td key={ci} className="bf-calc">{f(v)}</td>))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ))}
            </div>
          </Panel>

          <Panel
            title="Total building load (service) - for average pressure q and soil stiffness k"
            note="Wall heights are added to the wall loads (kPa x m). Wall lengths / types are as in the original sheet - CONFIRM: the edge-beam loads assume timber weatherboard while brick veneer is listed here. k is governed by q."
          >
            <div className="sx-scroll"><table className="sx-table bf-table rs-results">
              <thead>
                <tr>
                  <th>Item</th><th className="sx-num">Qty (m² | m)</th><th className="sx-num">Height (m)</th>
                  <th className="sx-num">Dead kPa</th><th className="sx-num">Dead kN</th>
                  <th className="sx-num">Live kPa</th><th className="sx-num">Live kN</th>
                </tr>
              </thead>
              <tbody>
                {result.loadRows.map((r) => (
                  <tr key={r.item}>
                    <Label>{r.item}</Label>
                    <td className="bf-calc">{f(r.qty)}</td>
                    <td className="bf-calc">{r.h === null ? '' : f(r.h)}</td>
                    <td className="bf-calc">{f(r.deadKPa)}</td>
                    <td className="bf-calc">{f(r.deadKN)}</td>
                    <td className="bf-calc">{r.liveKPa === null ? '' : f(r.liveKPa)}</td>
                    <td className="bf-calc">{r.liveKN === null ? '' : f(r.liveKN)}</td>
                  </tr>
                ))}
                <tr className="rs-subhead">
                  <Label>Total</Label><td /><td /><td />
                  <td className="bf-calc">{f(result.deadTotal)}</td><td />
                  <td className="bf-calc">{f(result.liveTotal)}</td>
                </tr>
                <tr><Label>Live-load area reduction (0.3 + 3 / sqrt(A))</Label><td className="bf-calc">{f(result.liveReduction)}</td><td colSpan={5} /></tr>
                <tr><Label>Total service load</Label><td className="bf-calc">{f(result.totalLoad)}</td><td className="sx-unit">kN</td><td colSpan={4} /></tr>
                <tr><Label>Average pressure q = load / slab area</Label><td className="bf-calc">{f(result.derived.q)}</td><td className="sx-unit">kPa</td><td colSpan={4} /></tr>
                <tr><Label>Soil stiffness k = max(100q, 1000)</Label><td className="bf-calc">{f(result.derived.k)}</td><td className="sx-unit">kPa/m</td><td colSpan={4} /></tr>
              </tbody>
            </table></div>
          </Panel>

          <Panel
            title="Quick bounding check - end-cantilever model (not part of the beam-on-springs pass / fail; also supplies the section capacities)"
            note="Centre heave: cantilever of length e loaded by the end wall and slab (1.2G + 1.5Q). Edge heave: heave force F = k(1 - wf) e ym against 0.9G. The beam-on-springs model above governs the result."
          >
            <CaseTable
              cases={result.cases}
              lines={[
                { label: 'Beam length in direction', unit: 'm', get: (c) => c.bound.len, note: 'L (long) / B (short)' },
                { label: 'Design mound movement ym', unit: 'mm', get: (c) => c.bound.ym, note: '0.7 ys centre; 0.5 ys edge' },
                { label: 'Edge distance e', unit: 'm', get: (c) => c.bound.e, note: 'C: Hs/8 + ym/36 (>= s); E: min(0.2L, 0.6 + ym/25)' },
                { label: 'Soil stiffness k (100q rule)', unit: 'kPa/m', get: (c) => c.bound.k, note: 'cantilever check only' },
                { label: 'Edge heave force F = k(1 - wf) e ym', unit: 'kN/m', get: (c) => c.bound.F, note: 'triangular, resultant at wf.e' },
                { label: 'Edge point load per rib P*', unit: 'kN', get: (c) => c.bound.Pstar, note: 'C: 1.2G + 1.5Q; E: 0.9G only' },
                { label: 'Slab / rib UDL on cantilever w*', unit: 'kN/m', get: (c) => c.bound.wstar, note: 'C: 1.2g (+1.5q); E: 0.9g' },
                { label: 'Design moment at root M*', unit: 'kNm', get: (c) => c.bound.Mstar, note: 'C hogging; E sagging' },
                { label: 'Design shear at root V*', unit: 'kN', get: (c) => c.bound.Vstar },
                { label: 'Tension steel As (incl. mesh, top)', unit: 'mm²', get: (_c, k) => (CASE_NAMES[k].endsWith('Centre') ? result.capCentre : result.capEdge).As, note: 'C: top bar + mesh x s; E: bottom' },
                { label: 'Effective depth d', unit: 'mm', get: (_c, k) => (CASE_NAMES[k].endsWith('Centre') ? result.capCentre : result.capEdge).d },
                { label: 'Compression width b', unit: 'mm', get: (_c, k) => (CASE_NAMES[k].endsWith('Centre') ? result.capCentre : result.capEdge).b, note: 'C: bw; E: T-flange bf' },
                { label: 'Stress block depth a', unit: 'mm', get: (_c, k) => (CASE_NAMES[k].endsWith('Centre') ? result.capCentre : result.capEdge).a, note: 'T-section if a > t' },
                { label: 'Flexural capacity phiMn', unit: 'kNm', get: (_c, k) => (CASE_NAMES[k].endsWith('Centre') ? result.capCentre : result.capEdge).phiMn, note: 'NZS 3101 (used by BEF checks)' },
                { label: 'Flexure  M* / phiMn', get: (c) => c.bound.flexUtil, cls: (c) => overClass(c.bound.flexUtil) },
                { label: 'Web steel ratio rw = As / (bw d)', unit: '%', get: (_c, k) => (CASE_NAMES[k].endsWith('Centre') ? result.capCentre : result.capEdge).rw * 100, note: 'flange steel counted (T-section)' },
                { label: 'Concrete shear phiVc', unit: 'kN', get: (_c, k) => (CASE_NAMES[k].endsWith('Centre') ? result.capCentre : result.capEdge).phiVc, note: "web bw.d; vb = (0.07 + 10 rw) sqrt f'c <= 0.2 sqrt f'c" },
                { label: 'Stirrup shear phiVs', unit: 'kN', get: (_c, k) => (CASE_NAMES[k].endsWith('Centre') ? result.capCentre : result.capEdge).phiVs, note: 'from stirrup inputs' },
                { label: 'Shear capacity phiVn', unit: 'kN', get: (_c, k) => (CASE_NAMES[k].endsWith('Centre') ? result.capCentre : result.capEdge).phiVn, note: 'limited to max shear stress' },
                { label: 'Shear  V* / phiVn', get: (c) => c.bound.shearUtil, cls: (c) => overClass(c.bound.shearUtil) },
                { label: 'Required Av/s', unit: 'mm²/mm', get: (c) => c.bound.avs, note: 'incl. minimum when V* > 0.5 phiVc' },
                { label: 'Max spacing, 2-leg (chosen / HD10) bar', unit: 'mm', get: (c) => c.bound.spacing, note: '<= 0.5d, <= 600' },
              ]}
            />
          </Panel>

          <Panel title="Notes and assumptions to confirm">
            <Fragment>
              <ol className="rs-notes">{NOTES.map((t) => (<li key={t}>{t}</li>))}</ol>
            </Fragment>
          </Panel>
        </>
      )}
    </div>
  );
}
