export type Gravity = [number, number, number];
export interface SelfWeightPattern { name: string; selfWeight: number }

/** A multiplier is dimensionless; self-weight also needs an explicitly chosen acceleration. */
export function selfWeightGravityIssue(patterns: readonly SelfWeightPattern[], gravity?: readonly number[] | null): string | undefined {
  const active = patterns.filter(pattern => pattern.selfWeight !== 0);
  if (!active.length || gravity?.some(component => component !== 0)) return undefined;
  return `GRAVITY_REQUIRED · Self-weight is enabled in ${active.map(pattern => pattern.name).join(', ')}, but model gravity is missing or zero. Set explicit global gravity in m/s² under Gravity and mesh settings, or set the self-weight multiplier to 0 if self-weight is not intended.`;
}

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
