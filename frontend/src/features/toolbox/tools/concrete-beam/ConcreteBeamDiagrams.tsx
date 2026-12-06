// SVG drawings for the concrete beam tool:
//   SectionChart    the cross-section to scale: concrete, stirrups, bars, cover, bar and layer
//                   spacing, effective depth, neutral axis and the equivalent stress block
//   ElevationChart  schematic beam elevation: supports, loads, stirrup spacing along the span
// Colours follow the other toolbox drawings: loads red, reactions green, supports blue.

import type { ReactNode } from 'react';

import type { BeamInput, BeamResult } from './concreteBeamCalc.ts';

export const COLOR = {
  concrete: '#d9dde3',
  concreteLine: '#4b5563',
  stirrup: '#2563eb',
  bar: '#1f2937',
  barTension: '#c02814',
  dim: '#6b7280',
  na: '#7c3aed',
  block: '#7c3aed',
  load: '#c02814',
  support: '#1e3a5f',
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

/** x positions (mm from the left face) of n bars between the stirrup legs, like the workbook. */
function barXs(n: number, dia: number, B: number, c: number, dv: number): number[] {
  if (n <= 0) return [];
  if (n === 1) return [B / 2];
  const x0 = c + dv + dia / 2;
  const sp = (B - 2 * (c + dv) - dia) / (n - 1);
  return Array.from({ length: n }, (_, k) => x0 + k * sp);
}

export function SectionChart({ input, result }: { input: BeamInput; result: BeamResult }) {
  const { B, D, c, dv, sv, nlegs } = input;
  const { geom } = result;
  const simple = geom.simple;

  const W = 640;
  const H = 500;
  const left = 74;
  const right = 118;
  const top = 64;
  const bottom = 92;
  const s = Math.min((W - left - right) / B, (H - top - bottom) / D);
  const x0 = left + ((W - left - right) - s * B) / 2;
  const yTop = top + ((H - top - bottom) - s * D) / 2;
  const X = (x: number) => x0 + s * x;
  /** Height above the bottom face (mm) to the drawing. */
  const Y = (y: number) => yTop + s * (D - y);
  const yBot = Y(0);
  const rpx = (dia: number) => Math.max(1.8, (dia / 2) * s);

  // Layers measured from their own face: bottom face and top face.
  const bottomLayers = simple ? geom.tens : geom.comp;
  const topLayers = simple ? geom.comp : geom.tens;
  const layerCentreY = (face: 'bottom' | 'top', k: 1 | 2) => {
    const L = face === 'bottom' ? bottomLayers : topLayers;
    const offs = k === 1 ? c + dv + L.d1 / 2 : c + dv + L.d1 + sv + L.d2 / 2;
    return face === 'bottom' ? offs : D - offs;
  };
  const bars: { x: number; y: number; r: number; tension: boolean }[] = [];
  const addLayer = (face: 'bottom' | 'top', k: 1 | 2) => {
    const L = face === 'bottom' ? bottomLayers : topLayers;
    const n = k === 1 ? L.n1 : L.n2;
    const dia = k === 1 ? L.d1 : L.d2;
    const tension = (face === 'bottom') === simple;
    barXs(n, dia, B, c, dv).forEach((x) => bars.push({ x, y: layerCentreY(face, k), r: rpx(dia), tension }));
  };
  addLayer('bottom', 1); addLayer('bottom', 2); addLayer('top', 1); addLayer('top', 2);

  // Stirrup: closed hoop on the centreline plus internal legs.
  const sc = c + dv / 2;
  const hoopW = B - 2 * sc;
  const hoopH = D - 2 * sc;
  const bend = Math.min(2.5 * dv, hoopW / 2, hoopH / 2);
  const legXs = Array.from({ length: nlegs }, (_, k) => sc + k * (hoopW / (nlegs - 1)));
  const sw = Math.max(1.4, dv * s);

  // Compression / tension face geometry for the neutral axis and the effective depth.
  const naY = simple ? D - Math.min(geom.cNA, D) : Math.min(geom.cNA, D);
  const blockH = Math.min(geom.aBlock, D);
  const blockTopY = simple ? D : 0;
  const blockBotY = simple ? D - blockH : blockH;
  const centroidY = simple ? geom.ybar : D - geom.ybar;
  const compFaceY = simple ? D : 0;

  // Spacing dimensions: tension bars always sit on the tension face; the opposite face is dimensioned too.
  const spacingDim = (face: 'bottom' | 'top') => {
    const L = face === 'bottom' ? bottomLayers : topLayers;
    if (L.n1 < 2) return null;
    const xs = barXs(L.n1, L.d1, B, c, dv);
    const cc = xs[1] - xs[0];
    const y = face === 'bottom' ? yBot + 22 : yTop - 24;
    const ext = face === 'bottom' ? [Y(layerCentreY('bottom', 1)), y + 4] : [Y(layerCentreY('top', 1)), y - 4];
    return (
      <g key={face}>
        <g stroke={COLOR.dim} strokeWidth={0.8} strokeDasharray="2 2">
          <line x1={X(xs[0])} y1={ext[0]} x2={X(xs[0])} y2={ext[1]} />
          <line x1={X(xs[1])} y1={ext[0]} x2={X(xs[1])} y2={ext[1]} />
        </g>
        <Dim x1={X(xs[0])} y1={y} x2={X(xs[1])} y2={y} />
        <Txt x={(X(xs[0]) + X(xs[1])) / 2} y={face === 'bottom' ? y + 13 : y - 6} bold>
          {face === 'bottom' ? 'bottom' : 'top'} {L.n1}-Ø{num(L.d1)}: s = {num(cc)} c/c, clear {num(cc - L.d1)}
        </Txt>
      </g>
    );
  };

  // Cover dimensions at the left face (mid-height) and at the bottom face (between bars 1 and 2).
  const midY = Y(D / 2);
  const bx = barXs(bottomLayers.n1, bottomLayers.d1, B, c, dv);
  const coverBottomX = bx.length > 1 ? (bx[0] + bx[1]) / 2 : B * 0.5;
  const coverY = Y(c);
  const legGapY = Y(D / 2) + 12;

  return (
    <svg className="bf-svg" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Beam cross-section with reinforcement, stirrups, cover and bar spacing">
      <Txt x={W / 2} y={18} bold size={12}>
        Section: {num(B)} × {num(D)} mm, {simple ? 'simple beam (tension at bottom)' : 'cantilever (tension at top)'}
      </Txt>

      {/* concrete */}
      <rect x={X(0)} y={yTop} width={s * B} height={s * D} fill={COLOR.concrete} fillOpacity={0.55} stroke={COLOR.concreteLine} strokeWidth={1.4} />

      {/* equivalent stress block and neutral axis */}
      <rect x={X(0)} y={Math.min(Y(blockTopY), Y(blockBotY))} width={s * B} height={s * blockH} fill={COLOR.block} fillOpacity={0.14} />
      <line x1={X(0)} y1={Y(naY)} x2={X(B)} y2={Y(naY)} stroke={COLOR.na} strokeWidth={1.2} strokeDasharray="6 3" />

      {/* stirrup hoop and internal legs */}
      <rect
        x={X(sc)} y={Y(D - sc)} width={s * hoopW} height={s * hoopH} rx={bend * s} ry={bend * s}
        fill="none" stroke={COLOR.stirrup} strokeWidth={sw} />
      <g stroke={COLOR.stirrup} strokeWidth={sw}>
        {legXs.slice(1, -1).map((x) => (
          <line key={x} x1={X(x)} y1={Y(sc)} x2={X(x)} y2={Y(D - sc)} />
        ))}
      </g>

      {/* bars */}
      {bars.map((b, k) => (
        <circle key={k} cx={X(b.x)} cy={Y(b.y)} r={b.r} fill={b.tension ? COLOR.barTension : COLOR.bar} stroke="var(--sx-bg)" strokeWidth={0.6} />
      ))}

      {/* centroid of tension steel */}
      <g stroke={COLOR.barTension} strokeWidth={1.4}>
        <line x1={X(B / 2) - 5} y1={Y(centroidY) - 5} x2={X(B / 2) + 5} y2={Y(centroidY) + 5} />
        <line x1={X(B / 2) - 5} y1={Y(centroidY) + 5} x2={X(B / 2) + 5} y2={Y(centroidY) - 5} />
      </g>

      {/* cover to stirrup: left face and bottom face */}
      <Dim x1={X(0)} y1={midY} x2={X(c)} y2={midY} />
      <Txt x={X(0) - 6} y={midY + 3} anchor="end" bold>c = {num(c)}</Txt>
      <Dim x1={X(coverBottomX)} y1={yBot} x2={X(coverBottomX)} y2={coverY} />
      <Txt x={X(coverBottomX) + 5} y={(yBot + coverY) / 2 + 3} anchor="start" bold>c = {num(c)}</Txt>

      {/* stirrup leg spacing, first two legs */}
      {legXs.length > 1 && (
        <>
          <Dim x1={X(legXs[0])} y1={legGapY} x2={X(legXs[1])} y2={legGapY} />
          <Txt x={(X(legXs[0]) + X(legXs[1])) / 2} y={legGapY + 13}>legs {num(geom.legSp)} c/c</Txt>
        </>
      )}

      {/* clear spacing between bar layers */}
      {bottomLayers.n2 > 0 && (
        <>
          <Dim x1={X(B * 0.04)} y1={Y(c + dv + bottomLayers.d1)} x2={X(B * 0.04)} y2={Y(c + dv + bottomLayers.d1 + sv)} />
          <Txt x={X(B * 0.04) + 5} y={(Y(c + dv + bottomLayers.d1) + Y(c + dv + bottomLayers.d1 + sv)) / 2 + 3} anchor="start">sv = {num(sv)}</Txt>
        </>
      )}
      {topLayers.n2 > 0 && (
        <>
          <Dim x1={X(B * 0.04)} y1={Y(D - c - dv - topLayers.d1)} x2={X(B * 0.04)} y2={Y(D - c - dv - topLayers.d1 - sv)} />
          <Txt x={X(B * 0.04) + 5} y={(Y(D - c - dv - topLayers.d1) + Y(D - c - dv - topLayers.d1 - sv)) / 2 + 3} anchor="start">sv = {num(sv)}</Txt>
        </>
      )}

      {/* bar spacing along each face */}
      {spacingDim('bottom')}
      {spacingDim('top')}

      {/* overall dimensions: B below, D and effective depth d on the right */}
      <Dim x1={X(0)} y1={yBot + 58} x2={X(B)} y2={yBot + 58} />
      <Txt x={X(B / 2)} y={yBot + 72} bold>B = {num(B)} mm</Txt>
      <Dim x1={X(B) + 22} y1={yTop} x2={X(B) + 22} y2={yBot} />
      <Txt x={X(B) + 17} y={(yTop + yBot) / 2} bold rotate={-90}>D = {num(D)} mm</Txt>
      <g stroke={COLOR.dim} strokeWidth={0.8} strokeDasharray="2 2">
        <line x1={X(B)} y1={Y(compFaceY)} x2={X(B) + 52} y2={Y(compFaceY)} />
        <line x1={X(B)} y1={Y(centroidY)} x2={X(B) + 52} y2={Y(centroidY)} />
      </g>
      <Dim x1={X(B) + 46} y1={Y(compFaceY)} x2={X(B) + 46} y2={Y(centroidY)} />
      <Txt x={X(B) + 41} y={(Y(compFaceY) + Y(centroidY)) / 2} color={COLOR.barTension} bold rotate={-90}>d = {num(geom.d)} mm</Txt>

      {/* neutral axis and stress block labels */}
      <Txt x={X(B) - 4} y={Y(naY) + (simple ? -4 : 12)} anchor="end" color={COLOR.na} bold>NA  c = {num(geom.cNA)}</Txt>
      <Txt x={X(B) - 4} y={Y(simple ? D - blockH / 2 : blockH / 2) + 3} anchor="end" color={COLOR.na}>a = {num(geom.aBlock)}</Txt>

      {/* tension face marker */}
      <Txt x={X(0) - 8} y={simple ? yBot - 4 : yTop + 12} anchor="end" color={COLOR.barTension} bold>tension face</Txt>
    </svg>
  );
}

const layerText = (l: { n1: number; d1: number; n2: number; d2: number }) => {
  const parts: string[] = [];
  if (l.n1 > 0 && l.d1 > 0) parts.push(`${l.n1}-Ø${num(l.d1)}`);
  if (l.n2 > 0 && l.d2 > 0) parts.push(`${l.n2}-Ø${num(l.d2)} (2nd layer)`);
  return parts.length ? parts.join(' + ') : 'none';
};

export const sectionLegend = (input: BeamInput, result: BeamResult) => {
  const { geom } = result;
  return [
    { color: COLOR.barTension, text: `Tension steel (${geom.simple ? 'bottom' : 'top'}): ${layerText(geom.tens)}` },
    { color: COLOR.bar, text: `Compression steel (${geom.simple ? 'top' : 'bottom'}): ${layerText(geom.comp)}` },
    { color: COLOR.stirrup, text: `Stirrups: ${input.nlegs}-leg Ø${num(input.dv)} @ ${num(input.s)} mm` },
    { color: COLOR.na, text: 'Neutral axis (dashed) and equivalent stress block (shaded)' },
    { color: COLOR.dim, text: `Cover to stirrup c = ${num(input.c)} mm (minimum ${num(input.cmin)} mm)` },
  ];
};

// ---------------------------------------------------------------------------
// Elevation
// ---------------------------------------------------------------------------

function Arrow({
  x1, y1, x2, y2, color, width = 1.6,
}: { x1: number; y1: number; x2: number; y2: number; color: string; width?: number }) {
  const ang = Math.atan2(y2 - y1, x2 - x1);
  const hx = (a: number) => x2 - 8 * Math.cos(ang + a);
  const hy = (a: number) => y2 - 8 * Math.sin(ang + a);
  const ex = x2 - 5 * Math.cos(ang);
  const ey = y2 - 5 * Math.sin(ang);
  return (
    <g stroke={color} fill={color} strokeWidth={width}>
      <line x1={x1} y1={y1} x2={ex} y2={ey} />
      <polygon points={`${x2},${y2} ${hx(0.4)},${hy(0.4)} ${hx(-0.4)},${hy(-0.4)}`} stroke="none" />
    </g>
  );
}

export function ElevationChart({ input, result }: { input: BeamInput; result: BeamResult }) {
  const { L, aPos, s, P } = input;
  const simple = result.geom.simple;
  const { w1, w3 } = result.v;

  const W = 640;
  const H = 250;
  const bx0 = 70;
  const bx1 = 570;
  const by0 = 108;
  const by1 = 156;
  const X = (m: number) => bx0 + ((bx1 - bx0) * m) / L;
  const Lmm = L * 1000;

  // Stirrups to scale along the span; thin out when too dense to read.
  const total = Math.max(0, Math.floor(Lmm / s));
  const pxPer = ((bx1 - bx0) * s) / Lmm;
  const step = pxPer >= 4 ? 1 : Math.ceil(4 / pxPer);
  const stirrups: number[] = [];
  for (let k = 0; k <= total; k += step) stirrups.push(((k * s) / 1000));
  const aClamp = Math.min(Math.max(aPos, 0), L);

  return (
    <svg className="bf-svg" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Beam elevation with loads, supports and stirrup spacing">
      <Txt x={W / 2} y={16} bold size={12}>Elevation (depth not to scale)</Txt>

      {/* supports */}
      {simple ? (
        <g fill={COLOR.support} stroke={COLOR.support}>
          <polygon points={`${X(0)},${by1} ${X(0) - 9},${by1 + 16} ${X(0) + 9},${by1 + 16}`} fillOpacity={0.25} />
          <circle cx={X(L)} cy={by1 + 8} r={6} fillOpacity={0.25} />
          <line x1={X(L) - 11} y1={by1 + 16} x2={X(L) + 11} y2={by1 + 16} />
          <line x1={X(0) - 12} y1={by1 + 16} x2={X(0) + 12} y2={by1 + 16} />
        </g>
      ) : (
        <g stroke={COLOR.support} strokeWidth={1.2}>
          <line x1={X(0)} y1={by0 - 18} x2={X(0)} y2={by1 + 18} strokeWidth={3} />
          {Array.from({ length: 6 }, (_, k) => (
            <line key={k} x1={X(0)} y1={by0 - 14 + k * 11} x2={X(0) - 9} y2={by0 - 6 + k * 11} />
          ))}
        </g>
      )}

      {/* concrete beam and stirrups */}
      <rect x={X(0)} y={by0} width={X(L) - X(0)} height={by1 - by0} fill={COLOR.concrete} fillOpacity={0.55} stroke={COLOR.concreteLine} strokeWidth={1.4} />
      <g stroke={COLOR.stirrup} strokeWidth={1}>
        {stirrups.map((m) => (<line key={m} x1={X(m)} y1={by0 + 5} x2={X(m)} y2={by1 - 5} />))}
      </g>
      <line x1={X(0) + 3} y1={by0 + 7} x2={X(L) - 3} y2={by0 + 7} stroke={COLOR.bar} strokeWidth={1.6} />
      <line x1={X(0) + 3} y1={by1 - 7} x2={X(L) - 3} y2={by1 - 7} stroke={COLOR.bar} strokeWidth={1.6} />

      {/* UDL */}
      <g stroke={COLOR.load} fill="none" strokeWidth={1.2}>
        <line x1={X(0)} y1={by0 - 30} x2={X(L)} y2={by0 - 30} />
      </g>
      {Array.from({ length: 11 }, (_, k) => (
        <Arrow key={k} x1={X((L * k) / 10)} y1={by0 - 30} x2={X((L * k) / 10)} y2={by0 - 2} color={COLOR.load} width={1.1} />
      ))}
      {(() => {
        const left = aClamp > L / 2;
        const tx = left ? X(0) + 4 : X(L) - 4;
        const anchor = left ? 'start' : 'end';
        return (
          <>
            <Txt x={tx} y={by0 - 48} anchor={anchor} color={COLOR.load} bold>w1 = {num(w1)} kN/m (ULS-1/2)</Txt>
            <Txt x={tx} y={by0 - 36} anchor={anchor} color={COLOR.load} bold>w3 = {num(w3)} kN/m (with E)</Txt>
          </>
        );
      })()}

      {/* point load P at a */}
      <Arrow x1={X(aClamp)} y1={by0 - 68} x2={X(aClamp)} y2={by0 - 1} color={COLOR.load} width={2.2} />
      <Txt x={X(aClamp) + 6} y={by0 - 62} anchor="start" color={COLOR.load} bold>P = {num(P)} kN (E)</Txt>

      {/* dimensions */}
      <Dim x1={X(0)} y1={by1 + 38} x2={X(L)} y2={by1 + 38} />
      <Txt x={(X(0) + X(L)) / 2} y={by1 + 52} bold>{simple ? 'L' : 'L (projection)'} = {num(L)} m</Txt>
      <Dim x1={X(0)} y1={by1 + 24} x2={X(aClamp)} y2={by1 + 24} />
      <Txt x={(X(0) + X(aClamp)) / 2} y={by1 + 20} size={9}>a = {num(aPos)} m</Txt>
      <Dim x1={X(0) + 0} y1={by1 + 70} x2={X(Math.min(L, s / 1000))} y2={by1 + 70} />
      <Txt x={X(Math.min(L, s / 1000)) + 6} y={by1 + 74} anchor="start">
        stirrups {input.nlegs}-leg Ø{num(input.dv)} @ {num(s)} mm{step > 1 ? ` (every ${step}th drawn)` : ''}
      </Txt>
    </svg>
  );
}
