// Section property engine.
//
// A section is a list of parts. Each part is a rectangle, a circle or a polygon
// and either adds area (sign +1) or removes it (sign -1, a void). Everything is
// computed in whatever length unit the coordinates use; the caller converts.
//
// Axes: x to the right, y up. Results are about the centroid unless stated.
// Fillets and rounded corners are not modelled.

export interface Pt {
  x: number;
  y: number;
}

export type Part =
  | { kind: 'rect'; sign: 1 | -1; x: number; y: number; w: number; h: number }
  | { kind: 'circle'; sign: 1 | -1; cx: number; cy: number; d: number }
  | { kind: 'poly'; sign: 1 | -1; pts: Pt[] };

export interface SectionResult {
  A: number;
  xc: number;
  yc: number;
  xmin: number;
  xmax: number;
  ymin: number;
  ymax: number;
  width: number;
  depth: number;

  Ix: number;
  Iy: number;
  Ixy: number;
  /** Polar moment of area, Ix + Iy. */
  Ip: number;
  I1: number;
  I2: number;
  /** Angle (deg, counter-clockwise from x) of the principal axis with I1. */
  thetaDeg: number;

  rx: number;
  ry: number;
  r1: number;
  r2: number;

  ZxTop: number;
  ZxBot: number;
  ZyLeft: number;
  ZyRight: number;

  Sx: number;
  Sy: number;
  /** y of the plastic neutral axis for bending about x, x of the one about y. */
  yPna: number;
  xPna: number;

  /** First moment of area about the x / y axis through the origin (A * yc, A * xc). */
  Qx0: number;
  Qy0: number;
  /** First moment of the half section above / right of the centroid (max shear flow). */
  QxHalf: number;
  QyHalf: number;
}

export interface SectionError {
  error: string;
}

// ---------------------------------------------------------------------------
// Per-part properties (positive area, about the part's own centroid)
// ---------------------------------------------------------------------------

interface PartProps {
  A: number;
  cx: number;
  cy: number;
  Ixx: number;
  Iyy: number;
  Ixy: number;
}

function polyProps(pts: Pt[]): PartProps | null {
  let sumA = 0;
  let sumCx = 0;
  let sumCy = 0;
  let sumIx = 0;
  let sumIy = 0;
  let sumIxy = 0;

  for (let i = 0; i < pts.length; i += 1) {
    const p = pts[i];
    const q = pts[(i + 1) % pts.length];
    const cross = p.x * q.y - q.x * p.y;

    sumA += cross;
    sumCx += (p.x + q.x) * cross;
    sumCy += (p.y + q.y) * cross;
    sumIx += (p.y * p.y + p.y * q.y + q.y * q.y) * cross;
    sumIy += (p.x * p.x + p.x * q.x + q.x * q.x) * cross;
    sumIxy += (p.x * q.y + 2 * p.x * p.y + 2 * q.x * q.y + q.x * p.y) * cross;
  }

  const signedA = sumA / 2;
  if (Math.abs(signedA) < 1e-12) return null;

  // A clockwise outline gives a negative signed area; flipping the sign of the
  // area moments cancels the sign of the cross terms.
  const orient = signedA < 0 ? -1 : 1;
  const A = Math.abs(signedA);
  const cx = sumCx / (6 * signedA);
  const cy = sumCy / (6 * signedA);

  const Ix0 = (orient * sumIx) / 12;
  const Iy0 = (orient * sumIy) / 12;
  const Ixy0 = (orient * sumIxy) / 24;

  return {
    A,
    cx,
    cy,
    Ixx: Ix0 - A * cy * cy,
    Iyy: Iy0 - A * cx * cx,
    Ixy: Ixy0 - A * cx * cy,
  };
}

function partProps(part: Part): PartProps | null {
  switch (part.kind) {
    case 'rect': {
      const { x, y, w, h } = part;
      if (!(w > 0) || !(h > 0)) return null;
      return {
        A: w * h,
        cx: x + w / 2,
        cy: y + h / 2,
        Ixx: (w * h * h * h) / 12,
        Iyy: (h * w * w * w) / 12,
        Ixy: 0,
      };
    }
    case 'circle': {
      if (!(part.d > 0)) return null;
      const I = (Math.PI * part.d ** 4) / 64;
      return {
        A: (Math.PI * part.d * part.d) / 4,
        cx: part.cx,
        cy: part.cy,
        Ixx: I,
        Iyy: I,
        Ixy: 0,
      };
    }
    case 'poly':
      return part.pts.length < 3 ? null : polyProps(part.pts);
  }
}

// ---------------------------------------------------------------------------
// Polygons for the plastic / half-section calculations
// ---------------------------------------------------------------------------

const CIRCLE_SEGMENTS = 720;

function circlePolygon(cx: number, cy: number, d: number): Pt[] {
  // Radius chosen so the polygon has exactly the area of the circle.
  const step = (2 * Math.PI) / CIRCLE_SEGMENTS;
  const r = (d / 2) * Math.sqrt((2 * Math.PI) / (CIRCLE_SEGMENTS * Math.sin(step)));
  const out: Pt[] = [];

  for (let i = 0; i < CIRCLE_SEGMENTS; i += 1) {
    out.push({ x: cx + r * Math.cos(i * step), y: cy + r * Math.sin(i * step) });
  }

  return out;
}

interface SignedPoly {
  sign: 1 | -1;
  pts: Pt[];
}

function toPolygons(parts: Part[]): SignedPoly[] {
  return parts.map((part) => {
    switch (part.kind) {
      case 'rect':
        return {
          sign: part.sign,
          pts: [
            { x: part.x, y: part.y },
            { x: part.x + part.w, y: part.y },
            { x: part.x + part.w, y: part.y + part.h },
            { x: part.x, y: part.y + part.h },
          ],
        };
      case 'circle':
        return { sign: part.sign, pts: circlePolygon(part.cx, part.cy, part.d) };
      case 'poly':
        return { sign: part.sign, pts: part.pts };
    }
  });
}

/** Keep the part of a polygon on one side of the horizontal line y = c. */
function clipY(pts: Pt[], c: number, above: boolean): Pt[] {
  const inside = (p: Pt) => (above ? p.y >= c : p.y <= c);
  const out: Pt[] = [];

  for (let i = 0; i < pts.length; i += 1) {
    const p = pts[i];
    const q = pts[(i + 1) % pts.length];
    const pin = inside(p);
    const qin = inside(q);

    if (pin) out.push(p);

    if (pin !== qin) {
      const t = (c - p.y) / (q.y - p.y);
      out.push({ x: p.x + t * (q.x - p.x), y: c });
    }
  }

  return out;
}

/** Area and centroid y of a (possibly clipped) polygon. */
function areaAndCy(pts: Pt[]): { a: number; cy: number } {
  if (pts.length < 3) return { a: 0, cy: 0 };
  const props = polyProps(pts);
  return props ? { a: props.A, cy: props.cy } : { a: 0, cy: 0 };
}

const swapXY = (polys: SignedPoly[]): SignedPoly[] =>
  polys.map((poly) => ({
    sign: poly.sign,
    pts: poly.pts.map((p) => ({ x: p.y, y: p.x })),
  }));

function areaAbove(polys: SignedPoly[], c: number): number {
  let total = 0;
  for (const poly of polys) {
    total += poly.sign * areaAndCy(clipY(poly.pts, c, true)).a;
  }
  return total;
}

/**
 * Plastic neutral axis (equal areas either side) of a horizontal bending axis,
 * the plastic modulus about it, and the first moment of the half section above
 * the centroid line `yc`.
 */
function horizontalAxisProps(
  polys: SignedPoly[],
  totalArea: number,
  ymin: number,
  ymax: number,
  yc: number,
) {
  let lo = ymin;
  let hi = ymax;

  for (let i = 0; i < 100; i += 1) {
    const mid = (lo + hi) / 2;
    if (areaAbove(polys, mid) > totalArea / 2) lo = mid;
    else hi = mid;
  }

  const yp = (lo + hi) / 2;

  let S = 0;
  let qHalf = 0;

  for (const poly of polys) {
    const up = areaAndCy(clipY(poly.pts, yp, true));
    const down = areaAndCy(clipY(poly.pts, yp, false));
    S += poly.sign * (up.a * (up.cy - yp) + down.a * (yp - down.cy));

    const half = areaAndCy(clipY(poly.pts, yc, true));
    qHalf += poly.sign * half.a * (half.cy - yc);
  }

  return { yp, S, qHalf };
}

// ---------------------------------------------------------------------------
// Whole section
// ---------------------------------------------------------------------------

function extent(parts: Part[]) {
  let xmin = Infinity;
  let xmax = -Infinity;
  let ymin = Infinity;
  let ymax = -Infinity;

  const add = (x: number, y: number) => {
    xmin = Math.min(xmin, x);
    xmax = Math.max(xmax, x);
    ymin = Math.min(ymin, y);
    ymax = Math.max(ymax, y);
  };

  for (const part of parts) {
    if (part.sign !== 1) continue;

    if (part.kind === 'rect') {
      add(part.x, part.y);
      add(part.x + part.w, part.y + part.h);
    } else if (part.kind === 'circle') {
      add(part.cx - part.d / 2, part.cy - part.d / 2);
      add(part.cx + part.d / 2, part.cy + part.d / 2);
    } else {
      for (const p of part.pts) add(p.x, p.y);
    }
  }

  return { xmin, xmax, ymin, ymax };
}

export function computeSection(parts: Part[]): SectionResult | SectionError {
  if (!parts.some((part) => part.sign === 1)) {
    return { error: 'The section needs at least one solid part.' };
  }

  const props: { part: Part; p: PartProps }[] = [];

  for (const part of parts) {
    const p = partProps(part);
    if (!p) return { error: 'A part has no area. Check its dimensions.' };
    props.push({ part, p });
  }

  let A = 0;
  let Sx0 = 0; // sum of s * A * cy
  let Sy0 = 0;

  for (const { part, p } of props) {
    A += part.sign * p.A;
    Sx0 += part.sign * p.A * p.cy;
    Sy0 += part.sign * p.A * p.cx;
  }

  if (!(A > 0)) return { error: 'The voids remove more area than the solid parts have.' };

  const xc = Sy0 / A;
  const yc = Sx0 / A;

  let Ix = 0;
  let Iy = 0;
  let Ixy = 0;

  for (const { part, p } of props) {
    const dx = p.cx - xc;
    const dy = p.cy - yc;
    Ix += part.sign * (p.Ixx + p.A * dy * dy);
    Iy += part.sign * (p.Iyy + p.A * dx * dx);
    Ixy += part.sign * (p.Ixy + p.A * dx * dy);
  }

  const { xmin, xmax, ymin, ymax } = extent(parts);

  // Principal axes: I(theta) = avg + R cos(2 theta - 2 alpha), largest at theta = alpha.
  const avg = (Ix + Iy) / 2;
  const half = (Ix - Iy) / 2;
  const R = Math.hypot(half, Ixy);
  const alpha = Math.atan2(-Ixy, half) / 2;
  const I1 = avg + R;
  const I2 = avg - R;

  const polys = toPolygons(parts);
  const hor = horizontalAxisProps(polys, A, ymin, ymax, yc);
  const ver = horizontalAxisProps(swapXY(polys), A, xmin, xmax, xc);

  return {
    A,
    xc,
    yc,
    xmin,
    xmax,
    ymin,
    ymax,
    width: xmax - xmin,
    depth: ymax - ymin,

    Ix,
    Iy,
    Ixy,
    Ip: Ix + Iy,
    I1,
    I2,
    thetaDeg: (alpha * 180) / Math.PI,

    rx: Math.sqrt(Ix / A),
    ry: Math.sqrt(Iy / A),
    r1: Math.sqrt(I1 / A),
    r2: Math.sqrt(Math.max(I2, 0) / A),

    ZxTop: Ix / (ymax - yc),
    ZxBot: Ix / (yc - ymin),
    ZyLeft: Iy / (xc - xmin),
    ZyRight: Iy / (xmax - xc),

    Sx: hor.S,
    Sy: ver.S,
    yPna: hor.yp,
    xPna: ver.yp,

    Qx0: A * yc,
    Qy0: A * xc,
    QxHalf: hor.qHalf,
    QyHalf: ver.qHalf,
  };
}

export function isSectionError(
  value: SectionResult | SectionError,
): value is SectionError {
  return 'error' in value;
}
