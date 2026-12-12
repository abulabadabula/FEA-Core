import { useInspectionNavigation } from './InspectionNavigation';
import { useEffect, useState, type ReactNode } from 'react';
import * as Primitive from '@radix-ui/react-dropdown-menu';
import { ArrowLeft, Check, ChevronRight, FileText, MousePointer2, Undo2, Redo2, CheckCircle2, PanelLeft, PanelRight, Upload, Download, Bot } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { DropdownMenu, DropdownMenuTrigger, DropdownMenuContent, DropdownMenuItem } from '@/components/ui/dropdown-menu';
import { MaterialManagerDialog } from '@/components/editor/MaterialManagerDialog';
import { SectionManagerDialog } from '@/components/editor/SectionManagerDialog';
import { BackToProjectsButton } from '@/components/editor/BackToProjectsButton';
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip';
import { availableEntries, getFEAMenus, structuralAgentAction, type FEACommands, type FEAModule, type MenuEntry } from './menuConfig';

export function FEAChrome({ mode, commands, selecting, leftOpen, rightOpen, readOnly=false, children }: {
  readOnly?:boolean; mode: FEAModule; commands: FEACommands; selecting: boolean; leftOpen: boolean; rightOpen: boolean; children?: ReactNode;
}) {
  const {navigate}=useInspectionNavigation();
  const [materials, setMaterials] = useState(false);
  const [sections, setSections] = useState(false);
  useEffect(() => { if (readOnly) { setMaterials(false); setSections(false); } }, [readOnly]);
  const actions: FEACommands = {
    ...commands,
    'define.materials': { disabled: readOnly, run: () => navigate(()=>setMaterials(true)) },
    'define.frames': { disabled: readOnly, run: () => navigate(()=>setSections(true)) },
  };
  const agent = actions[structuralAgentAction];
  function entries(items: MenuEntry[]) {
    return items.map(item => item.children ? (
      <Primitive.Sub key={item.label}>
        <Primitive.SubTrigger className="flex items-center justify-between gap-4 rounded-sm px-2 py-1.5 text-sm outline-none focus:bg-accent data-[state=open]:bg-accent">
          {item.label}<ChevronRight className="h-3.5 w-3.5" />
        </Primitive.SubTrigger>
        <Primitive.Portal><Primitive.SubContent sideOffset={4} className="z-50 min-w-48 rounded-md border bg-popover p-1 text-popover-foreground shadow-md">{entries(item.children)}</Primitive.SubContent></Primitive.Portal>
      </Primitive.Sub>
    ) : (
      <DropdownMenuItem key={item.label} disabled={actions[item.action!].disabled} onSelect={actions[item.action!].run}>
        <span className="mr-2 w-3.5">{actions[item.action!].checked && <Check className="h-3.5 w-3.5" />}</span>{item.label}
      </DropdownMenuItem>
    ));
  }
  const toolbar = [
    { id: 'select', label: 'Select', icon: MousePointer2 },
    { id: 'edit.undo', label: 'Undo', icon: Undo2 },
    { id: 'edit.redo', label: 'Redo', icon: Redo2 },
    { id: 'tools.check', label: 'Check model', icon: CheckCircle2 },
    { id: 'view.left', label: leftOpen ? 'Hide left panel' : 'Show left panel', icon: PanelLeft },
    { id: 'view.right', label: rightOpen ? 'Hide right panel' : 'Show right panel', icon: PanelRight },
    { id: 'file.import', label: 'Import JSON', icon: Upload },
    { id: 'file.export', label: 'Export JSON', icon: Download },
  ];
  return <>
    <header data-fea-module={mode} className="h-12 flex items-center gap-4 overflow-x-auto px-4 bg-editor-toolbar border-b border-border shrink-0">
      <BackToProjectsButton />
      <button aria-label="Back to Start" title="Back to Start" disabled={actions['file.back']?.disabled} onClick={actions['file.back']?.run} className="flex shrink-0 items-center gap-1.5 rounded px-2 py-1.5 text-xs text-muted-foreground hover:bg-editor-hover hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-40"><ArrowLeft className="h-4 w-4"/><span>Back to Start</span></button>
      <div className="flex items-center gap-2 font-semibold text-base tracking-tight whitespace-nowrap"><div className="w-6 h-6 bg-accent rounded flex items-center justify-center text-accent-foreground"><FileText className="w-4 h-4" /></div>{mode.toUpperCase()} FEA</div>
      <nav aria-label="FEA menu bar" className="flex items-center gap-1 text-sm text-muted-foreground">
        {agent && (
          <Button variant="ghost" size="sm" className="shrink-0" disabled={agent.disabled} onClick={agent.run}>
            <Bot className="h-4 w-4" aria-hidden="true" />Agent
          </Button>
        )}
        {getFEAMenus(mode).map(group => {
          const items = availableEntries(group.items, actions);
          return items.length ? <DropdownMenu key={group.label}><DropdownMenuTrigger asChild><button className="px-3 py-1.5 rounded hover:bg-editor-hover hover:text-foreground data-[state=open]:bg-editor-hover">{group.label}</button></DropdownMenuTrigger><DropdownMenuContent align="start" className="min-w-52">{entries(items)}</DropdownMenuContent></DropdownMenu> : null;
        })}
      </nav>
    </header>
    <div role="toolbar" aria-label={`${mode.toUpperCase()} FEA toolbar`} className="min-h-11 flex min-w-0 items-center gap-2 px-2 py-1 bg-editor-toolbar border-b border-border shrink-0 overflow-x-auto">
      <div role="group" aria-label="Modeling tools" className="flex shrink-0 items-center gap-1">
        {toolbar.map(({ id, label, icon: Icon }) => <Tooltip key={id}><TooltipTrigger asChild><button aria-label={label} aria-pressed={id === 'select' ? selecting : undefined} disabled={actions[id]?.disabled} onClick={actions[id]?.run} className={`h-8 flex shrink-0 items-center gap-1.5 rounded px-2 text-xs whitespace-nowrap disabled:opacity-40 ${id === 'select' && selecting ? 'bg-editor-active text-accent' : 'text-muted-foreground hover:bg-editor-hover hover:text-foreground'}`}><Icon className="h-4 w-4" /><span className="hidden 2xl:inline">{label}</span></button></TooltipTrigger><TooltipContent>{label}</TooltipContent></Tooltip>)}
      </div>
      {children && <><div role="separator" aria-orientation="vertical" className="h-6 shrink-0 border-l border-border"/>{children}</>}
    </div>
    <MaterialManagerDialog open={materials} onOpenChange={setMaterials} />
    <SectionManagerDialog open={sections} onOpenChange={setSections} />
  </>;
}
