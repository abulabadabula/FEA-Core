// Small building blocks shared by the tabs of the NZS 1170 loads tool: the tab props, text
// cells, panels and a generic read-only table. They only use the sx-* and bf-* classes.

import { isValidElement, type ReactNode } from 'react';

import { NumCell, f, type Field } from '../../sheetCells';
import type { CompRow, DirRow, FactorTexts, LineRow, State } from './nzsState';
import type { NzsInput, NzsResult } from './nzsCalc';

export interface TabProps {
  state: State;
  set: (patch: Partial<State>) => void;
  setDir: (i: number, patch: Partial<DirRow>) => void;
  setComp: (i: number, patch: Partial<CompRow>) => void;
  setLine: (i: number, patch: Partial<LineRow>) => void;
  setFactor: (key: keyof FactorTexts, v: string) => void;
  input: NzsInput;
  result: NzsResult | null;
}

type StringKeys = { [K in keyof State]: State[K] extends string ? K : never }[keyof State];

/** A labelled number input bound to a string field of the page state. */
export function numField(
  state: State, set: (patch: Partial<State>) => void, key: StringKeys, label: string,
  title?: string, placeholder?: string,
): Field {
  return {
    label, title,
    cell: <NumCell value={state[key]} placeholder={placeholder} onChange={(v) => set({ [key]: v } as Partial<State>)} />,
  };
}

export const calcField = (label: string, value: ReactNode, title?: string): Field => ({
  label, title, cell: <td className="bf-calc">{value}</td>,
});

export function TextCell({
  value, onChange, title,
}: { value: string; onChange: (v: string) => void; title?: string }) {
  return (
    <td className="sx-edit">
      <input
        className="sx-cell sx-cell-text"
        value={value}
        title={title}
        spellCheck={false}
        onChange={(e) => onChange(e.target.value)}
        onFocus={(e) => e.target.select()}
      />
    </td>
  );
}

export function Panel({
  title, aside, note, children, className,
}: { title: ReactNode; aside?: ReactNode; note?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`sx-panel ${className ?? ''}`}>
      <h3 className="sx-panel-title">
        {title}
        {aside !== undefined && <span className="bf-chart-title">{aside}</span>}
      </h3>
      {children}
      {note !== undefined && <p className="sx-note">{note}</p>}
    </section>
  );
}

export type Cell = number | string | null | ReactNode;
export type Row = Cell[] | { group: string };

const isGroup = (r: Row): r is { group: string } => !Array.isArray(r);

/**
 * Read-only table. Numbers and null are formatted calculated cells; strings are text; an element
 * (a <td> built with NumCell, SelCell or TextCell) is used as it is. A column is right-aligned in
 * the header when it holds numbers.
 */
export function DataTable({
  head, rows, fixedFirst,
}: { head: string[]; rows: Row[]; fixedFirst?: number }) {
  const numeric = head.map((_, c) =>
    rows.some((r) => !isGroup(r) && (typeof r[c] === 'number' || (r[c] === null && c > 0))));
  return (
    <div className="sx-scroll">
      <table className="sx-table bf-table">
        <thead>
          <tr>
            {head.map((t, c) => (
              <th key={c} className={numeric[c] ? 'sx-num' : undefined}>{t}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) =>
            isGroup(r) ? (
              <tr key={i} className="sx-group"><td colSpan={head.length}>{r.group}</td></tr>
            ) : (
              <tr key={i}>
                {r.map((cell, c) => {
                  if (isValidElement(cell)) return cell;
                  if (typeof cell === 'number' || cell === null) {
                    return <td key={c} className="bf-calc">{f(cell)}</td>;
                  }
                  return (
                    <td
                      key={c}
                      className="bf-label"
                      style={c === 0 && fixedFirst ? { minWidth: fixedFirst } : undefined}
                    >
                      {cell as ReactNode}
                    </td>
                  );
                })}
              </tr>
            ),
          )}
        </tbody>
      </table>
    </div>
  );
}

export const okClass = (ok: boolean) => (ok ? 'bf-ok' : 'bf-fail');

/** "12.3 kPa" style helper for text lines. */
export const withUnit = (v: number | null | undefined, unit: string) => `${f(v)} ${unit}`;
