// SVG drawings for the timber pole retaining wall tool, for the selected height:
//   SectionChart    section through a pole: retained soil, surcharge, active pressure, pole, concrete hole,
//                   rotation depth Zo, depth of maximum moment Zbm, embedment Le
//   ElevationChart  elevation along the wall: poles at the spacing, rails between them
//   PlanChart       plan: pole in its concrete hole, rails at the retained face, spacing
//   ActionsChart    factored shear and moment along the pole, static and seismic, against the pole capacity
//   HeightChart     minimum pole / hole diameter and hole depth against retained height
// Colours follow the other toolbox drawings: loads red, supports blue, results green.

import type { ReactNode } from 'react';

import {
  profileAbove, profileBelow, type HeightResult, type TimberPoleResult,
} from './timberPoleCalc';

export const COLOR = {
  timber: '#c9a46a',
  timberLine: '#7a5a2a',
  concrete: '#d9dde3',
  line: '#4b5563',
  soil: '#b08d57',
  soilFill: '#ece3d2',
  dim: '#6b7280',
  water: '#2563eb',
  load: '#c00000',
  static: '#1f4e79',
  seismic: '#c00000',
  ok: '#548235',
  pressure: '#7c3aed',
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

const Hatch = ({ id }: { id: string }) => (
  <defs>
    <pattern id={id} width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
      <rect width="8" height="8" fill={COLOR.soilFill} />
      <line x1="0" y1="0" x2="0" y2="8" stroke={COLOR.soil} strokeWidth="1" />
    </pattern>
  </defs>
);

/** Pole size drawn: the table size, or the last size tried when no listed size works. */
const drawnPole = (row: HeightResult, result: TimberPoleResult) =>
  row.poleMin ?? result.capacities.poles[result.capacities.poles.length - 1].size;

// ---------------------------------------------------------------------------
// Section through a pole
// ---------------------------------------------------------------------------

export function SectionChart({ result }: { result: TimberPoleResult }) {
  const row = result.selected;
  const inp = result.input;
  const d = result.derived;
  const H = row.H;
  const Le = row.Le;
  const W = 640;
  const padT = 40;
  const padB = 40;
  const sc = Math.min(340 / (H + Le), 130);
  const top = padT;
  const gl = top + H * sc;
  const bot = gl + Le * sc;
  const Hs = bot + padB;
  const cx = 340;
  const D = drawnPole(row, result) / 1000;
  const Dc = row.holeMin / 1000;
  const wpx = Math.max(D * sc, 6);
  const wc = Math.max(Dc * sc, wpx + 4);
  const S = d.S;
  const q = S.omega * S.Kaq;
  const hw = S.hwRatio * H;
  const pAt = (s: number) => {
    const hwz = Math.max(0, s - (H - hw));
    return S.Ka1 * (inp.gammaBf * s - inp.gammaW * hwz) + q + inp.gammaW * hwz;
  };
  const pMax = pAt(H);
  const pxPer = 80 / Math.max(pMax, 1);
  const leftEdge = cx - wpx / 2;
  const prof = Array.from({ length: 11 }, (_, i) => {
    const s = (H * i) / 10;
    return `${leftEdge - pAt(s) * pxPer},${top + s * sc}`;
  });
  const sel = row;
  const zoS = sel.pass2.S.Zo;
  const zoE = sel.pass2.E.Zo;
  const zbS = sel.pass2.S.Zbm;
  const zbE = sel.pass2.E.Zbm;
  const rx = cx + wc / 2 + 18;

  return (
    <svg data-wall-figure="section" className="bf-svg" viewBox={`0 0 ${W} ${Hs}`} role="img" aria-label="Section through a pole">
      <Hatch id="tp-soil" />
      {/* retained soil above GL and soil both sides below GL */}
      <rect x={40} y={top} width={leftEdge - 40} height={H * sc} fill="url(#tp-soil)" stroke={COLOR.soil} strokeWidth={0.8} />
      <rect x={40} y={gl} width={W - 80} height={Le * sc + 14} fill="url(#tp-soil)" stroke={COLOR.soil} strokeWidth={0.8} />
      {/* ground line and top of retained ground */}
      <line x1={40} y1={top} x2={leftEdge} y2={top} stroke={COLOR.line} strokeWidth={1.4} />
      <line x1={cx + wpx / 2} y1={gl} x2={W - 40} y2={gl} stroke={COLOR.line} strokeWidth={1.4} />
      {/* water */}
      {hw > 0 && (
        <g>
          <rect x={40} y={gl - hw * sc} width={leftEdge - 40} height={hw * sc} fill={COLOR.water} opacity={0.18} />
          <line x1={40} y1={gl - hw * sc} x2={leftEdge} y2={gl - hw * sc} stroke={COLOR.water} strokeWidth={1.2} strokeDasharray="5 3" />
          <Txt x={44} y={gl - hw * sc - 4} anchor="start" size={10} color={COLOR.water}>{`hw = ${num(hw)} m`}</Txt>
        </g>
      )}
      {/* concrete hole and pole */}
      <rect x={cx - wc / 2} y={gl} width={wc} height={Le * sc} fill={COLOR.concrete} stroke={COLOR.line} strokeWidth={1.2} />
      <rect x={cx - wpx / 2} y={top} width={wpx} height={bot - top} fill={COLOR.timber} stroke={COLOR.timberLine} strokeWidth={1.4} />
      {/* surcharge */}
      {S.omega > 0 && (
        <g stroke={COLOR.load} strokeWidth={1} fill={COLOR.load}>
          {[0, 1, 2, 3, 4].map((k) => {
            const x = 60 + k * ((leftEdge - 80) / 4);
            return (
              <g key={k}>
                <line x1={x} y1={top - 24} x2={x} y2={top - 3} />
                <path d={`M${x - 3},${top - 8} L${x},${top - 2} L${x + 3},${top - 8} Z`} />
              </g>
            );
          })}
        </g>
      )}
      {S.omega > 0 && <Txt x={leftEdge / 2 + 20} y={top - 28} size={10} color={COLOR.load} bold>{`ω* = ${num(inp.wD + inp.wL, 1)} kPa (G + Q)`}</Txt>}
      {/* active pressure on the retained face */}
      <polygon points={`${leftEdge},${top} ${prof.join(' ')} ${leftEdge},${gl}`} fill={COLOR.pressure} opacity={0.22} stroke={COLOR.pressure} strokeWidth={1} />
      <Txt x={leftEdge - pMax * pxPer - 4} y={gl + 12} anchor="end" size={10} color={COLOR.pressure} bold>{`p = ${num(pMax, 1)} kPa at GL (static, unfactored)`}</Txt>
      {/* rotation points and depth of maximum moment */}
      <g strokeWidth={1.1}>
        <line x1={cx - wc / 2 - 8} y1={gl + zoS * sc} x2={cx + wc / 2 + 8} y2={gl + zoS * sc} stroke={COLOR.static} strokeDasharray="5 3" />
        <line x1={cx - wc / 2 - 8} y1={gl + zoE * sc} x2={cx + wc / 2 + 8} y2={gl + zoE * sc} stroke={COLOR.seismic} strokeDasharray="5 3" />
        <circle cx={cx} cy={gl + zbS * sc} r={3.2} fill={COLOR.static} />
        <circle cx={cx} cy={gl + zbE * sc} r={3.2} fill={COLOR.seismic} />
      </g>
      <Txt x={cx + wc / 2 + 10} y={gl + zoS * sc - 3} anchor="start" size={9} color={COLOR.static}>{`Zo static ${num(zoS)} m`}</Txt>
      <Txt x={cx + wc / 2 + 10} y={gl + zoE * sc + 10} anchor="start" size={9} color={COLOR.seismic}>{`Zo seismic ${num(zoE)} m`}</Txt>
      {/* dimensions */}
      <Dim x1={rx + 70} y1={top} x2={rx + 70} y2={gl} />
      <Txt x={rx + 74} y={(top + gl) / 2} anchor="start" size={11}>{`H = ${num(H)} m`}</Txt>
      <Dim x1={rx + 70} y1={gl} x2={rx + 70} y2={bot} />
      <Txt x={rx + 74} y={(gl + bot) / 2 + 24} anchor="start" size={11}>{`Le = ${num(Le, 1)} m`}</Txt>
      <Dim x1={cx - wc / 2} y1={bot + 14} x2={cx + wc / 2} y2={bot + 14} />
      <Txt x={cx} y={bot + 28} size={10}>{`hole Ø${row.holeMin}`}</Txt>
      <Txt x={cx} y={top - 6} size={10} bold>{`${d.square ? 'post' : 'pole'} ${d.square ? `${drawnPole(row, result)}×${drawnPole(row, result)}` : `Ø${drawnPole(row, result)}`}${row.poleMin === null ? ' (NG)' : ''}`}</Txt>
      <Txt x={W - 42} y={gl - 5} anchor="end" size={10} color={COLOR.dim}>GL</Txt>
    </svg>
  );
}

export const sectionLegend = (): { color: string; text: string }[] => [
  { color: COLOR.pressure, text: 'active pressure behind pole' },
  { color: COLOR.static, text: 'static: rotation depth Zo (dashed), Zbm (dot)' },
  { color: COLOR.seismic, text: 'seismic: rotation depth Zo (dashed), Zbm (dot)' },
];

// ---------------------------------------------------------------------------
// Elevation along the wall
// ---------------------------------------------------------------------------

export function ElevationChart({ result }: { result: TimberPoleResult }) {
  const row = result.selected;
  const inp = result.input;
  const H = row.H;
  const Le = row.Le;
  const round = inp.roundRails === 'Yes';
  const railDepth = round ? result.capacities.roundRails[row.rails.n - 1].size : inp.railH;
  const pitch = (inp.railTrib > 0 ? inp.railTrib : railDepth) / 1000;
  const levels = Math.min(60, Math.max(1, Math.ceil(H / pitch - 1e-9)));
  const W = 640;
  const padT = 30;
  const padB = 34;
  const sc = Math.min(300 / (H + Le), 130);
  const gl = padT + H * sc;
  const bot = gl + Le * sc;
  const Sp = inp.Sp;
  const spPx = Math.min(Sp * sc, 420);
  const x0 = (W - spPx) / 2;
  const D = drawnPole(row, result) / 1000;
  const wp = Math.max(D * sc, 6);
  const Dc = Math.max((row.holeMin / 1000) * sc, wp + 4);
  const Hs = bot + padB;
  const railH = Math.max(pitch * sc, 2);

  return (
    <svg data-wall-figure="elevation" className="bf-svg" viewBox={`0 0 ${W} ${Hs}`} role="img" aria-label="Elevation along the wall">
      <Hatch id="tp-soil2" />
      <rect x={x0 - 90} y={gl} width={spPx + 180} height={Le * sc + 10} fill="url(#tp-soil2)" stroke={COLOR.soil} strokeWidth={0.8} />
      {[x0, x0 + spPx].map((x, i) => (
        <g key={i}>
          <rect x={x - Dc / 2} y={gl} width={Dc} height={Le * sc} fill={COLOR.concrete} stroke={COLOR.line} strokeWidth={1} />
          <rect x={x - wp / 2} y={padT} width={wp} height={bot - padT} fill={COLOR.timber} stroke={COLOR.timberLine} strokeWidth={1.2} />
        </g>
      ))}
      {Array.from({ length: levels }, (_, k) => {
        const yb = gl - k * pitch * sc;
        const yt = Math.max(padT, yb - railH);
        return (
          <rect
            key={k} x={x0 + wp / 2} y={yt} width={spPx - wp} height={Math.max(yb - yt - 0.6, 1)}
            fill={COLOR.timber} stroke={COLOR.timberLine} strokeWidth={0.8} opacity={0.85}
          />
        );
      })}
      <line x1={x0 - 90} y1={gl} x2={x0 + spPx + 90} y2={gl} stroke={COLOR.line} strokeWidth={1.4} />
      <Dim x1={x0} y1={bot + 16} x2={x0 + spPx} y2={bot + 16} />
      <Txt x={x0 + spPx / 2} y={bot + 30} size={11}>{`Sp = ${num(Sp)} m c/c`}</Txt>
      <Dim x1={x0 + spPx + 40} y1={padT} x2={x0 + spPx + 40} y2={gl} />
      <Txt x={x0 + spPx + 46} y={(padT + gl) / 2} anchor="start" size={11}>{`H = ${num(H)} m`}</Txt>
      <Txt x={x0 + spPx / 2} y={padT - 10} size={10} bold>{`Rails: ${row.rails.label} at ${num(pitch * 1000, 0)} mm, lowest rail designed`}</Txt>
    </svg>
  );
}

// ---------------------------------------------------------------------------
// Plan
// ---------------------------------------------------------------------------

export function PlanChart({ result }: { result: TimberPoleResult }) {
  const row = result.selected;
  const inp = result.input;
  const d = result.derived;
  const W = 640;
  const Hs = 275;
  const D = drawnPole(row, result) / 1000;
  const Dc = row.holeMin / 1000;
  const Sp = inp.Sp;
  const sc = Math.min(380 / Sp, 330 / Math.max(Dc * 2.2, 0.4));
  const cy = 120;
  const xA = (W - Sp * sc) / 2;
  const xB = xA + Sp * sc;
  const t = (inp.roundRails === 'Yes' ? result.capacities.roundRails[row.rails.n - 1].size : inp.railT) / 1000;
  const rail = Math.max(t * sc, 3);
  const n = inp.roundRails === 'Yes' ? 1 : row.rails.n;
  const pole = (x: number) => (d.square
    ? <rect x={x - (D * sc) / 2} y={cy - (D * sc) / 2} width={D * sc} height={D * sc} fill={COLOR.timber} stroke={COLOR.timberLine} strokeWidth={1.3} />
    : <circle cx={x} cy={cy} r={(D * sc) / 2} fill={COLOR.timber} stroke={COLOR.timberLine} strokeWidth={1.3} />);
  return (
    <svg data-wall-figure="plan" className="bf-svg" viewBox={`0 0 ${W} ${Hs}`} role="img" aria-label="Plan of the wall">
      <Hatch id="tp-soil3" />
      {[xA, xB].map((x, i) => (
        <g key={i}>
          <circle cx={x} cy={cy} r={(Dc * sc) / 2} fill={COLOR.concrete} stroke={COLOR.line} strokeWidth={1.2} />
          {pole(x)}
        </g>
      ))}
      {/* rails at the retained face (top of the plan = retained side) */}
      {Array.from({ length: n }, (_, k) => (
        <rect
          key={k} x={xA + (D * sc) / 2} y={cy - (D * sc) / 2 - rail * (k + 1) - 1 * k}
          width={Sp * sc - D * sc} height={rail} fill={COLOR.timber} stroke={COLOR.timberLine} strokeWidth={0.9}
        />
      ))}
      <Txt x={W / 2} y={cy - (D * sc) / 2 - rail * n - 12} size={10} color={COLOR.soil} bold>retained soil</Txt>
      <Txt x={W / 2} y={cy + (Dc * sc) / 2 + 22} size={10} color={COLOR.dim}>free face</Txt>
      <Dim x1={xA} y1={cy + (Dc * sc) / 2 + 40} x2={xB} y2={cy + (Dc * sc) / 2 + 40} />
      <Txt x={W / 2} y={cy + (Dc * sc) / 2 + 54} size={11}>{`Sp = ${num(Sp)} m`}</Txt>
      <Txt x={xA} y={cy + (Dc * sc) / 2 + 12} size={10}>{`hole Ø${row.holeMin}`}</Txt>
      <Txt x={xB} y={cy + (Dc * sc) / 2 + 12} size={10}>{`${d.square ? 'post' : 'pole'} ${drawnPole(row, result)}`}</Txt>
    </svg>
  );
}

// ---------------------------------------------------------------------------
// Shear and moment along the pole
// ---------------------------------------------------------------------------

export function ActionsChart({ result }: { result: TimberPoleResult }) {
  const row = result.selected;
  const { S, E } = result.derived;
  const g = result.globals;
  const H = row.H;
  const a = row.pass2;
  const W = 640;
  const panelW = 270;
  const padT = 34;
  const padB = 44;
  const plotH = 250;
  const Hs = padT + plotH + padB;
  const depthMax = H + Math.max(a.S.Zo, a.E.Zo);
  const yAt = (v: number) => padT + (v / depthMax) * plotH;
  const sample = (cp: typeof S, an: typeof a.S) => {
    const pts: { v: number; V: number; M: number }[] = [];
    for (let i = 0; i <= 24; i += 1) {
      const s = (H * i) / 24;
      const p = profileAbove(cp, g, an, s);
      pts.push({ v: s, V: p.V, M: p.M });
    }
    for (let i = 1; i <= 24; i += 1) {
      const z = (an.Zo * i) / 24;
      const p = profileBelow(cp, g, an, z);
      pts.push({ v: H + z, V: p.V, M: p.M });
    }
    return pts;
  };
  const sS = sample(S, a.S);
  const sE = sample(E, a.E);
  const range = (key: 'V' | 'M') => {
    const all = [...sS, ...sE].map((p) => p[key]);
    const lo = Math.min(0, ...all);
    const hi = Math.max(0, ...all);
    return { lo, hi: hi - lo < 1e-9 ? lo + 1 : hi };
  };
  const panel = (x0: number, key: 'V' | 'M', title: string, unit: string) => {
    const { lo, hi } = range(key);
    const xs = (val: number) => x0 + 25 + ((val - lo) / (hi - lo)) * (panelW - 50);
    const path = (pts: typeof sS) => pts.map((p) => `${xs(p[key])},${yAt(p.v)}`).join(' ');
    return (
      <g key={key}>
        <line x1={xs(0)} y1={padT} x2={xs(0)} y2={padT + plotH} stroke={COLOR.dim} strokeWidth={1} />
        <line x1={x0 + 10} y1={yAt(H)} x2={x0 + panelW - 10} y2={yAt(H)} stroke={COLOR.line} strokeWidth={1} strokeDasharray="4 3" />
        <polyline points={path(sS)} fill="none" stroke={COLOR.static} strokeWidth={1.8} />
        <polyline points={path(sE)} fill="none" stroke={COLOR.seismic} strokeWidth={1.8} />
        {key === 'M' && <circle cx={xs(a.S.Mpz)} cy={yAt(H + a.S.Zbm)} r={3.2} fill={COLOR.static} />}
        {key === 'M' && <circle cx={xs(a.E.Mpz)} cy={yAt(H + a.E.Zbm)} r={3.2} fill={COLOR.seismic} />}
        <Txt x={x0 + panelW / 2} y={padT - 14} size={11} bold>{`${title} (${unit})`}</Txt>
        <Txt x={xs(hi)} y={padT + plotH + 14} anchor="end" size={9} color={COLOR.dim}>{num(hi, 1)}</Txt>
        {lo < 0 && <Txt x={xs(lo)} y={padT + plotH + 14} anchor="start" size={9} color={COLOR.dim}>{num(lo, 1)}</Txt>}
        <Txt x={xs(0)} y={padT + plotH + 14} size={9} color={COLOR.dim}>0</Txt>
        <Txt x={x0 + 8} y={yAt(H) - 3} anchor="start" size={9} color={COLOR.dim}>GL</Txt>
      </g>
    );
  };
  return (
    <svg data-wall-figure="actions" className="bf-svg" viewBox={`0 0 ${W} ${Hs}`} role="img" aria-label="Shear and moment along the pole">
      {panel(20, 'V', 'Shear V*', 'kN')}
      {panel(330, 'M', 'Moment M*', 'kNm')}
      <Txt x={W / 2} y={Hs - 16} size={10} color={COLOR.dim}>{`M*p at GL ${num(a.S.Mgl, 1)} / ${num(a.E.Mgl, 1)} kNm, M*pz (dots) ${num(a.S.Mpz, 1)} / ${num(a.E.Mpz, 1)} kNm (static / seismic)`}</Txt>
      <Txt x={W / 2} y={Hs - 3} size={10} color={COLOR.dim}>top of wall at the top, depth down the page to the rotation depth Zo</Txt>
    </svg>
  );
}

export const actionsLegend = () => [
  { color: COLOR.static, text: 'static (long-term)' },
  { color: COLOR.seismic, text: 'seismic' },
];

// ---------------------------------------------------------------------------
// Sizes by retained height
// ---------------------------------------------------------------------------

export function HeightChart({ result }: { result: TimberPoleResult }) {
  const rows = result.rows;
  const W = 640;
  const Hs = 330;
  const padL = 50;
  const padR = 20;
  const x0 = padL;
  const x1 = W - padR;
  const hMin = rows[0].H;
  const hMax = rows[rows.length - 1].H;
  const xs = (h: number) => x0 + ((h - hMin) / Math.max(hMax - hMin, 1e-9)) * (x1 - x0);
  const topA = 28;
  const hA = 110;
  const topB = 190;
  const hB = 100;
  const mmMax = Math.max(100, ...rows.map((r) => r.holeMin), ...rows.map((r) => r.poleMin ?? 0)) * 1.05;
  const mMax = Math.max(1, ...rows.map((r) => r.poleLength)) * 1.05;
  const ya = (v: number) => topA + hA - (v / mmMax) * hA;
  const yb = (v: number) => topB + hB - (v / mMax) * hB;
  const line = (pts: [number, number][]) => pts.map(([x, y]) => `${x},${y}`).join(' ');
  const ok = rows.filter((r) => r.poleMin !== null);
  return (
    <svg data-wall-figure="sizes" className="bf-svg" viewBox={`0 0 ${W} ${Hs}`} role="img" aria-label="Minimum sizes by retained height">
      {[topA, topB].map((t, i) => (
        <g key={i}>
          <rect x={x0} y={t} width={x1 - x0} height={i === 0 ? hA : hB} fill="none" stroke={COLOR.dim} strokeWidth={0.8} />
        </g>
      ))}
      <Txt x={x0} y={topA - 10} anchor="start" size={11} bold>{result.derived.square ? 'Minimum post width and concrete hole Ø (mm)' : 'Minimum pole Ø and concrete hole Ø (mm)'}</Txt>
      <polyline points={line(rows.map((r) => [xs(r.H), ya(r.holeMin)]))} fill="none" stroke={COLOR.dim} strokeWidth={1.6} />
      <polyline points={line(ok.map((r) => [xs(r.H), ya(r.poleMin as number)]))} fill="none" stroke={COLOR.timberLine} strokeWidth={2} />
      {rows.map((r) => (
        <g key={r.H}>
          <circle cx={xs(r.H)} cy={ya(r.holeMin)} r={2.4} fill={COLOR.dim} />
          {r.poleMin === null
            ? <Txt x={xs(r.H)} y={topA + 12} size={9} color={COLOR.load} bold>NG</Txt>
            : <circle cx={xs(r.H)} cy={ya(r.poleMin)} r={2.8} fill={r.status === 'OK' ? COLOR.timberLine : COLOR.load} />}
        </g>
      ))}
      <Txt x={x0 - 6} y={ya(mmMax / 1.05) + 4} anchor="end" size={9} color={COLOR.dim}>{num(mmMax / 1.05, 0)}</Txt>
      <Txt x={x0 - 6} y={ya(0) + 3} anchor="end" size={9} color={COLOR.dim}>0</Txt>
      <Txt x={x0} y={topB - 10} anchor="start" size={11} bold>Hole depth Le and pole length H + Le (m)</Txt>
      <polyline points={line(rows.map((r) => [xs(r.H), yb(r.Le)]))} fill="none" stroke={COLOR.static} strokeWidth={1.8} />
      <polyline points={line(rows.map((r) => [xs(r.H), yb(r.poleLength)]))} fill="none" stroke={COLOR.ok} strokeWidth={1.8} />
      <Txt x={x0 - 6} y={yb(mMax / 1.05) + 4} anchor="end" size={9} color={COLOR.dim}>{num(mMax / 1.05, 1)}</Txt>
      <Txt x={x0 - 6} y={yb(0) + 3} anchor="end" size={9} color={COLOR.dim}>0</Txt>
      {rows.filter((_, i) => i % 2 === 0).map((r) => (
        <Txt key={r.H} x={xs(r.H)} y={topB + hB + 14} size={9} color={COLOR.dim}>{num(r.H, 1)}</Txt>
      ))}
      <Txt x={(x0 + x1) / 2} y={Hs - 6} size={10} color={COLOR.dim}>retained height H (m)</Txt>
    </svg>
  );
}

export const heightLegendA = () => [
  { color: COLOR.timberLine, text: 'timber pole Ø (red = status not OK)' },
  { color: COLOR.dim, text: 'concrete hole Ø' },
];
export const heightLegendB = () => [
  { color: COLOR.static, text: 'hole depth Le' },
  { color: COLOR.ok, text: 'pole length H + Le' },
];
