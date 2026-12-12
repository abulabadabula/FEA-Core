import { useEffect, useMemo, useState } from 'react';
import { SectionAnalysisFields } from './SectionAnalysisFields';
import { emptySectionAnalysis, parseSectionAnalysis, sectionAnalysisDraft, withAutomaticSectionDraft } from '@/core/section/sectionAnalysis';
import { useAppDispatch, useAppSelector } from '@/app/store/hooks';
import { addSection } from '@/app/store/slices/propertiesSlice';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import type { Material, Section } from '@/app/store/slices/propertiesSlice';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { FrameCatalogPanel } from './DefinitionCatalogs';
import { useModelReadOnly } from '@/features/fea/shared/ModelEditScope';
import {
  calculateSectionProperties,
  getSectionDimensionFields,
  sectionTypeLabel,
  type SectionDimensions,
  type SectionType,
} from '@/core/section/sectionGeometry';

interface SectionManagerDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  initialSnapshot?:{name:string;area:number;Ix:number};
  initialType?: SectionType;
}

const SECTION_TYPES: SectionType[] = [
  'Rectangular',
  'Circular',
  'Circular Tube',
  'Square Tube',
  'H-Section',
  'PFC',
  'L-Section',
  'Custom',
];

function getDefaultDimensionDraft(type: SectionType): Record<string, string> {
  return Object.fromEntries(
    getSectionDimensionFields(type).map((field) => [field.key, String(field.defaultValue)]),
  );
}

export function SectionManagerDialog({
  open,
  onOpenChange,
  initialType: requestedType,
  initialSnapshot,
}: SectionManagerDialogProps) {
  const dispatch = useAppDispatch();
  const readOnly = useModelReadOnly();
  const initialType = requestedType ?? 'Rectangular';
  const defaultTab = requestedType || initialSnapshot ? 'custom' : 'catalog';
  const materials = useAppSelector((s) => s.properties.materials);
  const sections = useAppSelector((s) => s.properties.sections);

  const [secName, setSecName] = useState('');
  const [secType, setSecType] = useState<SectionType>(initialType);
  const [secMatId, setSecMatId] = useState(materials[0]?.id || '');
  const [dimensions, setDimensions] = useState<Record<string, string>>(
    getDefaultDimensionDraft(initialType),
  );
  const [error, setError] = useState('');
  const [analysis, setAnalysis] = useState(emptySectionAnalysis);

  useEffect(() => {
    if (!open) return;
    if(initialSnapshot){setSecType('Custom');setSecName(initialSnapshot.name);setSecMatId('');setDimensions({area:String(initialSnapshot.area),Ix:String(initialSnapshot.Ix),Iy:''});setAnalysis(emptySectionAnalysis());setError('Complete the unknown Iy and choose a material before saving this library definition.');return;}
    setSecType(initialType);
    setSecName('');
    setError('');
    setSecMatId(materials[0]?.id || '');
    setDimensions(getDefaultDimensionDraft(initialType));
    setAnalysis(emptySectionAnalysis());
  }, [open, initialType, initialSnapshot]);

  useEffect(() => {
    if (!initialSnapshot && materials.length && !materials.some((material) => material.id === secMatId)) {
      setSecMatId(materials[0].id);
    }
  }, [materials, secMatId, initialSnapshot]);

  const dimensionFields = useMemo(() => getSectionDimensionFields(secType), [secType]);
  const numericDimensions: SectionDimensions = Object.fromEntries(dimensionFields.map(field => [field.key, Number(dimensions[field.key])]));
  const poissonRatio = materials.find(m => m.id === secMatId)?.poissonRatio;

  const handleTypeChange = (value: string) => {
    const nextType = value as SectionType;
    setSecType(nextType);
    setDimensions(getDefaultDimensionDraft(nextType));
    setAnalysis(emptySectionAnalysis());
    setError('');
  };

  const handleAddSection = () => {
    if (readOnly) return;
    setError('');

    if (!secName.trim()) {
      setError('Please enter a section name.');
      return;
    }

    if (!secMatId) {
      setError('Please define/select a material before adding a section.');
      return;
    }

    const invalidDimension = dimensionFields.some(
      (field) => !Number.isFinite(numericDimensions[field.key]) || numericDimensions[field.key] <= 0,
    );
    if (invalidDimension) {
      setError('All section dimensions must be positive numbers.');
      return;
    }

    const calculated = calculateSectionProperties(secType, numericDimensions);
    if (!calculated) {
      setError('The section dimensions are geometrically invalid for this section type.');
      return;
    }

    let properties: ReturnType<typeof parseSectionAnalysis>;
    try { properties = parseSectionAnalysis(withAutomaticSectionDraft(analysis, secType, numericDimensions, poissonRatio)); }
    catch (failure) { setError((failure as Error).message); return; }
    dispatch(addSection({
      name: secName.trim(),
      type: secType,
      materialId: secMatId,
      ...calculated,
      dimensions: numericDimensions,
      ...properties,
      ...(secType === 'Rectangular'
        ? { width: numericDimensions.width, height: numericDimensions.height }
        : {}),
    }));
    setSecName('');
  };

  return (
    <Dialog open={open && !readOnly} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-3xl max-h-[88vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>Define Section Properties</DialogTitle>
          <DialogDescription>Choose a catalog frame section or define a custom section for the model.</DialogDescription>
        </DialogHeader>
        <Tabs defaultValue={defaultTab}>
          <TabsList aria-label="Section library views"><TabsTrigger value="catalog">Standards Catalog</TabsTrigger><TabsTrigger value="custom">Custom</TabsTrigger><TabsTrigger value="model">In Model ({sections.length})</TabsTrigger></TabsList>
          <TabsContent value="catalog"><FrameCatalogPanel /></TabsContent>
          <TabsContent value="custom" className="space-y-4">
          <label className="block space-y-1 text-xs">Copy an existing section
            <select aria-label="Copy section definition" className="w-full rounded border bg-background p-2" value="" onChange={event=>{const section=sections.find(value=>value.id===event.target.value);if(!section)return;setSecName(section.name+' copy');setSecType(section.type);setSecMatId(section.materialId);setDimensions(Object.fromEntries(Object.entries(section.dimensions).map(([key,value])=>[key,String(value)])));setAnalysis(sectionAnalysisDraft(section));setError('');}}>
              <option value="">Choose a source…</option>{sections.map(section=><option key={section.id} value={section.id}>{section.name}</option>)}
            </select>
          </label>
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5">
              <Label className="text-xs">Name</Label>
              <Input
                className="h-8"
                value={secName}
                onChange={(e) => setSecName(e.target.value)}
                placeholder="e.g., 200x300 RC"
              />
            </div>

            <div className="space-y-1.5">
              <Label className="text-xs">Section Type</Label>
              <Select value={secType} onValueChange={handleTypeChange}>
                <SelectTrigger className="h-8">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {SECTION_TYPES.map((type) => (
                    <SelectItem key={type} value={type}>
                      {sectionTypeLabel(type)}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div className="space-y-1.5">
              <Label className="text-xs">Material</Label>
              <Select value={secMatId} onValueChange={setSecMatId}>
                <SelectTrigger className="h-8">
                  <SelectValue placeholder="Select material" />
                </SelectTrigger>
                <SelectContent>
                  {materials.map((m: Material) => (
                    <SelectItem key={m.id} value={m.id}>
                      {m.name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            {dimensionFields.map((field) => (
              <div key={field.key} className="space-y-1.5">
                <Label className="text-xs">{field.label}</Label>
                <Input
                  className="h-8"
                  type="number"
                  min="0"
                  step="any"
                  value={dimensions[field.key] ?? ''}
                  aria-label={field.label}
                  onChange={(e) =>
                    { setDimensions((current) => ({ ...current, [field.key]: e.target.value })); setAnalysis(emptySectionAnalysis()); }
                  }
                />
              </div>
            ))}
          </div>

          <div className="rounded-md border bg-muted/20 px-3 py-2 text-[11px] text-muted-foreground">
            <div>Section: <span className="font-medium text-foreground">{sectionTypeLabel(secType)}</span></div>
            <div className="mt-1">Properties: Area, Ix and Iy are calculated automatically in mm² and mm⁴.</div>
          </div>

          <SectionAnalysisFields value={analysis} onChange={setAnalysis} type={secType} dimensions={numericDimensions} poissonRatio={poissonRatio}/>
          {error && (
            <div className="rounded-md border border-destructive/30 bg-destructive/5 px-3 py-2 text-xs text-destructive">
              {error}
            </div>
          )}

          <Button onClick={handleAddSection} className="w-full h-9">
            Add Section
          </Button>
          </TabsContent>
          <TabsContent value="model">
          <div className="border rounded-md">
            <div className="p-2 bg-muted font-medium text-xs">Existing Sections</div>
            <div className="max-h-48 overflow-y-auto">
              {sections.length === 0 && (
                <div className="p-3 text-xs text-muted-foreground text-center">No sections defined yet.</div>
              )}
              {sections.map((s: Section) => {
                const mat = materials.find((m: Material) => m.id === s.materialId);
                return (
                  <div key={s.id} className="p-2 border-b text-xs last:border-0">
                    <div className="flex justify-between items-center gap-2">
                      <span className="truncate">
                        {s.name}{' '}
                        <span className="text-muted-foreground">({s.catalog?.profile ?? sectionTypeLabel(s.type)})</span>
                      </span>
                      <span className="text-muted-foreground shrink-0">
                        {mat?.name || 'No Material'}
                      </span>
                    </div>
                    <div className="mt-1 text-[10px] text-muted-foreground font-mono">
                      A={s.area.toFixed(1)} mm² · Ix={s.Ix.toExponential(3)} · Iy={s.Iy.toExponential(3)}
                    </div>
                    {s.catalog && <p className="mt-1 text-muted-foreground">{s.catalog.standard} · {s.catalog.edition}</p>}
                  </div>
                );
              })}
            </div>
          </div>
          </TabsContent>
        </Tabs>
      </DialogContent>
    </Dialog>
  );
}
