// SVG drawings for the pad footing tool, for the combination selected for plotting:
//   PlanChart     pad, column, both bar layers, corner pressures, one-way shear lines at d and the
//                 punching perimeter at d/2
//   SectionChart  section X-X or Y-Y to scale: pad, column, fill, ground and water levels, bars,
//                 cover, total soil pressure under the base
//   DiagramChart  net shear force or bending moment along the pad axis (sagging +ve)
// Colours follow the other toolbox drawings: loads red, supports blue, results green.

import type { ReactNode } from 'react';

import type { PadInput, PadResult, StripDiagram } from './padFootingCalc.ts';

export const COLOR = {
  concrete: '#d9dde3',
  line: '#4b5563',
  barX: '#c02814',
  barY: '#2563eb',
  dim: '#6b7280',
  soil: '#b08d57',
  water: '#2563eb',
  pressure: '#7c3aed',
  shear: '#c00000',
  moment: '#1f4e79',
  punch: '#f06e00',
  oneWay: '#548235',
};

const num = (v: number, d = 2) => String(Number(v.toFixed(d)));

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

function Dim({ x1, y1, x2, y2 }: { x1: number; y1: number; x2: number; y2: number }) {
  const horizontal = Math.abs(y2 - y1) < Math.abs(x2 - x1);
  const t = 4;
  return (
    <g stroke={COLOR.dim} strokeWidth={1} fill="none">
      <line x1={x1} y1={y1} x2={x2} y2={y2} />
      {horizontal ? (
        <><line x1={x1} y1={y1 - t} x2={x1} y2={y1 + t} /><line x1={x2} y1={y2 - t} x2={x2} y2={y2 + t} /></>
      ) : (
        <><line x1={x1 - t} y1={y1} x2={x1 + t} y2={y1} /><line x1={x2 - t} y1={y2} x2={x2 + t} y2={y2} /></>
      )}
    </g>
  );
}

// ---------------------------------------------------------------------------
// Plan
// ---------------------------------------------------------------------------

export function PlanChart({ input, result }: { input: PadInput; result: PadResult }) {
  const { B, L, cx, cy, cover } = input;
  const i = result.plotIndex;
  const W = 640;
  const padX = 70;
  const padT = 34;
  const padB = 64;
  const sc = Math.min((W - 2 * padX) / B, 330 / L);
  const w = sc * B;
  const h = sc * L;
  const H = padT + h + padB;
  const x0 = (W - w) / 2;
  const y0 = padT;
  const cxm = x0 + w / 2;
  const cym = y0 + h / 2;
  const c = result.pc[i];
  const cpx = sc * cover / 1000;
  const nBarsX = result.fx.nBars; // bars parallel to X, spaced along Y
  const nBarsY = result.fy.nBars; // bars parallel to Y, spaced along X
  const spX = (input.sx / 1000) * sc;
  const spY = (input.sy / 1000) * sc;
  const dAvg = result.dAvg / 1000;
  const punchW = Math.min(B, cx + dAvg) * sc;
  const punchH = Math.min(L, cy + dAvg) * sc;
  const dX = result.dX / 1000;
  const dY = result.dY / 1000;
  const barsX = Array.from({ length: Math.min(nBarsX, 60) }, (_, k) => y0 + h - cpx - k * spX);
  const barsY = Array.from({ length: Math.min(nBarsY, 60) }, (_, k) => x0 + cpx + k * spY);

  return (
    <svg className="bf-svg" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Pad footing plan">
      <rect x={x0} y={y0} width={w} height={h} fill={COLOR.concrete} stroke={COLOR.line} strokeWidth={1.2} />
      {/* bars */}
      <g stroke={COLOR.barX} strokeWidth={1}>
        {barsX.map((y, k) => (<line key={`bx${k}`} x1={x0 + cpx} y1={y} x2={x0 + w - cpx} y2={y} />))}
      </g>
      <g stroke={COLOR.barY} strokeWidth={1} strokeDasharray="4 2">
        {barsY.map((x, k) => (<line key={`by${k}`} x1={x} y1={y0 + cpx} x2={x} y2={y0 + h - cpx} />))}
      </g>
      {/* one-way shear sections at d from the column face */}
      <g stroke={COLOR.oneWay} strokeWidth={1.2} strokeDasharray="6 3">
        {[-1, 1].map((s) => {
          const x = cxm + s * (cx / 2 + dX) * sc;
          return x > x0 && x < x0 + w ? <line key={`sx${s}`} x1={x} y1={y0} x2={x} y2={y0 + h} /> : null;
        })}
        {[-1, 1].map((s) => {
          const y = cym + s * (cy / 2 + dY) * sc;
          return y > y0 && y < y0 + h ? <line key={`sy${s}`} x1={x0} y1={y} x2={x0 + w} y2={y} /> : null;
        })}
      </g>
      {/* punching perimeter */}
      <rect
        x={cxm - punchW / 2} y={cym - punchH / 2} width={punchW} height={punchH}
        fill="none" stroke={COLOR.punch} strokeWidth={1.4} strokeDasharray="3 3"
      />
      {/* column */}
      <rect x={cxm - (cx * sc) / 2} y={cym - (cy * sc) / 2} width={cx * sc} height={cy * sc} fill="#9aa3b0" stroke={COLOR.line} strokeWidth={1.4} />
      {/* axes */}
      <g stroke={COLOR.dim} strokeWidth={1}>
        <line x1={x0 - 22} y1={y0 + h} x2={x0 - 22} y2={y0 + h - 30} />
        <line x1={x0 - 22} y1={y0 + h} x2={x0 + 8} y2={y0 + h} />
      </g>
      <Txt x={x0 - 22} y={y0 + h - 34} size={10} color={COLOR.dim}>y</Txt>
      <Txt x={x0 + 14} y={y0 + h + 3} size={10} color={COLOR.dim} anchor="start">x</Txt>
      {/* corner pressures */}
      <Txt x={x0 + w - 4} y={y0 + 12} anchor="end" size={10} color={COLOR.pressure} bold>{`p1 ${num(c[0], 0)} kPa`}</Txt>
      <Txt x={x0 + 4} y={y0 + 12} anchor="start" size={10} color={COLOR.pressure} bold>{`p2 ${num(c[1], 0)} kPa`}</Txt>
      <Txt x={x0 + 4} y={y0 + h - 5} anchor="start" size={10} color={COLOR.pressure} bold>{`p3 ${num(c[2], 0)} kPa`}</Txt>
      <Txt x={x0 + w - 4} y={y0 + h - 5} anchor="end" size={10} color={COLOR.pressure} bold>{`p4 ${num(c[3], 0)} kPa`}</Txt>
      {/* dimensions */}
      <Dim x1={x0} y1={y0 + h + 16} x2={x0 + w} y2={y0 + h + 16} />
      <Txt x={x0 + w / 2} y={y0 + h + 30} size={11}>B = {num(B)} m</Txt>
      <Dim x1={x0 - 40} y1={y0} x2={x0 - 40} y2={y0 + h} />
      <Txt x={x0 - 44} y={y0 + h / 2} size={11} rotate={-90}>L = {num(L)} m</Txt>
      <Txt x={cxm} y={y0 - 20} size={10} color={COLOR.dim}>
        {`Column ${num(cx)} x ${num(cy)} m; ${result.pc[i] ? '' : ''}combination ${i + 1}`}
      </Txt>
      <Txt x={cxm} y={y0 + h + 46} size={10} color={COLOR.dim}>
        {`Reaction offset ex = ${num(result.ex[i], 3)} m, ey = ${num(result.ey[i], 3)} m (effective ${num(result.Beff[i])} x ${num(result.Leff[i])} m)`}
      </Txt>
      <Txt x={cxm} y={y0 + h + 58} size={10} color={COLOR.dim}>Red = X bars (bottom layer if X), blue dashed = Y bars</Txt>
    </svg>
  );
}

export const planLegend = (input: PadInput, result: PadResult) => [
  { color: COLOR.barX, text: `X bars HD${num(input.dbx, 0)} @ ${num(input.sx, 0)}` },
  { color: COLOR.barY, text: `Y bars HD${num(input.dby, 0)} @ ${num(input.sy, 0)}` },
  { color: COLOR.oneWay, text: `one-way shear at d (${num(result.dX, 0)} / ${num(result.dY, 0)} mm)` },
  { color: COLOR.punch, text: `punching perimeter d/2, bo = ${num(result.pun.bo, 0)} mm` },
  { color: COLOR.pressure, text: 'corner pressures (total, with pad and earth)' },
];

// ---------------------------------------------------------------------------
// Section
// ---------------------------------------------------------------------------

export function SectionChart({ input, result, dir }: { input: PadInput; result: PadResult; dir: 'X' | 'Y' }) {
  const isX = dir === 'X';
  const span = isX ? input.B : input.L;
  const col = isX ? input.cx : input.cy;
  const { h, Df, Dw, cover } = input;
  const W = 640;
  const padX = 80;
  const sc = Math.min((W - 2 * padX) / span, 210 / Math.max(Df, h + 0.4));
  const w = sc * span;
  const x0 = (W - w) / 2;
  const yGround = 40;
  const yBase = yGround + sc * Df;
  const yTop = yBase - sc * h;
  const cxm = x0 + w / 2;
  const colW = sc * col;
  const i = result.plotIndex;
  const dpS = isX ? result.dpx[i] : result.dpy[i];
  const dpO = isX ? result.dpy[i] : result.dpx[i];
  const p0 = result.p0[i];
  const pLo = p0 - dpS + dpO;
  const pHi = p0 + dpS + dpO;
  const pMin = p0 - Math.abs(dpS) - Math.abs(dpO);
  const pMax = p0 + Math.abs(dpS) + Math.abs(dpO);
  const pScale = 70 / Math.max(pMax, 1);
  const yPress = yBase + 10;
  const pressPts = [
    [x0, yPress + Math.max(0, pLo) * pScale],
    [x0 + w, yPress + Math.max(0, pHi) * pScale],
  ];
  const H = Math.ceil(yPress + 70 + 56);
  const dBot = (isX ? result.dX : result.dY) / 1000;
  const barLong = { y: yBase - sc * (cover / 1000) - sc * ((isX ? input.dbx : input.dby) / 2000), dia: isX ? input.dbx : input.dby };
  const sp = (isX ? input.sy : input.sx) / 1000;
  const otherDia = isX ? input.dby : input.dbx;
  const otherY = isX
    ? (input.bottom === 'X' ? yBase - sc * (cover + input.dbx + input.dby / 2) / 1000 : yBase - sc * (cover + input.dby / 2) / 1000)
    : (input.bottom === 'Y' ? yBase - sc * (cover + input.dby + input.dbx / 2) / 1000 : yBase - sc * (cover + input.dbx / 2) / 1000);
  const longY = isX
    ? (input.bottom === 'X' ? yBase - sc * (cover + input.dbx / 2) / 1000 : yBase - sc * (cover + input.dby + input.dbx / 2) / 1000)
    : (input.bottom === 'Y' ? yBase - sc * (cover + input.dby / 2) / 1000 : yBase - sc * (cover + input.dbx + input.dby / 2) / 1000);
  const nDots = Math.min(isX ? result.fy.nBars : result.fx.nBars, 40);
  const dots = Array.from({ length: nDots }, (_, k) => x0 + sc * (cover / 1000 + k * sp));
  void barLong;
  const wtY = Dw < Df + 0.5 ? yGround + sc * Dw : null;

  return (
    <svg className="bf-svg" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Pad section ${dir}-${dir}`}>
      {/* soil each side, ground line */}
      <rect x={x0 - 50} y={yGround} width={w + 100} height={sc * Df + 6} fill={COLOR.soil} opacity={0.18} />
      <line x1={x0 - 50} y1={yGround} x2={x0 + w + 50} y2={yGround} stroke={COLOR.soil} strokeWidth={1.6} />
      <Txt x={x0 - 46} y={yGround - 5} anchor="start" size={10} color={COLOR.soil}>Ground level</Txt>
      {wtY !== null && (
        <>
          <line x1={x0 - 50} y1={wtY} x2={x0 + w + 50} y2={wtY} stroke={COLOR.water} strokeWidth={1} strokeDasharray="6 3" />
          <Txt x={x0 + w + 48} y={wtY - 4} anchor="end" size={10} color={COLOR.water}>Water table</Txt>
        </>
      )}
      {/* pad and column */}
      <rect x={x0} y={yTop} width={w} height={sc * h} fill={COLOR.concrete} stroke={COLOR.line} strokeWidth={1.4} />
      <rect x={cxm - colW / 2} y={yGround - 6} width={colW} height={yTop - yGround + 6} fill="#9aa3b0" stroke={COLOR.line} strokeWidth={1.4} />
      {/* bars: long bars in plane, other layer as dots */}
      <line x1={x0 + sc * cover / 1000} y1={longY} x2={x0 + w - sc * cover / 1000} y2={longY} stroke={isX ? COLOR.barX : COLOR.barY} strokeWidth={Math.max(sc * (isX ? input.dbx : input.dby) / 1000, 1.6)} />
      {dots.map((x, k) => (
        <circle key={k} cx={x} cy={otherY} r={Math.max((sc * otherDia) / 2000, 1.8)} fill={isX ? COLOR.barY : COLOR.barX} stroke={COLOR.line} strokeWidth={0.5} />
      ))}
      {/* dimensions */}
      <Dim x1={x0} y1={yTop - 12} x2={x0 + w} y2={yTop - 12} />
      <Txt x={x0 + w / 2 + colW / 2 + 40} y={yTop - 16} size={10}>{isX ? 'B' : 'L'} = {num(span)} m</Txt>
      <Dim x1={x0 - 14} y1={yTop} x2={x0 - 14} y2={yBase} />
      <Txt x={x0 - 18} y={(yTop + yBase) / 2} size={10} rotate={-90}>h = {num(h * 1000, 0)} mm</Txt>
      <Dim x1={x0 + w + 14} y1={yGround} x2={x0 + w + 14} y2={yBase} />
      <Txt x={x0 + w + 36} y={(yGround + yBase) / 2} size={10} rotate={90}>Df = {num(Df)} m</Txt>
      <Dim x1={x0 + w - 40} y1={yBase - sc * dBot} x2={x0 + w - 40} y2={yBase - sc * dBot} />
      <Txt x={cxm} y={yBase - sc * h / 2 + 4} size={10} color={COLOR.dim}>
        {`d = ${num(dBot * 1000, 0)} mm, cover ${num(cover, 0)} mm`}
      </Txt>
      <Txt x={cxm} y={yGround - 12} size={10} bold>{`Section ${dir}-${dir}  (column ${num(col)} m)`}</Txt>
      {/* total soil pressure under the base (envelope along the edge) */}
      <g>
        <polygon
          points={`${x0},${yPress} ${pressPts[0][0]},${pressPts[0][1]} ${pressPts[1][0]},${pressPts[1][1]} ${x0 + w},${yPress}`}
          fill={COLOR.pressure} opacity={0.25} stroke={COLOR.pressure} strokeWidth={1}
        />
        <Txt x={x0 + 4} y={Math.max(yPress + 12, pressPts[0][1] + 12)} anchor="start" size={10} color={COLOR.pressure} bold>{num(pLo, 0)} kPa</Txt>
        <Txt x={x0 + w - 4} y={Math.max(yPress + 12, pressPts[1][1] + 12)} anchor="end" size={10} color={COLOR.pressure} bold>{num(pHi, 0)} kPa</Txt>
        <Txt x={cxm} y={yPress + 86} size={10} color={COLOR.dim}>
          {`Total soil pressure along one edge, combination ${i + 1} (min ${num(pMin, 0)}, max ${num(pMax, 0)} kPa at the corners)`}
        </Txt>
      </g>
    </svg>
  );
}

export const sectionLegend = (input: PadInput, dir: 'X' | 'Y') => [
  { color: dir === 'X' ? COLOR.barX : COLOR.barY, text: `${dir} bars (in plane) HD${num(dir === 'X' ? input.dbx : input.dby, 0)} @ ${num(dir === 'X' ? input.sx : input.sy, 0)}` },
  { color: dir === 'X' ? COLOR.barY : COLOR.barX, text: `${dir === 'X' ? 'Y' : 'X'} bars (dots)` },
  { color: COLOR.pressure, text: 'total soil pressure' },
];

// ---------------------------------------------------------------------------
// Net shear force and bending moment along the pad axis
// ---------------------------------------------------------------------------

export type DiagramQuantity = 'V' | 'M';

export function DiagramChart({
  d, quantity, span, col, title,
}: { d: StripDiagram; quantity: DiagramQuantity; span: number; col: number; title: string }) {
  const W = 320;
  const H = 190;
  const l = 44;
  const r = 12;
  const t = 26;
  const b = 28;
  const vals = quantity === 'V' ? d.V : d.M;
  const lo = Math.min(0, ...vals);
  const hi = Math.max(0, ...vals);
  const range = hi - lo || 1;
  const xp = (x: number) => l + ((x + span / 2) / span) * (W - l - r);
  // sagging +ve plotted downwards for M, up for V
  const yp = (v: number) => (quantity === 'M' ? t + ((v - lo) / range) * (H - t - b) : t + ((hi - v) / range) * (H - t - b));
  const color = quantity === 'V' ? COLOR.shear : COLOR.moment;
  const path = d.x.map((x, k) => `${k === 0 ? 'M' : 'L'}${xp(x).toFixed(1)},${yp(vals[k]).toFixed(1)}`).join(' ');
  const zeroY = yp(0);
  const fillPath = `${path} L${xp(d.x[d.x.length - 1]).toFixed(1)},${zeroY.toFixed(1)} L${xp(d.x[0]).toFixed(1)},${zeroY.toFixed(1)} Z`;
  const iMax = vals.reduce((a, v, k) => (Math.abs(v) > Math.abs(vals[a]) ? k : a), 0);
  const unit = quantity === 'V' ? 'kN' : 'kNm';
  return (
    <svg className="bf-svg" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={title}>
      <Txt x={W / 2} y={14} size={11} bold>{title}</Txt>
      <rect x={xp(-col / 2)} y={t} width={xp(col / 2) - xp(-col / 2)} height={H - t - b} fill="#9aa3b0" opacity={0.25} />
      <line x1={l} y1={zeroY} x2={W - r} y2={zeroY} stroke={COLOR.dim} strokeWidth={1} />
      <path d={fillPath} fill={color} opacity={0.18} />
      <path d={path} fill="none" stroke={color} strokeWidth={1.6} />
      <circle cx={xp(d.x[iMax])} cy={yp(vals[iMax])} r={3} fill={color} />
      <Txt x={xp(d.x[iMax])} y={yp(vals[iMax]) + (vals[iMax] >= 0 === (quantity === 'V') ? -7 : 14)} size={10} color={color} bold>{`${num(vals[iMax], 0)} ${unit}`}</Txt>
      <Txt x={l} y={H - 10} anchor="start" size={9} color={COLOR.dim}>{`-${num(span / 2)} m`}</Txt>
      <Txt x={W - r} y={H - 10} anchor="end" size={9} color={COLOR.dim}>{`+${num(span / 2)} m`}</Txt>
      <Txt x={W / 2} y={H - 10} size={9} color={COLOR.dim}>column zone shaded</Txt>
    </svg>
  );
}
