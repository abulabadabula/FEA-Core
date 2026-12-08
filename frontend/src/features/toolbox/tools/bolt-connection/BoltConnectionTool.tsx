// Steel beam bolted connections to NZS 3404: fin plate shear connection and in-line beam splice.
//
// Yellow cells are inputs, everything else is calculated. The longitudinal and cross-section
// drawings sit top right, next to the inputs; the code checks, bolt group forces and notes are
// in the lower part of the page.

import { useEffect, useMemo, useState } from 'react';
import { Check, Copy, RotateCcw } from 'lucide-react';

import { gridKeyDown } from '../../gridKeyDown';
import { FieldGrid, NumCell, SelCell, f, isBad, type Field } from '../../sheetCells';
import { parseNumber } from '../../units';
import '../beam-fea/beam-fea.css';
import { DEFAULT_DESIGNATION, steelNames, type SteelFamily } from '../beam-fea/steelSections';
import { FinCross, FinLongitudinal, SpliceCross, SpliceLongitudinal } from './BoltDiagrams';
import {
  isBoltError, solveBolt, type BoltInput, type BoltResult, type CheckRow, type ConnType,
} from './boltCalc';
import { BOLT_GRADES, BOLT_SIZES, PLATE_GRADES, SECTION_GRADES, findBoltSize } from './boltData';
import './bolt-connection.css';

// ---------------------------------------------------------------------------
// State
// ---------------------------------------------------------------------------

interface State {
  type: ConnType;
  V: string; M: string; N: string;
  boltSize: string; boltGrade: string; threads: string; edges: string;
  family: string; designation: string; grade: string;
  supFamily: string; supDesignation: string;
  plateGrade: string; clr: string; gap: string;
  // fin plate
  fpT: string; fpNr: string; fpNc: string; fpP: string; fpG: string; fpA1: string; fpE1: string; fpE2: string;
  // splice flange plates
  spFlOuterT: string; spFlOuterB: string; spFlInner: string; spFlInnerT: string;
  spFlNrow: string; spFlNcol: string; spFlP: string; spFlG: string; spFlA1: string; spFlE2: string;
  // splice web plates
  spWbBoth: string; spWbT: string;
  spWbNr: string; spWbNc: string; spWbPv: string; spWbPh: string; spWbA1: string; spWbE1: string; spWbE2: string;
}

const storageKey = (t: ConnType) => `toolbox.bolt-${t === 'Fin plate' ? 'fin-plate' : 'beam-splice'}.v1`;
const BEAM_FAMILIES: SteelFamily[] = ['UB', 'UC'];
const SUP_FAMILIES: SteelFamily[] = ['UB', 'UC', 'PFC'];
const THREADS = ['Threads in shear plane', 'Threads excluded'];
const EDGES = ['Rolled / machine cut', 'Sheared / hand flame cut'];
const YESNO = ['Yes', 'No'];

const defaultState = (): State => ({
  type: 'Fin plate',
  V: '150', M: '150', N: '0',
  boltSize: 'M20', boltGrade: '8.8/S', threads: THREADS[0], edges: EDGES[0],
  family: 'UB', designation: '310UB40.4', grade: 'G300',
  supFamily: 'UB', supDesignation: '460UB67.1',
  plateGrade: '300', clr: '15', gap: '10',
  fpT: '10', fpNr: '3', fpNc: '1', fpP: '70', fpG: '70', fpA1: '60', fpE1: '40', fpE2: '40',
  spFlOuterT: '12', spFlOuterB: '150', spFlInner: 'No', spFlInnerT: '10',
  spFlNrow: '2', spFlNcol: '3', spFlP: '60', spFlG: '90', spFlA1: '40', spFlE2: '40',
  spWbBoth: 'Yes', spWbT: '6',
  spWbNr: '3', spWbNc: '2', spWbPv: '70', spWbPh: '60', spWbA1: '40', spWbE1: '40', spWbE2: '40',
});

function normalise(s: State, fixed: ConnType): State {
  const next = { ...s, type: fixed };
  if (!BEAM_FAMILIES.includes(next.family as SteelFamily)) next.family = 'UB';
  if (!steelNames(next.family as SteelFamily).includes(next.designation)) {
    next.designation = DEFAULT_DESIGNATION[next.family as SteelFamily];
  }
  if (!SUP_FAMILIES.includes(next.supFamily as SteelFamily)) next.supFamily = 'UB';
  if (!steelNames(next.supFamily as SteelFamily).includes(next.supDesignation)) {
    next.supDesignation = DEFAULT_DESIGNATION[next.supFamily as SteelFamily];
  }
  if (!findBoltSize(next.boltSize)) next.boltSize = 'M20';
  if (!BOLT_GRADES.some((g) => g.name === next.boltGrade)) next.boltGrade = '8.8/S';
  return next;
}

function loadState(fixed: ConnType): State {
  try {
    const raw = window.localStorage.getItem(storageKey(fixed));
    if (raw) return normalise({ ...defaultState(), ...(JSON.parse(raw) as Partial<State>) }, fixed);
  } catch {
    // Fall through to the defaults.
  }
  return normalise(defaultState(), fixed);
}

const num = (text: string) => parseNumber(text);

function buildInput(s: State): BoltInput {
  return {
    type: s.type,
    V: num(s.V), M: num(s.M), N: num(s.N),
    boltSize: s.boltSize, boltGrade: s.boltGrade,
    threadsInPlane: s.threads === THREADS[0], shearedEdges: s.edges === EDGES[1],
    family: s.family, designation: s.designation, grade: s.grade,
    supFamily: s.supFamily, supDesignation: s.supDesignation,
    plateGrade: s.plateGrade, clr: num(s.clr), gap: num(s.gap),
    fpT: num(s.fpT), fpNr: num(s.fpNr), fpNc: num(s.fpNc), fpP: num(s.fpP), fpG: num(s.fpG),
    fpA1: num(s.fpA1), fpE1: num(s.fpE1), fpE2: num(s.fpE2),
    spFlOuterT: num(s.spFlOuterT), spFlOuterB: num(s.spFlOuterB), spFlInner: s.spFlInner === 'Yes', spFlInnerT: num(s.spFlInnerT),
    spFlNrow: num(s.spFlNrow), spFlNcol: num(s.spFlNcol), spFlP: num(s.spFlP), spFlG: num(s.spFlG),
    spFlA1: num(s.spFlA1), spFlE2: num(s.spFlE2),
    spWbBoth: s.spWbBoth === 'Yes', spWbT: num(s.spWbT),
    spWbNr: num(s.spWbNr), spWbNc: num(s.spWbNc), spWbPv: num(s.spWbPv), spWbPh: num(s.spWbPh),
    spWbA1: num(s.spWbA1), spWbE1: num(s.spWbE1), spWbE2: num(s.spWbE2),
  };
}

/** Numeric cells that matter for the chosen connection type (the others are ignored). */
function activeNumeric(s: State): string[] {
  const common: (keyof State)[] = ['V', 'N', 'clr', 'gap'];
  const fin: (keyof State)[] = ['fpT', 'fpNr', 'fpNc', 'fpP', 'fpG', 'fpA1', 'fpE1', 'fpE2'];
  const splice: (keyof State)[] = [
    'M', 'spFlOuterT', 'spFlOuterB', 'spFlNrow', 'spFlNcol', 'spFlP', 'spFlG', 'spFlA1', 'spFlE2',
    'spWbT', 'spWbNr', 'spWbNc', 'spWbPv', 'spWbPh', 'spWbA1', 'spWbE1', 'spWbE2',
    ...(s.spFlInner === 'Yes' ? (['spFlInnerT'] as (keyof State)[]) : []),
  ];
  const keys = s.type === 'Fin plate' ? [...common, ...fin] : [...common, ...splice];
  return keys.map((k) => s[k] as string);
}

// ---------------------------------------------------------------------------
// Page
// ---------------------------------------------------------------------------

export default function BoltConnectionTool({ connType }: { connType: ConnType }) {
  const [state, setState] = useState<State>(() => loadState(connType));
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    try {
      window.localStorage.setItem(storageKey(connType), JSON.stringify(state));
    } catch {
      // Storage can be blocked; the tool works without it.
    }
  }, [state, connType]);

  const set = (patch: Partial<State>) => setState((s) => normalise({ ...s, ...patch }, connType));

  const hasBad = useMemo(() => activeNumeric(state).some(isBad), [state]);
  const input = useMemo(() => buildInput(state), [state]);
  const outcome = useMemo(
    () => (hasBad ? { error: 'Some cells are not numbers - fix the highlighted cells.' } : solveBolt(input)),
    [input, hasBad],
  );
  const result: BoltResult | null = isBoltError(outcome) ? null : outcome;
  const errText = isBoltError(outcome) ? outcome.error : '';
  const isFin = state.type === 'Fin plate';

  const reset = () => {
    try { window.localStorage.removeItem(storageKey(connType)); } catch { /* ignore */ }
    setState(normalise(defaultState(), connType));
  };

  const copy = async () => {
    if (!result) return;
    const lines = [
      `${result.title} - ${result.sectionDesc}, ${result.boltDesc} (NZS 3404)`,
      result.overall,
      ...result.summary.map((s) => `${s.label}: ${s.value}`),
      '',
      ...result.checks
        .filter((c) => c.status !== 'INFO')
        .map((c) => `${c.status} | ${c.group} | ${c.label} (${c.ref}) | ${f(c.demand)} / ${f(c.capacity)} ${c.unit} = ${f(c.util)}`),
    ];
    try {
      await navigator.clipboard.writeText(lines.join('\n'));
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      // Clipboard can be blocked.
    }
  };

  const nc = (key: keyof State, label: string, title?: string, disabled?: boolean): Field => ({
    label, title,
    cell: <NumCell value={state[key] as string} disabled={disabled} onChange={(v) => set({ [key]: v } as Partial<State>)} />,
  });
  const sc = (key: keyof State, label: string, options: string[], title?: string): Field => ({
    label, title,
    cell: <SelCell value={state[key] as string} options={options} onChange={(v) => set({ [key]: v } as Partial<State>)} />,
  });
  const calc = (label: string, value: string, title?: string): Field => ({
    label, title, cell: <td className="bf-calc">{value}</td>,
  });

  const sizeInfo = findBoltSize(state.boltSize);
  const secNames = steelNames(state.family as SteelFamily);
  const supNames = steelNames(state.supFamily as SteelFamily);

  const actions: Field[] = [
    nc('V', 'Design shear V* (kN)'),
    nc('M', 'Design moment M* (kNm)', isFin ? 'Not used for the fin plate: the eccentricity moment is taken from V* e' : undefined, isFin),
    nc('N', 'Design axial N* (kN, +ve tension)'),
  ];

  const materials: Field[] = [
    sc('boltSize', 'Bolt size', BOLT_SIZES.map((b) => b.name)),
    sc('boltGrade', 'Bolt grade', BOLT_GRADES.map((g) => g.name), 'AS/NZS 1252 high strength structural bolt 8.8/S, or 4.6/S commercial'),
    calc('Standard hole diameter (mm)', sizeInfo ? f(sizeInfo.dh) : '-'),
    sc('threads', 'Threads', THREADS, 'Threads in the shear plane use the minor diameter area Ac; threads excluded use the shank area Ao'),
    sc('family', isFin ? 'Supported beam type' : 'Beam type', BEAM_FAMILIES),
    {
      label: isFin ? 'Supported beam section' : 'Beam section',
      cell: <SelCell value={state.designation} options={secNames} onChange={(v) => set({ designation: v })} />,
    },
    sc('grade', 'Beam steel grade', SECTION_GRADES),
    sc('plateGrade', 'Plate grade (AS/NZS 3678)', PLATE_GRADES),
    sc('edges', 'Plate edges', EDGES, 'Edge distance factor 1.5 df for rolled or machine cut edges, 1.75 df for sheared or hand flame cut'),
    nc('clr', 'Root clearance, plate to flange (mm)'),
    ...(isFin
      ? [
        sc('supFamily', 'Supporting member type', SUP_FAMILIES),
        {
          label: 'Supporting member section',
          cell: <SelCell value={state.supDesignation} options={supNames} onChange={(v) => set({ supDesignation: v })} />,
        },
        nc('gap', 'Beam end set-back from support (mm)'),
      ]
      : [nc('gap', 'Gap between beam ends (mm)')]),
  ];

  const finFields: Field[] = [
    nc('fpT', 'Fin plate thickness t (mm)'),
    nc('fpNr', 'Bolt rows (vertical)', 'Whole number from 1 to 12'),
    nc('fpNc', 'Bolt columns (1 or 2)'),
    nc('fpP', 'Vertical pitch p (mm)'),
    nc('fpG', 'Gauge g between columns (mm)'),
    nc('fpA1', 'a1: weld line to first column (mm)', 'Distance from the support face (weld line) to the first bolt column'),
    nc('fpE1', 'e1: top / bottom end distance (mm)'),
    nc('fpE2', 'e2: last column to free edge (mm)'),
  ];

  const spFlange: Field[] = [
    nc('spFlOuterT', 'Outer plate thickness (mm)'),
    nc('spFlOuterB', 'Outer plate width (mm)'),
    sc('spFlInner', 'Inner flange plates', YESNO, 'A pair of plates on the inside face of each flange, either side of the web (double shear)'),
    nc('spFlInnerT', 'Inner plate thickness (mm)', undefined, state.spFlInner !== 'Yes'),
    nc('spFlNrow', 'Bolt rows across the flange', 'Even when inner plates are used'),
    nc('spFlNcol', 'Bolt columns along the beam (each side)'),
    nc('spFlP', 'Pitch along the beam (mm)'),
    nc('spFlG', 'Gauge across the flange (mm)'),
    nc('spFlA1', 'Beam end to first bolt (mm)'),
    nc('spFlE2', 'Last bolt to plate end (mm)'),
  ];

  const spWeb: Field[] = [
    sc('spWbBoth', 'Web plates on both sides', YESNO, 'Both sides makes the web bolts double shear'),
    nc('spWbT', 'Web plate thickness (mm)'),
    nc('spWbNr', 'Bolt rows (vertical)'),
    nc('spWbNc', 'Bolt columns (each side)'),
    nc('spWbPv', 'Vertical pitch (mm)'),
    nc('spWbPh', 'Horizontal pitch (mm)'),
    nc('spWbA1', 'Beam end to first bolt (mm)'),
    nc('spWbE1', 'Top / bottom end distance (mm)'),
    nc('spWbE2', 'Last bolt to plate end (mm)'),
  ];

  return (
    <>
      <div className="sx-toolbar">
        <strong className="bc-title">{isFin ? 'Fin plate shear connection' : 'Beam splice connection'}</strong>
        <span className="sx-panel-actions" style={{ marginLeft: 'auto' }}>
          <button type="button" className="sx-btn" onClick={copy} disabled={!result} title="Copy the results as text">
            {copied ? <Check size={13} /> : <Copy size={13} />}
            {copied ? 'Copied' : 'Copy results'}
          </button>
          <button type="button" className="sx-btn" onClick={reset} title="Back to the example connection">
            <RotateCcw size={13} />
            Reset
          </button>
        </span>
      </div>
      <p
        className={`sx-note ${result ? '' : 'sx-error'}`} role="status"
        style={{ border: '1px solid var(--sx-grid)', borderTop: 0 }}
      >
        {result
          ? `Bolted ${state.type.toLowerCase()} to NZS 3404:1997. Units: kN, kNm, mm, MPa. Actions are design (ultimate) values.`
          : errText}
      </p>

      {/* ---------------- top: inputs left, drawings right ---------------- */}
      <div className="bc-top" onKeyDown={gridKeyDown}>
        <div className="sx-stack">
          <section className="sx-panel">
            <h3 className="sx-panel-title">1  Design actions</h3>
            <FieldGrid fields={actions} />
          </section>
          <section className="sx-panel">
            <h3 className="sx-panel-title">2  Bolts, sections and plates</h3>
            <FieldGrid fields={materials} />
          </section>
          {isFin ? (
            <section className="sx-panel">
              <h3 className="sx-panel-title">3  Fin plate and bolt layout</h3>
              <FieldGrid fields={finFields} />
            </section>
          ) : (
            <>
              <section className="sx-panel">
                <h3 className="sx-panel-title">3  Flange splice plates and bolts</h3>
                <FieldGrid fields={spFlange} />
              </section>
              <section className="sx-panel">
                <h3 className="sx-panel-title">4  Web splice plates and bolts</h3>
                <FieldGrid fields={spWeb} />
              </section>
            </>
          )}
        </div>

        <div className="sx-stack">
          <section className="sx-panel">
            <h3 className="sx-panel-title">Longitudinal section</h3>
            {result?.fin && <FinLongitudinal geo={result.fin} />}
            {result?.splice && <SpliceLongitudinal geo={result.splice} />}
            {!result && <p className="sx-note sx-error">{errText}</p>}
          </section>
          <section className="sx-panel">
            <h3 className="sx-panel-title">Cross section {isFin ? 'A - A' : 'B - B'}</h3>
            {result?.fin && <FinCross geo={result.fin} />}
            {result?.splice && <SpliceCross geo={result.splice} />}
            {!result && <p className="sx-note sx-error">{errText}</p>}
          </section>
        </div>
      </div>

      {result && (
        <>
          {/* ---------------- results ---------------- */}
          <section className="sx-panel bf-full">
            <h3 className="sx-panel-title">{isFin ? '4' : '5'}  Code checks to NZS 3404  -  {result.sectionDesc}, {result.boltDesc}</h3>
            <p className={`bf-pass-bar ${result.pass ? 'bf-ok' : 'bf-fail'}`}>{result.overall}</p>
            <div className="sx-scroll"><table className="sx-table bf-table">
              <thead>
                <tr>
                  <th>Check</th><th>Clause</th><th className="sx-num">Demand</th><th className="sx-num">Capacity</th>
                  <th>Unit</th><th className="sx-num">Ratio</th><th>Result</th><th>Note</th>
                </tr>
              </thead>
              <tbody>
                {groupRows(result.checks).map((g) => (
                  <GroupBlock key={g.group} group={g.group} rows={g.rows} />
                ))}
              </tbody>
            </table></div>
          </section>

          <div className="bf-two">
            <section className="sx-panel">
              <h3 className="sx-panel-title">{isFin ? '5' : '6'}  Design summary</h3>
              <div className="sx-scroll"><table className="sx-table bf-table bf-fixed">
                <colgroup><col style={{ width: '55%' }} /><col style={{ width: '45%' }} /></colgroup>
                <tbody>
                  {result.summary.map((s) => (
                    <tr key={s.label}><td className="bf-label">{s.label}</td><td className="bf-calc">{s.value}</td></tr>
                  ))}
                  <tr><td className="bf-label">Governing strength check</td><td className="bf-calc">{result.governing}</td></tr>
                </tbody>
              </table></div>
            </section>

            {result.groups.map((g) => (
              <section className="sx-panel" key={g.title}>
                <h3 className="sx-panel-title">{isFin ? '6' : '7'}  {g.title}</h3>
                <div className="sx-scroll"><table className="sx-table bf-table">
                  <thead>
                    <tr>
                      <th>Bolt</th><th className="sx-num">x (mm)</th><th className="sx-num">y (mm)</th>
                      <th className="sx-num">Fx (kN)</th><th className="sx-num">Fy (kN)</th><th className="sx-num">R (kN)</th>
                      <th className="sx-num">R / φVf</th>
                      {g.plies.map((p) => (<th key={p.name} className="sx-num">Bearing: {p.name.replace(/ \(.*\)/, '')}</th>))}
                    </tr>
                  </thead>
                  <tbody>
                    {g.bolts.map((b) => (
                      <tr key={b.id}>
                        <td className="bf-label">{b.id}</td>
                        <td className="bf-calc">{f(b.x)}</td><td className="bf-calc">{f(b.y)}</td>
                        <td className="bf-calc">{f(b.Fx)}</td><td className="bf-calc">{f(b.Fy)}</td>
                        <td className="bf-calc">{f(b.R)}</td>
                        <td className={b.shear <= 1 ? 'bf-calc' : 'bf-calc bf-fail'}>{f(b.shear)}</td>
                        {b.bearing.map((u, k) => (
                          <td key={k} className={u <= 1 ? 'bf-calc' : 'bf-calc bf-fail'}>{f(u)}</td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table></div>
                <p className="sx-note">
                  Bolt group centroid at the origin. Elastic method: direct shear {f(g.V)} kN and axial {f(g.N)} kN shared
                  equally, plus the moment {f(g.M)} kNm (e = {f(g.ex)} mm) resisted by rotation about the centroid,
                  polar moment Σr² = {f(g.Ip)} mm². φVf = {f(g.phiVf)} kN per bolt ({g.planes} shear plane{g.planes > 1 ? 's' : ''}).
                </p>
              </section>
            ))}
          </div>

          <section className="sx-panel bf-full">
            <h3 className="sx-panel-title">{isFin ? '7' : '8'}  Basis and limitations</h3>
            <p className="sx-note">
              BASIS (NZS 3404.1:1997): bolt in shear Vf = 0.62 fuf kr (nn Ac + nx Ao), φ = 0.8 (cl 9.3.2.1); ply in bearing
              Vb = 3.2 df tp fup but not more than ae tp fup, φ = 0.9 (cl 9.3.2.4); minimum pitch 2.5 df, edge distance
              1.5 df or 1.75 df, maximum edge distance the lesser of 12 t and 150 mm (cl 9.6); block shear (cl 9.1.9, φ = 0.75);
              plate shear 0.6 fy Ag with the reduction for shear and bending (cl 5.11, 5.12); tension members (cl 7.2).
              Bolts are bearing type, snug tight or tensioned; friction (slip critical) connections are not designed here.
              Bolt and plate strengths come from AS/NZS 1252 and AS/NZS 3678, and the sections from AS/NZS 3679.1. Check each
              table against the standard before use.
            </p>
            {result.notes.map((n) => (<p className="sx-note" key={n}>{n}</p>))}
            <p className="sx-note">
              This tool is a design aid. Its results must be checked against an independent calculation by a suitably
              qualified engineer before use in design.
            </p>
          </section>
        </>
      )}
    </>
  );
}

// ---------------------------------------------------------------------------
// Check table
// ---------------------------------------------------------------------------

function groupRows(rows: CheckRow[]): { group: string; rows: CheckRow[] }[] {
  const out: { group: string; rows: CheckRow[] }[] = [];
  rows.forEach((r) => {
    const last = out[out.length - 1];
    if (last && last.group === r.group) last.rows.push(r);
    else out.push({ group: r.group, rows: [r] });
  });
  return out;
}

function GroupBlock({ group, rows }: { group: string; rows: CheckRow[] }) {
  return (
    <>
      <tr><td className="bf-label bc-group" colSpan={8}>{group}</td></tr>
      {rows.map((r) => (
        <tr key={`${group}-${r.label}`}>
          <td className="bf-label">{r.label}</td>
          <td className="bf-label">{r.ref}</td>
          {r.status === 'INFO' ? (
            <>
              <td className="bf-calc" colSpan={4} />
              <td className="bf-calc">NOTE</td>
            </>
          ) : (
            <>
              <td className="bf-calc">{f(r.demand)}</td>
              <td className="bf-calc">{f(r.capacity)}</td>
              <td className="bf-label">{r.unit}</td>
              <td className={r.status === 'OK' ? 'bf-calc' : 'bf-calc bf-fail'}>{Number.isFinite(r.util) ? r.util.toFixed(2) : '-'}</td>
              <td className={r.status === 'OK' ? 'bf-ok' : 'bf-fail'}>{r.status}</td>
            </>
          )}
          <td className="bf-label bc-note">{r.note ?? ''}</td>
        </tr>
      ))}
    </>
  );
}
