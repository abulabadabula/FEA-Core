export type Gravity = [number, number, number];

export function validateGravity(value: unknown, dimension: 2 | 3): asserts value is Gravity | undefined {
  if (value === undefined) return;
  if (!Array.isArray(value) || value.length !== 3 || !value.every(v => typeof v === 'number' && Number.isFinite(v)) || dimension === 2 && value[2] !== 0) throw new Error('Gravity requires finite global XYZ accelerations in m/s²; planar Z must be zero.');
}

export function parseGravity(values: string[], dimension: 2 | 3): Gravity | undefined {
  if (values.every(v => !v.trim())) return undefined;
  if (values.length !== dimension || values.some(v => !v.trim() || !Number.isFinite(Number(v)))) throw new Error('Enter every gravity component in m/s², or clear all components.');
  const parsed: Gravity = [Number(values[0]), Number(values[1]), dimension === 3 ? Number(values[2]) : 0];
  validateGravity(parsed, dimension);
  return parsed;
}
