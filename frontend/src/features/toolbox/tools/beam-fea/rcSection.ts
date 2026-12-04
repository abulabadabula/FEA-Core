// Reinforced-concrete section analysis (NZS 3101:2006 basis), ported from the
// RCSection module of the Beam FEA workbook. Rectangular or circular section,
// bars at known depths. Depth y is measured from the TOP fibre; "sag" means
// sagging moment (compression at the top), otherwise hogging.

import { BeamError } from './errors.ts';
import { findConcrete } from './materials.ts';

export interface RCSec {
  shape: 'R' | 'C';
  b: number;
  h: number;
  fc: number;
  Ec: number;
  fr: number;
  a1: number;
  b1: number;
  Es: number;
  fy: number;
  fyt: number;
  phiF: number;
  phiV: number;
  area: number;
  Ig: number;
  Asum: number;
  barY: number[];
  barA: number[];
  n1: number;
  d1: number;
  y1: number;
  n2: number;
  d2: number;
  y2: number;
  nt: number;
  dt: number;
  yt: number;
  nc: number;
  dc: number;
  Rb: number;
  cov: number;
  tdia: number;
}

const NSTRIP = 200;

export function rcWidth(rc: RCSec, y: number): number {
  if (rc.shape === 'R') return rc.b;
  const v = y * (rc.h - y);
  return v > 0 ? 2 * Math.sqrt(v) : 0;
}

/** Integrals of b(y), b(y)(y-ref), b(y)(y-ref)^2 over y0..y1. */
export function rcStripSums(rc: RCSec, y0: number, y1: number, ref: number) {
  let s0 = 0;
  let s1 = 0;
  let s2 = 0;
  if (y1 <= y0) return { s0, s1, s2 };

  const dy = (y1 - y0) / NSTRIP;
  for (let i = 0; i < NSTRIP; i += 1) {
    const y = y0 + (i + 0.5) * dy;
    const w = rcWidth(rc, y) * dy;
    s0 += w;
    s1 += w * (y - ref);
    s2 += w * (y - ref) * (y - ref);
  }
  return { s0, s1, s2 };
}

export interface RCBuildInput {
  circular: boolean;
  grade: string;
  b: number;
  h: number;
  cover: number;
  tdia: number;
  fyl: number;
  fyt: number;
  n1: number;
  d1: number;
  n2: number;
  d2: number;
  nt: number;
  dt: number;
  nc: number;
  dc: number;
}

function placeBars(
  rc: RCSec, n: number, d: number, y: number, clearWidth: number, warn: string[],
) {
  for (let i = 0; i < n; i += 1) {
    if (rc.barY.length >= 160) throw new BeamError('Too many longitudinal bars.');
    rc.barY.push(y);
    rc.barA.push((Math.PI * d * d) / 4);
    rc.Asum += (Math.PI * d * d) / 4;
  }

  const gap = Math.max(25, d);
  const need = n * d + (n - 1) * gap;
  if (need > clearWidth + 1e-9) {
    warn.push(
      `${n}-D${d} does not fit the width (needs ${Math.round(need)} mm, clear width ${Math.round(clearWidth)} mm).`,
    );
  }
}

export function buildRC(input: RCBuildInput): { rc: RCSec; warn: string } {
  const cp = findConcrete(input.grade);
  if (!cp) throw new BeamError('Choose a concrete grade (f\'c) in the sub-material cell.');

  const { fyl, fyt, cover, tdia } = input;
  if (fyl <= 0 || fyl > 500) {
    throw new BeamError('Longitudinal steel fy must be 0 < fy <= 500 MPa (NZS 3101 cl 5.3.3).');
  }
  if (fyt <= 0 || fyt > 500) throw new BeamError('Transverse steel fyt must be 0 < fyt <= 500 MPa.');
  if (cover < 0 || tdia <= 0) throw new BeamError('Enter the cover and the transverse bar diameter.');

  const rc: RCSec = {
    shape: 'R', b: 0, h: 0, fc: cp.fc, Ec: cp.Ec, fr: cp.fr, a1: cp.a1, b1: cp.b1, Es: cp.Es,
    fy: fyl, fyt, phiF: cp.phiF, phiV: cp.phiV, area: 0, Ig: 0, Asum: 0, barY: [], barA: [],
    n1: 0, d1: 0, y1: 0, n2: 0, d2: 0, y2: 0, nt: 0, dt: 0, yt: 0, nc: 0, dc: 0, Rb: 0,
    cov: cover, tdia,
  };
  const warn: string[] = [];
  const edge = cover + tdia;
  const { b, h } = input;

  if (!input.circular) {
    if (b <= 0 || h <= 0) throw new BeamError('Rectangular concrete: enter b and h (mm).');
    rc.b = b;
    rc.h = h;
    const { n1, d1, n2, d2, nt, dt } = input;
    if (n1 <= 0 || d1 <= 0) throw new BeamError('Enter the bottom bars (layer 1): number and diameter.');
    if (n1 > 40 || n2 > 40 || nt > 40) throw new BeamError('No more than 40 bars per layer.');

    rc.n1 = n1;
    rc.d1 = d1;
    rc.y1 = h - cover - tdia - d1 / 2;
    placeBars(rc, n1, d1, rc.y1, b - 2 * edge, warn);

    if (n2 > 0 && d2 > 0) {
      const gap = Math.max(25, d1, d2);
      rc.n2 = n2;
      rc.d2 = d2;
      rc.y2 = rc.y1 - (d1 / 2 + gap + d2 / 2);
      placeBars(rc, n2, d2, rc.y2, b - 2 * edge, warn);
    }

    if (nt > 0 && dt > 0) {
      rc.nt = nt;
      rc.dt = dt;
      rc.yt = edge + dt / 2;
      placeBars(rc, nt, dt, rc.yt, b - 2 * edge, warn);
    }

    if (rc.y1 <= rc.h / 2) throw new BeamError('Bars do not fit the depth.');
    rc.area = b * h;
    rc.Ig = (b * h * h * h) / 12;
  } else {
    rc.shape = 'C';
    if (h <= 0) throw new BeamError('Circular concrete: enter the diameter D in the h / D cell (mm).');
    rc.b = h;
    rc.h = h;
    const { nc, dc } = input;
    if (nc < 3 || dc <= 0) throw new BeamError('Circular concrete: enter at least 3 bars and a bar diameter.');
    if (nc > 150) throw new BeamError('No more than 150 bars.');

    rc.nc = nc;
    rc.dc = dc;
    rc.Rb = h / 2 - cover - tdia - dc / 2;
    if (rc.Rb <= 0) throw new BeamError('Circular concrete: cover and bars do not fit the diameter.');

    for (let i = 0; i < nc; i += 1) {
      const th = (2 * Math.PI * i) / nc;
      rc.barY.push(h / 2 - rc.Rb * Math.cos(th));
      rc.barA.push((Math.PI * dc * dc) / 4);
      rc.Asum += (Math.PI * dc * dc) / 4;
    }

    const gp = 2 * rc.Rb * Math.sin(Math.PI / nc) - dc;
    if (gp < Math.max(25, dc) - 1e-9) {
      warn.push(`Bar clear spacing ${Math.round(gp)} mm is less than max(25 mm, bar dia).`);
    }
    rc.area = (Math.PI * h * h) / 4;
    rc.Ig = (Math.PI * h * h * h * h) / 64;
  }

  return { rc, warn: warn.join(' ') };
}

/** Distance of bar i from the compression face. */
export const barYo = (rc: RCSec, i: number, sag: boolean) =>
  sag ? rc.barY[i] : rc.h - rc.barY[i];

function crackedG(rc: RCSec, sag: boolean, n: number, kd: number): number {
  let t = -rcStripSums(rc, 0, kd, kd).s1;
  for (let i = 0; i < rc.barY.length; i += 1) {
    const y = barYo(rc, i, sag);
    t += y < kd ? (n - 1) * rc.barA[i] * (kd - y) : -n * rc.barA[i] * (y - kd);
  }
  return t;
}

export interface CrackedSection {
  kd: number;
  Icr: number;
  Ast: number;
  dcen: number;
  ymax: number;
}

/** Cracked transformed section for sagging (sag) or hogging. */
export function crackedSection(rc: RCSec, sag: boolean): CrackedSection {
  const n = rc.Es / rc.Ec;
  let lo = 1e-6;
  let hi = rc.h;
  let kd: number;

  if (crackedG(rc, sag, n, hi) <= 0) {
    kd = hi;
  } else {
    for (let it = 0; it < 60; it += 1) {
      const mid = 0.5 * (lo + hi);
      if (crackedG(rc, sag, n, mid) < 0) lo = mid;
      else hi = mid;
    }
    kd = 0.5 * (lo + hi);
  }

  let Icr = rcStripSums(rc, 0, kd, kd).s2;
  let Ast = 0;
  let sy = 0;
  let ymax = 0;

  for (let i = 0; i < rc.barY.length; i += 1) {
    const y = barYo(rc, i, sag);
    if (y < kd) {
      Icr += (n - 1) * rc.barA[i] * (kd - y) * (kd - y);
    } else {
      Icr += n * rc.barA[i] * (y - kd) * (y - kd);
      Ast += rc.barA[i];
      sy += rc.barA[i] * y;
      if (y > ymax) ymax = y;
    }
  }

  return { kd, Icr: Math.max(Icr, 0.03 * rc.Ig), Ast, dcen: Ast > 0 ? sy / Ast : 0, ymax };
}

function mnForces(rc: RCSec, sag: boolean, c: number) {
  const ECU = 0.003;
  const a = Math.min(rc.b1 * c, rc.h);
  const { s0, s1 } = rcStripSums(rc, 0, a, 0);
  const cc = rc.a1 * rc.fc * s0;
  const ybar = s0 > 0 ? s1 / s0 : 0;

  let N = cc;
  let M = cc * (rc.h / 2 - ybar);

  for (let i = 0; i < rc.barY.length; i += 1) {
    const y = barYo(rc, i, sag);
    const eps = (ECU * (c - y)) / c;
    const f = Math.max(-rc.fy, Math.min(rc.fy, rc.Es * eps));
    const F = y < a ? rc.barA[i] * (f - rc.a1 * rc.fc) : rc.barA[i] * f;
    N += F;
    M += F * (rc.h / 2 - y);
  }
  return { N, M };
}

/** Nominal moment (kNm), neutral axis depth c (mm), strain in the extreme tension bar. */
export function nominalMoment(rc: RCSec, sag: boolean) {
  let lo = 0.001;
  let hi = 3 * rc.h;

  for (let it = 0; it < 70; it += 1) {
    const mid = 0.5 * (lo + hi);
    if (mnForces(rc, sag, mid).N < 0) lo = mid;
    else hi = mid;
  }

  const c = 0.5 * (lo + hi);
  const { M } = mnForces(rc, sag, c);
  let ymax = 0;
  for (let i = 0; i < rc.barY.length; i += 1) ymax = Math.max(ymax, barYo(rc, i, sag));

  return { Mn: M * 1e-6, c, epst: (0.003 * (ymax - c)) / c };
}

/** Effective second moment of area (Branson form), <= Ig. */
export function effectiveI(rc: RCSec, Ma: number, Icr: number, Mcr: number): number {
  const m = Math.abs(Ma);
  if (m <= Mcr || m <= 1e-12) return rc.Ig;
  const r = Mcr / m;
  return Math.min(rc.Ig, Icr + (rc.Ig - Icr) * r * r * r);
}
