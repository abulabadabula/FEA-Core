// Plan drawing for one level: building outline, lateral members by family colour (columns as
// points), centre of mass and centre of rigidity. X and Y share one scale (1 m is the same
// length on both axes). Legend shows component types only.

import { FAMILY_COLOR, FAMILIES } from './seismicLibrary.ts';
import type { SeismicResult } from './seismicSolver.ts';

export function PlanChart({
  result, level, outline, compact = false,
}: { result: SeismicResult; level: number; outline: [number, number][]; compact?: boolean }) {
  const W = compact ? 360 : 640;
  const H = compact ? 260 : 420;
  const pad = compact ? 16 : 30;
  const lv = result.levels[level - 1];
  const ms = result.members.filter((m) => m.active && m.level === level);
  const xs = [...outline.map((p) => p[0]), ...ms.flatMap((m) => [m.x1, m.x2])];
  const ys = [...outline.map((p) => p[1]), ...ms.flatMap((m) => [m.y1, m.y2])];
  if (!xs.length) return <p className="sx-note sx-error">Enter at least one outline vertex.</p>;
  const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
  const s = Math.min((W - 2 * pad) / Math.max(x1 - x0, 1e-9), (H - 2 * pad) / Math.max(y1 - y0, 1e-9));
  const ox = (W - s * (x1 - x0)) / 2 - s * x0;
  const oy = (H - s * (y1 - y0)) / 2 + s * y1;
  const X = (x: number) => ox + s * x;
  const Y = (y: number) => oy - s * y;
  const fs = compact ? 9 : 11;

  return (
    <svg className="bf-svg" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Plan of level ${lv?.name ?? level}`}>
      <polygon
        points={outline.map(([x, y]) => `${X(x)},${Y(y)}`).join(' ')}
        fill="none" stroke="#4b5563" strokeWidth={1.4} strokeDasharray="5 3"
      />
      {ms.map((m) => {
        const color = FAMILY_COLOR[m.family || 'Wall'];
        return m.point ? (
          <g key={m.row}>
            <circle cx={X(m.x1)} cy={Y(m.y1)} r={compact ? 3.5 : 5} fill={color} />
            {!compact && <text x={X(m.x1) + 7} y={Y(m.y1) - 6} fontSize={fs} fill={color}>{m.id}</text>}
          </g>
        ) : (
          <g key={m.row}>
            <line x1={X(m.x1)} y1={Y(m.y1)} x2={X(m.x2)} y2={Y(m.y2)} stroke={color} strokeWidth={compact ? 3 : 4.5} strokeLinecap="round" />
            {!compact && (
              <text x={X((m.x1 + m.x2) / 2) + 6} y={Y((m.y1 + m.y2) / 2) - 6} fontSize={fs} fill={color}>{m.id}</text>
            )}
          </g>
        );
      })}
      {/* centre of mass: circle with cross */}
      <g stroke="#111827" fill="none" strokeWidth={1.3}>
        <circle cx={X(result.Cx)} cy={Y(result.Cy)} r={5} />
        <line x1={X(result.Cx) - 5} y1={Y(result.Cy)} x2={X(result.Cx) + 5} y2={Y(result.Cy)} />
        <line x1={X(result.Cx)} y1={Y(result.Cy) - 5} x2={X(result.Cx)} y2={Y(result.Cy) + 5} />
      </g>
      {/* centre of rigidity: diamond */}
      {lv?.stable && (
        <polygon
          points={`${X(lv.xR)},${Y(lv.yR) - 6} ${X(lv.xR) + 6},${Y(lv.yR)} ${X(lv.xR)},${Y(lv.yR) + 6} ${X(lv.xR) - 6},${Y(lv.yR)}`}
          fill="#7c3aed" stroke="#7c3aed"
        />
      )}
      {/* axes */}
      <g stroke="#c62828" strokeWidth={1}>
        <line x1={10} y1={H - 10} x2={34} y2={H - 10} />
        <line x1={10} y1={H - 10} x2={10} y2={H - 34} />
      </g>
      <text x={38} y={H - 7} fontSize={fs} fill="#c62828">X</text>
      <text x={5} y={H - 38} fontSize={fs} fill="#c62828">Y</text>
    </svg>
  );
}

export function PlanLegend({ present }: { present: Set<string> }) {
  return (
    <div className="sx-legend">
      <span style={{ color: '#4b5563' }}>┄ outline</span>
      {FAMILIES.filter((f) => present.has(f)).map((f) => (
        <span key={f} style={{ color: FAMILY_COLOR[f] }}>● {f}</span>
      ))}
      <span style={{ color: '#111827' }}>⊕ centre of mass</span>
      <span style={{ color: '#7c3aed' }}>◆ centre of rigidity</span>
    </div>
  );
}
