// The toolbox is driven by this list. To add a tool: create its page component,
// then add one entry here. It appears on the project list page and gets the
// route /tools/<id>. Tool pages are loaded on demand.

import { lazy, type ComponentType, type LazyExoticComponent } from 'react';
import { Activity, ArrowDownToLine, BrickWall, Grid3x3, Landmark, RectangleHorizontal, Sigma, Spline, Warehouse, Wind, type LucideIcon } from 'lucide-react';
import type { ToolProps } from './useToolState';

export const TOOL_SERIES = [
  { id: 'loads', title: 'Loads & building design' },
  { id: 'analysis', title: 'Structural analysis & sections' },
  { id: 'concrete', title: 'Concrete' },
  { id: 'steel', title: 'Steel' },
  { id: 'timber', title: 'Timber' },
  { id: 'aluminium', title: 'Aluminium' },
  { id: 'retaining', title: 'Retaining structures' },
  { id: 'foundations', title: 'Ground & foundations' },
] as const;

export interface ToolDef {
  series: (typeof TOOL_SERIES)[number]['id'];
  id: string;
  title: string;
  description: string;
  icon: LucideIcon;
  component: LazyExoticComponent<ComponentType<ToolProps>>;
}

export const TOOLS: ToolDef[] = [
  {
    id: 'section-properties',
    series: 'analysis',
    title: 'Section properties',
    description: 'Area, centroid, I, Z, S, r, Q for standard, composite and polygon sections',
    icon: Sigma,
    component: lazy(
      () => import('./tools/section-properties/SectionPropertiesTool'),
    ),
  },
  {
    id: 'beam-fea',
    series: 'analysis',
    title: '1D beam FEA',
    description:
      'Continuous beams with cantilevers: timber, concrete and steel sections, NZ load combinations, V / M / deflection and code checks',
    icon: Spline,
    component: lazy(() => import('./tools/beam-fea/BeamFeaTool')),
  },
  {
    id: 'portal-frame',
    series: 'analysis',
    title: '2D portal frame',
    description:
      'Portal frame with pinned or fixed bases: steel sections, point and trapezoidal member loads, load combinations, reactions, M / V / N and deflected shape',
    icon: Warehouse,
    component: lazy(() => import('./tools/portal-frame/PortalFrameTool')),
  },
  {
    id: 'seismic-distribution',
    series: 'loads',
    title: 'Seismic load distribution',
    description:
      'AS/NZS 1170.4 equivalent static base shear, storey forces, rigid-diaphragm shear distribution to walls, frames, braces and columns with accidental eccentricity, drift, end loads and level plans',
    icon: Activity,
    component: lazy(() => import('./tools/seismic-distribution/SeismicDistributionTool')),
  },
  {
    id: 'plywood-shear-wall',
    series: 'timber',
    title: 'Plywood shear wall',
    description:
      'BRANZ capacity-designed (PDE / CPE) check of a light timber plywood shear wall: overstrength shear flow, chord, plate and connector checks, deformation components D1-D6, fastener slip, drift and ductility, equivalent stick model',
    icon: BrickWall,
    component: lazy(() => import('./tools/plywood-shear-wall/PlywoodShearWallTool')),
  },
  {
    id: 'concrete-beam',
    series: 'concrete',
    title: 'Concrete beam (NZS 3101)',
    description:
      'Reinforced concrete beam to NZS 3101:2006: section diagram with bars, stirrups, cover and spacing, flexure, shear, torsion, deflection, crack width and development length with ULS / SLS load combinations',
    icon: RectangleHorizontal,
    component: lazy(() => import('./tools/concrete-beam/ConcreteBeamTool')),
  },
  {
    id: 'concrete-column',
    series: 'concrete',
    title: 'Concrete column (NZS 3101)',
    description:
      'Reinforced concrete column to NZS 3101:2006: section diagram with corner and face bars, stirrup legs, cover and spacing, uniaxial and biaxial N-M capacity with a 3D N-M interaction diagram, and a check of N*, Mx*, My*',
    icon: Landmark,
    component: lazy(() => import('./tools/concrete-column/ConcreteColumnTool')),
  },
  {
    id: 'differential-settlement',
    series: 'foundations',
    title: 'Differential settlement',
    description:
      'Polygon foundation on layered ground: raft, edge beams, wall strips, pads and bridge piles, settlement contour map, tilt and angular distortion',
    icon: ArrowDownToLine,
    component: lazy(() => import('./tools/differential-settlement/DifferentialSettlementTool')),
  },
  {
    id: 'raft-slab',
    series: 'foundations',
    title: 'Raft slab on expansive soil',
    description:
      'Waffle raft slab to AS 2870 / NZBC B1/AS1 with NZS 3101 sections: rib strips as T-section beams on compression-only springs under centre and edge heave, hogging / sagging / rib shear / differential deflection checks, bearing checks, plan and rib section, M / V / deflection diagrams and stiffness sensitivity',
    icon: Grid3x3,
    component: lazy(() => import('./tools/raft-slab/RaftSlabTool')),
  },
  {
    id: 'nzs1170-loads',
    series: 'loads',
    title: 'NZS 1170 loads',
    description: 'Gravity, wind, snow and earthquake loads, load combinations and component forces',
    icon: Wind,
    component: lazy(() => import('./tools/nzs1170-loads/NzsLoadsTool')),
  },
];

export const getTool = (id: string | undefined) =>
  TOOLS.find((tool) => tool.id === id);
