import { useId } from 'react';
import { Button } from '@/components/ui/button';
import type { CanonicalModel, PrescribedDisplacement } from '@/lib/backend/contracts';
import type { DisplacementDraft } from '@/lib/backend/planParameters';

export function PrescribedDisplacements({ model, rows, onChange, disabled }: {
  model: Pick<CanonicalModel, 'supports'> | null; rows: DisplacementDraft[]; onChange: (rows: DisplacementDraft[]) => void; disabled: boolean;
}) {
  const id = useId();
  const supports = model?.supports ?? [];
  const options = supports.flatMap(s => s.fixed_dofs.map(dof => ({ node: s.node_id, dof, key: `${s.node_id}/${dof}` })));
  const available = options.find(o => !rows.some(r => r.node_id === o.node && r.dof === o.dof));
  return <fieldset className="space-y-2 rounded border p-2" disabled={disabled}>
    <legend>Prescribed support displacements</legend>
    <p>Optional plan parameters on existing restraints. Translations in m; rotations in rad. Values apply once as the common boundary baseline.</p>
    {rows.map((row, index) => <div key={index} className="space-y-1 border-t pt-2">
      <label htmlFor={`${id}-target-${index}`}>Restrained node / DOF</label>
      <select id={`${id}-target-${index}`} aria-label={`Prescribed target ${index + 1}`} className="w-full rounded border bg-background p-1" value={`${row.node_id}/${row.dof}`} onChange={e => {
        const selected = options.find(o => o.key === e.target.value);
        if (selected) onChange(rows.map((r, i) => i === index ? { ...r, node_id: selected.node, dof: selected.dof } : r));
      }}>
        {!options.some(o => o.node === row.node_id && o.dof === row.dof) && <option value={`${row.node_id}/${row.dof}`}>Restraint no longer exists</option>}
        {options.map(o => <option key={o.key} value={o.key}>{o.node} · {o.dof}</option>)}
      </select>
      <label htmlFor={`${id}-value-${index}`}>Value ({row.dof.startsWith('R') ? 'rad' : 'm'})</label>
      <input id={`${id}-value-${index}`} aria-label={`Prescribed value ${index + 1}`} className="w-full rounded border bg-background p-1" value={row.value} inputMode="decimal" onChange={e => onChange(rows.map((r, i) => i === index ? { ...r, value: e.target.value } : r))}/>
      <Button size="sm" variant="ghost" onClick={() => onChange(rows.filter((_, i) => i !== index))}>Remove displacement {index + 1}</Button>
    </div>)}
    <Button size="sm" variant="outline" disabled={disabled || !available || rows.length >= 32} onClick={() => {
      const first = available;
      if (first) onChange([...rows, { node_id: first.node, dof: first.dof as PrescribedDisplacement['dof'], value: '' }]);
    }}>Add prescribed displacement</Button>
  </fieldset>;
}
