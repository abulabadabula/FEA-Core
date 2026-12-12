import type { PropertiesState } from '../../app/store/slices/propertiesSlice';
import { completeSectionLibrary } from '../section/automaticSectionAnalysis.ts';
import { validateSectionAnalysis } from '../section/sectionAnalysis.ts';
import { validateCatalogReference } from './catalogTypes.ts';

export function parsePropertyLibrary(value: unknown): PropertiesState | undefined {
  if (value === undefined) return undefined;
  const library = value as PropertiesState;
  if (!library || !Array.isArray(library.materials) || !Array.isArray(library.sections)) {
    throw new Error('Invalid property library.');
  }
  const materials = new Set(library.materials.map(material => material?.id));
  const sections = new Set(library.sections.map(section => section?.id));
  if (materials.size !== library.materials.length || sections.size !== library.sections.length) {
    throw new Error('Duplicate property library IDs.');
  }
  for (const material of library.materials) {
    if (!material || typeof material.id !== 'string' || typeof material.name !== 'string' ||
      !Number.isFinite(material.youngsModulus) || material.youngsModulus <= 0 ||
      !Number.isFinite(material.poissonRatio) || material.poissonRatio <= -1 || material.poissonRatio >= 0.5 ||
      !Number.isFinite(material.density) || material.density < 0) throw new Error('Invalid material properties.');
    validateCatalogReference(material.catalog);
  }
  for (const section of library.sections) {
    if (!section || typeof section.id !== 'string' || typeof section.name !== 'string' ||
      typeof section.materialId !== 'string' || (section.catalog !== undefined && !materials.has(section.materialId)) ||
      ![section.area, section.Ix, section.Iy].every(Number.isFinite) || section.area <= 0 ||
      section.Ix < 0 || section.Iy < 0 || !section.dimensions || typeof section.dimensions !== 'object') {
      throw new Error('Invalid frame section properties or material reference.');
    }
    validateSectionAnalysis(section);
    validateCatalogReference(section.catalog);
    if (section.catalog?.dimensions !== undefined && (
      !section.catalog.dimensions || typeof section.catalog.dimensions !== 'object' ||
      Object.values(section.catalog.dimensions).some(value => !Number.isFinite(value) || value <= 0)
    )) throw new Error('Invalid catalog section dimensions.');
  }
  return completeSectionLibrary(library);
}
