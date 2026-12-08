// SVG drawings for the bolt connection tool. Every drawing is to scale (one scale per drawing):
//
//   Fin plate    FinLongitudinal   elevation along the supported beam: supporting member, fin plate, bolts
//                FinCross          section A-A through the first bolt column, looking at the support
//   Beam splice  SpliceLongitudinal elevation along the beam: flange plates, web plate, bolt grids
//                SpliceCross       section through the flange bolt row: flange, web and bolts
//
// Colours: beam grey, plates blue, bolts dark blue, welds red. Text and dimension lines use
// currentColor so the drawings follow the page theme.

import type { ReactNode } from 'react';

import type { FinGeometry, SecDims, SpliceGeometry } from './boltCalc';

const COLOR = {
  beam: '#4b5563',
  beamFill: '#9ca3af',
  plate: '#2563eb',
  bolt: '#1e3a5f',
  weld: '#c02814',
  support: '#6b7280',
};

const FONT = 9.5;
const W = 620;
const PAD = 18;
const MAX_H = 540;

const n1 = (v: number) => String(Number(v.toFixed(1)));

// ---------------------------------------------------------------------------
// Drawing frame: world (mm, y up) to screen
// ---------------------------------------------------------------------------

interface Box { x0: number; x1: number; y0: number; y1: number }

interface Margin { t: number; b: number; l: number; r: number }

/**
 * Scale a drawing so that its content box fits W wide and MAX_H high, with a pixel margin on each
 * side for dimensions and labels (those are placed in pixels, so they stay clear at any scale).
 */
function useFrame(box: Box, m: Margin) {
  const bw = box.x1 - box.x0;
  const bh = box.y1 - box.y0;
  const s = Math.min((W - 2 * PAD - m.l - m.r) / bw, (MAX_H - 2 * PAD - m.t - m.b) / bh);
  const H = bh * s + 2 * PAD + m.t + m.b;
  const ox = PAD + m.l + ((W - 2 * PAD - m.l - m.r) - bw * s) / 2;
  const X = (x: number) => ox + (x - box.x0) * s;
  const Y = (y: number) => PAD + m.t + (box.y1 - y) * s;
  const L = (mm: number) => mm * s;
  return { s, H, X, Y, L };
}

type Frame = ReturnType<typeof useFrame>;

// ---------------------------------------------------------------------------
// Small drawing parts
// ---------------------------------------------------------------------------

function Rect({
  f, x0, x1, y0, y1, fill, stroke, opacity = 0.35, dash, width = 1,
}: {
  f: Frame; x0: number; x1: number; y0: number; y1: number;
  fill: string; stroke: string; opacity?: number; dash?: string; width?: number;
}) {
  return (
    <rect
      x={f.X(Math.min(x0, x1))} y={f.Y(Math.max(y0, y1))}
      width={f.L(Math.abs(x1 - x0))} height={f.L(Math.abs(y1 - y0))}
      fill={fill} fillOpacity={opacity} stroke={stroke} strokeWidth={width} strokeDasharray={dash}
    />
  );
}

function Txt({
  x, y, children, anchor = 'middle', size = FONT, color, rotate, bold,
}: {
  x: number; y: number; children: ReactNode; anchor?: 'start' | 'middle' | 'end';
  size?: number; color?: string; rotate?: number; bold?: boolean;
}) {
  return (
    <text
      x={x} y={y} textAnchor={anchor} fontSize={size} fill={color ?? 'currentColor'}
      fontWeight={bold ? 600 : 400}
      transform={rotate ? `rotate(${rotate} ${x} ${y})` : undefined}
    >
      {children}
    </text>
  );
}

/** Horizontal dimension at screen height y with extension lines up (dir -1) or down (dir 1) from yRef. */
function DimH({
  x1, x2, y, yRef, label, size = FONT - 1,
}: { x1: number; x2: number; y: number; yRef: number; label: string; size?: number }) {
  const lo = Math.min(x1, x2);
  const hi = Math.max(x1, x2);
  const dir = y >= yRef ? 1 : -1;
  return (
    <g stroke="currentColor" strokeWidth={0.7} opacity={0.85}>
      <line x1={x1} y1={yRef} x2={x1} y2={y + dir * 3} strokeDasharray="2 2" opacity={0.5} />
      <line x1={x2} y1={yRef} x2={x2} y2={y + dir * 3} strokeDasharray="2 2" opacity={0.5} />
      <line x1={lo} y1={y} x2={hi} y2={y} />
      <line x1={x1 - 2.5} y1={y + 2.5} x2={x1 + 2.5} y2={y - 2.5} />
      <line x1={x2 - 2.5} y1={y + 2.5} x2={x2 + 2.5} y2={y - 2.5} />
      <text x={(lo + hi) / 2} y={y + (dir > 0 ? 10 : -3)} textAnchor="middle" fontSize={size} fill="currentColor" stroke="none">
        {label}
      </text>
    </g>
  );
}

/** Vertical dimension at screen x with extension lines from xRef. */
function DimV({
  y1, y2, x, xRef, label, size = FONT - 1,
}: { y1: number; y2: number; x: number; xRef: number; label: string; size?: number }) {
  const lo = Math.min(y1, y2);
  const hi = Math.max(y1, y2);
  const dir = x >= xRef ? 1 : -1;
  return (
    <g stroke="currentColor" strokeWidth={0.7} opacity={0.85}>
      <line x1={xRef} y1={y1} x2={x + dir * 3} y2={y1} strokeDasharray="2 2" opacity={0.5} />
      <line x1={xRef} y1={y2} x2={x + dir * 3} y2={y2} strokeDasharray="2 2" opacity={0.5} />
      <line x1={x} y1={lo} x2={x} y2={hi} />
      <line x1={x - 2.5} y1={y1 + 2.5} x2={x + 2.5} y2={y1 - 2.5} />
      <line x1={x - 2.5} y1={y2 + 2.5} x2={x + 2.5} y2={y2 - 2.5} />
      <text
        x={x + (dir > 0 ? 9 : -4)} y={(lo + hi) / 2} fontSize={size} fill="currentColor" stroke="none"
        textAnchor="middle" transform={`rotate(-90 ${x + (dir > 0 ? 9 : -4)} ${(lo + hi) / 2})`}
      >
        {label}
      </text>
    </g>
  );
}

/** Bolt seen end on: hexagonal head, shank circle and centre cross. */
function BoltFace({ f, x, y, df }: { f: Frame; x: number; y: number; df: number }) {
  const cx = f.X(x);
  const cy = f.Y(y);
  const R = f.L(df * 0.95);
  const hex = Array.from({ length: 6 }, (_, i) => {
    const a = (Math.PI / 3) * i + Math.PI / 6;
    return `${cx + R * Math.cos(a)},${cy + R * Math.sin(a)}`;
  }).join(' ');
  return (
    <g>
      <polygon points={hex} fill={COLOR.bolt} fillOpacity={0.12} stroke={COLOR.bolt} strokeWidth={1} />
      <circle cx={cx} cy={cy} r={f.L(df / 2)} fill="none" stroke={COLOR.bolt} strokeWidth={0.9} />
      <line x1={cx - R * 1.15} y1={cy} x2={cx + R * 1.15} y2={cy} stroke={COLOR.bolt} strokeWidth={0.5} strokeDasharray="5 1.5 1 1.5" />
      <line x1={cx} y1={cy - R * 1.15} x2={cx} y2={cy + R * 1.15} stroke={COLOR.bolt} strokeWidth={0.5} strokeDasharray="5 1.5 1 1.5" />
    </g>
  );
}

/**
 * Bolt cut along its axis. Axis runs along `axis`; the shank spans from `from` to `to`
 * (world mm along the axis), head on the `from` side, nut on the `to` side.
 */
function BoltSide({
  f, axis, at, from, to, df, headSide = 'from',
}: {
  f: Frame; axis: 'x' | 'y'; at: number; from: number; to: number; df: number; headSide?: 'from' | 'to';
}) {
  const head = df * 0.65;
  const nut = df * 0.8;
  const across = df * 0.75;
  const parts: { a0: number; a1: number; half: number }[] = [
    { a0: Math.min(from, to), a1: Math.max(from, to), half: df / 2 },
  ];
  const lo = Math.min(from, to);
  const hi = Math.max(from, to);
  const headAtLo = (headSide === 'from') === (from <= to);
  parts.push(headAtLo ? { a0: lo - head, a1: lo, half: across } : { a0: hi, a1: hi + head, half: across });
  parts.push(headAtLo ? { a0: hi, a1: hi + nut, half: across } : { a0: lo - nut, a1: lo, half: across });
  parts[0] = { a0: lo, a1: hi + (headAtLo ? 3 : 0), half: df / 2 };
  return (
    <g fill={COLOR.bolt} fillOpacity={0.3} stroke={COLOR.bolt} strokeWidth={1}>
      {parts.map((p, i) =>
        axis === 'x' ? (
          <rect key={i} x={f.X(p.a0)} y={f.Y(at + p.half)} width={f.L(p.a1 - p.a0)} height={f.L(2 * p.half)} />
        ) : (
          <rect key={i} x={f.X(at - p.half)} y={f.Y(p.a1)} width={f.L(2 * p.half)} height={f.L(p.a1 - p.a0)} />
        ),
      )}
    </g>
  );
}

/** Zigzag break line at world x, from y0 to y1. */
function Break({ f, x, y0, y1 }: { f: Frame; x: number; y0: number; y1: number }) {
  const top = f.Y(y1);
  const bot = f.Y(y0);
  const cx = f.X(x);
  const pts: string[] = [];
  const steps = Math.max(2, Math.round((bot - top) / 10));
  for (let i = 0; i <= steps; i += 1) pts.push(`${cx + (i % 2 === 0 ? -3 : 3)},${top + ((bot - top) * i) / steps}`);
  return <polyline points={pts.join(' ')} fill="none" stroke="currentColor" strokeWidth={0.8} opacity={0.7} />;
}

const Svg = ({ f, label, children }: { f: Frame; label: string; children: ReactNode }) => (
  <svg className="bf-svg" viewBox={`0 0 ${W} ${f.H}`} role="img" aria-label={label}>
    {children}
  </svg>
);

/** Weld symbol: a small filled triangle at a plate edge. */
function Fillet({ f, x, y, size, dirX, dirY }: { f: Frame; x: number; y: number; size: number; dirX: number; dirY: number }) {
  const cx = f.X(x);
  const cy = f.Y(y);
  const s = f.L(size);
  return (
    <polygon
      points={`${cx},${cy} ${cx + dirX * s},${cy} ${cx},${cy - dirY * s}`}
      fill={COLOR.weld} fillOpacity={0.55} stroke={COLOR.weld} strokeWidth={0.8}
    />
  );
}

// ---------------------------------------------------------------------------
// Section outlines drawn end on (flanges and web)
// ---------------------------------------------------------------------------

/** I or channel cut across its axis, web centre at z = zc. Channel flanges point toward -z. */
function EndSection({
  f, s, zc, yc = 0, fill, stroke, opacity, dash,
}: { f: Frame; s: SecDims; zc: number; yc?: number; fill: string; stroke: string; opacity: number; dash?: string }) {
  const h = s.d / 2;
  const channel = s.family === 'PFC';
  const z0 = channel ? zc - s.tw / 2 - s.b + s.tw : zc - s.b / 2;
  const z1 = channel ? zc + s.tw / 2 : zc + s.b / 2;
  const props = { f, fill, stroke, opacity, dash };
  return (
    <g>
      <Rect {...props} x0={z0} x1={z1} y0={yc + h - s.tf} y1={yc + h} />
      <Rect {...props} x0={z0} x1={z1} y0={yc - h} y1={yc - h + s.tf} />
      <Rect {...props} x0={zc - s.tw / 2} x1={zc + s.tw / 2} y0={yc - h + s.tf} y1={yc + h - s.tf} />
    </g>
  );
}

// ---------------------------------------------------------------------------
// Fin plate: longitudinal section (elevation)
// ---------------------------------------------------------------------------

/**
 * Where the supported beam is deeper than the clear depth between the supporting member's flanges
 * its flanges are coped back (and the web notched to clear them) so that only the web reaches the fin plate.
 */
function finCope(beam: SecDims, sup: SecDims) {
  const channel = sup.family === 'PFC';
  const coped = !channel && beam.d / 2 > sup.d / 2 - sup.tf;
  const len = coped ? Math.max(sup.b / 2 - sup.tw / 2 + 10, 0) : 0;
  const webHalf = coped ? Math.min((beam.d - 2 * beam.tf) / 2, sup.d / 2 - sup.tf - 5) : (beam.d - 2 * beam.tf) / 2;
  return { coped, len, webHalf };
}

export function FinLongitudinal({ geo }: { geo: FinGeometry }) {
  const { beam, sup, gap, t, hp, Lp, bolts, nr, nc, p, g, a1, e1, e2, ex, df, dh } = geo;
  const hw = beam.d - 2 * beam.tf;
  const { coped, len: cope, webHalf } = finCope(beam, sup);
  const xc = coped ? Math.max(cope, gap) : gap; // flanges start here
  const xR = Math.max(Lp, xc) + Math.max(70, 0.3 * Lp);
  const channel = sup.family === 'PFC';
  const supLeft = channel ? -sup.b : -sup.tw / 2 - sup.b / 2;
  // the supporting member is cut short (break lines) so a deep member does not shrink the beam
  const tall = Math.max(beam.d / 2, hp / 2) + 50;
  const supCut = sup.d / 2 > tall;
  const supH = Math.min(sup.d / 2, tall);

  const box: Box = { x0: Math.min(supLeft, -30), x1: xR, y0: -tall, y1: tall };
  const f = useFrame(box, { t: 60, b: coped ? 76 : 58, l: 70, r: 16 });
  const { X, Y } = f;
  const xs = [a1, ...(nc > 1 ? [a1 + g] : [])];
  const dimY = (Y(-tall) + 22);
  const dimY2 = (Y(-tall) + 40);

  return (
    <Svg f={f} label="Fin plate connection, longitudinal section">
      {/* supporting member, end on, behind the plate */}
      <g>
        {!supCut && (
          <>
            <Rect f={f} x0={supLeft} x1={channel ? 0 : supLeft + sup.b} y0={sup.d / 2 - sup.tf} y1={sup.d / 2} fill={COLOR.support} stroke={COLOR.support} opacity={0.28} />
            <Rect f={f} x0={supLeft} x1={channel ? 0 : supLeft + sup.b} y0={-sup.d / 2} y1={-sup.d / 2 + sup.tf} fill={COLOR.support} stroke={COLOR.support} opacity={0.28} />
          </>
        )}
        <Rect f={f} x0={-sup.tw} x1={0} y0={-(supCut ? supH : sup.d / 2 - sup.tf)} y1={supCut ? supH : sup.d / 2 - sup.tf} fill={COLOR.support} stroke={COLOR.support} opacity={0.4} />
        {supCut && (
          <>
            <line x1={X(-sup.tw) - 8} y1={Y(supH)} x2={X(0) + 8} y2={Y(supH)} stroke="currentColor" strokeWidth={0.8} strokeDasharray="5 2" />
            <line x1={X(-sup.tw) - 8} y1={Y(-supH)} x2={X(0) + 8} y2={Y(-supH)} stroke="currentColor" strokeWidth={0.8} strokeDasharray="5 2" />
          </>
        )}
        <Txt x={X(-sup.tw) - 6} y={Y(-supH) + 14} anchor="end" size={FONT - 1}>{`Supporting ${sup.name}`}</Txt>
      </g>

      {/* supported beam */}
      <Rect f={f} x0={xc} x1={xR} y0={beam.d / 2 - beam.tf} y1={beam.d / 2} fill={COLOR.beamFill} stroke={COLOR.beam} />
      <Rect f={f} x0={xc} x1={xR} y0={-beam.d / 2} y1={-beam.d / 2 + beam.tf} fill={COLOR.beamFill} stroke={COLOR.beam} />
      <Rect f={f} x0={xc} x1={xR} y0={-hw / 2} y1={hw / 2} fill={COLOR.beamFill} stroke={COLOR.beam} opacity={0.14} />
      {coped && xc > gap && (
        <Rect f={f} x0={gap} x1={xc} y0={-webHalf} y1={webHalf} fill={COLOR.beamFill} stroke={COLOR.beam} opacity={0.14} />
      )}
      <Break f={f} x={xR} y0={-beam.d / 2} y1={beam.d / 2} />

      {/* fin plate in front of the web */}
      <Rect f={f} x0={0} x1={Lp} y0={-hp / 2} y1={hp / 2} fill={COLOR.plate} stroke={COLOR.plate} opacity={0.22} width={1.4} />
      <Fillet f={f} x={0} y={hp / 2} size={Math.max(6, t * 0.8)} dirX={-1} dirY={-1} />
      <Fillet f={f} x={0} y={-hp / 2} size={Math.max(6, t * 0.8)} dirX={-1} dirY={1} />

      {/* bolts */}
      {bolts.map((b, i) => (
        <BoltFace key={i} f={f} x={b.x} y={b.y} df={df} />
      ))}
      <circle cx={X(ex)} cy={Y(0)} r={3} fill="none" stroke={COLOR.weld} strokeWidth={1.2} />
      <line x1={X(ex) - 6} y1={Y(0)} x2={X(ex) + 6} y2={Y(0)} stroke={COLOR.weld} strokeWidth={1} />
      <line x1={X(ex)} y1={Y(0) - 6} x2={X(ex)} y2={Y(0) + 6} stroke={COLOR.weld} strokeWidth={1} />

      {/* section A-A mark through the first bolt column */}
      <g stroke="currentColor" strokeWidth={0.8} opacity={0.75}>
        <line x1={X(a1)} y1={(Y(tall) - 8)} x2={X(a1)} y2={Y(hp / 2) - 14} strokeDasharray="6 2 1 2" />
        <polygon points={`${X(a1)},${(Y(tall) - 20)} ${X(a1) - 7},${(Y(tall) - 20) + 4} ${X(a1) - 7},${(Y(tall) - 20) - 4}`} fill="currentColor" />
      </g>
      <Txt x={X(a1) + 4} y={(Y(tall) - 18)} anchor="start" bold>A</Txt>

      {/* dimensions along the bottom */}
      <DimH x1={X(0)} x2={X(gap)} y={dimY} yRef={Y(-beam.d / 2)} label={`${n1(gap)}`} />
      {coped && <DimH x1={X(0)} x2={X(xc)} y={Y(-tall) + 58} yRef={Y(-beam.d / 2)} label={`flange cope ${n1(xc)}`} />}
      <DimH x1={X(0)} x2={X(a1)} y={dimY2} yRef={Y(-hp / 2)} label={`a1 ${n1(a1)}`} />
      {nc > 1 && <DimH x1={X(a1)} x2={X(a1 + g)} y={dimY2} yRef={Y(-hp / 2)} label={`g ${n1(g)}`} />}
      <DimH x1={X(xs[xs.length - 1])} x2={X(Lp)} y={dimY2} yRef={Y(-hp / 2)} label={`e2 ${n1(e2)}`} />
      <DimH x1={X(0)} x2={X(ex)} y={(Y(tall) - 30)} yRef={Y(0)} label={`e ${n1(ex)} to bolt centroid`} />

      {/* vertical chain on the right: e1, p, e1 */}
      {(() => {
        const dx = X(xR) - 18;
        const ys = [hp / 2, ...Array.from({ length: nr }, (_, r) => ((nr - 1) / 2 - r) * p), -hp / 2];
        return ys.slice(0, -1).map((y, i) => (
          <DimV key={i} y1={Y(y)} y2={Y(ys[i + 1])} x={dx} xRef={X(Lp)} label={i === 0 || i === ys.length - 2 ? `e1 ${n1(e1)}` : `p ${n1(p)}`} />
        ));
      })()}
      <Txt x={X(Lp / 2)} y={Y(hp / 2) - 4} size={FONT - 1}>{`PL ${n1(hp)} x ${n1(Lp)} x ${n1(t)}`}</Txt>
      <Txt x={X(xc + (xR - xc) / 2)} y={Y(beam.d / 2) - 5} size={FONT - 1}>{`${beam.name}  (M${df} bolts, hole dia ${dh})`}</Txt>
    </Svg>
  );
}

// ---------------------------------------------------------------------------
// Fin plate: section A-A
// ---------------------------------------------------------------------------

export function FinCross({ geo }: { geo: FinGeometry }) {
  const { beam, sup, t, hp, bolts, nc, df, a1 } = geo;
  const { coped, len: cope, webHalf } = finCope(beam, sup);
  const xc = Math.max(cope, geo.gap);
  const cut = coped && a1 < xc; // the section passes through the coped zone
  const rows = Array.from(new Set(bolts.map((b) => b.y))).sort((a, b) => b - a);
  const tall = beam.d / 2;
  const half = beam.b / 2;
  const headL = df * 0.65;
  const nutR = df * 0.8 + 4;

  const box: Box = { x0: -half, x1: half, y0: -tall, y1: tall };
  const f = useFrame(box, { t: 36, b: 56, l: 56, r: 64 });
  const { X, Y } = f;
  const zPlate0 = beam.tw / 2;
  const zPlate1 = beam.tw / 2 + t;
  const shankL = -beam.tw / 2;
  const shankR = zPlate1;

  return (
    <Svg f={f} label="Fin plate connection, section A-A">
      {/* supporting member behind, drawn as a dashed outline clamped to the drawing area */}
      {(() => {
        const sx = Math.min(sup.b / 2, half * 1.3);
        const sy = Math.min(sup.d / 2, tall + 18 / f.s);
        return <Rect f={f} x0={-sx} x1={sx} y0={-sy} y1={sy} fill={COLOR.support} stroke={COLOR.support} opacity={0.08} dash="4 3" />;
      })()}
      <Txt x={X(-half)} y={Y(tall) - 22} anchor="start" size={FONT - 1}>{`${sup.name} behind (dashed outline)`}</Txt>

      {/* supported beam cut */}
      {cut ? (
        <Rect f={f} x0={-beam.tw / 2} x1={beam.tw / 2} y0={-webHalf} y1={webHalf} fill={COLOR.beamFill} stroke={COLOR.beam} opacity={0.55} />
      ) : (
        <EndSection f={f} s={beam} zc={0} fill={COLOR.beamFill} stroke={COLOR.beam} opacity={0.55} />
      )}
      {cut && (() => {
        const sx = Math.min(sup.b / 2, half * 1.3);
        const sy = Math.min(sup.d / 2, tall);
        return (
          <>
            <Rect f={f} x0={-sx} x1={sx} y0={sy - sup.tf} y1={sy} fill={COLOR.support} stroke={COLOR.support} opacity={0.3} />
            <Rect f={f} x0={-sx} x1={sx} y0={-sy} y1={-sy + sup.tf} fill={COLOR.support} stroke={COLOR.support} opacity={0.3} />
          </>
        );
      })()}
      {cut && (
        <>
          <Rect f={f} x0={-beam.b / 2} x1={beam.b / 2} y0={beam.d / 2 - beam.tf} y1={beam.d / 2} fill="none" stroke={COLOR.beam} dash="4 3" />
          <Rect f={f} x0={-beam.b / 2} x1={beam.b / 2} y0={-beam.d / 2} y1={-beam.d / 2 + beam.tf} fill="none" stroke={COLOR.beam} dash="4 3" />
        </>
      )}
      {cut && <Txt x={X(0)} y={Y(tall) - 6} size={FONT - 1}>{`beam flanges coped back ${n1(xc)} (dashed), web only`}</Txt>}

      {/* fin plate cut, on the right of the web */}
      <Rect f={f} x0={zPlate0} x1={zPlate1} y0={-hp / 2} y1={hp / 2} fill={COLOR.plate} stroke={COLOR.plate} opacity={0.45} width={1.4} />

      {/* bolts cut along their axis */}
      {rows.map((y) => (
        <BoltSide key={y} f={f} axis="x" at={y} from={shankL} to={shankR + nutR - 4 - df * 0.8} df={df} />
      ))}

      <Txt x={X(zPlate1) + f.L(headL + 10)} y={Y(hp / 2) + 3} anchor="start" size={FONT - 1}>{`PL ${n1(t)}`}</Txt>
      <Txt x={X(-beam.tw / 2) - f.L(df)} y={Y(hp / 2) + 3} anchor="end" size={FONT - 1}>{`tw ${n1(beam.tw)}`}</Txt>

      <DimV y1={Y(beam.d / 2)} y2={Y(-beam.d / 2)} x={X(-half) - 18} xRef={X(-beam.b / 2)} label={`d ${n1(beam.d)}`} />
      <DimV y1={Y(hp / 2)} y2={Y(-hp / 2)} x={X(half) + 30} xRef={X(zPlate1) + f.L(nutR)} label={`plate ${n1(hp)}`} />
      <DimH x1={X(-beam.b / 2)} x2={X(beam.b / 2)} y={Y(-tall) + 16} yRef={Y(-beam.d / 2)} label={`b ${n1(beam.b)}`} />
      {nc > 1 && <Txt x={X(0)} y={Y(-tall) + 32} size={FONT - 1}>two bolt columns, first shown</Txt>}
    </Svg>
  );
}

// ---------------------------------------------------------------------------
// Beam splice: longitudinal section (elevation)
// ---------------------------------------------------------------------------

export function SpliceLongitudinal({ geo }: { geo: SpliceGeometry }) {
  const {
    beam, gap, outerT, inner, innerT, fNrow, fNcol, fP, fA1, fE2, fHalf,
    both, hwp, wNr, wNc, wPv, wPh, wA1, wE1, wE2, wHalf, df, dh,
  } = geo;
  const hw = beam.d - 2 * beam.tf;
  const X0 = Math.max(fHalf, wHalf) + 60;
  const top = beam.d / 2 + outerT + df * 0.65;
  const box: Box = { x0: -X0, x1: X0, y0: -top, y1: top };
  const f = useFrame(box, { t: 60, b: 78, l: 16, r: 16 });
  const { X, Y } = f;
  const yTopDim = (Y(top) - 24);
  const yBotDim = (Y(-top) + 20);
  const yBotDim2 = (Y(-top) + 38);

  const fx = (c: number) => gap / 2 + fA1 + c * fP;
  const wx = (c: number) => gap / 2 + wA1 + c * wPh;
  const sgn = [-1, 1];

  return (
    <Svg f={f} label="Beam splice, longitudinal section">
      {sgn.map((sg) => (
        <g key={sg}>
          <Rect f={f} x0={sg * gap / 2} x1={sg * X0} y0={beam.d / 2 - beam.tf} y1={beam.d / 2} fill={COLOR.beamFill} stroke={COLOR.beam} />
          <Rect f={f} x0={sg * gap / 2} x1={sg * X0} y0={-beam.d / 2} y1={-beam.d / 2 + beam.tf} fill={COLOR.beamFill} stroke={COLOR.beam} />
          <Rect f={f} x0={sg * gap / 2} x1={sg * X0} y0={-hw / 2} y1={hw / 2} fill={COLOR.beamFill} stroke={COLOR.beam} opacity={0.14} />
          <Break f={f} x={sg * X0} y0={-beam.d / 2} y1={beam.d / 2} />
        </g>
      ))}

      {/* inner flange plates, hidden behind the web plate (dashed) */}
      {inner && (
        <>
          <Rect f={f} x0={-fHalf} x1={fHalf} y0={beam.d / 2 - beam.tf - innerT} y1={beam.d / 2 - beam.tf} fill={COLOR.plate} stroke={COLOR.plate} opacity={0.12} dash="4 3" />
          <Rect f={f} x0={-fHalf} x1={fHalf} y0={-beam.d / 2 + beam.tf} y1={-beam.d / 2 + beam.tf + innerT} fill={COLOR.plate} stroke={COLOR.plate} opacity={0.12} dash="4 3" />
        </>
      )}
      {/* outer flange plates */}
      <Rect f={f} x0={-fHalf} x1={fHalf} y0={beam.d / 2} y1={beam.d / 2 + outerT} fill={COLOR.plate} stroke={COLOR.plate} opacity={0.3} width={1.3} />
      <Rect f={f} x0={-fHalf} x1={fHalf} y0={-beam.d / 2 - outerT} y1={-beam.d / 2} fill={COLOR.plate} stroke={COLOR.plate} opacity={0.3} width={1.3} />
      {/* web plate on the near side */}
      <Rect f={f} x0={-wHalf} x1={wHalf} y0={-hwp / 2} y1={hwp / 2} fill={COLOR.plate} stroke={COLOR.plate} opacity={0.2} width={1.3} />

      {/* flange bolts cut along their axis: head outside, nut inside */}
      {sgn.flatMap((sg) =>
        Array.from({ length: fNcol }, (_, c) => (
          <g key={`${sg}-${c}`}>
            <BoltSide f={f} axis="y" at={sg * fx(c)} from={beam.d / 2 + outerT} to={beam.d / 2 - beam.tf - (inner ? innerT : 0)} df={df} />
            <BoltSide f={f} axis="y" at={sg * fx(c)} from={-beam.d / 2 - outerT} to={-beam.d / 2 + beam.tf + (inner ? innerT : 0)} df={df} />
          </g>
        )),
      )}

      {/* web bolts */}
      {sgn.flatMap((sg) =>
        Array.from({ length: wNc }, (_, c) =>
          Array.from({ length: wNr }, (_, r) => (
            <BoltFace key={`${sg}-${c}-${r}`} f={f} x={sg * wx(c)} y={((wNr - 1) / 2 - r) * wPv} df={df} />
          )),
        ),
      )}

      {/* joint centre line */}
      <line x1={X(0)} y1={(Y(top) - 14)} x2={X(0)} y2={(Y(-top) + 10)} stroke="currentColor" strokeWidth={0.8} strokeDasharray="8 2 2 2" opacity={0.7} />

      {/* section B-B mark through the first flange bolt column */}
      <g stroke="currentColor" strokeWidth={0.8} opacity={0.75}>
        <line x1={X(fx(0))} y1={(Y(top) - 4)} x2={X(fx(0))} y2={(Y(top) - 12)} />
        <polygon points={`${X(fx(0))},${(Y(top) - 14)} ${X(fx(0)) - 7},${(Y(top) - 14) + 4} ${X(fx(0)) - 7},${(Y(top) - 14) - 4}`} fill="currentColor" />
      </g>

      {/* flange dimensions on top */}
      <DimH x1={X(-gap / 2)} x2={X(gap / 2)} y={yTopDim} yRef={Y(top)} label={`${n1(gap)}`} />
      <DimH x1={X(gap / 2)} x2={X(fx(0))} y={yTopDim} yRef={Y(top)} label={`${n1(fA1)}`} />
      {fNcol > 1 && <DimH x1={X(fx(0))} x2={X(fx(fNcol - 1))} y={yTopDim} yRef={Y(top)} label={`${fNcol - 1} x ${n1(fP)}`} />}
      <DimH x1={X(fx(fNcol - 1))} x2={X(fHalf)} y={yTopDim} yRef={Y(top)} label={`${n1(fE2)}`} />

      {/* web dimensions along the bottom */}
      <DimH x1={X(gap / 2)} x2={X(wx(0))} y={yBotDim} yRef={Y(-hwp / 2)} label={`${n1(wA1)}`} />
      {wNc > 1 && <DimH x1={X(wx(0))} x2={X(wx(wNc - 1))} y={yBotDim} yRef={Y(-hwp / 2)} label={`${wNc - 1} x ${n1(wPh)}`} />}
      <DimH x1={X(wx(wNc - 1))} x2={X(wHalf)} y={yBotDim} yRef={Y(-hwp / 2)} label={`${n1(wE2)}`} />
      <DimH x1={X(-wHalf)} x2={X(wHalf)} y={yBotDim2} yRef={Y(-hwp / 2)} label={`web plate ${n1(2 * wHalf)} long`} />

      {/* vertical dimensions for the web bolt grid, left of the plate */}
      {(() => {
        const xd = X(-wHalf) - 14;
        const ys = [hwp / 2, ...Array.from({ length: wNr }, (_, r) => ((wNr - 1) / 2 - r) * wPv), -hwp / 2];
        return ys.slice(0, -1).map((y, i) => (
          <DimV key={i} y1={Y(y)} y2={Y(ys[i + 1])} x={xd} xRef={X(-wHalf)} label={i === 0 || i === ys.length - 2 ? `${n1(wE1)}` : `${n1(wPv)}`} />
        ));
      })()}

      <Txt x={X(0)} y={(Y(-top) + 68)} size={FONT - 1} bold>joint</Txt>
      <Txt x={X(X0)} y={(Y(top) - 48)} anchor="end" size={FONT - 1}>{`${beam.name}, M${df} bolts, hole dia ${dh}${both ? ', web plates both sides' : ''}`}</Txt>
    </Svg>
  );
}

// ---------------------------------------------------------------------------
// Beam splice: cross section through the flange bolt row
// ---------------------------------------------------------------------------

export function SpliceCross({ geo }: { geo: SpliceGeometry }) {
  const {
    beam, outerT, outerB, inner, innerT, fNrow, fG, both, wT, hwp, wNr, wPv, df,
  } = geo;
  const hw = beam.d - 2 * beam.tf;
  const half = Math.max(beam.b, outerB) / 2;
  const tall = beam.d / 2 + outerT + df * 0.65;
  const box: Box = { x0: -half, x1: half, y0: -tall, y1: tall };
  const f = useFrame(box, { t: 66, b: 56, l: 56, r: 64 });
  const { X, Y } = f;
  const rowsZ = Array.from({ length: fNrow }, (_, r) => ((fNrow - 1) / 2 - r) * fG);
  const rc = Math.max(0, (beam.b - beam.tw) / 2 - geo.innerB);
  const zi0 = beam.tw / 2 + rc;
  const yT = beam.d / 2;
  const nutIn = inner ? innerT : 0;

  return (
    <Svg f={f} label="Beam splice, cross section">
      <EndSection f={f} s={beam} zc={0} fill={COLOR.beamFill} stroke={COLOR.beam} opacity={0.55} />

      {/* outer flange plates */}
      <Rect f={f} x0={-outerB / 2} x1={outerB / 2} y0={yT} y1={yT + outerT} fill={COLOR.plate} stroke={COLOR.plate} opacity={0.4} width={1.3} />
      <Rect f={f} x0={-outerB / 2} x1={outerB / 2} y0={-yT - outerT} y1={-yT} fill={COLOR.plate} stroke={COLOR.plate} opacity={0.4} width={1.3} />
      {/* inner flange plates, either side of the web */}
      {inner &&
        [-1, 1].flatMap((sg) =>
          [1, -1].map((sy) => (
            <Rect
              key={`${sg}${sy}`} f={f}
              x0={sg * zi0} x1={sg * beam.b / 2}
              y0={sy * (yT - beam.tf)} y1={sy * (yT - beam.tf - innerT)}
              fill={COLOR.plate} stroke={COLOR.plate} opacity={0.4} width={1.3}
            />
          )),
        )}
      {/* web plates */}
      <Rect f={f} x0={beam.tw / 2} x1={beam.tw / 2 + wT} y0={-hwp / 2} y1={hwp / 2} fill={COLOR.plate} stroke={COLOR.plate} opacity={0.4} width={1.3} />
      {both && <Rect f={f} x0={-beam.tw / 2 - wT} x1={-beam.tw / 2} y0={-hwp / 2} y1={hwp / 2} fill={COLOR.plate} stroke={COLOR.plate} opacity={0.4} width={1.3} />}

      {/* flange bolts: vertical, head outside */}
      {rowsZ.map((z) => (
        <g key={z}>
          <BoltSide f={f} axis="y" at={z} from={yT + outerT} to={yT - beam.tf - nutIn} df={df} />
          <BoltSide f={f} axis="y" at={z} from={-yT - outerT} to={-yT + beam.tf + nutIn} df={df} />
        </g>
      ))}
      {/* web bolts: horizontal through the web and web plates */}
      {Array.from({ length: wNr }, (_, r) => ((wNr - 1) / 2 - r) * wPv).map((y) => (
        <BoltSide
          key={y} f={f} axis="x" at={y}
          from={both ? -beam.tw / 2 - wT : -beam.tw / 2} to={beam.tw / 2 + wT} df={df}
        />
      ))}

      <Txt x={X(0)} y={(Y(tall) - 46)} size={FONT - 1}>through the flange bolts, web bolts at their rows</Txt>
      <DimV y1={Y(yT)} y2={Y(-yT)} x={X(-half) - 18} xRef={X(-beam.b / 2)} label={`d ${n1(beam.d)}`} />
      <DimV y1={Y(hwp / 2)} y2={Y(-hwp / 2)} x={X(half) + 26} xRef={X(beam.tw / 2 + wT)} label={`web plate ${n1(hwp)}`} />
      <DimH x1={X(-outerB / 2)} x2={X(outerB / 2)} y={Y(-yT - outerT) + 18} yRef={Y(-yT - outerT)} label={`outer plate ${n1(outerB)} x ${n1(outerT)}`} />
      {fNrow > 1 && <DimH x1={X(rowsZ[0])} x2={X(rowsZ[fNrow - 1])} y={Y(yT + outerT) - 16 - f.L(df * 0.65)} yRef={Y(yT + outerT)} label={`${fNrow - 1} x ${n1(fG)}`} />}
      <Txt x={X(0)} y={Y(-yT - outerT) + 40} size={FONT - 1}>{`web ${n1(beam.tw)}, flange ${n1(beam.tf)}`}</Txt>
    </Svg>
  );
}
