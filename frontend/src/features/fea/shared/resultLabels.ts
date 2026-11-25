import type { ResultScene } from './resultGeometry';
const fields: Record<string, string> = {
  nodal_translation: 'Joint displacements', nodal_rotation: 'Joint rotations', support_force: 'Support reactions — forces', support_moment: 'Support reactions — moments',
  constraint_force: 'Connection forces', constraint_moment: 'Connection moments',
  member_force: 'Member forces', member_moment: 'Member moments', member_displacement: 'Member displacements', member_rotation: 'Member rotations', member_axial_stress: 'Member axial stress',
  plane_stress: 'Area stresses', plane_strain: 'Area strains', shell_membrane_force: 'Shell membrane forces', shell_bending_moment: 'Shell bending moments', shell_shear_force: 'Shell shear forces', shell_surface_stress: 'Shell surface stresses',
};
export const resultFieldLabel = (field: string) => fields[field] ?? field.replace(/_/g, ' ');
const components: Record<string, string> = { vector: 'Total displacement vector', UX: 'UX — global X displacement', UY: 'UY — global Y displacement', UZ: 'UZ — global Z displacement', RX: 'RX — global X rotation', RY: 'RY — global Y rotation', RZ: 'RZ — global Z rotation', Fx: 'Fx — local axial force', Fy: 'Fy — local y shear', Fz: 'Fz — local z shear', N: 'N — axial force', Vy: 'Vy — local y shear', Vz: 'Vz — local z shear', Mx: 'Mx — local torsion', My: 'My — bending about local y', Mz: 'Mz — bending about local z', dx: 'dx — local axial displacement', dy: 'dy — local y displacement', dz: 'dz — local z displacement' };
export const resultComponentLabel = (component: string, field = '') => /^(support|constraint)_/.test(field) && /^[fm][xyz]$/i.test(component) ? `${component} — global ${component[1].toUpperCase()} ${component[0].toLowerCase() === 'f' ? 'force' : 'moment'}` : components[component] ?? component;
export const resultEntityLabel = (id: string) => id.replace(/^node:/, 'Joint ').replace(/^frame:/, 'Member ').replace(/^(shell|area):/, 'Area ').replace(/^support:/, 'Support ').replace(/^constraint:/, 'Connection ');
export function displayUnit(unit: string, engineering = true) {
  const units: Record<string, [number, string]> = { m: [1000, 'mm'], N: [.001, 'kN'], 'N*m': [.001, 'kN·m'], Pa: [1e-6, 'MPa'], 'N/m': [.001, 'kN/m'], 'N*m/m': [.001, 'kN·m/m'] };
  const [factor, label] = engineering ? units[unit] ?? [1, unit] : [1, unit];
  return { factor, label };
}
export function displayNumber(value: number | null, factor = 1) {
  if (value === null) return 'n/a';
  const converted = value * factor, magnitude = Math.abs(converted);
  return magnitude > 0 && (magnitude < 1e-4 || magnitude >= 1e7) ? converted.toExponential(4) : converted.toLocaleString('en-US', { maximumSignificantDigits: 9 });
}

export function deformationScaleLabel(scene: ResultScene) {
  const automatic = scene.deformationScale?.mode === 'auto';
  const factor = scene.displayFactor;
  const ratio = scene.deformationScale;
  const value = Number.isFinite(factor) ? displayNumber(factor) : ratio && ratio.maximumDisplacement > 0 ? `10^${(Math.log10(ratio.displayedMaximum) - Math.log10(ratio.maximumDisplacement)).toFixed(2)}` : 'n/a';
  return `${automatic ? 'Automatic' : 'Manual'} display × ${value}${automatic ? scene.range === null ? ' · no available displacement' : ratio?.maximumDisplacement === 0 ? ' · zero displacement' : ' · max drawn displacement = 12% of model size' : ''}`;
}
