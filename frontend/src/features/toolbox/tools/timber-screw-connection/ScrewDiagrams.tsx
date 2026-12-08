// SVG drawings for the timber screw connection tool, like the diagrams on the workbook:
//   PlanChart     lap splice in plan: members A and B, screw grid, end / edge distances, N*
//   ElevChart     lap splice in elevation: headside member B, pointside member A, screw penetration
//   SectionChart  section across the grain: both members, screw rows, s_y and e_y
// Drawn to scale. Colours follow the other toolbox drawings: loads red, supports / dimensions blue.

import type { ScrewInput, ScrewResult } from './screwCalc.ts';

export const COLOR = {
  memberA: '#d9b98a',
  memberB: '#e6cfa8',
  line: '#6b4f2a',
  screw: '#374151',
  load: '#c02814',
  dim: '#2563eb',
  text: '#374151',
};

const num = (v: number) => String(Number(v.toFixed(1)));

interface Frame { X: (x: number) => number; Y: (y: number) => number; s: number }

/** Uniform-scale mapping of a world box (mm, y up) into the drawing. */
function frame(x0: number, x1: number, y0: number, y1: number, W: number, H: number, pad: number): Frame {
  const s = Math.min((W - 2 * pad) / Math.max(x1 - x0, 1e-9), (H - 2 * pad) / Math.max(y1 - y0, 1e-9));
  const ox = (W - s * (x1 - x0)) / 2 - s * x0;
  const oy = (H - s * (y1 - y0)) / 2 + s * y1;
  return { X: (x) => ox + s * x, Y: (y) => oy - s * y, s };
}

function Arrow({
  x1, y1, x2, y2, color, width = 1.8,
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

/** Dimension line with end ticks and a centred label; horizontal when y1 === y2, else vertical. */
function Dim({
  x1, y1, x2, y2, text, side = 1,
}: { x1: number; y1: number; x2: number; y2: number; text: string; side?: number }) {
  const horizontal = Math.abs(y2 - y1) < 1e-6;
  const mx = (x1 + x2) / 2;
  const my = (y1 + y2) / 2;
  const tk = 4;
  return (
    <g stroke={COLOR.dim} strokeWidth={0.9} fill={COLOR.dim}>
      <line x1={x1} y1={y1} x2={x2} y2={y2} />
      {horizontal ? (
        <>
          <line x1={x1} y1={y1 - tk} x2={x1} y2={y1 + tk} />
          <line x1={x2} y1={y2 - tk} x2={x2} y2={y2 + tk} />
          <text x={mx} y={side > 0 ? my - 4 : my + 13} textAnchor="middle" fontSize={10} stroke="none">{text}</text>
        </>
      ) : (
        <>
          <line x1={x1 - tk} y1={y1} x2={x1 + tk} y2={y1} />
          <line x1={x2 - tk} y1={y2} x2={x2 + tk} y2={y2} />
          <text x={mx + 5 * side} y={my + 3} textAnchor={side > 0 ? 'start' : 'end'} fontSize={10} stroke="none">{text}</text>
        </>
      )}
    </g>
  );
}

const screwXs = (input: ScrewInput) => Array.from({ length: input.nx }, (_, i) => input.ex + i * input.sx);
const screwYs = (input: ScrewInput) =>
  Array.from({ length: input.ny }, (_, j) => (j - (input.ny - 1) / 2) * input.sy);

export function PlanChart({ input, result }: { input: ScrewInput; result: ScrewResult }) {
  const { bA, bB, d, ex, sx, sy, nx, ny, N } = input;
  const Lc = result.lap;
  const stub = 0.8 * Lc;
  const arr = 0.28 * Lc;
  const half = Math.max(bA, bB) / 2;
  const fr = frame(-stub - arr - 20, Lc + stub + arr + 20, -half - 55, half + 40, 640, 300, 10);
  const { X, Y, s } = fr;
  const xs = screwXs(input);
  const ys = screwYs(input);
  const r = Math.max(2.2, (d / 2) * s);

  return (
    <svg className="bf-svg" viewBox="0 0 640 300" role="img" aria-label="Timber screw lap splice in plan">
      {/* member A: pointside, from -stub to the end of the lap; member B: headside */}
      <rect x={X(-stub)} y={Y(bA / 2)} width={s * (Lc + stub)} height={s * bA} fill={COLOR.memberA} fillOpacity={0.75} stroke={COLOR.line} strokeWidth={1} />
      <rect x={X(0)} y={Y(bB / 2)} width={s * (Lc + stub)} height={s * bB} fill={COLOR.memberB} fillOpacity={0.8} stroke={COLOR.line} strokeWidth={1} />
      {/* lap zone outline */}
      <rect x={X(0)} y={Y(Math.min(bA, bB) / 2)} width={s * Lc} height={s * Math.min(bA, bB)} fill="none" stroke={COLOR.line} strokeWidth={0.8} strokeDasharray="4 3" />
      {/* screws */}
      {xs.flatMap((x) => ys.map((y) => (
        <g key={`${x}_${y}`}>
          <circle cx={X(x)} cy={Y(y)} r={r} fill="#fff" stroke={COLOR.screw} strokeWidth={1.1} />
          <line x1={X(x) - r * 0.7} y1={Y(y)} x2={X(x) + r * 0.7} y2={Y(y)} stroke={COLOR.screw} strokeWidth={0.8} />
        </g>
      )))}
      {/* forces */}
      <Arrow x1={X(-stub)} y1={Y(0)} x2={X(-stub - arr)} y2={Y(0)} color={COLOR.load} />
      <Arrow x1={X(Lc + stub)} y1={Y(0)} x2={X(Lc + stub + arr)} y2={Y(0)} color={COLOR.load} />
      <text x={X(-stub - arr / 2)} y={Y(0) - 8} textAnchor="middle" fontSize={11} fill={COLOR.load}>N* = {num(N)} kN</text>
      <text x={X(Lc + stub + arr / 2)} y={Y(0) - 8} textAnchor="middle" fontSize={11} fill={COLOR.load}>N* = {num(N)} kN</text>
      {/* labels */}
      <text x={X(-stub / 2)} y={Y(bA / 2) - 6} textAnchor="middle" fontSize={11} fill={COLOR.text}>Member A (pointside)</text>
      <text x={X(Lc + stub / 2)} y={Y(-bB / 2) + 14} textAnchor="middle" fontSize={11} fill={COLOR.text}>Member B (headside)</text>
      {/* dimensions */}
      <Dim x1={X(0)} y1={Y(-half) + 22} x2={X(Lc)} y2={Y(-half) + 22} text={`lap ${num(Lc)}`} side={-1} />
      <Dim x1={X(0)} y1={Y(half) - 24} x2={X(ex)} y2={Y(half) - 24} text={`e_x ${num(ex)}`} />
      {nx > 1 && <Dim x1={X(xs[0])} y1={Y(-half) + 50} x2={X(xs[1])} y2={Y(-half) + 50} text={`s_x ${num(sx)}`} side={-1} />}
      {ny > 1 && <Dim x1={X(xs[nx - 1]) + r + 14} y1={Y(ys[0])} x2={X(xs[nx - 1]) + r + 14} y2={Y(ys[1])} text={`s_y ${num(sy)}`} />}
    </svg>
  );
}

export function ElevChart({ input, result }: { input: ScrewInput; result: ScrewResult }) {
  const { tA, tB, d, L, ex, sx, nx } = input;
  const Lc = result.lap;
  const stub = 0.8 * Lc;
  const fr = frame(-stub - 75, Lc + stub + 75, -Math.max(tA, L - tB) - 60, tB + 55, 640, 300, 10);
  const { X, Y, s } = fr;
  const xs = screwXs(input);
  const tip = tB - L;
  const w = Math.max(1.6, d * s);

  return (
    <svg className="bf-svg" viewBox="0 0 640 300" role="img" aria-label="Timber screw lap splice in elevation">
      {/* member A below (pointside), member B above (headside) */}
      <rect x={X(-stub)} y={Y(0)} width={s * (Lc + stub)} height={s * tA} fill={COLOR.memberA} fillOpacity={0.75} stroke={COLOR.line} strokeWidth={1} />
      <rect x={X(0)} y={Y(tB)} width={s * (Lc + stub)} height={s * tB} fill={COLOR.memberB} fillOpacity={0.8} stroke={COLOR.line} strokeWidth={1} />
      {/* screws: head on top of B, tip at L below */}
      {xs.map((x, i) => (
        <g key={i}>
          <line x1={X(x)} y1={Y(tB)} x2={X(x)} y2={Y(Math.max(tip, -tA))} stroke={COLOR.screw} strokeWidth={w} />
          <rect x={X(x) - Math.max(w * 1.3, 3)} y={Y(tB) - 3} width={Math.max(w * 2.6, 6)} height={3} fill={COLOR.screw} />
        </g>
      ))}
      <Arrow x1={X(-stub)} y1={Y(-tA / 2)} x2={X(-stub - 60)} y2={Y(-tA / 2)} color={COLOR.load} />
      <Arrow x1={X(Lc + stub)} y1={Y(tB / 2)} x2={X(Lc + stub + 60)} y2={Y(tB / 2)} color={COLOR.load} />
      <text x={X(-stub / 2)} y={Y(-tA) + 14} textAnchor="middle" fontSize={11} fill={COLOR.text}>Member A {num(tA)} thick</text>
      <text x={X(Lc + stub / 2)} y={Y(tB) - 8} textAnchor="middle" fontSize={11} fill={COLOR.text}>Member B {num(tB)} thick</text>
      <Dim x1={X(0)} y1={Y(-tA) + 34} x2={X(Lc)} y2={Y(-tA) + 34} text={`lap ${num(Lc)}`} side={-1} />
      <Dim x1={X(0)} y1={Y(tB) - 28} x2={X(ex)} y2={Y(tB) - 28} text={`e_x ${num(ex)}`} />
      {nx > 1 && <Dim x1={X(xs[0])} y1={Y(tB) - 46} x2={X(xs[1])} y2={Y(tB) - 46} text={`s_x ${num(sx)}`} />}
      <Dim x1={X(Lc) + 26} y1={Y(0)} x2={X(Lc) + 26} y2={Y(tip)} text={`pointside ${num(result.t2)}`} />
    </svg>
  );
}

export function SectionChart({ input, result }: { input: ScrewInput; result: ScrewResult }) {
  const { bA, bB, tA, tB, d, sy, ny } = input;
  const half = Math.max(bA, bB) / 2;
  const fr = frame(-half - 45, half + 95, -tA - 50, tB + 45, 640, 260, 10);
  const { X, Y, s } = fr;
  const ys = screwYs(input);
  const w = Math.max(1.6, d * s);

  return (
    <svg className="bf-svg" viewBox="0 0 640 260" role="img" aria-label="Section across the grain through the screw line">
      <rect x={X(-bA / 2)} y={Y(0)} width={s * bA} height={s * tA} fill={COLOR.memberA} fillOpacity={0.75} stroke={COLOR.line} strokeWidth={1} />
      <rect x={X(-bB / 2)} y={Y(tB)} width={s * bB} height={s * tB} fill={COLOR.memberB} fillOpacity={0.8} stroke={COLOR.line} strokeWidth={1} />
      {ys.map((y, i) => (
        <g key={i}>
          <line x1={X(y)} y1={Y(tB)} x2={X(y)} y2={Y(Math.max(tB - input.L, -tA))} stroke={COLOR.screw} strokeWidth={w} />
          <rect x={X(y) - Math.max(w * 1.3, 3)} y={Y(tB) - 3} width={Math.max(w * 2.6, 6)} height={3} fill={COLOR.screw} />
        </g>
      ))}
      <text x={X(-bA / 2) - 6} y={Y(-tA / 2) + 4} textAnchor="end" fontSize={11} fill={COLOR.text}>A</text>
      <text x={X(-bB / 2) - 6} y={Y(tB / 2) + 4} textAnchor="end" fontSize={11} fill={COLOR.text}>B</text>
      <Dim x1={X(-bA / 2)} y1={Y(-tA) + 22} x2={X(bA / 2)} y2={Y(-tA) + 22} text={`b_A ${num(bA)}`} side={-1} />
      <Dim x1={X(-bB / 2)} y1={Y(tB) - 26} x2={X(bB / 2)} y2={Y(tB) - 26} text={`b_B ${num(bB)}`} />
      {ny > 1 && <Dim x1={X(ys[0])} y1={Y(tB) - 8} x2={X(ys[1])} y2={Y(tB) - 8} text={`s_y ${num(sy)}`} />}
      <Dim x1={X(-Math.min(bA, bB) / 2)} y1={Y(tB / 2)} x2={X(ys[0])} y2={Y(tB / 2)} text={`e_y ${num(result.ey)}`} side={-1} />
      <Dim x1={X(bA / 2) + 20} y1={Y(0)} x2={X(bA / 2) + 20} y2={Y(-tA)} text={`t_A ${num(tA)}`} />
      <Dim x1={X(bB / 2) + 20} y1={Y(tB)} x2={X(bB / 2) + 20} y2={Y(0)} text={`t_B ${num(tB)}`} />
    </svg>
  );
}

export const planLegend = (_input: ScrewInput, result: ScrewResult) => [
  { color: COLOR.screw, text: `${result.nTot} screws, n_ef = ${num(result.nEf)}` },
  { color: COLOR.load, text: 'Design axial action N*' },
  { color: COLOR.dim, text: 'Dimensions in mm' },
];
