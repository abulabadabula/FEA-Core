import { validateAnalysisDefinitions, type AnalysisDefinitions } from '../fea3d/analysisDefinitions.ts';
import { validateCombinations, type LoadCombination } from '../fea/shared/combinations.ts';
import { validateCatalogReference, type CatalogReference } from '../../core/catalog/catalogTypes.ts';

export type AreaSection2D = {
  id: number; name: string; E: number; nu: number; thickness: number;
  behavior: 'plane-stress' | 'plane-strain'; massDensity?: number; catalog?: CatalogReference;
};
export type Definitions2D = AnalysisDefinitions & {
  patterns: { id: number; name: string; type: 'Dead' | 'Live' | 'Wind' | 'Other'; selfWeight: number }[];
  combinations: LoadCombination[]; areaSections: AreaSection2D[];
};
export type Load2D = { id: number; patternId: number; target: `node:${number}` | `frame:${number}` | `area:${number}`; values: [number, number, number] };
export function defaultDefinitions2D(): Definitions2D {
  return { patterns: [{ id: 1, name: 'DEAD', type: 'Dead', selfWeight: 1 }, { id: 2, name: 'LIVE', type: 'Live', selfWeight: 0 }], massSources: [], functions: [], loadCases: [], combinations: [], areaSections: [] };
}
export function validateDefinitions2D(value: Definitions2D) {
  if (!value || !Array.isArray(value.patterns) || !Array.isArray(value.areaSections)) throw new Error('Invalid planar definitions.');
  for (const items of [value.patterns, value.areaSections]) {
    if (items.some(p => !p || !Number.isSafeInteger(p.id) || p.id < 1 || typeof p.name !== 'string' || !p.name.trim()) || new Set(items.map(p => p.id)).size !== items.length || new Set(items.map(p => p.name.trim().toLowerCase())).size !== items.length) throw new Error('Invalid or duplicate definition IDs or names.');
  }
  if (value.patterns.some(p => !['Dead', 'Live', 'Wind', 'Other'].includes(p.type) || !Number.isFinite(p.selfWeight))) throw new Error('Invalid load pattern.');
  if (value.areaSections.some(a => ![a.E, a.thickness].every(n => Number.isFinite(n) && n > 0) || !Number.isFinite(a.nu) || a.nu <= -1 || a.nu >= .5 || !['plane-stress', 'plane-strain'].includes(a.behavior))) throw new Error('Invalid area section.');
  for (const area of value.areaSections) {
    if (area.massDensity !== undefined && (!Number.isFinite(area.massDensity) || area.massDensity <= 0)) throw new Error('Invalid area section density.');
    validateCatalogReference(area.catalog);
  }
  validateAnalysisDefinitions(value);
  if (value.loadCases.some(item => item.type === 'Nonlinear Static')) throw new Error('Nonlinear static cases require a 3D model.');
  validateCombinations(value.combinations, value.loadCases);
  if (value.loadCases.some(c => 'excitations' in c && c.excitations.some(e => e.direction === 'UZ'))) throw new Error('Planar acceleration inputs must use UX or UY.');
}
