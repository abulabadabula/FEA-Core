export type FEAModule = '2d' | '3d';
export const structuralAgentMenuItem = { label: 'Structural Agent', action: 'tools.structuralAgent' };
export type MenuEntry = { label: string; action?: string; children?: MenuEntry[] };
export type MenuGroup = { label: string; items: MenuEntry[] };
export type FEACommand = { run: () => void; disabled?: boolean; checked?: boolean };
export type FEACommands = Record<string, FEACommand>;

// Geometry and assignment capabilities are the extension points; the shell is shared.
export function getFEAMenus(mode: FEAModule): MenuGroup[] {
  const area = mode === '2d' ? 'Area' : 'Shell';
  return [
    { label: 'File', items: [
      { label: 'New Model', action: 'file.new' },
      { label: 'Open Server Model…', action: 'file.server' },
      { label: 'Save Model', action: 'file.save' },
      ...(mode === '3d' ? [
        { label: 'Import', children: [
          { label: 'JSON…', action: 'file.import' },
          { label: 'SAP2000 S2K…', action: 'file.importS2k' },
        ] },
        { label: 'Export', children: [
          { label: 'JSON', action: 'file.export' },
          { label: 'SAP2000 S2K', action: 'file.exportS2k' },
        ] },
      ] : [
        { label: 'Import JSON', action: 'file.import' },
        { label: 'Export JSON', action: 'file.export' },
      ]),
      { label: 'Back to Start', action: 'file.back' },
    ] },
    { label: 'Edit', items: [
      { label: 'Undo', action: 'edit.undo' }, { label: 'Redo', action: 'edit.redo' },
      { label: 'Move', action: 'edit.move' }, { label: 'Multiple', action: 'edit.multiple' },
      { label: 'Split Frame', action: 'edit.split' }, { label: 'Combine Frame', action: 'edit.combine' },
      { label: 'Delete Selected', action: 'edit.delete' },
      { label: 'Clear Selection', action: 'edit.deselect' },
      { label: 'Clear Model', action: 'file.new' },
    ] },
    { label: 'View', items: [
      { label: 'Fit View', action: 'view.fit' }, { label: 'Reset View', action: 'view.reset' },
      ...(mode === '3d' ? [{ label: 'Standard Views', children: ['ISO', 'XY', 'XZ', 'YZ'].map(label => ({ label, action: `view.${label}` })) }] : []),

      { label: 'Left Panel', action: 'view.left' }, { label: 'Right Panel', action: 'view.right' },
    ] },
    { label: 'Draw', items: [
      { label: 'Node', action: 'draw.node' }, { label: 'Frame', action: 'draw.frame' },
      { label: mode === '2d' ? 'Area Element' : 'Shell', action: 'draw.area' },
    ] },
    { label: 'Define', items: [
      { label: 'Materials', action: 'define.materials' },
      { label: 'Section Properties', children: [
        { label: 'Frame Sections', action: 'define.frames' },
        { label: `${area} Sections`, action: 'define.areas' },
      ] },
      { label: 'Joint Constraints', action: 'define.constraints' },
      ...(mode==='3d'?[{label:'Building Static',action:'define.building'}]:[]),
      { label: 'Groups', action: 'define.groups' },
      { label: 'Load Patterns', action: 'define.patterns' },
      { label: 'Load Cases', action: 'define.cases' },
      { label: 'Load Combinations', action: 'define.combinations' },
      { label: 'Mass Sources', action: 'define.mass' },
      { label: 'Modal Modes', action: 'define.modal' },
      { label: 'Functions', children: [
        { label: 'Response Spectrum Functions', action: 'define.spectrum' },
        { label: 'Time History Functions', action: 'define.history' },
      ] },
    ] },
    { label: 'Assign', items: [
      { label: 'Joint', children: [
        { label: 'Restraints', action: 'assign.restraints' },
        { label: 'Constraints', action: 'assign.constraints' },
      ] },
      { label: 'Frame', children: [
        { label: 'Sections', action: 'assign.frames' },
        { label: 'End Releases', action: 'assign.releases' },
      ] },
      { label: area, children: [{ label: 'Sections', action: 'assign.areas' }] },
      { label: 'Groups', action: 'assign.groups' },
      { label: 'Loads', children: [
        { label: 'Joint Loads', action: 'assign.jointLoads' },
        { label: 'Frame Loads', children: [{ label: 'Uniform Distributed Loads', action: 'assign.frameLoads' }] },
        { label: mode === '2d' ? 'Area Body Forces' : 'Shell Uniform Loads', action: 'assign.areaLoads' },
      ] },
    ] },
    { label: 'Analyze', items: [
      { label: 'Check Model', action: 'tools.check' },
      { label: 'Run Analysis…', action: 'analysis.open' },
      { label: 'View Results…', action: 'analysis.results' },
    ] },
    { label: 'Display', items: [
      { label: 'Grid', action: 'view.grid' },
      { label: 'Object Labels', action: 'view.labels' },
      { label: 'Assignment Symbols', action: 'view.assignments' },
    ] },
    { label: 'Tools', items: [
      structuralAgentMenuItem,
      { label: 'Snap to Grid', action: 'tools.snap' },
      { label: 'Coordinate Units', children: ['m','cm','mm'].map(unit=>({label:unit,action:`units.${unit}`})) },
    ] },
  ];
}

export function availableEntries(entries: MenuEntry[], commands: FEACommands): MenuEntry[] {
  return entries.flatMap(entry => {
    if (entry.children) {
      const children = availableEntries(entry.children, commands);
      return children.length ? [{ ...entry, children }] : [];
    }
    return entry.action && commands[entry.action] ? [entry] : [];
  });
}
