export const CATALOG_REGIONS = { US: 'United States', AU: 'Australia', NZ: 'New Zealand' } as const;
export type CatalogRegion = keyof typeof CATALOG_REGIONS;
// Joint AS/NZS records and snapshots created with the former combined catalog.
export type CatalogReferenceRegion = CatalogRegion | 'ANZ';

export function isCatalogRegion(value: unknown): value is CatalogRegion {
  return typeof value === 'string' && Object.prototype.hasOwnProperty.call(CATALOG_REGIONS, value);
}

export function catalogRegionPreference(value: unknown): CatalogRegion {
  if (isCatalogRegion(value)) return value;
  return value === 'ANZ' ? 'AU' : 'US';
}

export const MATERIAL_FAMILIES = ['Concrete', 'Steel', 'Timber', 'Aluminum', 'Glass'] as const;
export type MaterialFamily = typeof MATERIAL_FAMILIES[number];
export type MaterialType = MaterialFamily | 'Custom';

export interface CatalogReference {
  id: string;
  region: CatalogReferenceRegion;
  standard: string;
  edition: string;
}

export interface CatalogSource {
  standard: string;
  edition: string;
  url: string;
}

export function catalogReference(entry: { id: string; region: CatalogReferenceRegion; source: CatalogSource }): CatalogReference {
  const { id, region, source: { standard, edition } } = entry;
  return { id, region, standard, edition };
}

export function validateCatalogReference(value: CatalogReference | undefined): void {
  if (value !== undefined && (!value || (value.region !== 'ANZ' && !isCatalogRegion(value.region)) ||
    [value.id, value.standard, value.edition].some(text => typeof text !== 'string' || !text.trim()))) {
    throw new Error('Invalid standards catalog reference.');
  }
}
