import { useState } from 'react';
import { ChevronDown, ChevronRight, Folder, CircleDot } from 'lucide-react';
import type { ReactNode, MouseEvent, KeyboardEvent } from 'react';

export function TreeRow({ label, accessibleLabel, detail, selected, expanded, depth = 0, count, onClick, onDoubleClick, icon }: {
  label: string; accessibleLabel?: string; detail?: string; selected?: boolean; expanded?: boolean; depth?: number; count?: number;
  onClick: (event: MouseEvent | KeyboardEvent) => void; onDoubleClick?: (event: MouseEvent) => void; icon?: ReactNode;
}) {
  return <div role="treeitem" tabIndex={0} aria-label={accessibleLabel ?? label} aria-selected={expanded === undefined ? !!selected : undefined} aria-expanded={expanded} onClick={onClick} onDoubleClick={onDoubleClick}
    onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); e.stopPropagation(); onClick(e); } }}
    className={`flex min-w-0 cursor-pointer items-center gap-1.5 rounded py-1.5 pr-2 text-xs outline-none focus-visible:ring-2 focus-visible:ring-accent ${selected ? 'bg-editor-active text-accent' : 'hover:bg-editor-hover'}`} style={{ paddingLeft: depth * 14 + 6 }}>
    {expanded === undefined ? <span className="w-3 shrink-0"/> : expanded ? <ChevronDown className="h-3 w-3 shrink-0"/> : <ChevronRight className="h-3 w-3 shrink-0"/>}
    {icon ?? (expanded === undefined ? <CircleDot className="h-3.5 w-3.5 shrink-0"/> : <Folder className="h-3.5 w-3.5 shrink-0"/>)}
    <span className="min-w-0 flex-1 truncate" title={accessibleLabel ?? label}>{label}</span>
    {detail && <span className="max-w-[45%] truncate text-[10px] text-muted-foreground" title={detail}>{detail}</span>}
    {count !== undefined && <span className="text-[10px] text-muted-foreground">{count}</span>}
  </div>;
}
export type StructureBranch = { id: string; label: string; items: { id: string; label: string; detail?: string; objects?: string[] }[] };
export function StructureTree({ branches, selected, onSelect, onInspect, onSelectItem }: { branches: StructureBranch[]; selected: string[]; onSelect: (ids: string[], multi: boolean) => void; onInspect: () => void; onSelectItem?:(id:string)=>void }) {
  const [query,setQuery] = useState('');
  const [collapsed,setCollapsed] = useState<string[]>([]);
  return <div className="space-y-2">
    <input aria-label="Search model tree" placeholder="Search ID, name, or assignment..." className="w-full rounded border bg-background px-2 py-1.5 text-xs" value={query} onChange={e => setQuery(e.target.value)}/>
    <div className="flex gap-3 text-xs"><button onClick={() => setCollapsed([])}>Expand All</button><button onClick={() => setCollapsed(branches.map(b => b.id))}>Collapse All</button></div>
    <div role="tree" aria-label="Structural Model" aria-multiselectable="true">
      {branches.map(branch => {
        const items = branch.items.filter(i => `${branch.label} ${i.label} ${i.detail ?? ''}`.toLowerCase().includes(query.toLowerCase()));
        const expanded = !!query || !collapsed.includes(branch.id);
        return <div key={branch.id}><TreeRow label={branch.label} expanded={expanded} count={branch.items.length} onClick={() => setCollapsed(collapsed.includes(branch.id) ? collapsed.filter(id => id !== branch.id) : [...collapsed,branch.id])}/>
          {expanded && <div role="group">{items.map(item => <TreeRow key={item.id} depth={1} label={item.label} detail={item.detail} selected={selected.includes(item.id) || (!!item.objects?.length && item.objects.every(id => selected.includes(id)))} onClick={e => {onSelectItem?.(item.id);onSelect(item.objects ?? [item.id], e.ctrlKey || e.metaKey || e.shiftKey);}} onDoubleClick={onInspect}/>)}
          {!items.length && <p className="pl-9 py-1 text-xs text-muted-foreground">{query ? 'No matches' : 'None'}</p>}</div>}
        </div>;
      })}
    </div>
    <p className="text-[10px] text-muted-foreground">Ctrl / Cmd-click to select multiple objects. Double-click to inspect.</p>
  </div>;
}
