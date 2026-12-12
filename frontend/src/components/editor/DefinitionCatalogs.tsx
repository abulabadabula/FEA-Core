import { useEffect, useState } from 'react';
import { nanoid } from 'nanoid';
import { useAppDispatch, useAppSelector } from '@/app/store/hooks';
import { addMaterial, mergePropertyLibrary, type Material, type Section } from '@/app/store/slices/propertiesSlice';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { CatalogBrowser, CatalogRegionSelect, catalogSelectStyle } from './CatalogBrowser';
import { frameDefinition, materialDefinition } from '@/core/catalog/catalogDefinitions';
import { MATERIAL_CATALOG, matchesCatalogMaterial } from '@/core/catalog/materialCatalog';
import { frameAnalysis, nominalFrames, type CatalogFrameSection } from '@/core/catalog/sectionCatalog';
import { sectionDimensionLabel } from '@/core/section/sectionGeometry';
import type { CatalogRegion } from '@/core/catalog/catalogTypes';
import { useModelReadOnly } from '@/features/fea/shared/ModelEditScope';

async function loadSections(region: CatalogRegion): Promise<CatalogFrameSection[]> {
  if (region === 'US') return (await import('@/core/catalog/usFrameCatalog')).sections;
  const { sections } = await import('@/core/catalog/anzFrameCatalog');
  return [...sections, ...nominalFrames(region)];
}
const format = (value: number) => value.toLocaleString('en', { maximumSignificantDigits: 6 });
const nameMatches = (left: string, right: string) => left.trim().toLowerCase() === right.trim().toLowerCase();

export function MaterialCatalogPanel() {
  const region = useAppSelector(state => state.ui.catalogRegion);
  const materials = useAppSelector(state => state.properties.materials);
  const dispatch = useAppDispatch();
  const readOnly = useModelReadOnly();
  const entries = MATERIAL_CATALOG[region].map(entry => ({ ...entry, family: entry.type }));
  return <div className="space-y-3">
    <CatalogRegionSelect />
    <CatalogBrowser key={region} entries={entries} renderEntry={entry => {
      const inModel = materials.find(material => matchesCatalogMaterial(material.catalog, entry));
      const duplicateName = materials.some(material => nameMatches(material.name, entry.name));
      return <>
        <dl className="grid grid-cols-2 gap-x-2 gap-y-1">
          <dt>Young’s modulus</dt><dd>{format(entry.youngsModulus)} MPa</dd>
          <dt>Poisson ratio</dt><dd>{entry.poissonRatio}</dd>
          <dt>Density</dt><dd>{format(entry.density)} kg/m³</dd>
          {entry.compressiveStrength !== undefined && <><dt>Specified f′c</dt><dd>{format(entry.compressiveStrength)} MPa</dd></>}
        </dl>
        <p className="text-muted-foreground">{entry.note}</p>
        <Button type="button" size="sm" disabled={readOnly || !!inModel || duplicateName} onClick={() => {
          if (!readOnly && !inModel && !duplicateName) dispatch(addMaterial(materialDefinition(entry)));
        }}>{inModel ? 'In Model' : 'Add Material to Model'}</Button>
        {!inModel && duplicateName && <p role="status">A material with this name exists. Rename it in the model library to add this definition.</p>}
      </>;
    }} />
  </div>;
}

function AddCatalogFrame({ entry, region }: { entry: CatalogFrameSection; region: CatalogRegion }) {
  const dispatch = useAppDispatch();
  const readOnly = useModelReadOnly();
  const materials = useAppSelector(state => state.properties.materials);
  const sections = useAppSelector(state => state.properties.sections);
  const [name, setName] = useState(entry.name);
  const [materialId, setMaterialId] = useState('');
  const [message, setMessage] = useState('');

  const compatible = materials.filter(material => material.type === entry.family);
  const presets = MATERIAL_CATALOG[region].filter(material =>
    material.type === entry.family && !compatible.some(existing => matchesCatalogMaterial(existing.catalog, material)));
  const available = compatible.find(material => material.id === materialId);
  const preset = presets.find(material => material.id === materialId);
  const existingName = sections.some(section => nameMatches(section.name, name));
  const presetNameClash = !!preset && materials.some(material => nameMatches(material.name, preset.name));
  const { area, Ix, Iy } = entry.properties;
  const analysis = frameAnalysis(entry, available?.poissonRatio ?? preset?.poissonRatio ?? 0.3);

  function add() {
    if (readOnly || !name.trim() || existingName || presetNameClash || (!available && !preset)) return;
    const createdAt = new Date().toISOString();
    const source = 'user' as const;
    const newMaterial: Material | undefined = preset && { ...materialDefinition(preset), id: nanoid(), source, createdAt };
    const material = available ?? newMaterial!;
    const section: Section = { ...frameDefinition(entry, material, name), id: nanoid(), source, createdAt };
    dispatch(mergePropertyLibrary({ materials: newMaterial ? [newMaterial] : [], sections: [section] }));
    if (newMaterial) setMaterialId(newMaterial.id);
    setMessage(`Added ${section.name}.`);
  }

  return <>
    <p className="text-muted-foreground">
      {entry.basis}.{entry.principalAxes && ' Ix and Iy are principal inertias. Orient the frame’s local axes accordingly.'}
    </p>
    <dl className="grid grid-cols-2 gap-x-2 gap-y-1">
      {Object.entries(entry.dimensions).map(([key, value]) =>
        <div className="contents" key={key}><dt>{sectionDimensionLabel(key)}</dt><dd>{format(value)} mm</dd></div>)}
      <dt>Area</dt><dd>{format(area)} mm²</dd>
      <dt>Ix</dt><dd>{format(Ix)} mm⁴</dd>
      <dt>Iy</dt><dd>{format(Iy)} mm⁴</dd>
      <dt>J</dt><dd>{analysis.torsion ? `${format(analysis.torsion.J)} mm⁴${entry.J === undefined ? ' (geometry)' : ''}` : 'Requires input'}</dd>
    </dl>
    <p className="text-muted-foreground">
      {analysis.shear ? 'Effective shear areas use an idealized geometry calculation.' : 'Effective shear areas require input for Timoshenko analysis.'}
    </p>
    <label className="block font-medium">Section name
      <Input className="mt-1 h-9" value={name} onChange={event => { setName(event.target.value); setMessage(''); }} />
    </label>
    <label className="block font-medium">Section material
      <select className={catalogSelectStyle} value={materialId} onChange={event => { setMaterialId(event.target.value); setMessage(''); }}>
        <option value="">Choose {entry.family.toLowerCase()} material</option>
        {compatible.length > 0 && <optgroup label="In Model">
          {compatible.map(material => <option key={material.id} value={material.id}>{material.name}</option>)}
        </optgroup>}
        {presets.length > 0 && <optgroup label="Add from catalog">
          {presets.map(material => <option key={material.id} value={material.id}>{material.name}</option>)}
        </optgroup>}
      </select>
    </label>
    {preset && <p className="text-muted-foreground">{preset.note}</p>}
    {presetNameClash && <p role="status">A material with this name already exists in the model. Choose the model material or rename it.</p>}
    {existingName && !message && <p role="status">A section with this name exists. Enter another name to add a copy.</p>}
    <Button type="button" size="sm" disabled={readOnly || !name.trim() || existingName || presetNameClash || (!available && !preset)} onClick={add}>
      Add Section to Model
    </Button>
    {message && <p role="status">{message}</p>}
  </>;
}

function RegionalFrameCatalog({ region }: { region: CatalogRegion }) {
  const [entries, setEntries] = useState<CatalogFrameSection[]>();
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let active = true;
    loadSections(region).then(sections => {
      if (active) setEntries(sections);
    }).catch(() => {
      if (active) setFailed(true);
    });
    return () => { active = false; };
  }, [region]);

  if (failed) return <p role="alert" className="text-xs">Unable to load the section catalog. Reopen the dialog to retry.</p>;
  if (!entries) return <p role="status" className="text-xs">Loading section catalog…</p>;
  return <CatalogBrowser entries={entries} renderEntry={entry => <AddCatalogFrame entry={entry} region={region} />} />;
}

export function FrameCatalogPanel() {
  const region = useAppSelector(state => state.ui.catalogRegion);
  return <div className="space-y-3">
    <CatalogRegionSelect />
    <RegionalFrameCatalog key={region} region={region} />
  </div>;
}
