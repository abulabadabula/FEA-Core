// The toolbox is driven by this list. To add a tool: create its page component,
// then add one entry here and register its ID with the check API.
// Tool pages are loaded on demand inside the selected project.

import { lazy, type ComponentType, type LazyExoticComponent } from 'react';
import { Bolt, Link2, Wrench, Activity, ArrowDownToLine, BrickWall, Fence, Grid3x3, Landmark, PanelBottom, RectangleHorizontal, Ruler, Sigma, Spline, Warehouse, Wind, type LucideIcon } from 'lucide-react';
import type { ToolProps } from './useToolState';
import type { ToolCheckInput } from '@/lib/backend/contracts';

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
  id: ToolCheckInput['tool_id'];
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
    id: 'fin-plate-connection',
    series: 'steel',
    title: 'Fin plate connection',
    description:
      'Bolted fin plate shear connection to NZS 3404: bolt shear, bearing and tear-out, block shear, plate checks, detailing limits, longitudinal and cross-section drawings',
    icon: Bolt,
    component: lazy(() => import('./tools/bolt-connection/FinPlateTool')),
  },
  {
    id: 'beam-splice-connection',
    series: 'steel',
    title: 'Beam splice connection',
    description:
      'Bolted flange and web plate beam splice to NZS 3404: bolt group, bearing and tear-out, block shear, splice plate checks, detailing limits, longitudinal and cross-section drawings',
    icon: Link2,
    component: lazy(() => import('./tools/bolt-connection/BeamSpliceTool')),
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
    id: 'timber-screw-connection',
    series: 'timber',
    title: 'Timber screw connection (NZS AS 1720.1)',
    description:
      'Single-shear timber-to-timber screwed lap splice to the NZS AS 1720.1:2022 format: Johansen yield-model capacity per screw (six modes), group capacity N_d with effective screw number, spacing / end / edge / penetration checks, net-section tension of both members, plan, elevation and section drawings, editable lookup tables',
    icon: Wrench,
    component: lazy(() => import('./tools/timber-screw-connection/TimberScrewConnectionTool')),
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
  {
    id: 'timber-beam',
    series: 'timber',
    title: 'Timber beam (NZS AS 1720.1)',
    description:
      'Simple, continuous and cantilever timber beams with bending, shear, bearing, notch and deflection checks, plus force and deflection diagrams',
    icon: Ruler,
    component: lazy(() => import('./tools/timber-beam/TimberBeamTool')),
  },
  {
    id: 'timber-pole-wall',
    series: 'retaining',
    title: 'Timber pole retaining wall (SESOC)',
    description:
      'Cantilever concrete-encased timber pole retaining wall to the SESOC Design Guide v1.2 and NZS 1720.1:2022: for each retained height up to 3.0 m the minimum pole Ø, concrete hole Ø, hole depth and rails, static and seismic pressure-block equilibrium (rotation depth, embedment, maximum moment), scope checks, section / elevation / plan drawings and shear and moment diagrams',
    icon: Fence,
    component: lazy(() => import('./tools/timber-pole-wall/TimberPoleWallTool')),
  },
  {
    id: 'pad-footing',
    series: 'foundations',
    title: 'Pad footing (NZBC B1)',
    description:
      'Reinforced concrete pad footings under biaxial column loads, with bearing, sliding, settlement, flexure and shear checks, plus plan and section drawings',
    icon: PanelBottom,
    component: lazy(() => import('./tools/pad-footing/PadFootingTool')),
  },
];

export const getTool = (id: string | undefined) =>
  TOOLS.find((tool) => tool.id === id);
