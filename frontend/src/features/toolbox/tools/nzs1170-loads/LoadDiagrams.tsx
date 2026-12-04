// SVG drawings for the NZS 1170 loads tool:
//   BuildingSketch   plan and elevation with the dimensions the loads are based on
//   WindSectionChart building section with the ULS wall and roof-zone pressures of one wind case
//   SpectrumChart    ULS design spectrum Cd(T) with the fundamental period marked
// Colours follow the other toolbox tools: loads red / orange, reactions and results green,
// structure grey, dimensions blue.

import type { SeismicResult, WindCase } from './nzsCalc';

const COLOR = {
  body: '#4b5563', fill: '#e5e9f0', dim: '#2563eb', wind: '#2563eb', suction: '#c02814', down: '#f06e00',
  curve: '#c02814', mark: '#008032',
};

const n2 = (v: number) => String(Number(v.toFixed(2)));
const sgn = (v: number) => (v >= 0 ? `+${v.toFixed(2)}` : v.toFixed(2));

function Arrow({
  x1, y1, x2, y2, color,
}: { x1: number; y1: number; x2: number; y2: number; color: string }) {
  const ang = Math.atan2(y2 - y1, x2 - x1);
  const hx = (a: number) => x2 - 8 * Math.cos(ang + a);
  const hy = (a: number) => y2 - 8 * Math.sin(ang + a);
  return (
    <g stroke={color} fill={color} strokeWidth={1.4}>
      <line x1={x1} y1={y1} x2={x2 - 5 * Math.cos(ang)} y2={y2 - 5 * Math.sin(ang)} />
      <polygon points={`${x2},${y2} ${hx(0.4)},${hy(0.4)} ${hx(-0.4)},${hy(-0.4)}`} stroke="none" />
    </g>
  );
}

function DimH({ x1, x2, y, label }: { x1: number; x2: number; y: number; label: string }) {
  return (
    <g stroke={COLOR.dim} fill={COLOR.dim} strokeWidth={1}>
      <line x1={x1} y1={y} x2={x2} y2={y} />
      <line x1={x1} y1={y - 4} x2={x1} y2={y + 4} />
      <line x1={x2} y1={y - 4} x2={x2} y2={y + 4} />
      <text x={(x1 + x2) / 2} y={y - 4} textAnchor="middle" fontSize={10} stroke="none">{label}</text>
    </g>
  );
}

function DimV({ x, y1, y2, label }: { x: number; y1: number; y2: number; label: string }) {
  return (
    <g stroke={COLOR.dim} fill={COLOR.dim} strokeWidth={1}>
      <line x1={x} y1={y1} x2={x} y2={y2} />
      <line x1={x - 4} y1={y1} x2={x + 4} y2={y1} />
      <line x1={x - 4} y1={y2} x2={x + 4} y2={y2} />
      <text x={x + 6} y={(y1 + y2) / 2 + 3} fontSize={10} stroke="none">{label}</text>
    </g>
  );
}

export function BuildingSketch({
  L, B, h, pitch, hn,
}: { L: number; B: number; h: number; pitch: number; hn: number }) {
  const W = 640;
  const H = 210;
  if (!(L > 0 && B > 0 && h > 0)) return <p className="sx-note sx-error">Enter h, L and B.</p>;

  // plan on the left (L horizontal, B vertical), elevation on the right (L horizontal, h vertical)
  const s = Math.min(250 / L, 110 / Math.max(B, h));
  const px = 40;
  const py = 40;
  const ex = 340;
  const ey = 40;

  return (
    <svg className="bf-svg" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Plan and elevation of the building">
      <text x={px} y={16} fontSize={11} fontWeight={600} fill={COLOR.body}>Plan</text>
      <text x={ex} y={16} fontSize={11} fontWeight={600} fill={COLOR.body}>Elevation (long side)</text>

      <rect x={px} y={py} width={L * s} height={B * s} fill={COLOR.fill} stroke={COLOR.body} strokeWidth={1.6} />
      <DimH x1={px} x2={px + L * s} y={py + B * s + 22} label={`L = ${n2(L)} m`} />
      <DimV x={px + L * s + 14} y1={py} y2={py + B * s} label={`B = ${n2(B)} m`} />

      <rect x={ex} y={ey + (Math.max(B, h) - h) * s} width={L * s * 0.9} height={h * s} fill={COLOR.fill} stroke={COLOR.body} strokeWidth={1.6} />
      <DimV
        x={ex + L * s * 0.9 + 14} y1={ey + (Math.max(B, h) - h) * s} y2={ey + Math.max(B, h) * s}
        label={`h = ${n2(h)} m`}
      />
      <DimH x1={ex} x2={ex + L * s * 0.9} y={ey + Math.max(B, h) * s + 22} label={`L = ${n2(L)} m`} />
      <line
        x1={ex - 8} y1={ey + Math.max(B, h) * s} x2={ex + L * s * 0.9 + 8} y2={ey + Math.max(B, h) * s}
        stroke={COLOR.body} strokeWidth={1}
      />
      <text x={ex} y={H - 6} fontSize={10} fill={COLOR.body}>
        roof pitch {n2(pitch)}°, hn = {n2(hn)} m
      </text>
    </svg>
  );
}

export function WindSectionChart({
  wcase, h, qUls,
}: { wcase: WindCase; h: number; qUls: number }) {
  const W = 640;
  const H = 250;
  const d = wcase.d;
  const padX = 74;
  const s = Math.min((W - 2 * padX) / d, 120 / h);
  const x0 = (W - d * s) / 2;
  const y0 = 205;
  const yRoof = y0 - h * s;
  const win = wcase.walls[0];
  const lee = wcase.walls[1];

  return (
    <svg className="bf-svg" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={wcase.title}>
      <text x={8} y={16} fontSize={11} fontWeight={600} fill={COLOR.body}>{wcase.title}</text>
      <text x={8} y={30} fontSize={10} fill={COLOR.body}>
        ULS pressures, kPa. Roof zones are net of internal pressure: A = Cp,i +0.2 (uplift), B = Cp,i -0.3 (down)
      </text>

      <line x1={x0 - 50} y1={y0} x2={x0 + d * s + 50} y2={y0} stroke={COLOR.body} strokeWidth={1} />
      <rect x={x0} y={yRoof} width={d * s} height={h * s} fill={COLOR.fill} stroke={COLOR.body} strokeWidth={1.6} />

      {/* wind from the left: pressure on the windward wall, suction on the leeward wall */}
      {[0.25, 0.5, 0.75].map((k) => (
        <Arrow key={k} x1={x0 - 46} y1={yRoof + h * s * k} x2={x0 - 2} y2={yRoof + h * s * k} color={COLOR.wind} />
      ))}
      <text x={x0 - 50} y={y0 + 14} textAnchor="start" fontSize={10} fontWeight={600} fill={COLOR.wind}>
        {sgn(win.pUls)}
      </text>
      <text x={x0 - 50} y={yRoof - 6} fontSize={10} fill={COLOR.wind}>wind</text>
      {[0.25, 0.5, 0.75].map((k) => (
        <Arrow key={k} x1={x0 + d * s + 2} y1={yRoof + h * s * k} x2={x0 + d * s + 46} y2={yRoof + h * s * k} color={COLOR.suction} />
      ))}
      <text x={x0 + d * s + 50} y={y0 + 14} textAnchor="end" fontSize={10} fontWeight={600} fill={COLOR.suction}>
        {sgn(lee.pUls)}
      </text>

      {/* roof zones along the span d, measured from the windward edge */}
      {wcase.roof.map((z, i) => {
        const from = i === 0 ? 0 : [0, 0.5, 1, 2, 3][i] * h;
        const to = [0.5, 1, 2, 3, 99][i] * h;
        const a = Math.min(from, d);
        const b = Math.min(to, d);
        if (!(b > a)) return null;
        const xa = x0 + a * s;
        const xb = x0 + b * s;
        const mid = (xa + xb) / 2;
        const wide = xb - xa > 34;
        return (
          <g key={z.name}>
            <line x1={xa} y1={yRoof} x2={xb} y2={yRoof} stroke={i % 2 ? COLOR.suction : COLOR.down} strokeWidth={4} />
            {i > 0 && <line x1={xa} y1={yRoof - 22} x2={xa} y2={yRoof + 4} stroke={COLOR.body} strokeWidth={0.6} strokeDasharray="3 2" />}
            {wide && (
              <>
                <text x={mid} y={yRoof - 24} textAnchor="middle" fontSize={9} fontWeight={600} fill={COLOR.body}>{`Z${i + 1}`}</text>
                <text x={mid} y={yRoof - 13} textAnchor="middle" fontSize={9} fill={COLOR.suction}>{`A ${sgn(z.pUlsA)}`}</text>
                <text x={mid} y={yRoof - 3} textAnchor="middle" fontSize={9} fill={COLOR.down}>{`B ${sgn(z.pUlsB)}`}</text>
              </>
            )}
          </g>
        );
      })}

      <text x={W / 2} y={H - 8} textAnchor="middle" fontSize={10} fill={COLOR.body}>
        {`d = ${n2(d)} m, b = ${n2(wcase.b)} m, h/d = ${n2(wcase.hOverD)}, d/b = ${n2(wcase.dOverB)};  q(ULS) = ${qUls.toFixed(3)} kPa;  F = ${wcase.forceUls.toFixed(1)} kN`}
      </text>
    </svg>
  );
}

export function SpectrumChart({ seismic }: { seismic: SeismicResult }) {
  const W = 640;
  const H = 260;
  const left = 52;
  const right = 18;
  const top = 26;
  const bottom = 40;
  const pts = seismic.spectrum;
  const tMax = 3;
  const cdMax = Math.max(...pts.map((p) => p.cd), seismic.uls.cdDesign) * 1.15 || 1;
  const X = (t: number) => left + (t / tMax) * (W - left - right);
  const Y = (c: number) => H - bottom - (c / cdMax) * (H - top - bottom);
  const yTicks = [0, 0.25, 0.5, 0.75, 1].map((k) => k * cdMax);

  const path = pts.map((p, i) => `${i === 0 ? 'M' : 'L'}${X(p.t).toFixed(1)},${Y(p.cd).toFixed(1)}`).join(' ');
  const t1 = Math.min(seismic.t1, tMax);

  return (
    <svg className="bf-svg" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="ULS design spectrum">
      <text x={8} y={16} fontSize={11} fontWeight={600} fill={COLOR.body}>ULS design spectrum Cd(T), equivalent static method</text>
      {yTicks.map((c) => (
        <g key={c}>
          <line x1={left} y1={Y(c)} x2={W - right} y2={Y(c)} stroke="var(--sx-grid)" strokeWidth={0.6} />
          <text x={left - 6} y={Y(c) + 3} textAnchor="end" fontSize={9} fill={COLOR.body}>{c.toFixed(2)}</text>
        </g>
      ))}
      {[0, 0.5, 1, 1.5, 2, 2.5, 3].map((t) => (
        <g key={t}>
          <line x1={X(t)} y1={H - bottom} x2={X(t)} y2={H - bottom + 4} stroke={COLOR.body} />
          <text x={X(t)} y={H - bottom + 15} textAnchor="middle" fontSize={9} fill={COLOR.body}>{t}</text>
        </g>
      ))}
      <line x1={left} y1={H - bottom} x2={W - right} y2={H - bottom} stroke={COLOR.body} />
      <line x1={left} y1={top} x2={left} y2={H - bottom} stroke={COLOR.body} />
      <text x={(left + W - right) / 2} y={H - 8} textAnchor="middle" fontSize={10} fill={COLOR.body}>Period T (s)</text>

      <path d={path} fill="none" stroke={COLOR.curve} strokeWidth={2} />
      {pts.map((p) => <circle key={p.t} cx={X(p.t)} cy={Y(p.cd)} r={2} fill={COLOR.curve} />)}

      <line x1={X(t1)} y1={top} x2={X(t1)} y2={H - bottom} stroke={COLOR.mark} strokeWidth={1.2} strokeDasharray="5 3" />
      <circle cx={X(t1)} cy={Y(seismic.uls.cdDesign)} r={4} fill={COLOR.mark} />
      <text x={Math.min(X(t1) + 6, W - 150)} y={top + 12} fontSize={10} fontWeight={600} fill={COLOR.mark}>
        {`T1 = ${seismic.t1.toFixed(3)} s,  Cd(T1) = ${seismic.uls.cdDesign.toFixed(3)}`}
      </text>
    </svg>
  );
}
