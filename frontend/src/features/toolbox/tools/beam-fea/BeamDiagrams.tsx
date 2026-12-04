// SVG drawings for the beam tool:
//   GeometryChart  beam, supports, loads (selected combination) and reactions
//   ForceDiagrams  shear, bending moment and deflection stacked in one figure
// Colours follow the workbook: loads red / orange, self-weight and reactions
// green, beam grey, supports blue.

import type { BeamResult, Station } from './beamSolver';

const COLOR = {
  beam: '#4b5563',
  support: '#1e3a5f',
  point: '#c02814',
  dist: '#f06e00',
  self: '#008032',
  reaction: '#008032',
  shear: '#2563eb',
  moment: '#c02814',
  defl: '#008032',
};

const fmt = (v: number) => {
  const a = Math.abs(v);
  if (a >= 100) return v.toFixed(1);
  if (a >= 1) return v.toFixed(2);
  return v.toFixed(3);
};
const num = (v: number) => String(Number(v.toFixed(2)));

function Arrow({
  x, y1, y2, color, width = 1.4,
}: { x: number; y1: number; y2: number; color: string; width?: number }) {
  // arrow from y1 to y2, head at y2
  const dir = y2 >= y1 ? 1 : -1;
  return (
    <g stroke={color} fill={color} strokeWidth={width}>
      <line x1={x} y1={y1} x2={x} y2={y2 - dir * 5} />
      <polygon points={`${x},${y2} ${x - 3.5},${y2 - dir * 8} ${x + 3.5},${y2 - dir * 8}`} stroke="none" />
    </g>
  );
}

export function GeometryChart({ result }: { result: BeamResult }) {
  const W = 640;
  const padX = 46;
  const L = result.length;
  const X = (x: number) => padX + (x / L) * (W - 2 * padX);
  const { dists, wSelf } = result.chartLoads;

  // point loads at the same position are drawn as one arrow
  const merged = new Map<string, { x: number; p: number }>();
  result.chartLoads.points.forEach((pt) => {
    const key = pt.x.toFixed(6);
    const got = merged.get(key);
    if (got) got.p += pt.p;
    else merged.set(key, { ...pt });
  });
  const points = [...merged.values()].filter((pt) => Math.abs(pt.p) > 1e-12);

  // distributed loads share a lane unless their x ranges overlap
  const LANE = 62;
  const laneEnds: number[][] = wSelf > 0 ? [[0, L]] : [];
  const laneOf = dists.map((d) => {
    const a = Math.min(d.x1, d.x2);
    const b = Math.max(d.x1, d.x2);
    let lane = 0;
    const clash = (k: number) => (laneEnds[k] ?? []).some((_, i) => i % 2 === 0 && a < (laneEnds[k][i + 1] as number) - 1e-9 && b > laneEnds[k][i] + 1e-9);
    while (clash(lane)) lane += 1;
    laneEnds[lane] = [...(laneEnds[lane] ?? []), a, b];
    return lane;
  });
  const lanes = Math.max(1, laneEnds.length);
  const hasPoints = points.some((pt) => pt.p > 0);
  const baseY = 30 + lanes * LANE + (hasPoints ? 26 : 0);
  const reactionBottom = baseY + 24 + 70 + 40;
  const H = reactionBottom + 14;

  const maxP = Math.max(0, ...points.map((p) => Math.abs(p.p)));
  const maxW = Math.max(
    wSelf, ...dists.flatMap((d) => [Math.abs(d.w1), Math.abs(d.w2)]),
  );
  const maxR = Math.max(0, ...result.reactions.map((r) => Math.abs(r.R)));

  const distShape = (x1: number, x2: number, w1: number, w2: number, color: string, label: string, lift = 0) => {
    const hOf = (w: number) => (maxW > 0 ? 8 + (42 * Math.abs(w)) / maxW : 8);
    const sgn = (w: number) => (w < 0 ? -1 : 1);
    const ya = baseY - lift - 2 - sgn(w1) * hOf(w1);
    const yb = baseY - lift - 2 - sgn(w2) * hOf(w2);
    const xa = X(x1);
    const xb = X(x2);
    const nArrows = Math.max(2, Math.min(14, Math.round((xb - xa) / 22)));
    const ticks = Array.from({ length: nArrows + 1 }, (_, i) => i / nArrows);
    return (
      <g key={`${label}-${x1}-${x2}-${w1}-${lift}`} stroke={color} fill="none" strokeWidth={1}>
        <line x1={xa} y1={ya} x2={xb} y2={yb} />
        {ticks.map((t) => {
          const x = xa + (xb - xa) * t;
          const yTop = ya + (yb - ya) * t;
          return <Arrow key={t} x={x} y1={yTop} y2={baseY - lift - 2} color={color} width={0.8} />;
        })}
        <text x={(xa + xb) / 2} y={Math.min(ya, yb) - 4} textAnchor="middle" fill={color} stroke="none" fontSize={10} fontWeight={600}>
          {label}
        </text>
      </g>
    );
  };

  return (
    <svg className="bf-svg" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Beam geometry, loads and reactions">
      <line x1={X(0)} y1={baseY} x2={X(L)} y2={baseY} stroke={COLOR.beam} strokeWidth={3} />

      {wSelf > 0 &&
        distShape(0, L, wSelf, wSelf, COLOR.self, `Self-weight ${num(wSelf)} kN/m`, 0)}
      {dists.map((d, i) =>
        distShape(
          d.x1, d.x2, d.w1, d.w2, COLOR.dist,
          d.w1 === d.w2 ? `${num(d.w1)} kN/m` : `${num(d.w1)} to ${num(d.w2)} kN/m`,
          (laneOf[i] + (wSelf > 0 ? 0 : 0)) * LANE,
        ),
      )}

      {points.map((p, i) => {
        if (p.p === 0) return null;
        const h = (p.p > 0 ? 14 + (lanes - 1) * LANE + 50 : 36) + (maxP > 0 ? (24 * Math.abs(p.p)) / maxP : 0);
        const down = p.p > 0;
        const x = X(p.x);
        return (
          <g key={`p${i}`}>
            <Arrow
              x={x} color={COLOR.point} width={1.6}
              y1={down ? baseY - 4 - h : baseY + 4 + h}
              y2={down ? baseY - 4 : baseY + 4}
            />
            <text
              x={x} y={down ? baseY - 8 - h : baseY + 16 + h} textAnchor="middle"
              fontSize={10} fontWeight={600} fill={COLOR.point}
            >
              {num(Math.abs(p.p))} kN
            </text>
          </g>
        );
      })}

      {result.supports.map((s, i) => {
        const x = X(s.x);
        return s.fixed ? (
          <g key={`s${i}`} stroke={COLOR.support} strokeWidth={1.5}>
            <rect x={x - 7} y={baseY + 3} width={14} height={14} fill={COLOR.support} fillOpacity={0.25} />
          </g>
        ) : (
          <polygon
            key={`s${i}`} points={`${x},${baseY + 2} ${x - 9},${baseY + 17} ${x + 9},${baseY + 17}`}
            fill="none" stroke={COLOR.support} strokeWidth={1.5}
          />
        );
      })}

      {result.reactions.map((r, i) => {
        const h = 30 + (maxR > 0 ? (40 * Math.abs(r.R)) / maxR : 0);
        const x = X(r.x);
        const top = baseY + 24;
        const up = r.R >= 0;
        return (
          <g key={`r${i}`}>
            <Arrow x={x} color={COLOR.reaction} width={1.6} y1={up ? top + h : top} y2={up ? top : top + h} />
            <text x={x} y={top + h + 13} textAnchor="middle" fontSize={10} fontWeight={600} fill={COLOR.reaction}>
              {fmt(Math.abs(r.R))} kN
            </text>
            {r.M !== null && (
              <text x={x} y={top + h + 25} textAnchor="middle" fontSize={9} fill={COLOR.reaction}>
                M = {fmt(r.M)} kNm
              </text>
            )}
          </g>
        );
      })}

      <g fontSize={9} fill="currentColor" opacity={0.7} textAnchor="middle">
        {result.supports.slice(1).map((s, i) => (
          <text key={i} x={(X(result.supports[i].x) + X(s.x)) / 2} y={H - 4}>
            {num(s.x - result.supports[i].x)} m
          </text>
        ))}
        {result.leftCant > 0 && <text x={(X(0) + X(result.supports[0].x)) / 2} y={H - 4}>{num(result.leftCant)} m</text>}
        {result.rightCant > 0 && (
          <text x={(X(L) + X(result.supports[result.supports.length - 1].x)) / 2} y={H - 4}>
            {num(result.rightCant)} m
          </text>
        )}
      </g>
    </svg>
  );
}

interface PlotDef {
  title: string;
  unit: string;
  color: string;
  value: (s: Station) => number;
  /** deflection is drawn the way it moves: down is down */
  invert?: boolean;
}

export function ForceDiagrams({ result }: { result: BeamResult }) {
  const combo = result.combos[result.chosen];
  const st = combo.stations;
  const W = 960;
  const padL = 64;
  const padR = 24;
  const plotH = 118;
  const gap = 34;
  const top = 10;
  const L = result.length;
  const X = (x: number) => padL + (x / L) * (W - padL - padR);

  const plots: PlotDef[] = [
    { title: 'Shear force V', unit: 'kN', color: COLOR.shear, value: (s) => s.V },
    { title: 'Bending moment M', unit: 'kNm', color: COLOR.moment, value: (s) => s.M },
    { title: 'Deflection (+ down)', unit: 'mm', color: COLOR.defl, value: (s) => s.D, invert: true },
  ];
  const H = top + plots.length * (plotH + gap) + 6;

  return (
    <svg className="bf-svg" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Shear, moment and deflection diagrams">
      {plots.map((plot, pi) => {
        const y0 = top + pi * (plotH + gap) + 16;
        const values = st.map(plot.value);
        const vmax = Math.max(0, ...values);
        const vmin = Math.min(0, ...values);
        const span = vmax - vmin || 1;
        // y of a value: up = positive (or down = positive when inverted)
        const innerH = plotH - 36;
        const Y = (v: number) =>
          plot.invert
            ? y0 + 18 + ((v - vmin) / span) * innerH
            : y0 + 18 + ((vmax - v) / span) * innerH;
        const zeroY = Y(0);

        const line = st.map((s) => `${X(s.x)},${Y(plot.value(s))}`).join(' ');
        const area = `${X(st[0].x)},${zeroY} ${line} ${X(st[st.length - 1].x)},${zeroY}`;

        let iMax = 0;
        let iMin = 0;
        values.forEach((v, i) => {
          if (v > values[iMax]) iMax = i;
          if (v < values[iMin]) iMin = i;
        });
        const labelled = [...new Set([iMax, iMin])].filter((i) => Math.abs(values[i]) > 1e-6 * span);

        return (
          <g key={plot.title}>
            <rect x={padL} y={y0} width={W - padL - padR} height={plotH} fill="none" stroke="currentColor" opacity={0.25} />
            <text x={padL} y={y0 - 5} fontSize={11} fontWeight={600} fill={plot.color}>
              {plot.title} ({plot.unit})
            </text>
            {result.supports.map((s, i) => (
              <line key={i} x1={X(s.x)} y1={y0} x2={X(s.x)} y2={y0 + plotH} stroke={COLOR.support} strokeDasharray="3 3" opacity={0.5} />
            ))}
            <line x1={padL} y1={zeroY} x2={W - padR} y2={zeroY} stroke="currentColor" opacity={0.5} />
            <polygon points={area} fill={plot.color} fillOpacity={0.14} stroke="none" />
            <polyline points={line} fill="none" stroke={plot.color} strokeWidth={1.8} strokeLinejoin="round" />
            {labelled.map((i) => {
              const px = X(st[i].x);
              const py = Y(values[i]);
              const above = py > y0 + 30;
              const anchor = px > W - 90 ? 'end' : px < padL + 60 ? 'start' : 'middle';
              return (
                <g key={i}>
                  <circle cx={px} cy={py} r={3} fill={plot.color} />
                  <text x={px} y={above ? py - 6 : py + 14} textAnchor={anchor} fontSize={10} fontWeight={600} fill={plot.color}>
                    {fmt(values[i])} @ {num(st[i].x)} m
                  </text>
                </g>
              );
            })}
            <text x={padL - 5} y={Y(vmax) + 3} textAnchor="end" fontSize={9} fill="currentColor" opacity={0.7}>
              {Math.abs(vmax) < 1e-6 * span ? '' : fmt(vmax)}
            </text>
            <text x={padL - 5} y={Y(vmin) + 3} textAnchor="end" fontSize={9} fill="currentColor" opacity={0.7}>
              {Math.abs(vmin) < 1e-6 * span ? '' : fmt(vmin)}
            </text>
            <text x={padL - 5} y={zeroY + 3} textAnchor="end" fontSize={9} fill="currentColor" opacity={0.7}>
              0
            </text>
          </g>
        );
      })}
      <g fontSize={9} fill="currentColor" opacity={0.7} textAnchor="middle">
        {[0, 0.25, 0.5, 0.75, 1].map((t) => (
          <text key={t} x={X(t * L)} y={H - 1}>
            {num(t * L)} m
          </text>
        ))}
      </g>
    </svg>
  );
}
