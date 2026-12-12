import type { PropertiesState } from '@/app/store/slices/propertiesSlice';
import { emptyModel, normalizeModel, type Model } from './model.ts';
import { parsePropertyLibrary } from '../../core/catalog/propertyLibraryStorage.ts';
export type Project3D = { model: Model; library?: PropertiesState };
export function parseProject(text: string): Project3D {
  const raw = JSON.parse(text);
  const model = normalizeModel(raw.model ?? raw);
  return {model, library: parsePropertyLibrary(raw.library)};
}
export function readProject(key: string): Project3D & { error?: string } {
  try { const text=localStorage.getItem(key); return text?parseProject(text):{model:emptyModel()}; }
  catch(error) { return {model:emptyModel(),error:`Unable to read the saved model: ${(error as Error).message} Saved data has been preserved. Import a valid model or clear the model to continue.`}; }
}
