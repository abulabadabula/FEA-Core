// SVG drawings for the plywood shear wall tool, like the two diagrams on the workbook:
//   WallChart    wall frame, mid-studs, sheet joints, fasteners, hold-downs, anchors and loads
//   DeformChart  the six deformation components D1..D6 and the overall deformed shape
// Colours follow the other toolbox drawings: loads red / orange, reactions green, supports blue.

import type { PlywoodInput, PlywoodResult } from './plywoodCalc.ts';

export const COLOR = {
  wall: '#4b5563',
  chord: '#c69c6d',
  plate: '#d9b98a',
  stud: '#e6cfa8',
  timberLine: '#6b4f2a',
  joint: '#2563eb',
  support: '#1e3a5f',
  load: '#c02814',
  reaction: '#008032',
  nail: '#374151',
};

export const DEFORM_COLORS = ['#2563eb', '#7c3aed', '#0891b2', '#f06e00', '#be185d', '#6b7280'];

const num = (v: number) => String(Number(v.toFixed(2)));
const num1 = (v: number) => String(Number(v.toFixed(1)));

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

interface Frame { X: (x: number) => number; Y: (y: number) => number; s: number; W: number; H: number }

/** Uniform-scale mapping of a world box (mm, y up) into the drawing. */
function frame(x0: number, x1: number, y0: number, y1: number, W: number, H: number, pad: number): Frame {
  const s = Math.min((W - 2 * pad) / Math.max(x1 - x0, 1e-9), (H - 2 * pad) / Math.max(y1 - y0, 1e-9));
  const ox = (W - s * (x1 - x0)) / 2 - s * x0;
  const oy = (H - s * (y1 - y0)) / 2 + s * y1;
  return { X: (x) => ox + s * x, Y: (y) => oy - s * y, s, W, H };
}

/** Positions along an edge at spacing sp from a to b, always including the end point. */
function along(a: number, b: number, sp: number, cap = 160): number[] {
  const out: number[] = [];
  if (!(sp > 0) || b < a) return [a];
  for (let k = 0; k < cap; k += 1) {
    const p = a + k * sp;
    if (p >= b - 1e-6) break;
    out.push(p);
  }
  out.push(b);
  return out;
}

export function WallChart({ input, result }: { input: PlywoodInput; result: PlywoodResult }) {
  const { l, h, bc, hc, bs, sst, w, hs, s: sp, sb, grav } = input;
  const { lc, n, m, nst, nb } = result;
  const fr = frame(-0.42 * l, 1.3 * l, -0.5 * h, 1.36 * h, 640, 480, 12);
  const { X, Y, s } = fr;
  const R = (x0: number, y0: number, x1: number, y1: number, fill: string, key: string) => (
    <rect key={key} x={X(x0)} y={Y(y1)} width={s * (x1 - x0)} height={s * (y1 - y0)} fill={fill} stroke={COLOR.timberLine} strokeWidth={0.8} />
  );

  const studs = Array.from({ length: Math.min(nst, 40) }, (_, k) => (k + 1) * sst);
  const xs = along(bc / 2, l - bc / 2, sp);
  const ys = along(hc / 2, h - hc / 2, sp);
  const anchors = Array.from({ length: Math.min(nb, 60) }, (_, k) => Math.min(bc / 2 + k * sb, l - bc / 2));
  const anchorXs = anchors.filter((x, k) => k === 0 || x > anchors[k - 1] + 1e-6);

  const { Tstar, To, Cstar, Co } = result.v;
  const dimY = -0.4 * h;
  const dimX = 1.1 * l;
  const nailR = Math.max(0.9, Math.min(1.5, s * sp * 0.05));

  return (
    <svg className="bf-svg" viewBox="0 0 640 480" role="img" aria-label="Plywood shear wall: frame, fasteners, connectors and loads">
      {/* sheathing outline */}
      <rect x={X(0)} y={Y(h)} width={s * l} height={s * h} fill={COLOR.joint} fillOpacity={0.06} stroke={COLOR.wall} strokeWidth={1.2} />
      {/* plates, chords, studs */}
      {R(0, 0, l, hc, COLOR.plate, 'bp')}
      {R(0, h - hc, l, h, COLOR.plate, 'tp')}
      {R(0, hc, bc, h - hc, COLOR.chord, 'lc')}
      {R(l - bc, hc, l, h - hc, COLOR.chord, 'rc')}
      {studs.map((x) => R(x - bs / 2, hc, x + bs / 2, h - hc, COLOR.stud, `st${x}`))}
      {/* sheet joints */}
      <g stroke={COLOR.joint} strokeWidth={1} strokeDasharray="5 3" fill="none">
        {Array.from({ length: Math.max(0, m) }, (_, k) => (
          <line key={`v${k}`} x1={X((k + 1) * w)} y1={Y(hc)} x2={X((k + 1) * w)} y2={Y(h - hc)} />
        ))}
        {Array.from({ length: Math.max(0, n) }, (_, k) => (
          <line key={`h${k}`} x1={X(bc)} y1={Y((k + 1) * hs)} x2={X(l - bc)} y2={Y((k + 1) * hs)} />
        ))}
      </g>
      {/* edge fasteners */}
      <g fill={COLOR.nail}>
        {xs.map((x) => (
          <g key={`nx${x}`}>
            <circle cx={X(x)} cy={Y(hc / 2)} r={nailR} />
            <circle cx={X(x)} cy={Y(h - hc / 2)} r={nailR} />
          </g>
        ))}
        {ys.map((y) => (
          <g key={`ny${y}`}>
            <circle cx={X(bc / 2)} cy={Y(y)} r={nailR} />
            <circle cx={X(l - bc / 2)} cy={Y(y)} r={nailR} />
          </g>
        ))}
      </g>
      {/* base: ground line, hold-down rods and shear anchors */}
      <line x1={X(-0.12 * l)} y1={Y(0)} x2={X(1.12 * l)} y2={Y(0)} stroke={COLOR.wall} strokeWidth={1.4} />
      {[bc / 2, l - bc / 2].map((x) => (
        <g key={`hd${x}`} stroke={COLOR.support} fill={COLOR.support}>
          <line x1={X(x)} y1={Y(250)} x2={X(x)} y2={Y(-60)} strokeWidth={1.6} strokeDasharray="3 2" />
          <rect x={X(x) - 4} y={Y(250) - 4} width={8} height={8} stroke="none" />
          <circle cx={X(x)} cy={Y(-60)} r={3} stroke="none" />
        </g>
      ))}
      <g fill={COLOR.support}>
        {anchorXs.map((x) => (<rect key={`an${x}`} x={X(x) - 2.5} y={Y(-60) - 2.5} width={5} height={5} />))}
      </g>

      {/* lateral load V* at the top, pointing along +x */}
      <Arrow x1={X(-0.38 * l)} y1={Y(h - hc / 2)} x2={X(-0.02 * l)} y2={Y(h - hc / 2)} color={COLOR.load} width={2} />
      <text x={X(-0.4 * l)} y={Y(h - hc / 2) - 8} fontSize={11} fontWeight={600} fill={COLOR.load}>
        V* = {num(input.V)} kN
      </text>
      {/* gravity loads (used in the chord forces only when the switch is on) */}
      {[['G', input.G, 0.3], ['Q', input.Q, 0.62]].map(([name, value, at]) => (
        Number(value) > 0 && (
          <g key={String(name)} opacity={grav === 1 ? 1 : 0.4}>
            <Arrow x1={X(Number(at) * l)} y1={Y(1.26 * h)} x2={X(Number(at) * l)} y2={Y(h + 0.01 * h)} color={COLOR.load} width={1.5} />
            <text x={X(Number(at) * l)} y={Y(1.26 * h) - 5} fontSize={10} fontWeight={600} fill={COLOR.load} textAnchor="middle">
              {String(name)} = {num(Number(value))} kN
            </text>
          </g>
        )
      ))}
      {/* chord forces at the base */}
      <Arrow x1={X(bc / 2)} y1={Y(-0.07 * h)} x2={X(bc / 2)} y2={Y(-0.27 * h)} color={COLOR.reaction} width={2} />
      <text x={X(bc / 2) - 8} y={Y(-0.15 * h)} fontSize={10} fontWeight={600} fill={COLOR.reaction} textAnchor="end">
        <tspan x={X(bc / 2) - 8}>T* = {num1(Tstar)} kN</tspan>
        <tspan x={X(bc / 2) - 8} dy={12}>T_o = {num1(To)} kN</tspan>
      </text>
      <Arrow x1={X(l - bc / 2)} y1={Y(-0.27 * h)} x2={X(l - bc / 2)} y2={Y(-0.07 * h)} color={COLOR.reaction} width={2} />
      <text x={X(l - bc / 2) + 8} y={Y(-0.15 * h)} fontSize={10} fontWeight={600} fill={COLOR.reaction}>
        <tspan x={X(l - bc / 2) + 8}>C* = {num1(Cstar)} kN</tspan>
        <tspan x={X(l - bc / 2) + 8} dy={12}>C_o = {num1(Co)} kN</tspan>
      </text>

      {/* dimensions */}
      <g stroke="currentColor" strokeWidth={1} opacity={0.7} fill="none">
        <line x1={X(0)} y1={Y(dimY)} x2={X(l)} y2={Y(dimY)} />
        <line x1={X(0)} y1={Y(dimY) - 4} x2={X(0)} y2={Y(dimY) + 4} />
        <line x1={X(l)} y1={Y(dimY) - 4} x2={X(l)} y2={Y(dimY) + 4} />
        <line x1={X(dimX)} y1={Y(0)} x2={X(dimX)} y2={Y(h)} />
        <line x1={X(dimX) - 4} y1={Y(0)} x2={X(dimX) + 4} y2={Y(0)} />
        <line x1={X(dimX) - 4} y1={Y(h)} x2={X(dimX) + 4} y2={Y(h)} />
      </g>
      <text x={X(l / 2)} y={Y(dimY) + 15} fontSize={10} fill="currentColor" textAnchor="middle" opacity={0.8}>
        l = {num(l)} mm ; l_c = {num(lc)} mm
      </text>
      <text
        x={X(dimX) + 13} y={Y(h / 2)} fontSize={10} fill="currentColor" textAnchor="middle" opacity={0.8}
        transform={`rotate(-90 ${X(dimX) + 13} ${Y(h / 2)})`}
      >
        h = {num(h)} mm
      </text>
    </svg>
  );
}

export function wallLegend(input: PlywoodInput, result: PlywoodResult): { color: string; text: string }[] {
  return [
    { color: COLOR.chord, text: `chords ${num(input.bc)} x ${num(input.dc)} mm` },
    { color: COLOR.timberLine, text: `mid-studs @ ${num(input.sst)} mm (${result.nst} no.)` },
    { color: COLOR.joint, text: `sheet joints (w = ${num(input.w)}, h_s = ${num(input.hs)})` },
    { color: COLOR.nail, text: `edge fasteners @ ${num(input.s)} mm` },
    { color: COLOR.support, text: `hold-downs + rods; ${result.nb} shear anchors @ ${num(input.sb)} mm` },
    { color: COLOR.load, text: `V*, G, Q (G and Q faint when the gravity switch is 0)` },
    { color: COLOR.reaction, text: 'chord forces T, C at design (*) and at overstrength (_o)' },
  ];
}

// ---------------------------------------------------------------------------------------
// Deformed shape: the wall outline is a closed polygon of points along its edges; every
// component displaces those points with its own shape function (workbook columns AX:BM).
// ---------------------------------------------------------------------------------------

type Pt = [number, number];

function outline(l: number, h: number): Pt[] {
  const pts: Pt[] = [];
  for (let k = 0; k <= 8; k += 1) pts.push([0, (k * h) / 8]);
  for (let k = 8; k >= 0; k -= 1) pts.push([l, (k * h) / 8]);
  pts.push([0, 0]);
  return pts;
}

export function deformShapes(input: PlywoodInput, result: PlywoodResult) {
  const { l, h } = input;
  const d = result.shape;
  const base = outline(l, h);
  const f1 = (u: number) => 1.5 * u * u - 0.5 * u * u * u;
  const map = (fn: (x: number, y: number, u: number) => Pt) => base.map(([x, y]) => fn(x, y, y / h));
  const [m1, m2, m3, m4, m5, m6] = d.magD;

  const components: Pt[][] = [
    map((x, y, u) => [x + m1 * d.d1u * f1(u), y]),
    map((x, y, u) => [x + m2 * d.d2u * u * u, y]),
    map((x, y, u) => [x + m3 * d.d3u * u, y]),
    map((x, y, u) => [x + m4 * d.d4u * u, y]),
    map((x, y) => [x + m5 * d.t5u * y, y + m5 * (d.dTu - d.t5u * x)]),
    map((x, y) => [x + m6 * d.t6u * y, y - m6 * d.t6u * x]),
  ];
  const overallDesign = map((x, y, u) => [
    x + d.mag * (d.d1d * f1(u) + d.d2d * u * u + (d.d3d + d.d4d) * u + (d.t5d + d.t6d) * y),
    y + d.mag * (d.dTd - (d.t5d + d.t6d) * x),
  ]);
  const overallUls = map((x, y, u) => [
    x + d.mag * (d.d1u * f1(u) + d.d2u * u * u + (d.d3u + d.d4u) * u + (d.t5u + d.t6u) * y),
    y + d.mag * (d.dTu - (d.t5u + d.t6u) * x),
  ]);
  return { base, components, overallDesign, overallUls };
}

export function DeformChart({ input, result }: { input: PlywoodInput; result: PlywoodResult }) {
  const W = 640;
  const H = 480;
  const { base, components, overallDesign, overallUls } = deformShapes(input, result);
  const all = [...base, ...components.flat(), ...overallDesign, ...overallUls];
  const xs = all.map((p) => p[0]);
  const ys = all.map((p) => p[1]);
  const fr = frame(Math.min(...xs, -0.15 * input.l), Math.max(...xs, 1.15 * input.l), Math.min(...ys, -0.1 * input.h), Math.max(...ys, 1.1 * input.h), W, H, 16);
  const path = (pts: Pt[]) => pts.map(([x, y]) => `${fr.X(x)},${fr.Y(y)}`).join(' ');

  return (
    <svg className="bf-svg" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Wall deformed shape and the six deformation components">
      <line x1={fr.X(-0.15 * input.l)} y1={fr.Y(0)} x2={fr.X(1.15 * input.l)} y2={fr.Y(0)} stroke={COLOR.wall} strokeWidth={1.2} />
      <polyline points={path(base)} fill="none" stroke={COLOR.wall} strokeWidth={1.2} strokeDasharray="5 3" />
      {components.map((pts, k) => (
        <polyline key={k} points={path(pts)} fill="none" stroke={DEFORM_COLORS[k]} strokeWidth={1.3} />
      ))}
      <polyline points={path(overallDesign)} fill="none" stroke={COLOR.reaction} strokeWidth={2} />
      <polyline points={path(overallUls)} fill="none" stroke={COLOR.load} strokeWidth={2.4} />
    </svg>
  );
}

export function deformLegend(input: PlywoodInput, result: PlywoodResult): { color: string; text: string }[] {
  const { deform, deformTotal } = result;
  const d = result.shape;
  const names = ['D1 flexure (V)', 'D2 flexure (M)', 'D3 panel shear', 'D4 fastener slip', 'D5 anchorage rotation', 'D6 cumulative rotation'];
  return [
    ...names.map((name, k) => ({
      color: DEFORM_COLORS[k],
      text: `${name} = ${num1(deform[k].demand)} mm (x${Math.round(d.magD[k])})`,
    })),
    { color: COLOR.reaction, text: `Design level: D = ${num1(deformTotal.design)} mm (x${num(input.mag)})` },
    { color: COLOR.load, text: `ULS: D = ${num1(deformTotal.demand)} mm (x${num(input.mag)}), D4 slip = ${num1(deform[3].demand)} mm` },
  ];
}
