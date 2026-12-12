// NZS 1170 loads: one tab per load case (gravity, wind, snow, earthquake) plus summary and
// combinations. Same sheet-style UI as the other tools. Yellow cells are inputs; a blank input
// uses the default the workbook links to.

import { useMemo, useState, type KeyboardEvent } from 'react';
import { Check, Copy, RotateCcw } from 'lucide-react';

import { gridKeyDown } from '../../gridKeyDown';
import { f, isBad } from '../../sheetCells';
import { ToolCheckToolbar, useToolCheckControls } from '../../ToolCheckToolbar';
import { useToolCheckInputs, useToolState, type ToolProps } from '../../useToolState';
import '../beam-fea/beam-fea.css';
import './nzs1170-loads.css';
import CombosTab from './CombosTab';
import GravityTab from './GravityTab';
import { computeLoads, isNzsError, type NzsResult } from './nzsCalc';
import {
  TAB_IDS, buildInput, defaultState, loadState, numericStrings, type State, type TabId,
} from './nzsState';
import NotesTab from './NotesTab';
import SeismicTab from './SeismicTab';
import SiteTab from './SiteTab';
import SnowTab from './SnowTab';
import SummaryTab from './SummaryTab';
import type { TabProps } from './ui';
import WindTab from './WindTab';

const TABS: { id: TabId; label: string; letter?: string }[] = [
  { id: 'summary', label: 'Summary' },
  { id: 'site', label: 'Site & criteria' },
  { id: 'gravity', label: 'Gravity', letter: 'G, Q' },
  { id: 'wind', label: 'Wind', letter: 'W' },
  { id: 'snow', label: 'Snow', letter: 'S' },
  { id: 'seismic', label: 'Earthquake', letter: 'E' },
  { id: 'combos', label: 'Combinations' },
  { id: 'notes', label: 'Notes' },
];

const PANELS: Record<TabId, (p: TabProps) => JSX.Element> = {
  summary: SummaryTab, site: SiteTab, gravity: GravityTab, wind: WindTab, snow: SnowTab,
  seismic: SeismicTab, combos: CombosTab, notes: NotesTab,
};

export default function NzsLoadsTool({ storageKey }: ToolProps) {
  const [state, setState] = useToolState(storageKey, loadState);
  const [reporting, setReporting] = useState(false);
  const [copied, setCopied] = useState(false);

  const set = (patch: Partial<State>) => setState((s) => ({ ...s, ...patch }));
  const setDir: TabProps['setDir'] = (i, patch) =>
    setState((s) => ({ ...s, dirs: s.dirs.map((d, k) => (k === i ? { ...d, ...patch } : d)) }));
  const setComp: TabProps['setComp'] = (i, patch) =>
    setState((s) => ({ ...s, comps: s.comps.map((c, k) => (k === i ? { ...c, ...patch } : c)) }));
  const setLine: TabProps['setLine'] = (i, patch) =>
    setState((s) => ({ ...s, lines: s.lines.map((l, k) => (k === i ? { ...l, ...patch } : l)) }));
  const setFactor: TabProps['setFactor'] = (key, v) =>
    setState((s) => ({ ...s, factors: { ...s.factors, [key]: v } }));

  const hasBad = useMemo(() => numericStrings(state).some(isBad), [state]);
  const input = useMemo(() => buildInput(state), [state]);
  const outcome = useMemo(
    () => (hasBad ? { error: 'Some cells are not numbers - fix the highlighted cells.' } : computeLoads(input)),
    [input, hasBad],
  );
  const result: NzsResult | null = isNzsError(outcome) ? null : outcome;
  const check = useToolCheckControls();
  const checkTitle = check ? check.targetReference || check.projectName : state.project;
  useToolCheckInputs(state, result !== null);
  const errText = isNzsError(outcome) ? outcome.error : '';

  const reset = () => setState(defaultState());

  const copy = async () => {
    if (!result) return;
    const { wind: w, snow: s, seismic: q, combos: k } = result;
    const lines = [
      `NZS 1170 loads${checkTitle ? ` - ${checkTitle}` : ''}`,
      `Criteria: ${result.criteria.windUlsText}; snow ${result.criteria.snowText}; ${result.criteria.eqText}`,
      `Wind: VR ${f(w.vrUls)} m/s, Vdes ${f(w.vdesUls)} m/s, q ${f(w.qUls)} kPa, force ${f(w.forceUls)} kN, roof suction ${f(w.roofSuction)} kPa, roof pressure ${f(w.roofPressure)} kPa`,
      `Snow: sg ${f(s.sgUls)} kPa, s ${f(s.sUls)} kPa ULS / ${f(s.sSls)} kPa SLS`,
      `Earthquake: T1 ${f(q.t1)} s, Cd ${f(q.uls.cdDesign)}, Wt ${f(q.wt)} kN, V ${f(q.vUls)} kN ULS, governing ${q.governing}`,
      `Roof: downward ${f(k.roofDown)} kPa, uplift ${f(k.roofUplift)} kPa`,
    ];
    try {
      await navigator.clipboard.writeText(lines.join('\n'));
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      // Clipboard can be blocked.
    }
  };

  const onTabKey = (e: KeyboardEvent<HTMLButtonElement>, i: number) => {
    let n = i;
    if (e.key === 'ArrowRight') n = (i + 1) % TABS.length;
    else if (e.key === 'ArrowLeft') n = (i - 1 + TABS.length) % TABS.length;
    else if (e.key === 'Home') n = 0;
    else if (e.key === 'End') n = TABS.length - 1;
    else return;
    e.preventDefault();
    set({ tab: TABS[n].id });
    document.getElementById(`nl-tab-${TABS[n].id}`)?.focus();
  };

  const props: TabProps = { state, set, setDir, setComp, setLine, setFactor, input, result };
  const Panel = PANELS[TAB_IDS.includes(state.tab) ? state.tab : 'summary'];

  return (
    <div className="nl-root" onKeyDown={gridKeyDown}>
      <ToolCheckToolbar setReporting={setReporting} actions={<>
        <button type="button" className="sx-btn" onClick={copy} disabled={!result} title="Copy the results as text">
          {copied ? <Check size={13} /> : <Copy size={13} />}
          {copied ? 'Copied' : 'Copy results'}
        </button>
        <button type="button" className="sx-btn" onClick={reset} title="Back to the example building">
          <RotateCcw size={13} />
          Reset
        </button>
      </>}>
        <span className="sx-field">Units: kPa, kN, m, s</span>
      </ToolCheckToolbar>
      <p className={`sx-note ${result ? '' : 'sx-error'}`} role="status" style={{ border: '1px solid var(--sx-grid)', borderTop: 0 }}>
        {result ? 'Yellow cells are inputs; a blank cell uses the default shown in grey.' : errText}
      </p>

      <div className="nl-tabs" role="tablist" aria-label="Load cases">
        {TABS.map((t, i) => (
          <button
            key={t.id}
            id={`nl-tab-${t.id}`}
            type="button"
            role="tab"
            className="nl-tab"
            aria-selected={state.tab === t.id}
            aria-controls="nl-panel"
            tabIndex={state.tab === t.id ? 0 : -1}
            onClick={() => set({ tab: t.id })}
            onKeyDown={(e) => onTabKey(e, i)}
          >
            {t.label}
            {t.letter && <span className="nl-tab-letter">{t.letter}</span>}
          </button>
        ))}
      </div>
      <div id="nl-panel" role="tabpanel" aria-labelledby={`nl-tab-${state.tab}`}>
        {reporting ? TABS.map(tab => {
          const Page = PANELS[tab.id];
          return <section key={tab.id}><h2>{tab.label}</h2><Page {...props} /></section>;
        }) : <Panel {...props} />}
      </div>
    </div>
  );
}
