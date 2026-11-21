import { useEffect, useId, useState } from 'react';
import { Button } from '@/components/ui/button';
import { parseGravity, type Gravity } from './gravity';

export function GravityFields({ dimension, gravity, onApply, disabled }: {
  dimension: 2 | 3; gravity?: Gravity; onApply: (value: Gravity | undefined) => void; disabled: boolean;
}) {
  const id = useId();
  const [values, setValues] = useState<string[]>([]);
  const [error, setError] = useState('');
  useEffect(() => { setValues(Array.from({ length: dimension }, (_, i) => gravity ? String(gravity[i]) : '')); setError(''); }, [gravity, dimension]);
  return <fieldset disabled={disabled} className="space-y-2 rounded border p-2">
    <legend>Model gravity (m/s²)</legend><p>Explicit global acceleration for self-weight. Clear all to leave it undefined. Saving a changed vector creates a new revision.</p>
    {values.map((value, index) => <label key={index} htmlFor={`${id}-${index}`} className="block">{'XYZ'[index]}<input id={`${id}-${index}`} aria-label={`Gravity ${'XYZ'[index]} (m/s²)`} className="w-full rounded border bg-background p-1" value={value} inputMode="decimal" onChange={e => { setValues(values.map((v, i) => i === index ? e.target.value : v)); setError(''); }}/></label>)}
    <Button size="sm" variant="outline" onClick={() => { try { onApply(parseGravity(values, dimension)); setError(''); } catch (error) { setError((error as Error).message); } }}>Apply model gravity</Button>
    {error && <p role="alert">{error}</p>}
  </fieldset>;
}
