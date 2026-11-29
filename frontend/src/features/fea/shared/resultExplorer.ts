import type { ResultField } from '@/lib/backend/contracts';
import type { ResultMode } from './resultGeometry';

export interface ResultGroup { id: string; label: string; fields: ResultFieldIndex[] }
export interface ResultFieldIndex { field: string; entities: string[]; components: string[] }
export interface ResultSelection { field: string; component: string; entity: string }

export function resultModeForField(field: string): ResultMode {
  if (field === 'nodal_translation') return 'deformation';
  if (field.startsWith('member_')) return 'diagram';
  if (field.startsWith('plane_') || field.startsWith('shell_')) return 'surface';
  return 'samples';
}

/** Index the verified memory data once; absent fields are never fabricated. */
export function indexResultFields(rows: readonly ResultField[]): ResultGroup[] {
  const fields = new Map<string, { entities: Set<string>; components: Set<string> }>();
  for (const row of rows) {
    let value = fields.get(row.field);
    if (!value) { value = { entities: new Set(), components: new Set() }; fields.set(row.field, value); }
    value.entities.add(row.entity_id);
    for (const component of row.component_names ?? []) value.components.add(component);
  }
  const groups: ResultGroup[] = [
    { id: 'nodes', label: 'Joint output', fields: [] }, { id: 'members', label: 'Member output', fields: [] },
    { id: 'surfaces', label: 'Areas / shells', fields: [] }, { id: 'supports', label: 'Supports', fields: [] },
    { id: 'connections', label: 'Connections', fields: [] }, { id: 'other', label: 'Other results', fields: [] },
  ];
  for (const [field, value] of fields) {
    const group = field.startsWith('nodal_') ? 0 : field.startsWith('member_') ? 1 : /^(shell|plane)_/.test(field) ? 2 : field.startsWith('support_') ? 3 : field.startsWith('constraint_') ? 4 : 5;
    groups[group].fields.push({ field, entities: [...value.entities].sort((a,b) => a.localeCompare(b, 'en', { numeric: true })), components: [...(field === 'nodal_translation' ? ['vector'] : []), ...value.components] });
  }
  return groups.filter(group => group.fields.length);
}

export function resolveResultSelection(groups: ResultGroup[], selection: ResultSelection): ResultSelection | null {
  const fields = groups.flatMap(group => group.fields);
  const field = fields.find(value => value.field === selection.field) ?? fields.find(value => value.field === 'nodal_translation') ?? fields[0];
  if (!field) return null;
  return { field: field.field, component: field.components.includes(selection.component) ? selection.component : field.components[0] ?? '', entity: field.entities.includes(selection.entity) ? selection.entity : '' };
}

export function rowsForResultSelection(rows: ResultField[], field: string, entity: string, side: 'top' | 'bottom') {
  const visible = rows.filter(row => (entity ? row.entity_id === entity : row.field === field)
    && (row.field !== 'shell_surface_stress' || row.surface_side === side));
  return entity ? visible.sort((a, b) => Number(b.field === field) - Number(a.field === field)) : visible;
}
