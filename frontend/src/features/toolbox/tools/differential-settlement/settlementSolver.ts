// Differential settlement of a polygonal foundation on layered ground.
//
// Method (own formulation, not a transcription of the workbook):
//
//  * Ground: layers of thickness H (m) and constrained modulus M (MPa). Each layer is
//    cut into sub-layers that grow thicker with depth. Settlement is the 1D sum
//        s = sum( dSigma_z * h / M )          [kPa * m / MPa = mm]
//    over the sub-layers below the founding level of each load, with dSigma_z from
//    the elastic half-space (Boussinesq).
//  * Loads are uniform pressures on rectangles (raft cells, edge-beam segments, strip
//    segments, pads). The stress under any point of a rectangle uses the exact
//    Newmark / Love corner solution, so there is no point-load approximation near the
//    load. Far from a load (> 3.5 sizes) the cheap point-load formula is used.
//  * Raft: the polygon is cut into a regular grid of cells; each cell takes the exact
//    polygon area fraction (Sutherland-Hodgman clipping) times the raft pressure.
//    Because the cells are regular, the raft settlement of every grid node is a
//    convolution of the pressure grid with one precomputed influence kernel.
//  * Everything else (edge beams, strips, pads) is summed directly at each point.
//  * Bridge piles do not load the ground; their own settlement comes from the pile
//    response (ground stiffness or reference Q-s) plus elastic shaft shortening.
//  * Differential measures: tilt (least-squares plane), local angular distortion
//    between neighbours, and angular distortion over a user gauge length for every
//    pair of points whose straight connection stays inside the polygon.

export interface SoilLayer { H: number; M: number }
export interface Vertex { x: number; y: number; b: number; d: number; wAdd: number; gamma: number }
export interface Strip { id: string; x1: number; y1: number; x2: number; y2: number; b: number; w: number; df: number }
export interface Pad { id: string; x: number; y: number; P: number; bx: number; by: number; df: number }
export type PileMethod = 'Stiffness' | 'Reference Q-s';
export interface Pile {
  id: string; x: number; y: number; Q: number; L: number; D: number; E: number;
  method: PileMethod; k: number; qref: number; sref: number;
}

export interface SettlementInput {
  layers: SoilLayer[];
  verts: Vertex[];
  strips: Strip[];
  pads: Pad[];
  piles: Pile[];
  totalLoad: number;
  autoMode: boolean;
  manualPressure: number;
  raftDepth: number;
  edgeInside: boolean;
  mesh: number;
  segMax: number;
  cutoff: number; // compressible depth limit below ground, <= 0 = whole profile
  gauge: number;
  shaftFactor: number;
  includePiles: boolean;
  maxPoints: number;
}

export type PointKind = 'mesh' | 'vertex' | 'edge' | 'strip' | 'pad' | 'pile';

export interface ResultPoint { id: string; kind: PointKind; x: number; y: number; s: number }

export interface Pair {
  a: ResultPoint; b: ResultPoint; dist: number; ds: number; beta: number;
}

export interface Grid {
  x0: number; y0: number; hx: number; hy: number; nx: number; ny: number;
  s: Float64Array; inside: Uint8Array;
}

export interface ElementStat {
  id: string; length: number; sMin: number; sMax: number; sAvg: number; ds: number;
  /** largest settlement change between adjacent samples divided by their spacing */
  beta: number; note: string;
}

export interface PileStat {
  id: string; x: number; y: number; Q: number; sGround: number; sShaft: number; s: number;
  sSoil: number; mismatch: number; note: string;
}

export interface Tilt {
  a: number; gx: number; gy: number; // plane s = a + gx*(x-xc) + gy*(y-yc), gx, gy in mm/m
  xc: number; yc: number;
  grad: number; ratio: number; dirDeg: number; maxDev: number; residualRange: number;
}

export interface SettlementResult {
  area: number; perimeter: number; clockwise: boolean;
  reactions: { edge: number; strip: number; pad: number; pile: number; raft: number };
  raftPressure: number; balance: number; autoMode: boolean;
  grid: Grid;
  meshUsed: number;
  points: ResultPoint[];
  sMax: ResultPoint; sMin: ResultPoint; range: number; sMean: number;
  local: Pair | null;
  gauge: Pair | null; gaugeLength: number;
  worst: Pair[];
  envelope: { d: number; beta: number }[];
  tilt: Tilt;
  edges: ElementStat[]; strips: ElementStat[]; pads: ElementStat[]; piles: PileStat[];
  warnings: string[];
  counts: { mesh: number; loads: number; pairs: number };
  loadsDraw: { strips: Strip[]; pads: Pad[] };
}

export interface SolveError { error: string }
export const isSolveError = (r: SettlementResult | SolveError): r is SolveError => 'error' in r;

// ---------------------------------------------------------------------------
// Elastic stress under a uniform rectangle
// ---------------------------------------------------------------------------

/** Corner function for a, b >= 0: vertical stress / q below the corner of a quarter plane rectangle. */
function cornerI(a: number, b: number, z: number): number {
  if (a === 0 || b === 0) return 0;
  const m = a / z;
  const n = b / z;
  const m2 = m * m;
  const n2 = n * n;
  const t = m2 + n2 + 1;
  const A = 2 * m * n * Math.sqrt(t);
  return ((A / (t + m2 * n2)) * ((t + 1) / t) + Math.atan2(A, t - m2 * n2)) / (4 * Math.PI);
}

function corner(a: number, b: number, z: number): number {
  const s = (a < 0 ? -1 : 1) * (b < 0 ? -1 : 1);
  return s * cornerI(Math.abs(a), Math.abs(b), z);
}

/** dSigma_z / q at depth z below a point at (u, v) from the centre of a rectangle of half sizes hl, hb. */
export function rectStress(u: number, v: number, hl: number, hb: number, z: number): number {
  return (
    corner(hl - u, hb - v, z) - corner(-hl - u, hb - v, z)
    - corner(hl - u, -hb - v, z) + corner(-hl - u, -hb - v, z)
  );
}

// ---------------------------------------------------------------------------
// Ground model
// ---------------------------------------------------------------------------

interface DepthTable { z: Float64Array; c: Float64Array; n: number }

interface Sub { zt: number; zb: number; M: number }

function buildSublayers(layers: SoilLayer[], cutoff: number): Sub[] {
  const subs: Sub[] = [];
  let top = 0;
  const limit = cutoff > 0 ? cutoff : Infinity;
  for (const layer of layers) {
    const bottom = Math.min(top + layer.H, limit);
    if (bottom > top) {
      const t = Math.max(0.2, 0.12 * (top + bottom) / 2);
      const n = Math.max(1, Math.ceil((bottom - top) / t));
      const h = (bottom - top) / n;
      for (let i = 0; i < n; i += 1) subs.push({ zt: top + i * h, zb: top + (i + 1) * h, M: layer.M });
    }
    top += layer.H;
    if (top >= limit) break;
  }
  return subs;
}

/** Sub-layer mid depths below a load founded at depth df, with weights h/M (mm per kPa). */
function depthTable(subs: Sub[], df: number): DepthTable {
  const z = new Float64Array(subs.length);
  const c = new Float64Array(subs.length);
  let n = 0;
  for (const s of subs) {
    const t = Math.max(s.zt, df);
    if (s.zb - t <= 1e-9) continue;
    z[n] = (t + s.zb) / 2 - df;
    c[n] = (s.zb - t) / s.M;
    n += 1;
  }
  return { z, c, n };
}

interface RectLoad { cx: number; cy: number; hl: number; hb: number; cs: number; sn: number; q: number; tab: DepthTable }

function settleRect(px: number, py: number, ld: RectLoad): number {
  const dx = px - ld.cx;
  const dy = py - ld.cy;
  const { tab } = ld;
  const r2 = dx * dx + dy * dy;
  const size = 2 * Math.max(ld.hl, ld.hb);
  let sum = 0;
  if (r2 > 12.25 * size * size) {
    const Q = ld.q * 4 * ld.hl * ld.hb;
    for (let k = 0; k < tab.n; k += 1) {
      const z = tab.z[k];
      const R2 = r2 + z * z;
      sum += tab.c[k] * ((3 * Q * z * z * z) / (2 * Math.PI * R2 * R2 * Math.sqrt(R2)));
    }
    return sum;
  }
  const u = dx * ld.cs + dy * ld.sn;
  const v = -dx * ld.sn + dy * ld.cs;
  for (let k = 0; k < tab.n; k += 1) {
    sum += tab.c[k] * ld.q * rectStress(u, v, ld.hl, ld.hb, tab.z[k]);
  }
  return sum;
}

// ---------------------------------------------------------------------------
// Polygon helpers
// ---------------------------------------------------------------------------

type P2 = [number, number];

function signedArea(poly: P2[]): number {
  let a = 0;
  for (let i = 0; i < poly.length; i += 1) {
    const [x1, y1] = poly[i];
    const [x2, y2] = poly[(i + 1) % poly.length];
    a += x1 * y2 - x2 * y1;
  }
  return a / 2;
}

function distToSeg(px: number, py: number, ax: number, ay: number, bx: number, by: number): number {
  const dx = bx - ax;
  const dy = by - ay;
  const l2 = dx * dx + dy * dy;
  const t = l2 === 0 ? 0 : Math.max(0, Math.min(1, ((px - ax) * dx + (py - ay) * dy) / l2));
  return Math.hypot(px - (ax + t * dx), py - (ay + t * dy));
}

/** Inside or on the boundary. */
export function pointInPolygon(poly: P2[], x: number, y: number, tol = 1e-7): boolean {
  let inside = false;
  const n = poly.length;
  for (let i = 0, j = n - 1; i < n; j = i, i += 1) {
    const [xi, yi] = poly[i];
    const [xj, yj] = poly[j];
    if (distToSeg(x, y, xi, yi, xj, yj) <= tol) return true;
    if ((yi > y) !== (yj > y) && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}

function segmentsCross(a: P2, b: P2, c: P2, d: P2): boolean {
  const o = (p: P2, q: P2, r: P2) => (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]);
  const d1 = o(a, b, c);
  const d2 = o(a, b, d);
  const d3 = o(c, d, a);
  const d4 = o(c, d, b);
  return d1 * d2 < -1e-12 && d3 * d4 < -1e-12;
}

function clipArea(poly: P2[], x1: number, y1: number, x2: number, y2: number): number {
  let pts: P2[] = poly;
  const clip = (inside: (p: P2) => boolean, cut: (a: P2, b: P2) => P2) => {
    const out: P2[] = [];
    for (let i = 0; i < pts.length; i += 1) {
      const cur = pts[i];
      const prev = pts[(i + pts.length - 1) % pts.length];
      const ci = inside(cur);
      const pi = inside(prev);
      if (ci) {
        if (!pi) out.push(cut(prev, cur));
        out.push(cur);
      } else if (pi) {
        out.push(cut(prev, cur));
      }
    }
    pts = out;
  };
  const atX = (x: number) => (a: P2, b: P2): P2 => [x, a[1] + ((b[1] - a[1]) * (x - a[0])) / (b[0] - a[0])];
  const atY = (y: number) => (a: P2, b: P2): P2 => [a[0] + ((b[0] - a[0]) * (y - a[1])) / (b[1] - a[1]), y];
  clip((p) => p[0] >= x1, atX(x1));
  if (pts.length) clip((p) => p[0] <= x2, atX(x2));
  if (pts.length) clip((p) => p[1] >= y1, atY(y1));
  if (pts.length) clip((p) => p[1] <= y2, atY(y2));
  return pts.length < 3 ? 0 : Math.abs(signedArea(pts));
}

// ---------------------------------------------------------------------------
// Solver
// ---------------------------------------------------------------------------

const MIN_WIDTH = 0.05;

export function solveSettlement(input: SettlementInput): SettlementResult | SolveError {
  const warnings: string[] = [];
  const { verts, layers } = input;

  // ---- checks ----
  if (verts.length < 3) return { error: 'The foundation outline needs at least 3 vertices.' };
  if (layers.length < 1 || layers.some((l) => !(l.H > 0) || !(l.M > 0))) {
    return { error: 'Every soil layer needs a thickness H > 0 and a constrained modulus M > 0.' };
  }
  if (!(input.mesh > 0)) return { error: 'The mesh spacing must be greater than zero.' };
  const poly: P2[] = verts.map((v) => [v.x, v.y]);
  const n = poly.length;
  for (let i = 0; i < n; i += 1) {
    for (let j = i + 1; j < n; j += 1) {
      if (j === i + 1 || (i === 0 && j === n - 1)) continue;
      if (segmentsCross(poly[i], poly[(i + 1) % n], poly[j], poly[(j + 1) % n])) {
        return { error: `Outline edges ${i + 1} and ${j + 1} cross each other - check the vertex order.` };
      }
    }
  }
  const sArea = signedArea(poly);
  const area = Math.abs(sArea);
  if (area < 1e-6) return { error: 'The foundation outline has no area.' };
  const ccw = sArea > 0;

  // ---- edge beams, strips, pads as rectangular loads ----
  const subs = buildSublayers(layers, input.cutoff);
  if (!subs.length) return { error: 'No compressible soil: check the layer thicknesses and the depth limit.' };
  const tables = new Map<number, DepthTable>();
  const tableFor = (df: number) => {
    const key = Math.max(0, df);
    let t = tables.get(key);
    if (!t) { t = depthTable(subs, key); tables.set(key, t); }
    return t;
  };

  const rects: RectLoad[] = [];
  const segMax = input.segMax > 0.05 ? input.segMax : 1;
  let perimeter = 0;
  let edgeReaction = 0;
  const edgeSamples: { id: string; edge: number; pts: P2[] }[] = [];

  for (let i = 0; i < n; i += 1) {
    const a = poly[i];
    const b = poly[(i + 1) % n];
    const len = Math.hypot(b[0] - a[0], b[1] - a[1]);
    perimeter += len;
    const v = verts[i];
    const w = v.b * v.d * v.gamma + v.wAdd;
    edgeReaction += w * len;
    const ux = (b[0] - a[0]) / len;
    const uy = (b[1] - a[1]) / len;
    const width = Math.max(v.b, MIN_WIDTH);
    // inward normal: left of the edge for a counter-clockwise outline
    const nxv = ccw ? -uy : uy;
    const nyv = ccw ? ux : -ux;
    const off = input.edgeInside ? width / 2 : 0;
    const segs = Math.max(1, Math.ceil(len / segMax));
    const tab = tableFor(input.raftDepth);
    if (w !== 0) {
      for (let k = 0; k < segs; k += 1) {
        const t = (k + 0.5) / segs;
        rects.push({
          cx: a[0] + ux * len * t + nxv * off, cy: a[1] + uy * len * t + nyv * off,
          hl: len / segs / 2, hb: width / 2, cs: ux, sn: uy, q: w / width, tab,
        });
      }
    }
    const samples: P2[] = [];
    const ns = Math.max(1, Math.ceil(len / Math.min(segMax, 1)));
    for (let k = 0; k <= ns; k += 1) {
      const t = k / ns;
      samples.push([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]);
    }
    edgeSamples.push({ id: `E${String(i + 1).padStart(2, '0')}`, edge: i, pts: samples });
  }

  let stripReaction = 0;
  const stripSamples: { s: Strip; pts: P2[]; length: number }[] = [];
  for (const s of input.strips) {
    const len = Math.hypot(s.x2 - s.x1, s.y2 - s.y1);
    if (len < 1e-9) { warnings.push(`${s.id}: start and end coincide - ignored.`); continue; }
    stripReaction += s.w * len;
    const width = Math.max(s.b, MIN_WIDTH);
    const ux = (s.x2 - s.x1) / len;
    const uy = (s.y2 - s.y1) / len;
    const segs = Math.max(1, Math.ceil(len / segMax));
    const tab = tableFor(s.df);
    const pts: P2[] = [];
    for (let k = 0; k <= segs; k += 1) pts.push([s.x1 + ux * len * (k / segs), s.y1 + uy * len * (k / segs)]);
    if (s.w !== 0) {
      for (let k = 0; k < segs; k += 1) {
        const t = (k + 0.5) / segs;
        rects.push({ cx: s.x1 + ux * len * t, cy: s.y1 + uy * len * t, hl: len / segs / 2, hb: width / 2, cs: ux, sn: uy, q: s.w / width, tab });
      }
    }
    stripSamples.push({ s, pts, length: len });
  }

  let padReaction = 0;
  for (const p of input.pads) {
    const bx = Math.max(p.bx, MIN_WIDTH);
    const by = Math.max(p.by, MIN_WIDTH);
    padReaction += p.P;
    if (p.P !== 0) rects.push({ cx: p.x, cy: p.y, hl: bx / 2, hb: by / 2, cs: 1, sn: 0, q: p.P / (bx * by), tab: tableFor(p.df) });
  }
  const pileReaction = input.piles.reduce((acc, p) => acc + p.Q, 0);

  const others = edgeReaction + stripReaction + padReaction + pileReaction;
  const raftLoad = input.autoMode ? input.totalLoad - others : input.manualPressure * area;
  const raftPressure = raftLoad / area;
  const balance = input.autoMode ? 0 : raftLoad + others - input.totalLoad;
  if (input.autoMode && raftPressure < 0) {
    warnings.push('Load balance: the beam, strip, pad and pile reactions exceed the total load, so the raft pressure is negative.');
  }
  if (!input.autoMode && Math.abs(balance) > 0.01 * Math.max(1, Math.abs(input.totalLoad))) {
    warnings.push(`Load balance: manual raft pressure leaves a difference of ${balance.toFixed(1)} kN against the stated total load.`);
  }

  // ---- grid ----
  let xmin = Infinity; let xmax = -Infinity; let ymin = Infinity; let ymax = -Infinity;
  for (const [x, y] of poly) {
    xmin = Math.min(xmin, x); xmax = Math.max(xmax, x);
    ymin = Math.min(ymin, y); ymax = Math.max(ymax, y);
  }
  const W = xmax - xmin;
  const H = ymax - ymin;
  let mesh = input.mesh;
  const cap = Math.max(100, input.maxPoints);
  while (Math.ceil(W / mesh) * Math.ceil(H / mesh) > cap) mesh *= 1.1;
  if (mesh > input.mesh + 1e-9) {
    warnings.push(`Mesh spacing increased from ${input.mesh} m to ${mesh.toFixed(2)} m to stay within ${cap} grid points.`);
  }
  const nx = Math.max(2, Math.ceil(W / mesh - 1e-9));
  const ny = Math.max(2, Math.ceil(H / mesh - 1e-9));
  const hx = W / nx;
  const hy = H / ny;
  const gx = (i: number) => xmin + (i + 0.5) * hx;
  const gy = (j: number) => ymin + (j + 0.5) * hy;

  const inside = new Uint8Array(nx * ny);
  const loadCells: { i: number; j: number; p: number }[] = [];
  let coveredArea = 0;
  for (let j = 0; j < ny; j += 1) {
    for (let i = 0; i < nx; i += 1) {
      inside[j * nx + i] = pointInPolygon(poly, gx(i), gy(j)) ? 1 : 0;
      const a = clipArea(poly, xmin + i * hx, ymin + j * hy, xmin + (i + 1) * hx, ymin + (j + 1) * hy);
      if (a > 0) {
        coveredArea += a;
        loadCells.push({ i, j, p: (raftPressure * a) / (hx * hy) });
      }
    }
  }
  if (Math.abs(coveredArea - area) > 1e-6 * area) warnings.push('Grid area differs from the polygon area - check the outline.');

  // raft influence kernel: mm of settlement per kPa on one cell at offset (di, dj)
  const raftTab = tableFor(input.raftDepth);
  const kw = 2 * nx - 1;
  const kh = 2 * ny - 1;
  const kernel = new Float64Array(kw * kh);
  for (let dj = 0; dj < ny; dj += 1) {
    for (let di = 0; di < nx; di += 1) {
      const ld: RectLoad = { cx: 0, cy: 0, hl: hx / 2, hb: hy / 2, cs: 1, sn: 0, q: 1, tab: raftTab };
      const v = settleRect(di * hx, dj * hy, ld);
      kernel[(ny - 1 + dj) * kw + (nx - 1 + di)] = v;
      kernel[(ny - 1 - dj) * kw + (nx - 1 + di)] = v;
      kernel[(ny - 1 + dj) * kw + (nx - 1 - di)] = v;
      kernel[(ny - 1 - dj) * kw + (nx - 1 - di)] = v;
    }
  }

  const gs = new Float64Array(nx * ny);
  if (raftPressure !== 0) {
    for (let j = 0; j < ny; j += 1) {
      for (let i = 0; i < nx; i += 1) {
        let sum = 0;
        for (const c of loadCells) sum += c.p * kernel[(ny - 1 + j - c.j) * kw + (nx - 1 + i - c.i)];
        gs[j * nx + i] = sum;
      }
    }
  }
  for (let j = 0; j < ny; j += 1) {
    for (let i = 0; i < nx; i += 1) {
      let sum = 0;
      const px = gx(i);
      const py = gy(j);
      for (const r of rects) sum += settleRect(px, py, r);
      gs[j * nx + i] += sum;
    }
  }

  // direct evaluation at any point (vertices, element samples, pads, piles)
  const cellRects: RectLoad[] = raftPressure === 0 ? [] : loadCells.map((c) => ({
    cx: gx(c.i), cy: gy(c.j), hl: hx / 2, hb: hy / 2, cs: 1, sn: 0, q: c.p, tab: raftTab,
  }));
  const settleAt = (x: number, y: number) => {
    let sum = 0;
    for (const r of cellRects) sum += settleRect(x, y, r);
    for (const r of rects) sum += settleRect(x, y, r);
    return sum;
  };

  // ---- result points ----
  const points: ResultPoint[] = [];
  const meshPts: ResultPoint[] = [];
  let meshCount = 0;
  for (let j = 0; j < ny; j += 1) {
    for (let i = 0; i < nx; i += 1) {
      if (!inside[j * nx + i]) continue;
      meshCount += 1;
      meshPts.push({ id: `M${String(meshCount).padStart(5, '0')}`, kind: 'mesh', x: gx(i), y: gy(j), s: gs[j * nx + i] });
    }
  }
  const specials: ResultPoint[] = [];
  verts.forEach((v, i) => specials.push({ id: `V${String(i + 1).padStart(2, '0')}`, kind: 'vertex', x: v.x, y: v.y, s: settleAt(v.x, v.y) }));

  const edges: ElementStat[] = edgeSamples.map((e) => {
    const vals = e.pts.map((p) => settleAt(p[0], p[1]));
    e.pts.forEach((p, k) => {
      if (k > 0 && k < e.pts.length - 1) specials.push({ id: `${e.id}-${k}`, kind: 'edge', x: p[0], y: p[1], s: vals[k] });
    });
    const len = Math.hypot(poly[(e.edge + 1) % n][0] - poly[e.edge][0], poly[(e.edge + 1) % n][1] - poly[e.edge][1]);
    return elementStat(e.id, len, vals, len / (e.pts.length - 1));
  });

  const stripStats: ElementStat[] = stripSamples.map(({ s, pts, length }) => {
    const vals = pts.map((p) => settleAt(p[0], p[1]));
    pts.forEach((p, k) => specials.push({ id: `${s.id}-P${String(k + 1).padStart(2, '0')}`, kind: 'strip', x: p[0], y: p[1], s: vals[k] }));
    const stat = elementStat(s.id, length, vals, length / (pts.length - 1));
    if (!pointInPolygon(poly, s.x1, s.y1, 1e-6) || !pointInPolygon(poly, s.x2, s.y2, 1e-6)) stat.note = 'Outside outline';
    return stat;
  });

  const padStats: ElementStat[] = input.pads.map((p) => {
    const s = settleAt(p.x, p.y);
    specials.push({ id: p.id, kind: 'pad', x: p.x, y: p.y, s });
    const q = p.P / (Math.max(p.bx, MIN_WIDTH) * Math.max(p.by, MIN_WIDTH));
    return { id: p.id, length: 0, sMin: s, sMax: s, sAvg: s, ds: 0, beta: 0, note: `q = ${q.toFixed(0)} kPa` };
  });

  const pileStats: PileStat[] = input.piles.map((p) => {
    const sSoil = settleAt(p.x, p.y);
    let note = '';
    let sGround = 0;
    if (p.method === 'Stiffness') {
      if (!(p.k > 0)) note = 'k must be > 0';
      else sGround = p.Q / p.k;
    } else if (!(p.qref > 0) || !(p.sref >= 0)) {
      note = 'Qref must be > 0';
    } else {
      sGround = (p.sref * p.Q) / p.qref;
      if (p.Q > p.qref) note = 'Q > Qref (extrapolated)';
    }
    const area = (Math.PI * (p.D / 1000) ** 2) / 4; // m2
    const sShaft = p.E > 0 && area > 0 ? ((input.shaftFactor * p.Q * p.L) / (area * p.E * 1000)) * 1000 : 0; // mm
    const s = sGround + sShaft;
    specials.push({ id: p.id, kind: 'pile', x: p.x, y: p.y, s });
    return { id: p.id, x: p.x, y: p.y, Q: p.Q, sGround, sShaft, s, sSoil, mismatch: s - sSoil, note };
  });

  // analysis set: decimated mesh + all special points
  const specialPts = specials.filter((p) => input.includePiles || p.kind !== 'pile');
  let decim = 1;
  while (meshPts.length / (decim * decim) + specialPts.length > 450 && decim < 12) decim += 1;
  const analysis: ResultPoint[] = [];
  {
    let idx = 0;
    for (let j = 0; j < ny; j += 1) {
      for (let i = 0; i < nx; i += 1) {
        if (!inside[j * nx + i]) continue;
        if (i % decim === 0 && j % decim === 0) analysis.push(meshPts[idx]);
        idx += 1;
      }
    }
  }
  analysis.push(...specialPts);
  points.push(...meshPts, ...specials);

  // ---- statistics ----
  const soilPts = points.filter((p) => p.kind !== 'pile');
  const statPts = input.includePiles ? points : soilPts;
  let sMax = statPts[0]; let sMin = statPts[0]; let sum = 0;
  for (const p of statPts) {
    if (p.s > sMax.s) sMax = p;
    if (p.s < sMin.s) sMin = p;
    sum += p.s;
  }

  // tilt: least-squares plane through the mesh nodes
  const tp = meshPts.length >= 3 ? meshPts : soilPts;
  let xc = 0; let yc = 0; let sc = 0;
  for (const p of tp) { xc += p.x; yc += p.y; sc += p.s; }
  xc /= tp.length; yc /= tp.length; sc /= tp.length;
  let sxx = 0; let sxy = 0; let syy = 0; let sxs = 0; let sys = 0;
  for (const p of tp) {
    const dx = p.x - xc; const dy = p.y - yc; const ds = p.s - sc;
    sxx += dx * dx; sxy += dx * dy; syy += dy * dy; sxs += dx * ds; sys += dy * ds;
  }
  const det = sxx * syy - sxy * sxy;
  const tgx = Math.abs(det) > 1e-9 ? (sxs * syy - sys * sxy) / det : 0;
  const tgy = Math.abs(det) > 1e-9 ? (sys * sxx - sxs * sxy) / det : 0;
  let rMin = Infinity; let rMax = -Infinity; let maxDev = 0;
  for (const p of tp) {
    const r = p.s - (sc + tgx * (p.x - xc) + tgy * (p.y - yc));
    rMin = Math.min(rMin, r); rMax = Math.max(rMax, r);
    if (Math.abs(r) > Math.abs(maxDev)) maxDev = r;
  }
  const grad = Math.hypot(tgx, tgy);
  const tilt: Tilt = {
    a: sc, gx: tgx, gy: tgy, xc, yc, grad, ratio: grad > 1e-12 ? 1000 / grad : Infinity,
    dirDeg: (Math.atan2(tgy, tgx) * 180) / Math.PI, maxDev, residualRange: rMax - rMin,
  };

  // local angular distortion: grid neighbours and consecutive element samples
  let local: Pair | null = null;
  const consider = (a: ResultPoint, b: ResultPoint) => {
    const dist = Math.hypot(a.x - b.x, a.y - b.y);
    if (dist < 0.05) return;
    const ds = Math.abs(a.s - b.s);
    const beta = ds / (dist * 1000);
    if (!local || beta > local.beta) local = { a, b, dist, ds, beta };
  };
  {
    const at = new Map<number, ResultPoint>();
    let idx = 0;
    for (let j = 0; j < ny; j += 1) for (let i = 0; i < nx; i += 1) if (inside[j * nx + i]) { at.set(j * nx + i, meshPts[idx]); idx += 1; }
    for (let j = 0; j < ny; j += 1) {
      for (let i = 0; i < nx; i += 1) {
        const a = at.get(j * nx + i);
        if (!a) continue;
        for (const [di, dj] of [[1, 0], [0, 1], [1, 1], [1, -1]]) {
          const ii = i + di; const jj = j + dj;
          if (ii < 0 || ii >= nx || jj < 0 || jj >= ny) continue;
          const b = at.get(jj * nx + ii);
          if (b) consider(a, b);
        }
      }
    }
    // along edges and strips: rebuild the consecutive samples
    const lookup = new Map(specials.map((p) => [p.id, p]));
    for (const e of edgeSamples) {
      const seq: ResultPoint[] = [];
      e.pts.forEach((p, k) => {
        if (k === 0) seq.push(lookup.get(`V${String(e.edge + 1).padStart(2, '0')}`)!);
        else if (k === e.pts.length - 1) seq.push(lookup.get(`V${String(((e.edge + 1) % n) + 1).padStart(2, '0')}`)!);
        else seq.push(lookup.get(`${e.id}-${k}`)!);
      });
      for (let k = 1; k < seq.length; k += 1) consider(seq[k - 1], seq[k]);
    }
    for (const { s, pts } of stripSamples) {
      for (let k = 1; k < pts.length; k += 1) {
        const a = lookup.get(`${s.id}-P${String(k).padStart(2, '0')}`);
        const b = lookup.get(`${s.id}-P${String(k + 1).padStart(2, '0')}`);
        if (a && b) consider(a, b);
      }
    }
  }

  // gauge-length angular distortion over all valid pairs
  const gaugeLen = input.gauge > 0 ? input.gauge : 3;
  const nA = analysis.length;
  const worstAll: Pair[] = [];
  const keepWorst = (pr: Pair) => {
    if (worstAll.length < 8) {
      worstAll.push(pr);
      worstAll.sort((p, q) => q.beta - p.beta);
    } else if (pr.beta > worstAll[7].beta) {
      worstAll[7] = pr;
      worstAll.sort((p, q) => q.beta - p.beta);
    }
  };
  const diag = Math.hypot(W, H);
  const binW = Math.max(0.5, Math.round((diag / 40) * 2) / 2);
  const bins = new Float64Array(Math.ceil(diag / binW) + 1);
  const binHas = new Uint8Array(bins.length);
  let gaugePair: Pair | null = null;
  let pairCount = 0;
  const segInside = (a: ResultPoint, b: ResultPoint, dist: number) => {
    const steps = Math.max(2, Math.ceil(dist / 0.5));
    for (let k = 1; k < steps; k += 1) {
      const t = k / steps;
      if (!pointInPolygon(poly, a.x + (b.x - a.x) * t, a.y + (b.y - a.y) * t, 1e-6)) return false;
    }
    return true;
  };
  for (let a = 0; a < nA; a += 1) {
    for (let b = a + 1; b < nA; b += 1) {
      const A = analysis[a]; const B = analysis[b];
      const dist = Math.hypot(A.x - B.x, A.y - B.y);
      if (dist < Math.min(gaugeLen, 1) - 1e-9) continue;
      const ds = Math.abs(A.s - B.s);
      const beta = ds / (dist * 1000);
      const bi = Math.round(dist / binW);
      const needGauge = dist >= gaugeLen - 1e-9;
      const needEnv = beta > bins[bi] || !binHas[bi];
      if (!needGauge && !needEnv) continue;
      if (!segInside(A, B, dist)) continue;
      pairCount += 1;
      if (needEnv) { bins[bi] = Math.max(bins[bi], beta); binHas[bi] = 1; }
      if (needGauge) {
        const pr: Pair = { a: A, b: B, dist, ds, beta };
        if (!gaugePair || beta > gaugePair.beta) gaugePair = pr;
        keepWorst(pr);
      }
    }
  }
  const envelope: { d: number; beta: number }[] = [];
  for (let k = 0; k < bins.length; k += 1) if (binHas[k]) envelope.push({ d: k * binW, beta: bins[k] });

  if (!gaugePair) warnings.push(`No pair of points is ${gaugeLen} m or more apart inside the outline: reduce the gauge length.`);
  if (stripStatsOutside(stripStats)) warnings.push('A wall strip lies partly outside the outline.');

  return {
    area, perimeter, clockwise: !ccw,
    reactions: { edge: edgeReaction, strip: stripReaction, pad: padReaction, pile: pileReaction, raft: raftLoad },
    raftPressure, balance, autoMode: input.autoMode,
    grid: { x0: xmin, y0: ymin, hx, hy, nx, ny, s: gs, inside },
    meshUsed: Math.max(hx, hy),
    points, sMax, sMin, range: sMax.s - sMin.s, sMean: sum / statPts.length,
    local, gauge: gaugePair, gaugeLength: gaugeLen, worst: worstAll, envelope, tilt,
    edges, strips: stripStats, pads: padStats, piles: pileStats, warnings,
    counts: { mesh: meshCount, loads: rects.length + loadCells.length, pairs: pairCount },
    loadsDraw: { strips: input.strips, pads: input.pads },
  };
}

function stripStatsOutside(stats: ElementStat[]) {
  return stats.some((s) => s.note === 'Outside outline');
}

function elementStat(id: string, length: number, vals: number[], spacing: number): ElementStat {
  let sMin = Infinity; let sMax = -Infinity; let sum = 0; let beta = 0;
  vals.forEach((v, k) => {
    sMin = Math.min(sMin, v); sMax = Math.max(sMax, v); sum += v;
    if (k > 0 && spacing > 0.05) beta = Math.max(beta, Math.abs(v - vals[k - 1]) / (spacing * 1000));
  });
  return { id, length, sMin, sMax, sAvg: sum / vals.length, ds: sMax - sMin, beta, note: '' };
}
