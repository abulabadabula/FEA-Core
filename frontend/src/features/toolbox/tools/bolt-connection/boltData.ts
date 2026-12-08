// Bolt, plate and steel strength data for the bolt connection tool.
//
//   Bolts   AS/NZS 1252 high strength structural bolts (8.8/S) and commercial bolts (4.6/S),
//           sizes with tensile stress area As, minor diameter (core) area Ac and the nominal
//           standard hole diameter dh (NZS 3404 Table 14.3.5.2: df + 2 mm up to M24, + 3 mm above).
//   Plates  AS/NZS 3678 Grade 250 / 300 / 350 plate: yield stress by thickness, minimum tensile strength.
//   Rolled sections  AS/NZS 3679.1 Grade 300 / 350 (yield by thickness shared with the beam tool).
//
// Units: mm, mm2, MPa. Verify every value against the standards before relying on it.

import { steelFy } from '../beam-fea/materials';

export interface BoltSize {
  name: string;
  /** nominal bolt diameter */
  df: number;
  /** tensile stress area */
  As: number;
  /** minor diameter (core) area, used when the threads are in the shear plane */
  Ac: number;
  /** standard hole diameter */
  dh: number;
}

export const BOLT_SIZES: BoltSize[] = [
  { name: 'M12', df: 12, As: 84.3, Ac: 76.2, dh: 14 },
  { name: 'M16', df: 16, As: 157, Ac: 144, dh: 18 },
  { name: 'M20', df: 20, As: 245, Ac: 225, dh: 22 },
  { name: 'M24', df: 24, As: 353, Ac: 324, dh: 26 },
  { name: 'M30', df: 30, As: 561, Ac: 519, dh: 33 },
  { name: 'M36', df: 36, As: 817, Ac: 759, dh: 39 },
];

export interface BoltGrade {
  name: string;
  /** minimum tensile strength of the bolt */
  fuf: number;
}

export const BOLT_GRADES: BoltGrade[] = [
  { name: '8.8/S', fuf: 830 },
  { name: '4.6/S', fuf: 400 },
];

export const findBoltSize = (name: string) => BOLT_SIZES.find((b) => b.name === name);
export const findBoltGrade = (name: string) => BOLT_GRADES.find((g) => g.name === name);

export const PLATE_GRADES = ['250', '300', '350'];

/** AS/NZS 3678 plate: yield stress by thickness and minimum tensile strength. */
export function plateStrength(grade: string, t: number): { fy: number; fu: number } {
  switch (grade) {
    case '300':
      return { fy: t <= 8 ? 320 : t <= 12 ? 310 : t <= 20 ? 300 : 280, fu: 430 };
    case '350':
      return { fy: t <= 12 ? 360 : t <= 20 ? 350 : 340, fu: 450 };
    default:
      return { fy: t <= 8 ? 280 : t <= 12 ? 260 : t <= 50 ? 250 : 230, fu: 410 };
  }
}

export const SECTION_GRADES = ['G300', 'G350'];

/** AS/NZS 3679.1 rolled section: yield stress for the element thickness, minimum tensile strength. */
export function sectionStrength(grade: string, t: number): { fy: number; fu: number } {
  return { fy: steelFy(grade, t, 0), fu: grade.toUpperCase() === 'G350' ? 480 : 440 };
}
