export type LengthUnit = 'mm' | 'cm' | 'm' | 'in';

export const LENGTH_UNITS: { id: LengthUnit; toMm: number }[] = [
  { id: 'mm', toMm: 1 },
  { id: 'cm', toMm: 10 },
  { id: 'm', toMm: 1000 },
  { id: 'in', toMm: 25.4 },
];

export const toMm = (unit: LengthUnit) =>
  LENGTH_UNITS.find((item) => item.id === unit)?.toMm ?? 1;

const SUPERSCRIPT = ['', '', '²', '³', '⁴'];

/** "mm", "mm²", "mm³", "mm⁴" for a quantity of dimension length^power. */
export const unitLabel = (unit: LengthUnit, power: number) =>
  power === 0 ? '' : `${unit}${SUPERSCRIPT[power] ?? ''}`;

/** Parse a cell. Empty or invalid text gives NaN. */
export function parseNumber(text: string): number {
  const clean = text.trim().replace(/,/g, '');
  if (clean === '') return Number.NaN;
  const value = Number(clean);
  return Number.isFinite(value) ? value : Number.NaN;
}

/** Up to 6 significant digits; very large or small values switch to E notation. */
export function formatNumber(value: number): string {
  if (!Number.isFinite(value)) return '-';
  if (value === 0 || Math.abs(value) < 1e-12) return '0';

  const abs = Math.abs(value);
  if (abs >= 1e6 || abs < 1e-3) {
    return value.toExponential(4).replace('e', 'E');
  }

  return String(Number(value.toPrecision(6)));
}
