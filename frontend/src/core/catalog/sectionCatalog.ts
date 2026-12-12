import { automaticSectionAnalysis } from '../section/automaticSectionAnalysis.ts';
import { calculateSectionProperties, type SectionDimensions, type SectionGeometricProperties, type SectionType } from '../section/sectionGeometry.ts';
import type { SectionAnalysis } from '../section/sectionAnalysis.ts';
import type { CatalogReference, CatalogReferenceRegion, CatalogRegion, CatalogSource, MaterialFamily } from './catalogTypes.ts';

export interface CatalogFrameSection {
  id: string;
  name: string;
  region: CatalogReferenceRegion;
  family: MaterialFamily;
  profile: string;
  source: CatalogSource;
  dimensions: SectionDimensions;
  shape?: SectionType;
  properties: SectionGeometricProperties;
  J?: number;
  principalAxes?: boolean;
  basis: 'Published properties' | 'Nominal geometry';
}

export interface CatalogSurfaceSection {
  id: string;
  name: string;
  region: CatalogRegion;
  family: MaterialFamily;
  source: CatalogSource;
  thicknessMm: number;
}

export type SteelRow = [profile: string, name: string, area: number, Ix: number, Iy: number, J: number, dimensions: number[]];
const INCH = 25.4;

export function steelSection(
  region: 'US' | 'ANZ', profile: string, name: string, source: CatalogSource,
  dimensions: SectionDimensions, properties: SectionGeometricProperties, J?: number,
  shape?: SectionType, principalAxes = false,
): CatalogFrameSection {
  return {
    id: `${region.toLowerCase()}:section:${profile}:${name}`, region, name, family: 'Steel',
    profile, source, dimensions, properties, J, shape, principalAxes, basis: 'Published properties',
  };
}

export function frameAnalysis(entry: CatalogFrameSection, nu: number): SectionAnalysis {
  const automatic = entry.shape ? automaticSectionAnalysis(entry.shape, entry.dimensions, nu) : {};
  const torsion = entry.J === undefined ? automatic.torsion : {
    J: entry.J,
    unit: 'mm4' as const,
    method: 'explicit' as const,
    source: `${entry.source.standard} · ${entry.source.edition} · ${entry.name} (${entry.source.url})`,
  };
  if (entry.basis === 'Nominal geometry') return { torsion, shear: automatic.shear };
  return {
    torsion: torsion && { ...torsion, version: 'catalog-section/1' },
    shear: automatic.shear && { ...automatic.shear, version: 'catalog-section/1' },
  };
}

const usTimber = {
  standard: 'PS 20', edition: '2025, dry dressed sizes',
  url: 'https://www.nist.gov/system/files/documents/2024/12/11/PS%2020-25%20Final.pdf#page=15',
};
const nzTimber = {
  standard: 'AS/NZS 1748.1', edition: 'NZ dry stock sizes',
  url: 'https://www.graderight.co.nz/home/grade-verified-company-list/',
};
const auTimber = {
  standard: 'AS/NZS 1748.1', edition: 'AU MGP stock sizes',
  url: 'https://www.timberlinkaustralia.com.au/product-information/indoor-timber/indoor-structural-timber/',
};
const usAluminum = {
  standard: 'ASTM B221', edition: '6061-T6 supplier sizes',
  url: 'https://www.onlinemetals.com/en/buy/aluminum-square-tube',
};
const usAluminumBar = { ...usAluminum, edition: '6061-T6511 supplier sizes', url: 'https://www.onlinemetals.com/en/buy/aluminum-rectangle-bar-6061' };
const anzAluminum = {
  standard: 'AS/NZS 1866', edition: 'Capral flat-bar range',
  url: 'https://www.capral.com.au/extrusion-plate-sheet/extrusion/angles-geometrics/flat-bar/',
};
const anzAluminumRound = { ...anzAluminum, edition: 'Capral round tube range', url: 'https://capral.com.au/extrusion-plate-sheet/extrusion/angles-geometrics/tubes/' };
const anzAluminumSquare = { ...anzAluminum, edition: 'Capral square tube range', url: 'https://capral.com.au/extrusion-plate-sheet/extrusion/angles-geometrics/square-hollows/' };
const concreteSource = {
  US: { standard: 'ACI 318', edition: '318-19(22), modeling sizes', url: 'https://www.concrete.org/store/productdetail.aspx?ItemID=318U19' },
  AU: { standard: 'AS 3600', edition: '2018, modeling sizes', url: 'https://docs.bentley.com/LiveContent/web/RAM%20Concept%20Help-v16/en/GUID-A756A8CB-A39A-4BF3-87C6-B1A7B813C51B.html' },
  NZ: { standard: 'NZS 3101', edition: '2006, modeling sizes', url: 'https://codehub.building.govt.nz/resources/nzs-3101-12006-inc-a1-a2-a3' },
};

function nominal(
  region: CatalogReferenceRegion, family: MaterialFamily, name: string,
  source: CatalogSource, shape: SectionType, dimensions: SectionDimensions, profile: string = shape,
): CatalogFrameSection {
  const properties = calculateSectionProperties(shape, dimensions);
  if (!properties) throw new Error(`Invalid catalog geometry: ${name}`);
  return {
    id: `${region.toLowerCase()}:section:${family}:${name}`, region, name, family, profile,
    source, dimensions, shape, properties, basis: 'Nominal geometry',
  };
}

function timberFrames(region: CatalogRegion): CatalogFrameSection[] {
  if (region === 'US') {
    return [[4, 3.5], [6, 5.5], [8, 7.25], [10, 9.25], [12, 11.25]].map(([size, depth]) =>
      nominal(region, 'Timber', `2x${size} dry dressed`, usTimber, 'Rectangular',
        { width: 1.5 * INCH, height: depth * INCH }, 'Sawn lumber'));
  }
  if (region === 'AU') {
    return [[35, 70], [35, 90], [35, 120], [35, 140], [35, 190], [45, 70], [45, 90], [45, 120], [45, 140], [45, 190], [45, 240], [45, 290]].map(([width, height]) =>
      nominal(region, 'Timber', `AU ${height}x${width} MGP`, auTimber, 'Rectangular', { width, height }, 'Sawn lumber'));
  }
  return [[45, 70], [45, 90], [45, 140], [45, 190], [45, 240], [45, 290], [70, 90], [90, 90]].map(([width, height]) =>
    nominal(region, 'Timber', `NZ ${height}x${width} dry dressed`, nzTimber, 'Rectangular', { width, height }, 'Sawn lumber'));
}

export function nominalFrames(region: CatalogRegion): CatalogFrameSection[] {
  const us = region === 'US';
  const scale = us ? INCH : 1;
  const unit = us ? 'in' : 'mm';
  const concrete = concreteSource[region];
  const concreteRects = us ? [[8, 12], [10, 16], [12, 12], [12, 18], [12, 24], [16, 24], [18, 18], [24, 24]]
    : [[200, 300], [250, 400], [300, 300], [300, 450], [300, 600], [350, 600], [400, 400], [500, 500]];
  const concreteRounds = us ? [12, 16, 18, 24, 30, 36] : [250, 300, 350, 400, 450, 500, 600];
  return [
    ...concreteRects.map(([width, height]) => nominal(region, 'Concrete', `RC ${width}x${height} ${unit}`,
      concrete, 'Rectangular', { width: width * scale, height: height * scale })),
    ...concreteRounds.map(diameter => nominal(region, 'Concrete', `RC Ø${diameter} ${unit}`,
      concrete, 'Circular', { diameter: diameter * scale })),
    ...timberFrames(region),
    ...(us ? [
      ...[[1, 0.125], [1.5, 0.125], [1.5, 0.1875], [2, 0.125], [2, 0.25], [4, 0.125], [4, 0.375]].map(([size, thickness]) =>
        nominal(region, 'Aluminum', `6061-T6 ${size}x${size}x${thickness} in tube`, usAluminum,
          'Square Tube', { outsideWidth: size * INCH, thickness: thickness * INCH })),
      ...[[0.25, 1], [0.625, 1.25], [0.75, 3.5], [0.75, 5]].map(([width, height]) =>
        nominal(region, 'Aluminum', `6061-T6511 ${height}x${width} in flat bar`, usAluminumBar,
          'Rectangular', { width: width * INCH, height: height * INCH }, 'Flat bar')),
    ] : [
      ...[[25, 1.6], [25, 3], [25, 6], [50, 6]].map(([height, width]) =>
        nominal('ANZ', 'Aluminum', `6060-T5 ${height}x${width} mm flat bar`, anzAluminum, 'Rectangular', { width, height }, 'Flat bar')),
      ...[[19.05, 1.6], [20, 1.6], [20, 3], [25, 1.6], [40, 1.6]].map(([outerDiameter, thickness]) =>
        nominal('ANZ', 'Aluminum', `6060-T5 Ø${outerDiameter}x${thickness} mm tube`, anzAluminumRound, 'Circular Tube', { outerDiameter, thickness })),
      ...[1.6, 2].map(thickness => nominal('ANZ', 'Aluminum', `6060-T5 25x25x${thickness} mm tube`, anzAluminumSquare,
        'Square Tube', { outsideWidth: 25, thickness })),
    ]),
  ];
}

const metricSlabSizes = [100, 125, 150, 175, 200, 250, 300];
const surfaceSizes = {
  US: {
    concrete: [4, 5, 6, 8, 10, 12],
    glass: [6, 8, 10, 12],
    source: { standard: 'ASTM C1036', edition: 'Viracon nominal sizes', url: 'https://viracon.com/products/components/substrates/' },
  },
  AU: {
    concrete: metricSlabSizes,
    glass: [4, 5, 6, 8, 10, 12, 15, 19],
    source: { standard: 'AS 1288', edition: 'Viridian Australia VFloat nominal sizes', url: 'https://www.viridianglass.com/wp-content/uploads/2024/04/Viridian-Product-Card-Essential-VFloat%E2%84%A2.pdf#page=2' },
  },
  NZ: {
    concrete: metricSlabSizes,
    glass: [3, 4, 5, 6, 8, 10, 12],
    source: { standard: 'NZS 4223', edition: 'Viridian New Zealand VFloat nominal sizes', url: 'https://www.viridianglass.co.nz/project/vfloat-annealed-glass/' },
  },
};

export function surfaceSections(region: CatalogRegion): CatalogSurfaceSection[] {
  const { concrete, glass, source } = surfaceSizes[region];
  const us = region === 'US';
  return [
    ...concrete.map(size => ({
      id: `${region}:slab:${size}`, region, name: `Concrete ${size} ${us ? 'in' : 'mm'}`,
      family: 'Concrete' as const, source: concreteSource[region], thicknessMm: us ? size * INCH : size,
    })),
    ...glass.map(thicknessMm => ({
      id: `${region}:glass:${thicknessMm}`, region, name: `Monolithic glass ${thicknessMm} mm`,
      family: 'Glass' as const, source, thicknessMm,
    })),
  ];
}

export function surfaceCatalogFamily(reference?: CatalogReference): MaterialFamily | undefined {
  if (!reference) return undefined;
  // The former metric thickness table is retained in the Australian presets.
  const region = reference.region === 'ANZ' ? 'AU' : reference.region;
  const id = reference.region === 'ANZ' ? reference.id.replace(/^ANZ:/, 'AU:') : reference.id;
  return surfaceSections(region).find(entry => entry.id === id)?.family;
}
