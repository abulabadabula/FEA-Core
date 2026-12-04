// Member type library and spectral-shape table, copied from the Input and Calc sheets of
// Seismic_Load_Distribution_AS-NZS1170_4_v5.xlsm. k and n are indicative relative stiffnesses
// (K = k x L^n, kN/mm); kt, mu and Sp are indicative - verify against the Standard.

export const FAMILIES = ['Wall', 'Frame', 'Brace', 'Column'] as const;
export type Family = (typeof FAMILIES)[number];

export interface MemberType {
  name: string;
  family: Family;
  k: number;
  n: number;
  kt: number;
  mu: number;
  sp: number;
}

/** [name, family, k, n, kt, mu, Sp] - 16 preset rows; the sheet leaves 6 more rows free. */
const PRESETS: [string, Family, number, number, number, number, number][] = [
  ['RC wall - ductile', 'Wall', 50, 2, 0.05, 3, 0.67],
  ['RC wall - limited ductile', 'Wall', 50, 2, 0.05, 2, 0.77],
  ['RC wall - nominal ductility', 'Wall', 50, 2, 0.05, 1.5, 0.77],
  ['Precast concrete wall (PCP)', 'Wall', 40, 2, 0.05, 2, 0.77],
  ['Reinforced masonry wall', 'Wall', 30, 2, 0.05, 2, 0.77],
  ['Timber plywood shear wall', 'Wall', 1.5, 1, 0.05, 2, 0.77],
  ['RC moment frame - ductile', 'Frame', 15, 1, 0.075, 4, 0.67],
  ['RC moment frame - limited ductile', 'Frame', 15, 1, 0.075, 3, 0.67],
  ['Steel MRF - ductile', 'Frame', 10, 1, 0.11, 4, 0.67],
  ['Steel MRF - limited ductile', 'Frame', 10, 1, 0.11, 3, 0.67],
  ['Timber/LVL portal frame', 'Frame', 1, 1, 0.05, 2, 0.77],
  ['Steel CBF (concentrically braced)', 'Brace', 25, 1, 0.05, 3, 0.67],
  ['Steel EBF (eccentrically braced)', 'Brace', 25, 1, 0.075, 4, 0.67],
  ['RC column (cantilever)', 'Column', 5, 1, 0.05, 1.5, 0.77],
  ['Steel column (cantilever)', 'Column', 3, 1, 0.05, 2, 0.77],
  ['Timber post (cantilever)', 'Column', 0.3, 1, 0.05, 2, 0.77],
];

export const LIBRARY_ROWS = 22;

export interface LibraryRow {
  name: string;
  family: string;
  k: string;
  n: string;
  kt: string;
  mu: string;
  sp: string;
}

export const defaultLibrary = (): LibraryRow[] => [
  ...PRESETS.map(([name, family, k, n, kt, mu, sp]): LibraryRow => ({
    name, family, k: String(k), n: String(n), kt: String(kt), mu: String(mu), sp: String(sp),
  })),
  ...Array.from({ length: LIBRARY_ROWS - PRESETS.length }, (): LibraryRow => (
    { name: '', family: 'Wall', k: '', n: '', kt: '', mu: '', sp: '' }
  )),
];

/**
 * Spectral shape factor Ch(T) coefficients by site sub-soil class (Calc sheet C):
 * T <= 0.1: a0 + a1 T;  0.1 < T <= 1.5: min(cap, b / T);  T > 1.5: c / T^2.
 * "As published in software documentation - not checked against the Standard."
 */
export const SITE_CLASSES = ['Ae', 'Be', 'Ce', 'De', 'Ee'] as const;
export const SPECTRUM: Record<string, { a0: number; a1: number; b: number; cap: number; c: number }> = {
  Ae: { a0: 0.8, a1: 15.5, b: 0.704, cap: 2.35, c: 1.056 },
  Be: { a0: 1, a1: 19.4, b: 0.88, cap: 2.94, c: 1.32 },
  Ce: { a0: 1.3, a1: 23.8, b: 1.25, cap: 3.68, c: 1.874 },
  De: { a0: 1.1, a1: 25.8, b: 1.98, cap: 3.68, c: 2.97 },
  Ee: { a0: 1.1, a1: 25.8, b: 3.08, cap: 3.68, c: 4.62 },
};

/** Plot colours by family, shared by the plan drawing and its legend. */
export const FAMILY_COLOR: Record<Family, string> = {
  Wall: '#1e3a5f',
  Frame: '#c02814',
  Brace: '#008032',
  Column: '#f06e00',
};
