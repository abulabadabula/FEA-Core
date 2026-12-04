// Material library, ported from the MaterialLib module of the Beam FEA workbook:
// timber (NZS 3603), concrete (NZS 3101:2006) and structural steel grades.
// Units: MPa, kg/m3. Verify every value against the standard or manufacturer
// data before design use.

export interface TimberProps {
  name: string;
  /** 0 sawn, 1 LVL, 2 glulam */
  kind: 0 | 1 | 2;
  fbE: number;
  fbF: number;
  fsE: number;
  fsF: number;
  E: number;
  rho: number;
  phi: number;
  desc: string;
}

// name, kind, fb edge, fb flat, fs edge, fs flat, E, density, phi, description
const T = (
  name: string, kind: 0 | 1 | 2, fbE: number, fbF: number, fsE: number, fsF: number,
  E: number, rho: number, phi: number, desc: string,
): TimberProps => ({ name, kind, fbE, fbF, fsE, fsF, E, rho, phi, desc });

export const TIMBER: TimberProps[] = [
  T('SG6', 0, 10, 10, 3.8, 3.8, 6000, 400, 0.8, 'Sawn radiata pine SG6 (NZS 3603 / 3604)'),
  T('SG8', 0, 14, 14, 3.8, 3.8, 8000, 450, 0.8, 'Sawn radiata pine SG8 (NZS 3603 / 3604)'),
  T('SG10', 0, 20, 20, 3.8, 3.8, 10000, 500, 0.8, 'Sawn radiata pine SG10 (NZS 3603)'),
  T('SG12', 0, 28, 28, 3.8, 3.8, 12000, 540, 0.8, 'Sawn radiata pine SG12 (NZS 3603)'),
  T('GL8', 2, 19, 19, 3.7, 3.7, 8000, 500, 0.8, 'Glulam GL8 radiata pine, dry (NZS 3603)'),
  T('GL10', 2, 22, 22, 3.7, 3.7, 10000, 500, 0.8, 'Glulam GL10 radiata pine, dry (NZS 3603)'),
  T('GL12', 2, 25, 25, 3.7, 3.7, 11500, 500, 0.8, 'Glulam GL12 radiata pine, dry (NZS 3603)'),
  T('hySPAN', 1, 50, 42, 4.6, 3.5, 13200, 600, 0.9, 'Futurebuild hySPAN LVL'),
  T('hyONE', 1, 65, 52, 4.6, 3.2, 16000, 600, 0.9, 'Futurebuild hyONE LVL'),
  T('hy90', 1, 34, 30, 4.6, 2.6, 9500, 600, 0.9, 'Futurebuild hy90 LVL'),
  T('hyCHORD', 1, 40, 40, 4.4, 2.5, 11000, 600, 0.9, 'Futurebuild hyCHORD LVL'),
];

export const findTimber = (name: string) =>
  TIMBER.find((t) => t.name.toLowerCase() === name.trim().toLowerCase());

export interface ConcreteProps {
  fc: number;
  rho: number;
  Ec: number;
  lambda: number;
  fr: number;
  ft: number;
  a1: number;
  b1: number;
  phiF: number;
  phiV: number;
  Es: number;
}

export const CONCRETE_GRADES = [20, 25, 30, 35, 40, 45, 50, 55, 60, 70, 80, 100];
export const concreteName = (fc: number) => `${fc} MPa`;

/** NZS 3101:2006 properties for a grade named like "30 MPa" (or a bare number). */
export function findConcrete(name: string): ConcreteProps | undefined {
  const fc = parseFloat(name.trim());
  if (!Number.isFinite(fc) || fc < 20 || fc > 100) return undefined;

  const rho = 2300;
  const lambda = Math.min(1, 0.4 + (0.6 * rho) / 2200);
  const a1 = fc <= 55 ? 0.85 : Math.max(0.75, 0.85 - 0.004 * (fc - 55));
  const b1 = fc <= 30 ? 0.85 : Math.max(0.65, 0.85 - 0.008 * (fc - 30));

  return {
    fc,
    rho,
    Ec: 4700 * Math.sqrt(fc) * (rho / 2300) ** 1.5, // cl 5.2.3(b)
    lambda,
    fr: 0.6 * lambda * Math.sqrt(fc), // modulus of rupture
    ft: 0.38 * lambda * Math.sqrt(fc), // lower-bound tensile strength
    a1,
    b1,
    phiF: 0.85,
    phiV: 0.75,
    Es: 200000,
  };
}

export const STEEL_GRADES = ['G300', 'G350', 'C250L0', 'C350L0', 'C450L0'];

/** Yield stress by grade and element thickness (mm); userFy > 0 overrides. */
export function steelFy(grade: string, t: number, userFy: number): number {
  if (userFy > 0) return userFy;

  switch (grade.trim().toUpperCase()) {
    case 'G300':
      return t <= 11 ? 320 : t <= 17 ? 300 : 280;
    case 'G350':
      return t <= 11 ? 360 : 340;
    case 'C250L0':
      return 250;
    case 'C350L0':
      return 350;
    case 'C450L0':
      return 450;
    default:
      return 300;
  }
}

const LVL_SIZES: Record<string, Record<number, number[]>> = {
  hyspan: {
    45: [150, 170, 200, 240, 300, 360, 400],
    63: [150, 200, 240, 300, 360, 400, 450, 600],
  },
  hy90: { 90: [150, 200, 240, 300, 360, 400] },
  hyone: { 90: [240, 300, 360, 400] },
  hychord: { 45: [90, 140, 190] },
};

/** Standard Futurebuild LVL sizes (thickness x depth, mm). */
export function isStdLvlSize(grade: string, t: number, d: number): boolean {
  if (!Number.isInteger(t) || !Number.isInteger(d)) return false;
  return LVL_SIZES[grade.toLowerCase()]?.[t]?.includes(d) ?? false;
}
