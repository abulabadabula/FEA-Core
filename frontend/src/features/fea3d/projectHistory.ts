import type { PropertiesState } from '../../app/store/slices/propertiesSlice';
import type { Model } from './model';

export interface ProjectSnapshot { model: Model; library: PropertiesState }
export function mergeProjectLibrary(current: PropertiesState, incoming: PropertiesState): PropertiesState {
  const merge = <T extends { id: string }>(before: T[], after: T[]): T[] => {
    const items = new Map(before.map(item => [item.id, item]));
    after.forEach(item => items.set(item.id, item));
    return [...items.values()];
  };
  return { materials: merge(current.materials, incoming.materials), sections: merge(current.sections, incoming.sections) };
}
