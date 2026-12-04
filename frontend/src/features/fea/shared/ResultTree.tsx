import type { KeyboardEvent, ReactNode } from 'react';
import { TreeRow } from '@/components/structure/StructureTree';

export function ResultBranch({ children, open, ...row }: Omit<Parameters<typeof TreeRow>[0], 'expanded'> & { open: boolean; children: ReactNode }) {
  return <div>
    <TreeRow {...row} expanded={open}/>
    {open && <div role="group">{children}</div>}
  </div>;
}

export function resultTreeKeys(event: KeyboardEvent<HTMLDivElement>) {
  const items = [...event.currentTarget.querySelectorAll<HTMLElement>('[role="treeitem"]')];
  const current = items.indexOf(document.activeElement as HTMLElement);
  if (current < 0) return;
  const item = items[current];
  const expanded = item.getAttribute('aria-expanded');
  let target: HTMLElement | undefined;
  switch (event.key) {
    case 'ArrowDown': target = items[current + 1]; break;
    case 'ArrowUp': target = items[current - 1]; break;
    case 'Home': target = items[0]; break;
    case 'End': target = items[items.length - 1]; break;
    case 'ArrowRight':
      if (expanded === 'false') item.click();
      if (expanded === 'true') target = item.nextElementSibling?.querySelector<HTMLElement>('[role="treeitem"]') ?? undefined;
      break;
    case 'ArrowLeft':
      if (expanded === 'true') item.click();
      else {
        const parent = item.closest('[role="group"]')?.previousElementSibling;
        if (parent instanceof HTMLElement && parent.getAttribute('role') === 'treeitem') target = parent;
      }
      break;
    default: return;
  }
  event.preventDefault();
  target?.focus();
}
