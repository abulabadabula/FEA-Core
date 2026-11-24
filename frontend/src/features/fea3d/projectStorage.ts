import type { PropertiesState } from '@/app/store/slices/propertiesSlice';
import { emptyModel, normalizeModel, type Model } from './model.ts';
import { validateSectionAnalysis } from '../../core/section/sectionAnalysis.ts';
import { completeSectionLibrary } from '../../core/section/automaticSectionAnalysis.ts';
export type Project3D = { model: Model; library?: PropertiesState };
export function parseProject(text: string): Project3D {
  const raw = JSON.parse(text);
  const model = normalizeModel(raw.model ?? raw);
  const library = raw.library as PropertiesState | undefined;
  if (library) {
    if (!Array.isArray(library.materials) || !Array.isArray(library.sections)) throw new Error('Invalid property library.');
    if (library.materials.some(m=>typeof m.id!=='string'||typeof m.name!=='string'||!Number.isFinite(m.youngsModulus)||m.youngsModulus<=0||!Number.isFinite(m.poissonRatio)||m.poissonRatio<=-1||m.poissonRatio>=0.5||!Number.isFinite(m.density)||m.density<0)) throw new Error('Invalid material properties.');
    if (library.sections.some(s=>typeof s.id!=='string'||typeof s.name!=='string'||typeof s.materialId!=='string'||![s.area,s.Ix,s.Iy].every(Number.isFinite)||s.area<=0||s.Ix<0||s.Iy<0||!s.dimensions||typeof s.dimensions!=='object')) throw new Error('Invalid frame section properties.');
    library.sections.forEach(validateSectionAnalysis);
  }
  return {model,library: library ? completeSectionLibrary(library) : undefined};
}
export function readProject(key: string): Project3D & { error?: string } {
  try { const text=localStorage.getItem(key); return text?parseProject(text):{model:emptyModel()}; }
  catch(error) { return {model:emptyModel(),error:`Unable to read the saved model: ${(error as Error).message} Saved data has been preserved. Import a valid model or clear the model to continue.`}; }
}
