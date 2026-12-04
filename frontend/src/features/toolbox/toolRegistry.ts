// The toolbox is driven by this list. To add a tool: create its page component,
// then add one entry here. It appears on the project list page and gets the
// route /tools/<id>. Tool pages are loaded on demand.

import { lazy, type ComponentType, type LazyExoticComponent } from 'react';
import { Sigma, Spline, Warehouse, type LucideIcon } from 'lucide-react';
import type { ToolProps } from './useToolState';

export interface ToolDef {
  id: string;
  title: string;
  description: string;
  icon: LucideIcon;
  component: LazyExoticComponent<ComponentType<ToolProps>>;
}

export const TOOLS: ToolDef[] = [
  {
    id: 'section-properties',
    title: 'Section properties',
    description: 'Area, centroid, I, Z, S, r, Q for standard, composite and polygon sections',
    icon: Sigma,
    component: lazy(
      () => import('./tools/section-properties/SectionPropertiesTool'),
    ),
  },
  {
    id: 'beam-fea',
    title: '1D beam FEA',
    description:
      'Continuous beams with cantilevers: timber, concrete and steel sections, NZ load combinations, V / M / deflection and code checks',
    icon: Spline,
    component: lazy(() => import('./tools/beam-fea/BeamFeaTool')),
  },
  {
    id: 'portal-frame',
    title: '2D portal frame',
    description:
      'Portal frame with pinned or fixed bases: steel sections, point and trapezoidal member loads, load combinations, reactions, M / V / N and deflected shape',
    icon: Warehouse,
    component: lazy(() => import('./tools/portal-frame/PortalFrameTool')),
  },
];

export const getTool = (id: string | undefined) =>
  TOOLS.find((tool) => tool.id === id);
