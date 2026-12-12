import { calculateSectionProperties, type SectionDimensions, type SectionType } from './sectionGeometry.ts';
import type { SectionAnalysis } from './sectionAnalysis.ts';

export const AUTOMATIC_SECTION_VERSION = 'section-geometry/1';
const theory = 'https://docs.oasys-software.com/structural/gsa/references-theory/';

/** Saint-Venant approximation for an ideal solid rectangle; dimensions in mm. */
export function rectangularTorsion(width: number, height: number): number {
  const a = Math.max(width, height), b = Math.min(width, height), ratio = b / a;
  return a * b ** 3 / 3 * (1 - 0.63 * ratio * (1 - ratio ** 4 / 12));
}

/** Ideal homogeneous, sharp-corner sections. Thin-wall approximations stop at t/length > 0.2. */
export function automaticSectionAnalysis(type: SectionType, d: SectionDimensions, nu?: number): SectionAnalysis {
  const geometry = calculateSectionProperties(type, d);
  if (!geometry || !Object.values(geometry).every(v => Number.isFinite(v) && v > 0)) return {};
  const { area, Ix } = geometry;
  let J: number | undefined, torsionSource = '', Ay: number | undefined, Az: number | undefined, shearSource = '';
  const thin = (t: number, length: number) => t / length <= 0.2;
  switch (type) {
    case 'Rectangular':
      J = rectangularTorsion(d.width, d.height);
      torsionSource = `Solid rectangle Saint-Venant approximation; ${theory}rectangular-sections/`;
      Ay = Az = 5 * area / 6;
      shearSource = `Solid rectangle effective shear area = 5A/6 (approximation); ${theory}solid-sections/`;
      break;
    case 'Circular':
      J = 2 * Ix;
      torsionSource = `Solid circle exact J = pi*d^4/32; ${theory}other-sections/`;
      if (nu !== undefined && Number.isFinite(nu) && nu > -1 && nu < 0.5) {
        Ay = Az = 6 * area / (7 + (nu / (1 + nu)) ** 2);
        shearSource = `Solid circle effective shear area = 6A/(7+nu^2/(1+nu)^2), nu=${nu}; ${theory}solid-sections/`;
      }
      break;
    case 'Circular Tube':
      J = 2 * Ix;
      torsionSource = `Concentric circular annulus exact J = pi*(D^4-di^4)/32; ${theory}other-sections/`;
      if (thin(d.thickness, d.outerDiameter / 2)) {
        Ay = Az = area / 2;
        shearSource = `Thin circular annulus effective shear area = A/2; ${theory}thin-walled-sections/`;
      }
      break;
    case 'Square Tube': {
      const mid = d.outsideWidth - d.thickness;
      if (!thin(d.thickness, mid)) break;
      J = d.thickness * mid ** 3;
      torsionSource = `Sharp-corner thin closed square: median-line Bredt J = t*(B-t)^3; ${theory}other-sections/`;
      Ay = Az = 5 / 6 * 2 * mid * d.thickness;
      shearSource = `Thin square tube approximation: 5/6 of two median-line web areas; ${theory}thin-walled-sections/`;
      break;
    }
    case 'H-Section':
    case 'PFC': {
      const web = d.depth - 2 * d.flangeThickness;
      const flange = type === 'H-Section' ? d.flangeWidth : d.flangeWidth - d.webThickness;
      if (!thin(d.webThickness, web) || !thin(d.flangeThickness, flange)) break;
      J = (2 * d.flangeWidth * d.flangeThickness ** 3 + web * d.webThickness ** 3) / 3;
      torsionSource = `Ideal sharp-corner thin open section: sum(b*t^3)/3, clear web height; fillets/warping excluded; ${theory}other-sections/`;
      if (type === 'H-Section') {
        // Library Ix maps to solver Iy; local y shear bends about solver Iz (weak axis).
        Ay = 5 / 6 * 2 * d.flangeWidth * d.flangeThickness;
        Az = 5 / 6 * (d.depth - d.flangeThickness) * d.webThickness;
        shearSource = `Thin I/H approximation: Ay=5/6 of two flanges, Az=5/6 of web between flange centres; ${theory}thin-walled-sections/`;
      }
      break;
    }
    case 'L-Section':
      if (!thin(d.thickness, d.legA - d.thickness / 2) || !thin(d.thickness, d.legB - d.thickness / 2)) break;
      J = (d.legA + d.legB - d.thickness) * d.thickness ** 3 / 3;
      torsionSource = `Thin angle approximation: sum of median-line strip b*t^3/3; principal-axis conversion still required; ${theory}other-sections/`;
      break;
    case 'Custom': break; // A and bending inertias do not determine torsion or shear areas.
  }
  const result: SectionAnalysis = {};
  if (J !== undefined && Number.isFinite(J) && J > 0) result.torsion = {
    J, unit: 'mm4', source: torsionSource, method: 'explicit', version: AUTOMATIC_SECTION_VERSION,
  };
  if (Ay !== undefined && Az !== undefined && [Ay, Az].every(v => Number.isFinite(v) && v > 0)) result.shear = {
    Ay, Az, unit: 'mm2', source: shearSource, basis: 'effective_includes_shear_correction',
    method: 'explicit', version: AUTOMATIC_SECTION_VERSION,
  };
  return result;
}

/** Fill legacy missing values and refresh our generated values; preserve catalog/manual overrides. */
export function completeSectionAnalysis<T extends SectionAnalysis & { type?: SectionType; dimensions: SectionDimensions }>(section: T, nu?: number): T {
  if (!section.type) return section;
  const automatic = automaticSectionAnalysis(section.type, section.dimensions, nu);
  const torsion = section.torsion && section.torsion.version !== AUTOMATIC_SECTION_VERSION ? section.torsion : automatic.torsion;
  const shear = section.shear && section.shear.version !== AUTOMATIC_SECTION_VERSION ? section.shear : automatic.shear;
  const originalTorsion = section.torsion, originalShear = section.shear;
  const sameTorsion = torsion === originalTorsion || !!torsion && !!originalTorsion &&
    torsion.J === originalTorsion.J && torsion.version === originalTorsion.version && torsion.source === originalTorsion.source;
  const sameShear = shear === originalShear || !!shear && !!originalShear &&
    shear.Ay === originalShear.Ay && shear.Az === originalShear.Az &&
    shear.version === originalShear.version && shear.source === originalShear.source;
  if (sameTorsion && sameShear) return section;
  return { ...section, torsion, shear };
}

export function completeSectionLibrary<T extends { materials: { id: string; poissonRatio: number }[]; sections: (SectionAnalysis & { materialId: string; type?: SectionType; dimensions: SectionDimensions })[] }>(library: T): T {
  const ratios = new Map(library.materials.map(material => [material.id, material.poissonRatio]));
  const sections = library.sections.map(section => completeSectionAnalysis(section, ratios.get(section.materialId)));
  return sections.every((section, index) => section === library.sections[index]) ? library : { ...library, sections };
}
