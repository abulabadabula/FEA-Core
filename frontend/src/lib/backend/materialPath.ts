import type { MaterialPathPage } from './contracts';

export type MaterialPathMonitor = { node_id: string; dof: 'UX' | 'UY' | 'UZ' };

/** One explicit abscissa for the entire recorded page, including preload rows. */
export function materialPathPoints(page: MaterialPathPage) {
  const monitored = page.monitor_node !== null;
  if (monitored !== (page.monitor_dof !== null) || page.rows.length > 100
      || (monitored && (!page.monitor_node || !['UX', 'UY', 'UZ'].includes(page.monitor_dof!)))) {
    throw new Error('MATERIAL_STATIC_PATH_VALUES_INVALID');
  }
  const basis = monitored ? 'monitor_displacement' : page.definition.settings.control === 'displacement' ? 'control_displacement' : 'load_factor';
  const label = monitored ? `Monitored displacement (m): ${page.monitor_node}/${page.monitor_dof}`
    : basis === 'control_displacement' ? 'Control displacement (m)' : 'Main load factor';
  const points = page.rows.map(row => {
    const x = row[basis];
    if (x === null || !Number.isFinite(x) || !Number.isFinite(row.load_factor)
        || row.base_wrench_global_origin.length !== 6 || row.base_wrench_global_origin.some(v => !Number.isFinite(v))) {
      throw new Error('MATERIAL_STATIC_PATH_VALUES_INVALID');
    }
    return [x, ...row.base_wrench_global_origin.slice(0, 3)];
  });
  return { basis, label, points };
}
