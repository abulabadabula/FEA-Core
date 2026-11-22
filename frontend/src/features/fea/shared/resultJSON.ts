/** JSON numbers round-trip binary64, including the sign of zero. No precision rounding. */
export function resultJSON(value: unknown, depth = 0): string {
  if (depth > 32) throw new Error('Result metadata nesting exceeds the browser limit.');
  if (typeof value === 'number') {
    if (!Number.isFinite(value)) throw new Error('Nonfinite result value.');
    return Object.is(value, -0) ? '-0' : String(value);
  }
  if (Array.isArray(value)) return '[' + value.map(item => resultJSON(item, depth + 1)).join(',') + ']';
  if (value !== null && typeof value === 'object') return '{' + Object.entries(value).filter(([,item]) => item !== undefined).map(([key,item]) => JSON.stringify(key) + ':' + resultJSON(item, depth + 1)).join(',') + '}';
  return JSON.stringify(value) ?? 'null';
}
