import { useId } from 'react';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import type { SectionAnalysisDraft } from '@/core/section/sectionAnalysis';

export function SectionAnalysisFields({ value, onChange }: { value: SectionAnalysisDraft; onChange: (value: SectionAnalysisDraft) => void }) {
  const prefix = useId();
  const fields: [keyof SectionAnalysisDraft, string, boolean][] = [
    ['J', 'Torsion J (mm⁴)', true], ['torsionSource', 'Torsion J source', false],
    ['Ay', 'Effective Ay (mm²)', true], ['Az', 'Effective Az (mm²)', true], ['shearSource', 'Effective shear-area source', false],
  ];
  return <fieldset className="space-y-3 rounded-md border p-3">
    <legend className="px-1 text-xs font-medium">3D analysis properties</legend>
    {fields.map(([key, label, numeric]) => <div key={key} className="space-y-1">
      <Label htmlFor={`${prefix}-${key}`} className="text-xs">{label}</Label>
      <Input id={`${prefix}-${key}`} aria-label={label} type={numeric ? 'number' : 'text'} step={numeric ? 'any' : undefined}
        className="h-8" value={value[key]} onChange={event => onChange({ ...value, [key]: event.target.value })}/>
    </div>)}
    <p className="text-[11px] text-muted-foreground">J is required for noncircular 3D sections. Circular sections use their geometry. Enter verified values and sources; J is never inferred from Ix + Iy.</p>
    <p className="text-[11px] text-muted-foreground">3D inertias must refer to centroidal principal axes. L-section geometric-axis values require a verified Custom section. Warping and shear-center offsets are outside this model.</p>
    <p className="text-[11px] text-muted-foreground">Ay/Az are optional for Euler–Bernoulli. Timoshenko requires both effective areas, already including shear correction. No correction factor is applied again. Changing geometry clears these inputs.</p>
  </fieldset>;
}
