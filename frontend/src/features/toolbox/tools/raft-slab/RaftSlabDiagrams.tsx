// SVG drawings for the raft slab tool:
//   PlanChart     raft plan to scale: edge beams, rib grid, the long and short rib strips analysed,
//                 heave zone width e
//   SectionChart  rib T-section and edge beam to scale: slab, web, top / bottom bars, mesh, stirrup,
//                 cover and the main dimensions
//   StripChart    bending moment, shear force, deflection or soil pressure along one rib strip,
//                 like the 12 diagrams under the workbook calc (sagging +ve)
// Colours follow the other toolbox drawings: loads red, supports blue, results green.

import type { ReactNode } from 'react';

import type { CaseResult, RaftInput, RaftResult } from './raftSlabCalc.ts';

export const COLOR = {
  concrete: '#d9dde3',
  concreteLine: '#4b5563',
  rib: '#9aa3b0',
  edge: '#6b7280',
  bar: '#1f2937',
  barTop: '#c02814',
  mesh: '#2563eb',
  stirrup: '#2563eb',
  dim: '#6b7280',
  longStrip: '#2563eb',
  shortStrip: '#f06e00',
  zone: '#7c3aed',
  moment: '#1f4e79',
  shear: '#c00000',
  defl: '#548235',
  pressure: '#7c3aed',
};

const num = (v: number) => String(Number(v.toFixed(2)));
const num1 = (v: number) => String(Number(v.toFixed(1)));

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

// ---------------------------------------------------------------------------
// Plan
// ---------------------------------------------------------------------------

export function PlanChart({ input, result }: { input: RaftInput; result: RaftResult }) {
  const { L, s, ebw } = input;
  const B = result.derived.B;
  const W = 640;
  const padL = 40;
  const padR = 30;
  const padT = 22;
  const padB = 46;
  const sc = Math.min((W - padL - padR) / L, 300 / B);
  const w = sc * L;
  const h = sc * B;
  const H = padT + h + padB;
  const x0 = (W - w) / 2;
  const y0 = padT;
  const eb = Math.max(sc * ebw / 1000, 2);
  const ribPx = sc * s;
  const nx = ribPx >= 3 ? Math.floor(L / s - 1e-9) : 0;
  const ny = ribPx >= 3 ? Math.floor(B / s - 1e-9) : 0;
  const cLong = result.cases[0];
  const e = cLong.e;
  const eShort = result.cases[2].e;
  const stripW = Math.max(ribPx, 3);
  const midY = y0 + h / 2;
  const midX = x0 + w / 2;

  return (
    <svg className="bf-svg" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Raft plan with rib strips">
      <rect x={x0} y={y0} width={w} height={h} fill={COLOR.concrete} stroke={COLOR.concreteLine} strokeWidth={1.2} />
      <g stroke={COLOR.rib} strokeWidth={1}>
        {Array.from({ length: nx }, (_, k) => {
          const px = x0 + (k + 1) * ribPx;
          return <line key={`vx${k}`} x1={px} y1={y0} x2={px} y2={y0 + h} />;
        })}
        {Array.from({ length: ny }, (_, k) => {
          const py = y0 + (k + 1) * ribPx;
          return <line key={`hy${k}`} x1={x0} y1={py} x2={x0 + w} y2={py} />;
        })}
      </g>
      {/* edge beams */}
      <rect x={x0 + eb / 2} y={y0 + eb / 2} width={w - eb} height={h - eb} fill="none" stroke={COLOR.edge} strokeWidth={eb} opacity={0.55} />
      {/* heave zone e, centre-heave case */}
      {sc * e * 2 < Math.min(w, h) && (
        <rect
          x={x0 + sc * eShort} y={y0 + sc * eShort} width={w - 2 * sc * eShort} height={h - 2 * sc * eShort}
          fill="none" stroke={COLOR.zone} strokeWidth={1} strokeDasharray="5 3"
        />
      )}
      {/* strips analysed */}
      <rect x={x0} y={midY - stripW / 2} width={w} height={stripW} fill={COLOR.longStrip} opacity={0.28} stroke={COLOR.longStrip} strokeWidth={1} />
      <rect x={midX - stripW / 2} y={y0} width={stripW} height={h} fill={COLOR.shortStrip} opacity={0.28} stroke={COLOR.shortStrip} strokeWidth={1} />

      {/* dimensions */}
      <Dim x1={x0} y1={y0 + h + 14} x2={x0 + w} y2={y0 + h + 14} />
      <Txt x={x0 + w / 2} y={y0 + h + 28} size={11}>L = {num(L)} m (long strip)</Txt>
      <Dim x1={x0 - 14} y1={y0} x2={x0 - 14} y2={y0 + h} />
      <Txt x={x0 - 18} y={y0 + h / 2} size={11} rotate={-90}>B = {num(B)} m (short strip)</Txt>
      <Txt x={x0 + w / 2} y={y0 + h + 42} size={10} color={COLOR.dim}>
        ribs at s = {num(s)} m both ways; edge beam {num(ebw)} mm; dashed line = heave zone e = {num(eShort)} m (centre heave, short direction)
      </Txt>
      <Txt x={x0 + 6} y={midY - stripW / 2 - 4} anchor="start" size={10} color={COLOR.longStrip} bold>Long rib strip</Txt>
      <Txt x={midX + stripW / 2 + 4} y={y0 + 12} anchor="start" size={10} color={COLOR.shortStrip} bold>Short rib strip</Txt>
    </svg>
  );
}

export const planLegend = (input: RaftInput, result: RaftResult) => [
  { color: COLOR.longStrip, text: `long strip, L = ${num(input.L)} m` },
  { color: COLOR.shortStrip, text: `short strip, B = ${num(result.derived.B)} m` },
  { color: COLOR.zone, text: 'heave zone e' },
  { color: COLOR.edge, text: 'edge beam' },
];

// ---------------------------------------------------------------------------
// Section
// ---------------------------------------------------------------------------

function Bars({
  n, dia, xc, y, bw, sc, color,
}: { n: number; dia: number; xc: number; y: number; bw: number; sc: number; color: string }) {
  const side = 30;
  const count = Math.max(0, Math.round(n));
  const pitch = count > 1 ? Math.max((bw - 2 * side - dia) / (count - 1), 0) : 0;
  return (
    <>
      {Array.from({ length: count }, (_, k) => (
        <circle
          key={k} cx={xc + (k - (count - 1) / 2) * pitch * sc} cy={y} r={Math.max(sc * dia / 2, 2)}
          fill={color} stroke={COLOR.bar} strokeWidth={0.6}
        />
      ))}
    </>
  );
}

export function SectionChart({ input, result }: { input: RaftInput; result: RaftResult }) {
  const { t, D, bw, ebw, ebd, covTop, covBot, HDt, HDb, nTop, nBot, stirDia } = input;
  const { bf } = result.derived;
  const W = 640;
  const sc = Math.min(330 / Math.max(bf, ebw), 230 / Math.max(D, ebd));
  const ox = 70;
  const oy = 28;
  const H = Math.ceil(oy + sc * Math.max(D, ebd) + 76);
  const cx = ox + sc * bf / 2;
  const web = { x: cx - sc * bw / 2, y: oy + sc * t, w: sc * bw, h: sc * (D - t) };
  const ebX = ox + sc * bf + 70;
  const dTop = result.capCentre.d;
  const dBot = result.capEdge.d;

  return (
    <svg className="bf-svg" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Rib T-section and edge beam">
      {/* T-section: flange then web */}
      <rect x={ox} y={oy} width={sc * bf} height={sc * t} fill={COLOR.concrete} stroke={COLOR.concreteLine} strokeWidth={1.2} />
      <rect x={web.x} y={web.y} width={web.w} height={web.h} fill={COLOR.concrete} stroke={COLOR.concreteLine} strokeWidth={1.2} />
      <line x1={web.x + 0.6} y1={web.y} x2={web.x + web.w - 0.6} y2={web.y} stroke={COLOR.concrete} strokeWidth={2} />
      {/* mesh at mid slab depth */}
      <line x1={ox + 4} y1={oy + sc * t / 2} x2={ox + sc * bf - 4} y2={oy + sc * t / 2} stroke={COLOR.mesh} strokeWidth={1.4} strokeDasharray="6 3" />
      {/* stirrup */}
      {stirDia > 0 && (
        <rect
          x={web.x + sc * 30 - sc * stirDia / 2} y={oy + sc * covTop - sc * stirDia / 2}
          width={web.w - 2 * (sc * 30 - sc * stirDia / 2)} height={sc * (D - covTop - covBot + stirDia)}
          fill="none" stroke={COLOR.stirrup} strokeWidth={Math.max(sc * stirDia, 1.2)} rx={3}
        />
      )}
      {/* bars */}
      <Bars n={nTop} dia={HDt} xc={cx} y={oy + sc * (covTop + HDt / 2)} bw={bw} sc={sc} color={COLOR.barTop} />
      <Bars n={nBot} dia={HDb} xc={cx} y={oy + sc * (D - covBot - HDb / 2)} bw={bw} sc={sc} color={COLOR.bar} />

      {/* dimensions: bf, t, bw, D, d */}
      <Dim x1={ox} y1={oy - 12} x2={ox + sc * bf} y2={oy - 12} />
      <Txt x={ox + sc * bf / 2} y={oy - 16} size={10}>b_f = {num(bf)} mm (flange, min(s, b_w + 16t))</Txt>
      <Dim x1={ox - 12} y1={oy} x2={ox - 12} y2={oy + sc * t} />
      <Txt x={ox - 16} y={oy + sc * t / 2} size={10} rotate={-90}>t = {num(t)}</Txt>
      <Dim x1={web.x} y1={oy + sc * D + 14} x2={web.x + web.w} y2={oy + sc * D + 14} />
      <Txt x={cx} y={oy + sc * D + 28} size={10}>b_w = {num(bw)} mm</Txt>
      <Dim x1={ox + sc * bf + 14} y1={oy} x2={ox + sc * bf + 14} y2={oy + sc * D} />
      <Txt x={ox + sc * bf + 10} y={oy + sc * D / 2} size={10} rotate={-90}>D = {num(D)} mm</Txt>
      {/* labels */}
      <line
        x1={cx} y1={oy + sc * (covTop + HDt / 2)} x2={web.x + web.w + 8} y2={oy + sc * t + 14}
        stroke={COLOR.barTop} strokeWidth={0.8}
      />
      <Txt x={web.x + web.w + 10} y={oy + sc * t + 17} anchor="start" size={10} color={COLOR.barTop}>
        {nTop}-HD{num(HDt)} top, d = {num1(dTop)} mm
      </Txt>
      <Txt x={web.x + web.w + 6} y={oy + sc * (D - covBot - HDb / 2) + 3} anchor="start" size={10}>
        {nBot}-HD{num(HDb)} bottom, d = {num1(dBot)} mm
      </Txt>
      <Txt x={ox + 6} y={oy + sc * t / 2 - 4} anchor="start" size={10} color={COLOR.mesh}>SE{input.mesh} mesh</Txt>
      {stirDia > 0 && (
        <Txt x={web.x - 6} y={oy + sc * D * 0.55} anchor="end" size={10} color={COLOR.stirrup}>
          R{num(stirDia)} @ {num(input.stirSp)}
        </Txt>
      )}

      {/* edge beam */}
      <rect x={ebX} y={oy} width={sc * ebw} height={sc * ebd} fill={COLOR.concrete} stroke={COLOR.concreteLine} strokeWidth={1.2} />
      <Dim x1={ebX} y1={oy + sc * ebd + 14} x2={ebX + sc * ebw} y2={oy + sc * ebd + 14} />
      <Txt x={ebX + sc * ebw / 2} y={oy + sc * ebd + 28} size={10}>{num(ebw)} mm</Txt>
      <Dim x1={ebX + sc * ebw + 14} y1={oy} x2={ebX + sc * ebw + 14} y2={oy + sc * ebd} />
      <Txt x={ebX + sc * ebw + 10} y={oy + sc * ebd / 2} size={10} rotate={-90}>{num(ebd)} mm</Txt>
      <Txt x={ebX + sc * ebw / 2} y={oy - 16} size={10} bold>Edge beam</Txt>
      <Txt x={ox} y={H - 22} anchor="start" size={10} color={COLOR.dim}>
        Rib T-section to scale (sagging: flange in compression).
      </Txt>
      <Txt x={ox} y={H - 8} anchor="start" size={10} color={COLOR.dim}>
        Hogging uses the web width b_w with the top bar and mesh.
      </Txt>
    </svg>
  );
}

export const sectionLegend = (input: RaftInput) => [
  { color: COLOR.barTop, text: `top bar ${input.nTop}-HD${num(input.HDt)} + mesh` },
  { color: COLOR.bar, text: `bottom bar ${input.nBot}-HD${num(input.HDb)}` },
  { color: COLOR.mesh, text: `SE${input.mesh} mesh` },
];

// ---------------------------------------------------------------------------
// Strip diagrams
// ---------------------------------------------------------------------------

function niceStep(range: number, target = 4): number {
  if (!(range > 0)) return 1;
  const raw = range / target;
  const pow = 10 ** Math.floor(Math.log10(raw));
  const f = raw / pow;
  const nice = f < 1.5 ? 1 : f < 3.5 ? 2 : f < 7.5 ? 5 : 10;
  return nice * pow;
}

export type StripQuantity = 'M' | 'V' | 'vRel' | 'p';

export const QUANTITY: Record<StripQuantity, { title: string; unit: string; color: string }> = {
  M: { title: 'Bending moment', unit: 'kNm', color: COLOR.moment },
  V: { title: 'Shear force', unit: 'kN', color: COLOR.shear },
  vRel: { title: 'Deflection rel. to ends', unit: 'mm', color: COLOR.defl },
  p: { title: 'Soil pressure', unit: 'kPa', color: COLOR.pressure },
};

export function StripChart({ c, quantity, caption }: { c: CaseResult; quantity: StripQuantity; caption?: string }) {
  const q = QUANTITY[quantity];
  const xs = c.out.x;
  const ys = c.out[quantity];
  const W = 380;
  const H = 190;
  const m = { l: 44, r: 12, t: 24, b: 28 };
  const L = c.len;
  let lo = Math.min(0, ...ys);
  let hi = Math.max(0, ...ys);
  if (hi - lo < 1e-9) { lo -= 1; hi += 1; }
  const step = niceStep(hi - lo);
  lo = Math.floor(lo / step - 1e-9) * step;
  hi = Math.ceil(hi / step + 1e-9) * step;
  const X = (x: number) => m.l + (x / L) * (W - m.l - m.r);
  const Y = (y: number) => m.t + (1 - (y - lo) / (hi - lo)) * (H - m.t - m.b);
  const yTicks: number[] = [];
  for (let v = lo; v <= hi + step * 1e-6; v += step) yTicks.push(Math.abs(v) < step * 1e-9 ? 0 : v);
  const xStep = niceStep(L, 5);
  const xTicks: number[] = [];
  for (let v = 0; v <= L + xStep * 1e-6; v += xStep) xTicks.push(v);

  const path = xs.map((x, k) => `${k === 0 ? 'M' : 'L'}${X(x).toFixed(1)},${Y(ys[k]).toFixed(1)}`).join(' ');
  const area = `${path} L${X(xs[xs.length - 1]).toFixed(1)},${Y(0).toFixed(1)} L${X(xs[0]).toFixed(1)},${Y(0).toFixed(1)} Z`;

  // label the extreme values (largest magnitude each side of zero)
  let iMax = 0; let iMin = 0;
  ys.forEach((v, k) => { if (v > ys[iMax]) iMax = k; if (v < ys[iMin]) iMin = k; });
  const labels: number[] = [];
  const span = hi - lo;
  if (ys[iMax] > 0.05 * span) labels.push(iMax);
  if (ys[iMin] < -0.05 * span) labels.push(iMin);

  return (
    <svg className="bf-svg" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${q.title}, ${c.name}`}>
      <text x={m.l} y={13} fontSize={10.5} fontWeight={600} fill="currentColor">{caption ?? c.name}: {q.title} ({q.unit})</text>
      {yTicks.map((v) => (
        <g key={`y${v}`}>
          <line x1={m.l} x2={W - m.r} y1={Y(v)} y2={Y(v)} stroke={v === 0 ? COLOR.dim : 'var(--sx-grid)'} strokeWidth={v === 0 ? 1.2 : 0.7} />
          <text x={m.l - 5} y={Y(v) + 3} fontSize={9} textAnchor="end" fill="var(--sx-fg-muted)">{num(v)}</text>
        </g>
      ))}
      {xTicks.map((v) => (
        <g key={`x${v}`}>
          <line x1={X(v)} x2={X(v)} y1={H - m.b} y2={H - m.b + 3} stroke={COLOR.dim} />
          <text x={X(v)} y={H - m.b + 13} fontSize={9} textAnchor="middle" fill="var(--sx-fg-muted)">{num(v)}</text>
        </g>
      ))}
      <text x={W - m.r} y={H - 3} fontSize={9} textAnchor="end" fill="var(--sx-fg-muted)">x (m)</text>
      <path d={area} fill={q.color} opacity={0.12} />
      <path d={path} fill="none" stroke={q.color} strokeWidth={1.6} strokeLinejoin="round" />
      {labels.map((k) => (
        <g key={k}>
          <circle cx={X(xs[k])} cy={Y(ys[k])} r={2.6} fill={q.color} />
          <Txt
            x={X(xs[k]) + (X(xs[k]) < (m.l + W - m.r) / 2 ? 7 : -7)}
            y={Y(ys[k]) + 3}
            anchor={X(xs[k]) < (m.l + W - m.r) / 2 ? 'start' : 'end'}
            size={9.5} color={q.color} bold
          >
            {num1(ys[k])} @ {num1(xs[k])} m
          </Txt>
        </g>
      ))}
    </svg>
  );
}
