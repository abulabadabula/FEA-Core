// Spreadsheet-style cells shared by the toolbox tools: yellow input cells, drop-downs,
// labels and the two-fields-per-row grid, all built on the portable sx-* classes.

import type { ReactNode } from 'react';

import { formatNumber, parseNumber } from './units';

/** Text that is not empty but is not a number. */
export const isBad = (text: string) => text.trim() !== '' && !Number.isFinite(parseNumber(text));

/** Number for display: 5 significant digits, "-" when missing. */
export const f = (v: number | null | undefined) =>
  v === null || v === undefined || !Number.isFinite(v) ? '-' : formatNumber(Number(v.toPrecision(5)));

export function NumCell({
  value, onChange, row, col, disabled, placeholder, title,
}: {
  value: string; onChange: (v: string) => void; row?: number; col?: string;
  disabled?: boolean; placeholder?: string; title?: string;
}) {
  return (
    <td className="sx-edit">
      <input
        className="sx-cell"
        value={value}
        disabled={disabled}
        placeholder={placeholder}
        title={title}
        inputMode="decimal"
        spellCheck={false}
        aria-invalid={!disabled && isBad(value)}
        data-r={row}
        data-c={col}
        onChange={(e) => onChange(e.target.value)}
        onFocus={(e) => e.target.select()}
      />
    </td>
  );
}

export function SelCell({
  value, options, onChange, disabled, className,
}: { value: string; options: string[]; onChange: (v: string) => void; disabled?: boolean; className?: string }) {
  return (
    <td className={className ? `sx-edit ${className}` : 'sx-edit'}>
      <select
        className="sx-cell sx-cell-text"
        value={value}
        disabled={disabled}
        onChange={(e) => onChange(e.target.value)}
      >
        {options.map((o) => (
          <option key={o} value={o}>{o}</option>
        ))}
      </select>
    </td>
  );
}

export const Label = ({ children, title }: { children: ReactNode; title?: string }) => (
  <td className="bf-label" title={title ?? (typeof children === 'string' ? children : undefined)}>{children}</td>
);

export interface Field { label: string; title?: string; cell: ReactNode }

/** Two fields per row: label | input | label | input, like the sheet. */
export function FieldGrid({ fields }: { fields: Field[] }) {
  const rows: Field[][] = [];
  for (let i = 0; i < fields.length; i += 2) rows.push(fields.slice(i, i + 2));
  return (
    <div className="sx-scroll"><table className="sx-table bf-table bf-fixed">
      <colgroup><col style={{ width: '30%' }} /><col style={{ width: '20%' }} /><col style={{ width: '30%' }} /><col style={{ width: '20%' }} /></colgroup>
      <tbody>
        {rows.map((row, i) => (
          <tr key={i}>
            {row.map((field) => (
              <FieldPair key={field.label} field={field} />
            ))}
            {row.length === 1 && (<><td className="bf-label" /><td /></>)}
          </tr>
        ))}
      </tbody>
    </table></div>
  );
}

function FieldPair({ field }: { field: Field }) {
  return (
    <>
      <Label title={field.title}>{field.label}</Label>
      {field.cell}
    </>
  );
}
