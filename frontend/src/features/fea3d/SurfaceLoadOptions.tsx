import { PropertyField, propertyInputStyle } from '@/features/fea/shared/EntityProperties';
import type { Load3D } from './model';

export function SurfaceLoadOptions({kind,coordinateSystem,onChange}: {
  kind: Load3D['kind']; coordinateSystem: Load3D['coordinateSystem'];
  onChange: (kind: NonNullable<Load3D['kind']>, coordinateSystem: 'global'|'local')=>void;
}) {
  return <>
    <PropertyField label="Surface load type"><select aria-label="Surface load type" className={propertyInputStyle} value={kind??'surface_traction'} onChange={e=>{const next=e.target.value as NonNullable<Load3D['kind']>;onChange(next,next==='normal_pressure'?'local':coordinateSystem??'global');}}><option value="surface_traction">Vector traction</option><option value="normal_pressure">Normal pressure</option></select></PropertyField>
    {kind==='normal_pressure'?<p>Pressure in kN/m²; positive acts opposite the ordered normal. Reversing connectivity reverses its global direction.</p>:<PropertyField label="Surface load axes"><select aria-label="Surface load axes" className={propertyInputStyle} value={coordinateSystem??'global'} onChange={e=>onChange('surface_traction',e.target.value as 'global'|'local')}><option value="global">Global XYZ</option><option value="local">Ordered local xyz</option></select></PropertyField>}
    <p>Membrane accepts in-plane traction; Plate-Thin accepts normal loading. The server checks each load against the actual behavior.</p>
  </>;
}
