import { useState } from 'react';
import { Dialog, DialogContent, DialogTitle, DialogDescription } from '@/components/ui/dialog';
import { Button } from '@/components/ui/button';
import { defaultDefinitions2D, type AreaSection2D } from './definitions';
import { nextId, type Model2D } from './model';
import { SurfaceCatalogSelect } from '@/components/editor/SurfaceCatalogSelect';
import { useAppSelector } from '@/app/store/hooks';
import { MATERIAL_CATALOG } from '@/core/catalog/materialCatalog';
import { catalogReference, type CatalogReference } from '@/core/catalog/catalogTypes';
import { surfaceCatalogFamily } from '@/core/catalog/sectionCatalog';
import { useModelReadOnly } from '@/features/fea/shared/ModelEditScope';

const style = 'w-full rounded border bg-background px-2 py-1.5 text-xs';
export function TwoDefinitionDialog({ category, model, onCommit, onClose, initialSection }: {
  initialSection?:Omit<AreaSection2D,'id'>; category: 'patterns' | 'areaSections'; model: Model2D; onCommit: (model: Model2D) => void; onClose: () => void;
}) {
  const definitions = model.definitions ?? defaultDefinitions2D();
  const items = definitions[category];
  const region = useAppSelector(state => state.ui.catalogRegion);
  const materials = useAppSelector(state => state.properties.materials);
  const readOnly = useModelReadOnly();
  const [id, setId] = useState(0), [name, setName] = useState(initialSection?.name??''), [error, setError] = useState('');
  const [E, setE] = useState(initialSection?.E??30e6), [nu, setNu] = useState(initialSection?.nu??.2), [thickness, setThickness] = useState(initialSection?.thickness??.2);
  const [density, setDensity] = useState(initialSection?.massDensity ?? NaN);
  const [catalog, setCatalog] = useState<CatalogReference | undefined>(initialSection?.catalog);
  const surfaceFamily = surfaceCatalogFamily(catalog);
  const projectMaterials = materials.filter(material => !surfaceFamily || material.type === surfaceFamily);
  const catalogMaterials = MATERIAL_CATALOG[region].filter(material => !surfaceFamily || material.type === surfaceFamily);
  const [behavior, setBehavior] = useState<AreaSection2D['behavior']>(initialSection?.behavior??'plane-stress');
  const [patternType, setPatternType] = useState<'Dead' | 'Live' | 'Wind' | 'Other'>('Dead');
  const [selfWeight, setSelfWeight] = useState(0);
  function choose(value: number) {
    const item = items.find(i => i.id === value); setId(value); setName(item?.name ?? ''); setError('');
    if (item && 'E' in item) { setE(item.E); setNu(item.nu); setThickness(item.thickness); setBehavior(item.behavior); }
    setDensity(item && 'E' in item ? item.massDensity ?? NaN : NaN);
    setCatalog(item && 'E' in item ? item.catalog : undefined);
    if (item && 'selfWeight' in item) { setPatternType(item.type); setSelfWeight(item.selfWeight); }
  }
  function apply(remove = false) {
    if (readOnly) return;
    try {
      const next = structuredClone(model); next.definitions = structuredClone(definitions);
      if (remove) {
        if (category === 'patterns' && model.loads?.some(l => l.patternId === id)) throw new Error('This pattern has assigned loads. Remove those assignments first.');
        if (category === 'patterns') next.definitions.patterns = definitions.patterns.filter(i => i.id !== id);
        else next.definitions.areaSections = definitions.areaSections.filter(i => i.id !== id);
      } else {
        const base = { id: id || nextId(items), name: name.trim() };
        if (category === 'patterns') next.definitions.patterns = [...definitions.patterns.filter(i => i.id !== id), { ...base, type: patternType, selfWeight }];
        else next.definitions.areaSections = [...definitions.areaSections.filter(i => i.id !== id), {
          ...base, E, nu, thickness, behavior, catalog, massDensity: Number.isNaN(density) ? undefined : density,
        }];
      }
      onCommit(next); setError('Saved.'); if (remove) choose(0); else if (!id) setId(nextId(items));
    } catch (e) { setError((e as Error).message); }
  }
  const number = (label: string, value: number, change: (n: number) => void) => <label className="text-xs" key={label}>{label}<input className={style} aria-label={label} type="number" step="any" value={Number.isNaN(value) ? '' : value} onChange={e => change(e.target.value === '' ? NaN : Number(e.target.value))} /></label>;
  return <Dialog open={!readOnly} onOpenChange={open => { if (!open) onClose(); }}><DialogContent className="max-h-[88vh] overflow-y-auto"><DialogTitle>{category === 'patterns' ? 'Load Patterns' : 'Area Sections'}</DialogTitle><DialogDescription>Manage named definitions for the planar model.</DialogDescription>
    <select aria-label="Definition" className={style} value={id} onChange={e => choose(Number(e.target.value))}><option value={0}>New definition</option>{items.map(i => <option key={i.id} value={i.id}>{i.name}</option>)}</select>
    <label className="text-xs">Name<input className={style} aria-label="Definition name" value={name} onChange={e => setName(e.target.value)} /></label>
    {category === 'patterns' ? <><label className="text-xs">Pattern type<select className={style} value={patternType} onChange={e => setPatternType(e.target.value as typeof patternType)}>{['Dead', 'Live', 'Wind', 'Other'].map(t => <option key={t}>{t}</option>)}</select></label>{number('Self-weight multiplier', selfWeight, setSelfWeight)}</> : <>
      <SurfaceCatalogSelect key={id} onChoose={section => {
        setThickness(section.thicknessMm / 1000);
        setCatalog(catalogReference(section));
        if (surfaceFamily !== section.family) {
          setE(NaN);
          setNu(NaN);
          setDensity(NaN);
        }
        if (!id) setName(section.name);
      }} />
      <label className="text-xs">Copy material properties
        <select className={style} value="" onChange={event => {
          const material = projectMaterials.find(value => value.id === event.target.value) ??
            catalogMaterials.find(value => value.id === event.target.value);
          if (!material) return;
          setE(material.youngsModulus * 1000);
          setNu(material.poissonRatio);
          setDensity(material.density || NaN);
        }}>
          <option value="">Choose a material</option>
          <optgroup label="In Model">{projectMaterials.map(material => <option key={material.id} value={material.id}>{material.name}</option>)}</optgroup>
          <optgroup label="Standards Catalog">{catalogMaterials.map(material => <option key={material.id} value={material.id}>{material.name}</option>)}</optgroup>
        </select>
      </label>
      {number('E (kN/m²)', E, setE)}{number('Poisson ratio', nu, setNu)}{number('Density (kg/m³)', density, setDensity)}
      {number('Thickness (m)', thickness, value => { setThickness(value); setCatalog(undefined); })}
      <label className="text-xs">Behavior<select className={style} value={behavior} onChange={e => setBehavior(e.target.value as typeof behavior)}><option value="plane-stress">Plane stress</option><option value="plane-strain">Plane strain</option></select></label>
    </>}
    <div className="flex gap-2"><Button onClick={() => apply()}>Save Definition</Button><Button variant="outline" disabled={!id} onClick={() => apply(true)}>Delete</Button></div>{error && <p role="status" className="text-xs">{error}</p>}
  </DialogContent></Dialog>;
}
