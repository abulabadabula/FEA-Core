import { useId } from 'react';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Button } from '@/components/ui/button';
import { emptySectionAnalysis, withAutomaticSectionDraft, type SectionAnalysisDraft } from '@/core/section/sectionAnalysis';
import { AUTOMATIC_SECTION_VERSION } from '@/core/section/automaticSectionAnalysis';
import { calculateSectionProperties, type SectionDimensions, type SectionType } from '@/core/section/sectionGeometry';

interface Props {
  value: SectionAnalysisDraft;
  onChange: (value: SectionAnalysisDraft) => void;
  type: SectionType;
  dimensions: SectionDimensions;
  poissonRatio?: number;
}

export function SectionAnalysisFields({ value, onChange, type, dimensions, poissonRatio }: Props) {
  const prefix = useId();
  const resolved = withAutomaticSectionDraft(value, type, dimensions, poissonRatio);
  const geometry = calculateSectionProperties(type, dimensions);
  const automaticJ = resolved.torsionVersion === AUTOMATIC_SECTION_VERSION;
  const automaticShear = resolved.shearVersion === AUTOMATIC_SECTION_VERSION;
  const fields: [keyof SectionAnalysisDraft, string, boolean][] = [
    ['J', 'Torsion J (mm⁴)', true], ['torsionSource', 'Torsion J source', false],
    ['Ay', 'Effective Ay (mm²)', true], ['Az', 'Effective Az (mm²)', true], ['shearSource', 'Effective shear-area source', false],
  ];
  function change(key: keyof SectionAnalysisDraft, text: string) {
    const torsion = key === 'J' || key === 'torsionSource';
    onChange({ ...resolved, [key]: text,
      ...(torsion ? { torsionVersion: 'section-input/1', ...(key === 'J' && automaticJ ? { torsionSource: '' } : {}) }
        : { shearVersion: 'section-input/1', ...(key !== 'shearSource' && automaticShear ? { shearSource: '' } : {}) }),
    });
  }
  const format = (v: number | string | undefined) => v !== undefined && v !== '' && Number.isFinite(Number(v)) ? Number(v).toExponential(5) : '—';
  return <fieldset className="space-y-3 rounded-md border p-3">
    <legend className="px-1 text-xs font-medium">3D analysis properties</legend>
    <p className="text-xs">{type === 'Custom' ? 'Choose a standard shape to calculate properties from dimensions, or supply verified Custom properties.' : 'Standard sections calculate their properties from dimensions automatically.'}</p>
    <dl aria-label="Section property preview" className="grid grid-cols-2 gap-x-4 gap-y-1 text-xs font-mono">
      <dt>A (mm²)</dt><dd>{format(geometry?.area)}</dd>
      <dt>Ix (mm⁴)</dt><dd>{format(geometry?.Ix)}</dd>
      <dt>Iy (mm⁴)</dt><dd>{format(geometry?.Iy)}</dd>
      <dt>J (mm⁴)</dt><dd>{format(resolved.J)} {resolved.J && (automaticJ ? '(automatic)' : '(supplied)')}</dd>
      <dt>Ay (mm²)</dt><dd>{format(resolved.Ay)} {resolved.Ay && (automaticShear ? '(automatic)' : '(supplied)')}</dd>
      <dt>Az (mm²)</dt><dd>{format(resolved.Az)} {resolved.Az && (automaticShear ? '(automatic)' : '(supplied)')}</dd>
    </dl>
    {!resolved.J && <p role="note" className="text-xs text-amber-700">{type === 'Custom'
      ? 'Custom sections need a verified J: area and bending inertias alone cannot determine torsion.'
      : 'J cannot be generated for these dimensions. Check the geometry; thick-walled open/box sections need a verified torsion value.'}</p>}
    {type === 'L-Section' && <p role="note" className="text-xs text-amber-700">Angle sections have coupled geometric axes. Automatic J does not enable 3D analysis: verified principal inertias and member orientation in a Custom section are still required.</p>}
    <p className="text-[11px] text-muted-foreground">Ix/Iy are centroidal geometric axes (3D solver Iy/Iz). J uses Saint-Venant torsion, never Ix + Iy except for circles. Open and box profiles use thin-wall approximations with ideal sharp corners; fillets, warping and shear-center offsets are excluded.</p>
    <p className="text-[11px] text-muted-foreground">Ay/Az already include shear correction. Euler–Bernoulli does not require them. {resolved.Ay && resolved.Az ? 'Effective areas are approximate.' : 'Timoshenko needs verified effective areas for this shape.'} Changing dimensions resets overrides and recalculates properties.</p>
    <details className="text-xs">
      <summary className="cursor-pointer">Manual / catalog overrides and calculation sources</summary>
      <div className="mt-3 space-y-3">
        {fields.map(([key, label, numeric]) => <div key={key} className="space-y-1">
          <Label htmlFor={`${prefix}-${key}`} className="text-xs">{label}</Label>
          <Input id={`${prefix}-${key}`} aria-label={label} type={numeric ? 'number' : 'text'} step={numeric ? 'any' : undefined}
            className="h-8" value={resolved[key]} onChange={event => change(key, event.target.value)}/>
        </div>)}
        <p className="text-[11px] text-muted-foreground">Overrides require a source. Circular J must agree with its geometry. Existing supplied values are preserved until dimensions change or you restore automatic values.</p>
        <Button type="button" variant="outline" size="sm" onClick={() => onChange(emptySectionAnalysis())}>Restore automatic values</Button>
      </div>
    </details>
  </fieldset>;
}
