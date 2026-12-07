// SVG drawings for the differential settlement tool:
//   PlanChart       the foundation as entered, to scale (outline, edge beams, strips, pads, piles)
//   SettlementMap   settlement topography: coloured cells, contour lines, support markers
//   EnvelopeChart   largest angular distortion against the separation of the two points

import { useMemo, useState } from 'react';

import type { Grid, Pad, Pile, SettlementResult, Strip, Vertex } from './settlementSolver';

const COLOR = {
  outline: '#1e3a5f',
  beam: '#1e3a5f',
  strip: '#2563eb',
  pad: '#f06e00',
  pile: '#c02814',
  worst: '#c026d3',
};

type Pt = [number, number];

export interface PlanModel { verts: Vertex[]; strips: Strip[]; pads: Pad[]; piles: Pile[]; edgeInside: boolean }

function niceStep(range: number, target: number): number {
  const raw = range / target;
  const pow = 10 ** Math.floor(Math.log10(raw));
  for (const m of [1, 2, 2.5, 5, 10]) if (m * pow >= raw) return m * pow;
  return 10 * pow;
}

const trim = (v: number) => String(Number(v.toFixed(3)));

/** World (m, y up) to SVG pixels, fitted into a box. */
function makeFit(x0: number, x1: number, y0: number, y1: number, left: number, top: number, w: number, h: number) {
  const s = Math.min(w / Math.max(x1 - x0, 1e-9), h / Math.max(y1 - y0, 1e-9));
  const ox = left + (w - s * (x1 - x0)) / 2 - s * x0;
  const oy = top + (h - s * (y1 - y0)) / 2 + s * y1;
  return { X: (x: number) => ox + s * x, Y: (y: number) => oy - s * y, s, ox, oy };
}

const polyPath = (pts: Pt[], X: (x: number) => number, Y: (y: number) => number) =>
  `${pts.map((p, i) => `${i ? 'L' : 'M'}${X(p[0]).toFixed(1)},${Y(p[1]).toFixed(1)}`).join('')}Z`;

function Axes({
  fit, x0, x1, y0, y1, left, top, w, h,
}: {
  fit: ReturnType<typeof makeFit>; x0: number; x1: number; y0: number; y1: number;
  left: number; top: number; w: number; h: number;
}) {
  const step = niceStep(Math.max(x1 - x0, y1 - y0), 6);
  const xs: number[] = [];
  const ys: number[] = [];
  for (let v = Math.ceil(x0 / step) * step; v <= x1 + 1e-9; v += step) xs.push(v);
  for (let v = Math.ceil(y0 / step) * step; v <= y1 + 1e-9; v += step) ys.push(v);
  const bx0 = fit.X(x0); const bx1 = fit.X(x1);
  const by0 = fit.Y(y1); const by1 = fit.Y(y0);
  void left; void top; void w; void h;
  return (
    <g fontSize={9} fill="currentColor" opacity={0.75}>
      {xs.map((v) => (
        <g key={`x${v}`}>
          <line x1={fit.X(v)} x2={fit.X(v)} y1={by0} y2={by1} stroke="currentColor" strokeOpacity={0.12} />
          <text x={fit.X(v)} y={by1 + 11} textAnchor="middle">{trim(v)}</text>
        </g>
      ))}
      {ys.map((v) => (
        <g key={`y${v}`}>
          <line x1={bx0} x2={bx1} y1={fit.Y(v)} y2={fit.Y(v)} stroke="currentColor" strokeOpacity={0.12} />
          <text x={bx0 - 4} y={fit.Y(v) + 3} textAnchor="end">{trim(v)}</text>
        </g>
      ))}
      <text x={bx1} y={by1 + 22} textAnchor="end">X (m)</text>
      <text x={bx0 - 4} y={by0 - 4} textAnchor="end">Y (m)</text>
    </g>
  );
}

function bounds(verts: Vertex[], extra: Pt[] = []) {
  const xs = [...verts.map((v) => v.x), ...extra.map((p) => p[0])];
  const ys = [...verts.map((v) => v.y), ...extra.map((p) => p[1])];
  const pad = 0.04 * Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys), 1);
  return { x0: Math.min(...xs) - pad, x1: Math.max(...xs) + pad, y0: Math.min(...ys) - pad, y1: Math.max(...ys) + pad };
}

// ---------------------------------------------------------------------------
// Foundation plan
// ---------------------------------------------------------------------------

export function PlanChart({ model, result }: { model: PlanModel; result: SettlementResult | null }) {
  const { verts, strips, pads, piles } = model;
  const W = 640;
  const H = 440;
  const extra: Pt[] = [...strips.flatMap((s): Pt[] => [[s.x1, s.y1], [s.x2, s.y2]]), ...pads.map((p): Pt => [p.x, p.y]), ...piles.map((p): Pt => [p.x, p.y])];
  const bb = bounds(verts, extra);
  const left = 40; const top = 14; const bw = W - left - 14; const bh = H - top - 34;
  const fit = makeFit(bb.x0, bb.x1, bb.y0, bb.y1, left, top, bw, bh);
  const pts: Pt[] = verts.map((v) => [v.x, v.y]);
  const n = pts.length;
  let sa = 0;
  for (let i = 0; i < n; i += 1) sa += pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1];
  const ccw = sa > 0;
  const barLen = niceStep((bb.x1 - bb.x0) / 4, 1);

  return (
    <svg className="bf-svg" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Foundation plan to scale">
      <Axes fit={fit} {...bb} left={left} top={top} w={bw} h={bh} />
      {n >= 3 && <path d={polyPath(pts, fit.X, fit.Y)} fill="#9db8e6" fillOpacity={0.25} stroke="none" />}
      {/* edge beams, to scale */}
      {n >= 3 && verts.map((v, i) => {
        const a = pts[i]; const b = pts[(i + 1) % n];
        const len = Math.hypot(b[0] - a[0], b[1] - a[1]);
        if (len < 1e-9) return null;
        const ux = (b[0] - a[0]) / len; const uy = (b[1] - a[1]) / len;
        const nxv = ccw ? -uy : uy; const nyv = ccw ? ux : -ux;
        const off = model.edgeInside ? v.b / 2 : 0;
        return (
          <line
            key={i}
            x1={fit.X(a[0] + nxv * off)} y1={fit.Y(a[1] + nyv * off)}
            x2={fit.X(b[0] + nxv * off)} y2={fit.Y(b[1] + nyv * off)}
            stroke={COLOR.beam} strokeOpacity={0.45} strokeWidth={Math.max(2, v.b * fit.s)}
          />
        );
      })}
      {n >= 3 && <path d={polyPath(pts, fit.X, fit.Y)} fill="none" stroke={COLOR.outline} strokeWidth={1.6} strokeLinejoin="round" />}
      {/* edge lengths */}
      {n >= 3 && pts.map((a, i) => {
        const b = pts[(i + 1) % n];
        const len = Math.hypot(b[0] - a[0], b[1] - a[1]);
        if (len * fit.s < 38) return null;
        // label on the outside of the edge: outward normal in screen space
        const ux = (b[0] - a[0]) / len; const uy = (b[1] - a[1]) / len;
        const ox = ccw ? uy : -uy; const oy = ccw ? -ux : ux;
        const mx = fit.X((a[0] + b[0]) / 2) + ox * 9; const my = fit.Y((a[1] + b[1]) / 2) - oy * 9 + 3;
        return <text key={i} x={mx} y={my} fontSize={8.5} fill="currentColor" opacity={0.6} textAnchor="middle">{trim(len)}</text>;
      })}
      {/* strips */}
      {strips.map((s) => (
        <g key={s.id}>
          <line x1={fit.X(s.x1)} y1={fit.Y(s.y1)} x2={fit.X(s.x2)} y2={fit.Y(s.y2)} stroke={COLOR.strip} strokeWidth={Math.max(2.5, s.b * fit.s)} strokeLinecap="butt" opacity={0.8} />
          <text x={(fit.X(s.x1) + fit.X(s.x2)) / 2 + 5} y={(fit.Y(s.y1) + fit.Y(s.y2)) / 2 - 4} fontSize={8.5} fill={COLOR.strip}>{s.id}</text>
        </g>
      ))}
      {/* pads */}
      {pads.map((p) => {
        const w = Math.max(5, p.bx * fit.s); const h = Math.max(5, p.by * fit.s);
        return (
          <g key={p.id}>
            <rect x={fit.X(p.x) - w / 2} y={fit.Y(p.y) - h / 2} width={w} height={h} fill={COLOR.pad} fillOpacity={0.55} stroke={COLOR.pad} />
            <text x={fit.X(p.x) + w / 2 + 3} y={fit.Y(p.y) - h / 2 - 2} fontSize={8.5} fill={COLOR.pad}>{p.id}</text>
          </g>
        );
      })}
      {/* piles */}
      {piles.map((p) => {
        const r = Math.max(3.2, ((p.D / 1000) * fit.s) / 2);
        return (
          <g key={p.id}>
            <circle cx={fit.X(p.x)} cy={fit.Y(p.y)} r={r} fill={COLOR.pile} fillOpacity={0.6} stroke={COLOR.pile} />
            <text x={fit.X(p.x) + r + 3} y={fit.Y(p.y) + 3} fontSize={8.5} fill={COLOR.pile}>{p.id}</text>
          </g>
        );
      })}
      {/* vertices */}
      {pts.map((p, i) => (
        <g key={i}>
          <circle cx={fit.X(p[0])} cy={fit.Y(p[1])} r={2.6} fill={COLOR.outline} />
          <text x={fit.X(p[0]) + 4} y={fit.Y(p[1]) - 4} fontSize={8.5} fontWeight={600} fill="currentColor">{`V${String(i + 1).padStart(2, '0')}`}</text>
        </g>
      ))}
      {/* scale bar */}
      <g stroke="currentColor" fill="currentColor">
        <line x1={left} x2={left + barLen * fit.s} y1={H - 8} y2={H - 8} strokeWidth={2} />
        <text x={left + barLen * fit.s + 5} y={H - 5} fontSize={9} stroke="none">{trim(barLen)} m</text>
      </g>
      {result && <text x={W - 14} y={H - 5} fontSize={9} textAnchor="end" fill="currentColor" opacity={0.7}>{`Plan area ${result.area.toFixed(1)} m²`}</text>}
    </svg>
  );
}

// ---------------------------------------------------------------------------
// Settlement topography
// ---------------------------------------------------------------------------

const RAMP = ['#ffffcc', '#ffeda0', '#fed976', '#feb24c', '#fd8d3c', '#fc4e2a', '#e31a1c', '#bd0026', '#800026'];

function hex(c: string): [number, number, number] {
  return [parseInt(c.slice(1, 3), 16), parseInt(c.slice(3, 5), 16), parseInt(c.slice(5, 7), 16)];
}

export function rampColor(t: number): string {
  const x = Math.max(0, Math.min(1, t)) * (RAMP.length - 1);
  const i = Math.min(RAMP.length - 2, Math.floor(x));
  const f = x - i;
  const a = hex(RAMP[i]); const b = hex(RAMP[i + 1]);
  return `rgb(${[0, 1, 2].map((k) => Math.round(a[k] + (b[k] - a[k]) * f)).join(',')})`;
}

type Seg = [number, number, number, number];

function contourSegments(g: Grid, level: number): Seg[] {
  const out: Seg[] = [];
  const { nx, ny, s, x0, y0, hx, hy } = g;
  const X = (i: number) => x0 + (i + 0.5) * hx;
  const Y = (j: number) => y0 + (j + 0.5) * hy;
  for (let j = 0; j < ny - 1; j += 1) {
    for (let i = 0; i < nx - 1; i += 1) {
      const v00 = s[j * nx + i]; const v10 = s[j * nx + i + 1];
      const v11 = s[(j + 1) * nx + i + 1]; const v01 = s[(j + 1) * nx + i];
      const idx = (v00 >= level ? 1 : 0) | (v10 >= level ? 2 : 0) | (v11 >= level ? 4 : 0) | (v01 >= level ? 8 : 0);
      if (idx === 0 || idx === 15) continue;
      const t = (a: number, b: number) => (b === a ? 0.5 : (level - a) / (b - a));
      const edge = (e: number): [number, number] => {
        switch (e) {
          case 0: return [X(i) + t(v00, v10) * hx, Y(j)];
          case 1: return [X(i + 1), Y(j) + t(v10, v11) * hy];
          case 2: return [X(i) + t(v01, v11) * hx, Y(j + 1)];
          default: return [X(i), Y(j) + t(v00, v01) * hy];
        }
      };
      const table: Record<number, [number, number][]> = {
        1: [[3, 0]], 2: [[0, 1]], 3: [[3, 1]], 4: [[1, 2]], 5: [[3, 0], [1, 2]], 6: [[0, 2]], 7: [[2, 3]],
        8: [[2, 3]], 9: [[2, 0]], 10: [[0, 1], [2, 3]], 11: [[1, 2]], 12: [[1, 3]], 13: [[0, 1]], 14: [[3, 0]],
      };
      for (const [e1, e2] of table[idx]) {
        const p = edge(e1); const q = edge(e2);
        out.push([p[0], p[1], q[0], q[1]]);
      }
    }
  }
  return out;
}

export function SettlementMap({ model, result }: { model: PlanModel; result: SettlementResult }) {
  const { verts, strips, pads, piles } = model;
  const g = result.grid;
  const W = 640;
  const H = 470;
  const bb = bounds(verts);
  const left = 40; const top = 14; const bw = W - left - 14; const bh = H - top - 60;
  const fit = makeFit(bb.x0, bb.x1, bb.y0, bb.y1, left, top, bw, bh);
  const pts: Pt[] = verts.map((v) => [v.x, v.y]);
  const [hover, setHover] = useState<{ x: number; y: number; s: number } | null>(null);

  const { lo, hi } = useMemo(() => {
    let a = Infinity; let b = -Infinity;
    for (const p of result.points) {
      if (p.kind === 'pile' && !pileInRange(p.s, result)) continue;
      a = Math.min(a, p.s); b = Math.max(b, p.s);
    }
    for (let k = 0; k < g.s.length; k += 1) if (g.inside[k]) { a = Math.min(a, g.s[k]); b = Math.max(b, g.s[k]); }
    return { lo: a, hi: Math.max(b, a + 1e-9) };
  }, [result, g]);
  const col = (v: number) => rampColor((v - lo) / (hi - lo));

  const contours = useMemo(() => {
    const range = hi - lo;
    const step = niceStep(range, 8);
    const levels: number[] = [];
    for (let v = Math.ceil((lo + 1e-9) / step) * step; v < hi - 1e-9; v += step) levels.push(v);
    return levels.map((level) => ({ level, segs: contourSegments(g, level) }));
  }, [g, lo, hi]);

  const onMove = (e: React.MouseEvent<SVGSVGElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    const px = ((e.clientX - r.left) / r.width) * W;
    const py = ((e.clientY - r.top) / r.height) * H;
    const x = (px - fit.ox) / fit.s;
    const y = (fit.oy - py) / fit.s;
    const i = Math.floor((x - g.x0) / g.hx);
    const j = Math.floor((y - g.y0) / g.hy);
    if (i >= 0 && i < g.nx && j >= 0 && j < g.ny && g.inside[j * g.nx + i]) setHover({ x, y, s: g.s[j * g.nx + i] });
    else setHover(null);
  };

  const clipId = 'ds-clip';
  const barX = left; const barY = H - 30; const barW = bw;
  const worst = result.gauge;

  return (
    <div>
      <svg
        className="bf-svg" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Settlement contour map"
        onMouseMove={onMove} onMouseLeave={() => setHover(null)}
      >
        <defs>
          <clipPath id={clipId}><path d={polyPath(pts, fit.X, fit.Y)} /></clipPath>
          <linearGradient id="ds-ramp" x1="0" x2="1" y1="0" y2="0">
            {RAMP.map((c, i) => <stop key={c} offset={`${(i / (RAMP.length - 1)) * 100}%`} stopColor={c} />)}
          </linearGradient>
        </defs>
        <Axes fit={fit} {...bb} left={left} top={top} w={bw} h={bh} />
        <g clipPath={`url(#${clipId})`}>
          {Array.from({ length: g.ny }, (_, j) => Array.from({ length: g.nx }, (_, i) => (
            <rect
              key={`${i}-${j}`}
              x={fit.X(g.x0 + i * g.hx)} y={fit.Y(g.y0 + (j + 1) * g.hy)}
              width={g.hx * fit.s + 0.6} height={g.hy * fit.s + 0.6}
              fill={col(g.s[j * g.nx + i])} shapeRendering="crispEdges"
            />
          )))}
          {contours.map(({ level, segs }) => (
            <path
              key={level}
              d={segs.map((q) => `M${fit.X(q[0]).toFixed(1)},${fit.Y(q[1]).toFixed(1)}L${fit.X(q[2]).toFixed(1)},${fit.Y(q[3]).toFixed(1)}`).join('')}
              stroke="#1d2433" strokeOpacity={0.55} strokeWidth={0.8} fill="none"
            />
          ))}
        </g>
        <path d={polyPath(pts, fit.X, fit.Y)} fill="none" stroke={COLOR.outline} strokeWidth={1.6} strokeLinejoin="round" />
        {contours.map(({ level, segs }) => {
          const inside = segs.filter((q) => pointIn(pts, (q[0] + q[2]) / 2, (q[1] + q[3]) / 2));
          if (!inside.length) return null;
          const q = inside[Math.floor(inside.length / 2)];
          return (
            <text
              key={level} x={fit.X((q[0] + q[2]) / 2)} y={fit.Y((q[1] + q[3]) / 2) + 3} fontSize={8.5} textAnchor="middle"
              fill="#1d2433" stroke="#fff" strokeWidth={2.5} paintOrder="stroke" strokeOpacity={0.8}
            >
              {trim(level)}
            </text>
          );
        })}
        {strips.map((s) => (
          <line key={s.id} x1={fit.X(s.x1)} y1={fit.Y(s.y1)} x2={fit.X(s.x2)} y2={fit.Y(s.y2)} stroke={COLOR.strip} strokeWidth={1.6} strokeDasharray="4 2" />
        ))}
        {pads.map((p) => (
          <rect key={p.id} x={fit.X(p.x) - 3.5} y={fit.Y(p.y) - 3.5} width={7} height={7} fill="none" stroke={COLOR.pad} strokeWidth={1.6} />
        ))}
        {piles.map((p, i) => {
          const ps = result.piles[i];
          return (
            <g key={p.id}>
              <circle cx={fit.X(p.x)} cy={fit.Y(p.y)} r={4.5} fill={ps ? col(ps.s) : 'none'} stroke={COLOR.pile} strokeWidth={1.6} />
              {ps && <text x={fit.X(p.x) + 7} y={fit.Y(p.y) + 3} fontSize={8.5} fill="currentColor">{ps.s.toFixed(1)}</text>}
            </g>
          );
        })}
        {worst && (
          <g>
            <line x1={fit.X(worst.a.x)} y1={fit.Y(worst.a.y)} x2={fit.X(worst.b.x)} y2={fit.Y(worst.b.y)} stroke={COLOR.worst} strokeWidth={2} strokeDasharray="5 3" />
            <circle cx={fit.X(worst.a.x)} cy={fit.Y(worst.a.y)} r={3} fill={COLOR.worst} />
            <circle cx={fit.X(worst.b.x)} cy={fit.Y(worst.b.y)} r={3} fill={COLOR.worst} />
          </g>
        )}
        <g fontSize={9} fontWeight={700} fill="currentColor">
          <polygon points={`${fit.X(result.sMax.x)},${fit.Y(result.sMax.y) - 7} ${fit.X(result.sMax.x) - 5},${fit.Y(result.sMax.y) + 2} ${fit.X(result.sMax.x) + 5},${fit.Y(result.sMax.y) + 2}`} fill="#800026" stroke="#fff" strokeWidth={0.8} />
          <text x={fit.X(result.sMax.x) + 8} y={fit.Y(result.sMax.y) - 2} stroke="#fff" strokeWidth={2.5} paintOrder="stroke" fill="#1d2433">{`max ${result.sMax.s.toFixed(1)}`}</text>
          <polygon points={`${fit.X(result.sMin.x)},${fit.Y(result.sMin.y) + 7} ${fit.X(result.sMin.x) - 5},${fit.Y(result.sMin.y) - 2} ${fit.X(result.sMin.x) + 5},${fit.Y(result.sMin.y) - 2}`} fill="#2563eb" stroke="#fff" strokeWidth={0.8} />
          <text x={fit.X(result.sMin.x) + 8} y={fit.Y(result.sMin.y) + 9} stroke="#fff" strokeWidth={2.5} paintOrder="stroke" fill="#1d2433">{`min ${result.sMin.s.toFixed(1)}`}</text>
        </g>
        {/* colour bar */}
        <rect x={barX} y={barY} width={barW} height={9} fill="url(#ds-ramp)" stroke="currentColor" strokeOpacity={0.4} />
        <g fontSize={9} fill="currentColor">
          <text x={barX} y={barY + 20}>{lo.toFixed(1)}</text>
          <text x={barX + barW / 2} y={barY + 20} textAnchor="middle">Settlement (mm)</text>
          <text x={barX + barW} y={barY + 20} textAnchor="end">{hi.toFixed(1)}</text>
        </g>
      </svg>
      <div className="sx-legend">
        <span style={{ minWidth: 190 }}>
          {hover ? `x ${hover.x.toFixed(2)} m, y ${hover.y.toFixed(2)} m: ${hover.s.toFixed(2)} mm` : 'Hover the map to read the settlement'}
        </span>
        <span style={{ color: COLOR.strip }}>- - wall strips</span>
        <span style={{ color: COLOR.pad }}>□ pads</span>
        <span style={{ color: COLOR.pile }}>○ piles (own settlement)</span>
        <span style={{ color: COLOR.worst }}>- - worst pair over the gauge length</span>
      </div>
    </div>
  );
}

const pileInRange = (s: number, r: SettlementResult) => {
  // keep an unusually stiff or soft pile from stretching the colour scale of the soil
  const soil = r.points.filter((p) => p.kind !== 'pile');
  if (!soil.length) return true;
  const a = Math.min(...soil.map((p) => p.s));
  const b = Math.max(...soil.map((p) => p.s));
  return s >= a - 0.5 * (b - a) && s <= b + 0.5 * (b - a);
};

function pointIn(poly: Pt[], x: number, y: number): boolean {
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i, i += 1) {
    const [xi, yi] = poly[i]; const [xj, yj] = poly[j];
    if ((yi > y) !== (yj > y) && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}

// ---------------------------------------------------------------------------
// Angular distortion against separation
// ---------------------------------------------------------------------------

export function EnvelopeChart({
  result, limitN,
}: { result: SettlementResult; limitN: number }) {
  const W = 640; const H = 230;
  const left = 46; const right = 14; const top = 12; const bot = 32;
  const env = result.envelope;
  if (!env.length) return <p className="sx-note">No pairs to plot.</p>;
  const dMax = Math.max(...env.map((e) => e.d), result.gaugeLength) * 1.03;
  const limit = limitN > 0 ? 1000 / limitN : 0;
  const bMax = Math.max(...env.map((e) => e.beta * 1000), limit) * 1.1 || 1;
  const X = (d: number) => left + (d / dMax) * (W - left - right);
  const Y = (b: number) => top + (1 - b / bMax) * (H - top - bot);
  const ystep = niceStep(bMax, 4);
  const xstep = niceStep(dMax, 6);
  const yt: number[] = []; for (let v = 0; v <= bMax; v += ystep) yt.push(v);
  const xt: number[] = []; for (let v = 0; v <= dMax; v += xstep) xt.push(v);
  return (
    <svg className="bf-svg" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Angular distortion against separation">
      <g fontSize={9} fill="currentColor" opacity={0.75}>
        {yt.map((v) => (
          <g key={`y${v}`}>
            <line x1={left} x2={W - right} y1={Y(v)} y2={Y(v)} stroke="currentColor" strokeOpacity={0.12} />
            <text x={left - 4} y={Y(v) + 3} textAnchor="end">{trim(v)}</text>
          </g>
        ))}
        {xt.map((v) => (<text key={`x${v}`} x={X(v)} y={H - bot + 12} textAnchor="middle">{trim(v)}</text>))}
        <text x={(left + W - right) / 2} y={H - 6} textAnchor="middle">Distance between the two points (m)</text>
        <text x={left} y={top - 2} textAnchor="start">β × 10⁻³ (worst pair at each distance)</text>
      </g>
      <line x1={X(result.gaugeLength)} x2={X(result.gaugeLength)} y1={top} y2={H - bot} stroke="currentColor" strokeOpacity={0.4} strokeDasharray="4 3" />
      {limit > 0 && (
        <g>
          <line x1={left} x2={W - right} y1={Y(limit)} y2={Y(limit)} stroke="#c02814" strokeDasharray="6 3" />
          <text x={W - right - 2} y={Y(limit) - 3} fontSize={9} textAnchor="end" fill="#c02814">{`limit 1/${limitN}`}</text>
        </g>
      )}
      <path
        d={env.map((e, i) => `${i ? 'L' : 'M'}${X(e.d).toFixed(1)},${Y(e.beta * 1000).toFixed(1)}`).join('')}
        fill="none" stroke="#2563eb" strokeWidth={1.8}
      />
      {env.map((e) => (<circle key={e.d} cx={X(e.d)} cy={Y(e.beta * 1000)} r={2.2} fill="#2563eb" />))}
    </svg>
  );
}
