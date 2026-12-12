import type { Material, Section } from '../../app/store/slices/propertiesSlice';
import { catalogReference } from './catalogTypes.ts';
import type { CatalogMaterial } from './materialCatalog.ts';
import { frameAnalysis, type CatalogFrameSection } from './sectionCatalog.ts';

type GeneratedFields = 'id' | 'source' | 'createdAt';

export function materialDefinition(entry: CatalogMaterial): Omit<Material, GeneratedFields> {
  const { name, type, youngsModulus, poissonRatio, density } = entry;
  return { name, type, youngsModulus, poissonRatio, density, catalog: catalogReference(entry) };
}

export function frameDefinition(entry: CatalogFrameSection, material: Pick<Material, 'id' | 'poissonRatio'>, name: string): Omit<Section, GeneratedFields> {
  // Save the published properties as explicit values. The custom geometry editor
  // preserves these values without recalculating from an idealized outline.
  const type = entry.basis === 'Nominal geometry' ? entry.shape ?? 'Custom' : 'Custom';
  return {
    name: name.trim(),
    type,
    materialId: material.id,
    ...entry.properties,
    dimensions: type === 'Custom' ? { ...entry.properties } : { ...entry.dimensions },
    ...(type === 'Rectangular' ? { width: entry.dimensions.width, height: entry.dimensions.height } : {}),
    ...frameAnalysis(entry, material.poissonRatio),
    catalog: { ...catalogReference(entry), profile: entry.profile, dimensions: { ...entry.dimensions } },
  };
}
