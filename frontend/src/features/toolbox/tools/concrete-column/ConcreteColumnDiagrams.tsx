// SVG drawing for the concrete column tool: the cross-section to scale with concrete, stirrup
// hoop and legs, corner / x-face / y-face bars, cover, bar spacing and overall dimensions.
// The 3D N-M diagram is in NMChart3D.tsx. Styling follows the concrete beam tool drawings
// (sx colour tokens, halo text, thin dimension lines).

import type { ReactNode } from 'react';

import type { Bar, BarType, ColumnInput, ColumnResult } from './concreteColumnCalc.ts';

export const COLOR = {
  concrete: '#d9dde3',
  concreteLine: '#4b5563',
  stirrup: '#2563eb',
  corner: '#c02814',
  sideX: '#1f2937',
  sideY: '#0f766e',
  dim: '#6b7280',
  axis: '#9ca3af',
};

const BAR_COLOR: Record<BarType, string> = {
  corner: COLOR.corner,
  sideX: COLOR.sideX,
  sideY: COLOR.sideY,
};

const num = (v: number) => String(Number(v.toFixed(1)));

/** Text with a halo (a background-coloured copy drawn first) so it stays readable over the drawing. */
const Txt = ({
  x, y, children, anchor = 'middle', color = 'currentColor', size = 10, bold = false, rotate,
}: {
  x: number; y: number; children: ReactNode; anchor?: 'start' | 'middle' | 'end';
  color?: string; size?: number; bold?: boolean; rotate?: number;
}) => {
  const common = {
    x, y, fontSize: size, fontWeight: bold ? 600 : 400, textAnchor: anchor,
    transform: rotate === undefined ? undefined : `rotate(${rotate} ${x} ${y})`,
  } as const;
  return (
    <>
      <text {...common} fill="var(--sx-bg)" stroke="var(--sx-bg)" strokeWidth={3.5} strokeLinejoin="round">{children}</text>
      <text {...common} fill={color}>{children}</text>
    </>
  );
};

/** Dimension line with end ticks between two points (pixels). */
function Dim({ x1, y1, x2, y2 }: { x1: number; y1: number; x2: number; y2: number }) {
  const horizontal = Math.abs(y2 - y1) < Math.abs(x2 - x1);
  const t = 4;
  return (
    <g stroke={COLOR.dim} strokeWidth={1} fill="none">
      <line x1={x1} y1={y1} x2={x2} y2={y2} />
      {horizontal ? (
        <>
          <line x1={x1} y1={y1 - t} x2={x1} y2={y1 + t} />
          <line x1={x2} y1={y2 - t} x2={x2} y2={y2 + t} />
        </>
      ) : (
        <>
          <line x1={x1 - t} y1={y1} x2={x1 + t} y2={y1} />
          <line x1={x2 - t} y1={y2} x2={x2 + t} y2={y2} />
        </>
      )}
    </g>
  );
}

/** Leader from a bar to a note in the right-hand column. */
function Leader({
  x1, y1, x2, y2, color, children,
}: { x1: number; y1: number; x2: number; y2: number; color: string; children: ReactNode }) {
  return (
    <g>
      <line x1={x1} y1={y1} x2={x2} y2={y2} stroke={color} strokeWidth={0.9} />
      <circle cx={x1} cy={y1} r={1.8} fill={color} />
      <Txt x={x2 + 4} y={y2 + 3} anchor="start" color={color} bold>{children}</Txt>
    </g>
  );
}

export function SectionChart({ input, result }: { input: ColumnInput; result: ColumnResult }) {
  const { b, h, c, dv, legsX, legsY } = input;
  const { bars, legXs, legYs } = result;

  const W = 640;
  const H = 520;
  const left = 74;
  const right = 170;
  const top = 58;
  const bottom = 110;
  const s = Math.min((W - left - right) / b, (H - top - bottom) / h);
  const x0 = left + ((W - left - right) - s * b) / 2;
  const yTop = top + ((H - top - bottom) - s * h) / 2;
  const X = (x: number) => x0 + s * (x + b / 2);
  const Y = (y: number) => yTop + s * (h / 2 - y);
  const yBot = Y(-h / 2);
  const xLeft = X(-b / 2);
  const xRight = X(b / 2);

  const sc = c + dv / 2;
  const hoopW = b - 2 * sc;
  const hoopH = h - 2 * sc;
  const bend = Math.min(2.5 * dv, hoopW / 2, hoopH / 2);
  const sw = Math.max(1.4, dv * s);
  const rpx = (d: number) => Math.max(1.8, (d / 2) * s);

  // Notes: one example bar of each kind on the upper / right side.
  const cornerBar = bars.find((p) => p.type === 'corner' && p.x > 0 && p.y > 0);
  const sideXBar = bars.find((p) => p.type === 'sideX' && p.y > 0);
  const sideYBar = bars.find((p) => p.type === 'sideY' && p.x > 0);
  const noteX = W - right + 16;

  // Spacing dimensions: first two bars along the bottom face (x) and along the left face (y).
  const bottomRow = bars.filter((p) => (p.type === 'corner' ? p.y < 0 : p.type === 'sideX' && p.y < 0)).sort((p, q) => p.x - q.x);
  const leftCol = bars.filter((p) => (p.type === 'corner' ? p.x < 0 : p.type === 'sideY' && p.x < 0)).sort((p, q) => p.y - q.y);
  const spacingNote = (a: Bar, z: Bar, axis: 'x' | 'y') => {
    const cc = axis === 'x' ? z.x - a.x : z.y - a.y;
    return { cc, clear: cc - (a.d + z.d) / 2 };
  };

  return (
    <svg className="bf-svg" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Column cross-section with reinforcement, stirrups, cover and bar spacing">
      <Txt x={W / 2} y={18} bold size={12}>
        Section: {num(b)} × {num(h)} mm, {bars.length} longitudinal bars
      </Txt>

      {/* centroid axes */}
      <g stroke={COLOR.axis} strokeWidth={1} strokeDasharray="10 4 2 4">
        <line x1={xLeft - 12} y1={Y(0)} x2={xRight + 12} y2={Y(0)} />
        <line x1={X(0)} y1={Y(h / 2) - 12} x2={X(0)} y2={yBot + 12} />
      </g>
      <Txt x={xRight + 18} y={Y(0) + 3} anchor="start" color={COLOR.dim} bold>x</Txt>
      <Txt x={X(0) + 6} y={Y(h / 2) - 14} anchor="start" color={COLOR.dim} bold>y</Txt>

      {/* concrete */}
      <rect x={xLeft} y={Y(h / 2)} width={s * b} height={s * h} fill={COLOR.concrete} fillOpacity={0.55} stroke={COLOR.concreteLine} strokeWidth={1.4} />

      {/* stirrup hoop and internal legs */}
      <rect
        x={X(-b / 2 + sc)} y={Y(h / 2 - sc)} width={s * hoopW} height={s * hoopH} rx={bend * s} ry={bend * s}
        fill="none" stroke={COLOR.stirrup} strokeWidth={sw} />
      <g stroke={COLOR.stirrup} strokeWidth={sw}>
        {legXs.map((x) => (<line key={`v${x}`} x1={X(x)} y1={Y(h / 2 - sc)} x2={X(x)} y2={Y(-h / 2 + sc)} />))}
        {legYs.map((y) => (<line key={`h${y}`} x1={X(-b / 2 + sc)} y1={Y(y)} x2={X(b / 2 - sc)} y2={Y(y)} />))}
      </g>

      {/* longitudinal bars */}
      {bars.map((p, k) => (
        <circle key={k} cx={X(p.x)} cy={Y(p.y)} r={rpx(p.d)} fill={BAR_COLOR[p.type]} stroke="var(--sx-bg)" strokeWidth={0.6} />
      ))}

      {/* notes in the right-hand column */}
      {cornerBar && (
        <Leader x1={X(cornerBar.x)} y1={Y(cornerBar.y)} x2={noteX} y2={yTop + 4} color={COLOR.corner}>
          4-HD{num(input.dCorner)} corner
        </Leader>
      )}
      {sideXBar && input.nSideX > 0 && (
        <Leader x1={X(sideXBar.x)} y1={Y(sideXBar.y)} x2={noteX} y2={yTop + 22} color={COLOR.sideX}>
          {input.nSideX}-HD{num(input.dSideX)} each top / bottom
        </Leader>
      )}
      {sideYBar && input.nSideY > 0 && (
        <Leader x1={X(sideYBar.x)} y1={Y(sideYBar.y)} x2={noteX} y2={yTop + 40} color={COLOR.sideY}>
          {input.nSideY}-HD{num(input.dSideY)} each left / right
        </Leader>
      )}
      <Leader x1={X(b / 2 - sc)} y1={Y(0)} x2={noteX} y2={yTop + 58} color={COLOR.stirrup}>
        HD{num(dv)} @ {num(input.s)}, {legsX} × {legsY} legs
      </Leader>

      {/* cover to stirrup: left face at mid-height */}
      <Dim x1={xLeft} y1={Y(h * 0.18)} x2={X(-b / 2 + c)} y2={Y(h * 0.18)} />
      <Txt x={xLeft - 6} y={Y(h * 0.18) + 3} anchor="end" bold>c = {num(c)}</Txt>

      {/* clear spacing, bottom face (first two bars) */}
      {bottomRow.length > 1 && (() => {
        const { cc, clear } = spacingNote(bottomRow[0], bottomRow[1], 'x');
        const y = yBot + 24;
        return (
          <g>
            <g stroke={COLOR.dim} strokeWidth={0.8} strokeDasharray="2 2">
              <line x1={X(bottomRow[0].x)} y1={Y(bottomRow[0].y)} x2={X(bottomRow[0].x)} y2={y + 4} />
              <line x1={X(bottomRow[1].x)} y1={Y(bottomRow[1].y)} x2={X(bottomRow[1].x)} y2={y + 4} />
            </g>
            <Dim x1={X(bottomRow[0].x)} y1={y} x2={X(bottomRow[1].x)} y2={y} />
            <Txt x={(X(bottomRow[0].x) + X(bottomRow[1].x)) / 2} y={y + 13} bold>s = {num(cc)} c/c, clear {num(clear)}</Txt>
          </g>
        );
      })()}

      {/* clear spacing, left face (first two bars) */}
      {leftCol.length > 1 && (() => {
        const { cc, clear } = spacingNote(leftCol[0], leftCol[1], 'y');
        const x = xLeft - 26;
        return (
          <g>
            <g stroke={COLOR.dim} strokeWidth={0.8} strokeDasharray="2 2">
              <line x1={X(leftCol[0].x)} y1={Y(leftCol[0].y)} x2={x - 4} y2={Y(leftCol[0].y)} />
              <line x1={X(leftCol[1].x)} y1={Y(leftCol[1].y)} x2={x - 4} y2={Y(leftCol[1].y)} />
            </g>
            <Dim x1={x} y1={Y(leftCol[0].y)} x2={x} y2={Y(leftCol[1].y)} />
            <Txt x={x - 5} y={(Y(leftCol[0].y) + Y(leftCol[1].y)) / 2} bold rotate={-90}>s = {num(cc)} c/c, clear {num(clear)}</Txt>
          </g>
        );
      })()}

      {/* overall dimensions */}
      <Dim x1={xLeft} y1={yBot + 64} x2={xRight} y2={yBot + 64} />
      <Txt x={X(0)} y={yBot + 78} bold>b = {num(b)} mm</Txt>
      <Dim x1={xRight + 22} y1={Y(h / 2)} x2={xRight + 22} y2={yBot} />
      <Txt x={xRight + 17} y={Y(0)} bold rotate={-90}>h = {num(h)} mm</Txt>

      {/* moment axes */}
      <Txt x={xLeft} y={yBot + 96} anchor="start" color={COLOR.dim}>Mx acts about x (depth h resists); My acts about y (width b resists)</Txt>
    </svg>
  );
}

export const sectionLegend = (input: ColumnInput, result: ColumnResult) => [
  { color: COLOR.corner, text: `Corner bars: 4-HD${num(input.dCorner)}` },
  { color: COLOR.sideX, text: `Top / bottom faces: ${input.nSideX} × 2 HD${num(input.dSideX)}` },
  { color: COLOR.sideY, text: `Left / right faces: ${input.nSideY} × 2 HD${num(input.dSideY)}` },
  { color: COLOR.stirrup, text: `Stirrups: HD${num(input.dv)} @ ${num(input.s)} mm, ${input.legsX} vertical × ${input.legsY} horizontal legs` },
  { color: COLOR.dim, text: `Ast = ${num(result.v.Ast)} mm², ρ = ${num(result.v.rho)} %, cover to stirrup c = ${num(input.c)} mm` },
];
