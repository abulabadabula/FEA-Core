import type { Model, ObjectKey } from './model';

export const ASSIGNMENTS = {
  node: [{ value: 'restraints', label: 'Joint Restraints' }, { value: 'constraint', label: 'Joint Constraint' }, { value: 'load', label: 'Joint Loads' }],
  frame: [{ value: 'frame', label: 'Frame Section' }, { value: 'releases', label: 'Frame End Releases' }, { value: 'load', label: 'Frame Uniform Loads' }],
  shell: [{ value: 'shell', label: 'Shell Section' }, { value: 'load', label: 'Shell Uniform Loads' }],
} as const;

export type Assignment = typeof ASSIGNMENTS[keyof typeof ASSIGNMENTS][number]['value'];

// Every selected item must be a real object of the same type; never silently skip items.
export function assignmentSelection(model: Model, selection: string[]) {
  const objects: ObjectKey[] = [];
  let kind: keyof typeof ASSIGNMENTS | undefined;
  for (const key of selection) {
    const [type, rawId] = key.split(':');
    const id = Number(rawId);
    const exists = type === 'node' ? model.nodes.some(n => n.id === id)
      : type === 'frame' ? model.frames.some(f => f.id === id)
      : type === 'shell' ? model.shells.some(s => s.id === id) : false;
    if (!exists || (kind && kind !== type)) return { objects: [], kind: undefined, options: [] };
    kind = type as keyof typeof ASSIGNMENTS;
    if (!objects.includes(key as ObjectKey)) objects.push(key as ObjectKey);
  }
  return { objects, kind, options: kind ? ASSIGNMENTS[kind] : [] };
}
