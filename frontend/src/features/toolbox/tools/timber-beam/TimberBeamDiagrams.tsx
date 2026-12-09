// SVG drawings for the timber beam tool:
//   ElevationChart  beam, supports and bearings, notches, lateral restraints, loads,
//                   reactions, clear and effective spans
//   SectionChart    cross-section of the laminated member and the notched net depth
//   ForceCharts     shear, bending (with design capacity) and deflection, in one figure

import type { BeamInput, BeamResult, Envelope } from './timberBeamCalc.ts';

const COLOR = {
  timber: '#d9b98a',
  line: '#6b4f2a',
  support: '#1e3a5f',
  point: '#c02814',
  dist: '#f06e00',
  wind: '#7c3aed',
  reaction: '#008032',
  dim: '#2563eb',
  shear: '#2563eb',
  moment: '#c02814',
  defl: '#008032',
};

const num = (v: number, n = 2) => String(Number(v.toFixed(n)));

function Arrow({ x, y1, y2, color, width = 1.4 }: { x: number; y1: number; y2: number; color: string; width?: number }) {
  const dir = y2 >= y1 ? 1 : -1;
  return (
    <g stroke={color} fill={color} strokeWidth={width}>
      <line x1={x} y1={y1} x2={x} y2={y2 - dir * 5} />
      <polygon points={`${x},${y2} ${x - 3.5},${y2 - dir * 8} ${x + 3.5},${y2 - dir * 8}`} stroke="none" />
    </g>
  );
}

function HDim({ x1, x2, y, text, color = COLOR.dim }: { x1: number; x2: number; y: number; text: string; color?: string }) {
  return (
    <g stroke={color} strokeWidth={0.9}>
      <line x1={x1} y1={y} x2={x2} y2={y} />
      <line x1={x1} y1={y - 4} x2={x1} y2={y + 4} />
      <line x1={x2} y1={y - 4} x2={x2} y2={y + 4} />
      <text x={(x1 + x2) / 2} y={y - 3} textAnchor="middle" fontSize={10} fill={color} stroke="none">{text}</text>
    </g>
  );
}

export function ElevationChart({ input, result }: { input: BeamInput; result: BeamResult }) {
  const W = 720;
  const padX = 44;
  const L = result.length;
  const X = (x: number) => padX + (x / L) * (W - 2 * padX);

  const beamTop = 118;
  const depth = Math.min(44, Math.max(22, (input.d / 1000 / L) * (W - 2 * padX)));
  const beamBot = beamTop + depth;
  const supTop = beamBot;
  const reactTop = supTop + 20;
  const dimY = reactTop + 74;
  const H = dimY + 40;

  const { supports, segments } = result;
  const first = supports[0];
  const last = supports[supports.length - 1];
  // the member runs past an end support by half its bearing length
  const xa = X(0) - (first.atEnd ? Math.max(6, (first.lb / 2000 / L) * (W - 2 * padX)) : 0);
  const xb = X(L) + (last.atEnd ? Math.max(6, (last.lb / 2000 / L) * (W - 2 * padX)) : 0);

  // beam outline with notches cut out
  const cut = (input.dn / input.d) * depth;
  const endNotch = (s: typeof first) => input.notch === 'end' && s.atEnd;
  const lnPx = Math.max(8, (input.ln / 1000 / L) * (W - 2 * padX));
  const outline: [number, number][] = [[xa, beamTop], [xb, beamTop]];
  if (endNotch(last)) outline.push([xb, beamBot - cut], [xb - lnPx, beamBot - cut], [xb - lnPx, beamBot]);
  else outline.push([xb, beamBot]);
  if (endNotch(first)) outline.push([xa + lnPx, beamBot], [xa + lnPx, beamBot - cut], [xa, beamBot - cut]);
  else outline.push([xa, beamBot]);

  const restraintMarks = (edge: 'top' | 'bottom') => {
    const r = edge === 'top' ? input.top : input.bot;
    if (r.type === 'none') return null;
    const y = edge === 'top' ? beamTop : beamBot;
    const s = edge === 'top' ? -1 : 1;
    const xs: number[] = [];
    if (r.type === 'continuous') {
      for (let px = xa + 5; px < xb; px += 10) xs.push(px);
      return xs.map((px) => <line key={`${edge}${px}`} x1={px} y1={y} x2={px - 4} y2={y + s * 5} stroke={COLOR.support} strokeWidth={0.8} />);
    }
    segments.forEach((seg) => {
      const n = Math.max(1, Math.ceil((seg.L * 1000) / r.lay - 1e-6));
      if (n > 80) return;
      for (let i = 0; i <= n; i += 1) xs.push(X(seg.x0 + Math.min(seg.L, (i * r.lay) / 1000)));
    });
    return xs.map((px, i) => (
      <g key={`${edge}${i}`} stroke={COLOR.support} strokeWidth={1.2}>
        <line x1={px - 3} y1={y + s * 1} x2={px + 3} y2={y + s * 7} />
        <line x1={px + 3} y1={y + s * 1} x2={px - 3} y2={y + s * 7} />
      </g>
    ));
  };

  const udl = (y: number, color: string, label: string, up: boolean) => {
    const n = Math.max(8, Math.min(32, Math.round((X(L) - X(0)) / 24)));
    return (
      <g>
        <line x1={X(0)} y1={y} x2={X(L)} y2={y} stroke={color} strokeWidth={1} />
        {Array.from({ length: n + 1 }, (_, i) => {
          const px = X(0) + ((X(L) - X(0)) * i) / n;
          return <Arrow key={i} x={px} y1={up ? y + 18 : y} y2={up ? y : y + 18} color={color} width={0.8} />;
        })}
        <text x={X(0)} y={y - 4} fontSize={10} fontWeight={600} fill={color}>{label}</text>
      </g>
    );
  };

  const maxR = Math.max(1e-9, ...result.ulsEnv.Rmax);

  return (
    <svg className="bf-svg" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Beam elevation with spans, loads, restraints and reactions">
      {udl(22, COLOR.dist, `G = ${num(result.gTotal)} kN/m${result.gSelf ? ' (incl. self-weight)' : ''},  Q = ${num(input.q)} kN/m`, false)}
      {input.w !== 0 && udl(62, COLOR.wind, `Wu = ${num(input.w)} kN/m ${input.w < 0 ? '(uplift)' : ''}`, input.w < 0)}

      {input.points.map((p, i) => (
        <g key={`p${i}`}>
          <Arrow x={X(p.x)} y1={48 + (i % 2) * 14} y2={beamTop - 8} color={COLOR.point} width={1.8} />
          <text x={X(p.x)} y={44 + (i % 2) * 14} textAnchor="middle" fontSize={10} fontWeight={600} fill={COLOR.point}>
            G {num(p.g)} / Q {num(p.q)} kN
          </text>
        </g>
      ))}
      {input.qc > 0 && (
        <text x={X(L)} y={14} textAnchor="end" fontSize={10} fontWeight={600} fill={COLOR.point}>
          Qc = {num(input.qc)} kN (moving)
        </text>
      )}

      <polygon points={outline.map((p) => p.join(',')).join(' ')} fill={COLOR.timber} stroke={COLOR.line} strokeWidth={1.2} />
      {restraintMarks('top')}
      {restraintMarks('bottom')}

      {input.notch === 'span' && (() => {
        const px = X(input.xn);
        const y = input.face === 'top' ? beamTop : beamBot - cut;
        return (
          <g>
            <rect x={px - 7} y={y} width={14} height={cut} fill="var(--sx-bg)" stroke={COLOR.line} strokeWidth={1.2} />
            <text x={px + 10} y={input.face === 'top' ? beamTop + cut + 10 : beamBot - cut - 3} fontSize={10} fill={COLOR.point}>
              notch {num(input.dn, 0)} @ {num(input.xn)} m
            </text>
          </g>
        );
      })()}
      {input.notch === 'end' && (first.atEnd || last.atEnd) && (
        <text x={first.atEnd ? xa + lnPx + 4 : xb - lnPx - 4} y={beamBot - cut - 3} textAnchor={first.atEnd ? 'start' : 'end'} fontSize={10} fill={COLOR.point}>
          notch {num(input.dn, 0)} x {num(input.ln, 0)} mm
        </text>
      )}

      {supports.map((s, i) => {
        const x = X(s.x);
        const y = endNotch(s) ? beamBot - cut : supTop;
        const wb = Math.max(8, (s.lb / 1000 / L) * (W - 2 * padX));
        const R = Math.max(0, result.ulsEnv.Rmax[i]);
        const h = 14 + (36 * R) / maxR;
        return (
          <g key={s.name}>
            <rect x={x - wb / 2} y={y} width={wb} height={5} fill={COLOR.support} />
            <polygon points={`${x},${y + 5} ${x - 8},${y + 18} ${x + 8},${y + 18}`} fill="none" stroke={COLOR.support} strokeWidth={1.4} />
            <text x={x} y={y + 16} dx={13} fontSize={9} fill={COLOR.support}>{s.name}</text>
            <Arrow x={x} y1={reactTop + h} y2={reactTop} color={COLOR.reaction} width={1.8} />
            <text x={x} y={reactTop + h + 12} textAnchor="middle" fontSize={10} fontWeight={600} fill={COLOR.reaction}>
              R* {num(R)} kN
            </text>
          </g>
        );
      })}

      {segments.map((s) => (
        <g key={s.name}>
          <HDim x1={X(s.x0)} x2={X(s.x1)} y={dimY} text={`L_ef ${num(s.L, 3)} m`} />
          <text x={X((s.x0 + s.x1) / 2)} y={dimY + 13} textAnchor="middle" fontSize={9} fill="currentColor" opacity={0.7}>
            clear {num(s.clear, 3)} m
          </text>
        </g>
      ))}
      <HDim x1={X(0)} x2={X(L)} y={dimY + 32} text={`overall ${num(L, 3)} m (support centres)`} color="currentColor" />
    </svg>
  );
}

export function SectionChart({ input, result }: { input: BeamInput; result: BeamResult }) {
  const W = 360;
  const H = 240;
  const s = Math.min(170 / input.d, 180 / result.bt);
  const w = result.bt * s;
  const h = input.d * s;
  const x0 = (W - w) / 2 - 20;
  const y0 = 22;
  const notchH = input.notch === 'none' ? 0 : input.dn * s;
  const notchTop = input.notch === 'span' && input.face === 'top';
  const ny = notchTop ? y0 : y0 + h - notchH;
  return (
    <svg className="bf-svg tb-section" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Beam cross-section">
      {Array.from({ length: input.ncom }, (_, i) => (
        <rect key={i} x={x0 + (i * w) / input.ncom} y={y0} width={w / input.ncom} height={h} fill={COLOR.timber} stroke={COLOR.line} strokeWidth={1.2} />
      ))}
      {notchH > 0 && (
        <>
          <rect x={x0} y={ny} width={w} height={notchH} fill="var(--sx-bg)" fillOpacity={0.85} stroke={COLOR.point} strokeDasharray="4 3" />
          <text x={x0 + w / 2} y={ny + notchH / 2 + 3} textAnchor="middle" fontSize={9} fill={COLOR.point}>notch {num(input.dn, 0)}</text>
        </>
      )}
      <HDim x1={x0} x2={x0 + w} y={y0 + h + 14} text="" />
      <text x={x0 + w / 2} y={y0 + h + 32} textAnchor="middle" fontSize={10} fill={COLOR.dim}>
        {input.ncom > 1 ? `${input.ncom} x ${num(input.b, 0)} = ` : ''}{num(result.bt, 0)} mm
      </text>
      <g stroke={COLOR.dim} strokeWidth={0.9}>
        <line x1={x0 + w + 16} y1={y0} x2={x0 + w + 16} y2={y0 + h} />
        <line x1={x0 + w + 12} y1={y0} x2={x0 + w + 20} y2={y0} />
        <line x1={x0 + w + 12} y1={y0 + h} x2={x0 + w + 20} y2={y0 + h} />
        <text x={x0 + w + 22} y={y0 + h / 2 + 3} fontSize={10} fill={COLOR.dim} stroke="none">d = {num(input.d, 0)}</text>
        {notchH > 0 && (
          <text x={x0 + w + 22} y={y0 + h / 2 + 17} fontSize={10} fill={COLOR.dim} stroke="none">d_n = {num(input.d - input.dn, 0)}</text>
        )}
      </g>
      <text x={W / 2} y={12} textAnchor="middle" fontSize={10} fontWeight={600} fill="currentColor">{input.gradeName}</text>
    </svg>
  );
}

interface Plot {
  title: string; unit: string; color: string;
  max: number[]; min: number[];
  limits?: number[][];
  /** positive values are drawn below the axis */
  down?: boolean;
}

/** `view` is a combination of the result, or the ultimate envelope. */
export function ForceCharts({ result, view, capacityIndex, deflection }: {
  result: BeamResult; view: Envelope; capacityIndex: number | null; deflection: Envelope;
}) {
  const W = 960;
  const padL = 62;
  const padR = 20;
  const plotH = 150;
  const gap = 28;
  const { stations, length: L, supports } = result;
  const X = (x: number) => padL + (x / L) * (W - padL - padR);

  const cap = capacityIndex === null ? null : result.capacity[capacityIndex];
  const vCap = capacityIndex === null ? null : result.shearCap[capacityIndex];
  const plots: Plot[] = [
    {
      title: 'Shear force V*', unit: 'kN', color: COLOR.shear, max: view.Vmax, min: view.Vmin,
      limits: vCap === null ? undefined : [stations.map(() => vCap), stations.map(() => -vCap)],
    },
    {
      title: 'Bending moment M* (sagging drawn downward)', unit: 'kNm', color: COLOR.moment, max: view.Mmax, min: view.Mmin,
      limits: cap ? [cap.plus, cap.minus] : undefined, down: true,
    },
    { title: 'Deflection (+ down)', unit: 'mm', color: COLOR.defl, max: deflection.Dmax, min: deflection.Dmin, down: true },
  ];
  const H = plots.length * (plotH + gap) + 24;

  return (
    <svg className="bf-svg" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Shear force, bending moment and deflection diagrams">
      {plots.map((plot, pi) => {
        const y0 = pi * (plotH + gap) + 18;
        const dataHi = Math.max(0, ...plot.max);
        const dataLo = Math.min(0, ...plot.min);
        const dataSpan = dataHi - dataLo || 1;
        // show capacity lines unless they would flatten the diagram
        const shown = (plot.limits ?? []).map((line) => {
          const peak = Math.max(...line.map(Math.abs));
          const needed = line[0] >= 0 ? dataHi : -dataLo;
          return needed > 1e-6 * dataSpan && peak <= 4 * needed ? line : null;
        });
        const all = [...plot.max, ...plot.min, ...shown.flatMap((l) => l ?? []), 0];
        const vmax = Math.max(...all);
        const vmin = Math.min(...all);
        const span = vmax - vmin || 1;
        const Y = (v: number) => y0 + 14 + ((plot.down ? v - vmin : vmax - v) / span) * (plotH - 28);
        const path = (values: number[]) => values.map((v, i) => `${X(stations[i].x)},${Y(v)}`).join(' ');
        const area = (values: number[]) => `${X(0)},${Y(0)} ${path(values)} ${X(L)},${Y(0)}`;
        const peaks = [
          { values: plot.max, i: plot.max.indexOf(Math.max(...plot.max)) },
          { values: plot.min, i: plot.min.indexOf(Math.min(...plot.min)) },
        ].filter((p) => Math.abs(p.values[p.i]) > 1e-3 * dataSpan);
        const isEnvelope = plot.max.some((v, i) => Math.abs(v - plot.min[i]) > 1e-6 * span);

        return (
          <g key={plot.title}>
            <text x={padL} y={y0 - 5} fontSize={11} fontWeight={600} fill={plot.color}>{plot.title} ({plot.unit})</text>
            <rect x={padL} y={y0} width={W - padL - padR} height={plotH} fill="none" stroke="currentColor" opacity={0.25} />
            {supports.map((s) => (
              <line key={s.name} x1={X(s.x)} y1={y0} x2={X(s.x)} y2={y0 + plotH} stroke={COLOR.support} strokeDasharray="3 3" opacity={0.5} />
            ))}
            <line x1={padL} y1={Y(0)} x2={W - padR} y2={Y(0)} stroke="currentColor" opacity={0.5} />
            <polygon points={area(plot.max)} fill={plot.color} fillOpacity={0.14} />
            <polyline points={path(plot.max)} fill="none" stroke={plot.color} strokeWidth={1.8} strokeLinejoin="round" />
            {isEnvelope && (
              <>
                <polygon points={area(plot.min)} fill={plot.color} fillOpacity={0.14} />
                <polyline points={path(plot.min)} fill="none" stroke={plot.color} strokeWidth={1.8} strokeLinejoin="round" />
              </>
            )}
            {shown.map((line, k) => line && (
              <polyline key={k} points={path(line)} fill="none" stroke="currentColor" strokeWidth={1} strokeDasharray="6 4" opacity={0.7} />
            ))}
            {peaks.map((p, k) => {
              const px = X(stations[p.i].x);
              const py = Y(p.values[p.i]);
              const anchor = px > W - 110 ? 'end' : px < padL + 80 ? 'start' : 'middle';
              return (
                <g key={k}>
                  <circle cx={px} cy={py} r={3} fill={plot.color} />
                  <text x={px} y={py > y0 + plotH - 20 ? py - 6 : py + 13} textAnchor={anchor} fontSize={10} fontWeight={600} fill={plot.color} stroke="var(--sx-bg)" strokeWidth={3} paintOrder="stroke">
                    {num(p.values[p.i])} @ {num(stations[p.i].x)} m
                  </text>
                </g>
              );
            })}
            <text x={padL - 5} y={Y(0) + 3} textAnchor="end" fontSize={9} fill="currentColor" opacity={0.7}>0</text>
            {[vmax, vmin].map((v, k) => Math.abs(v) > 0.08 * span && (
              <text key={k} x={padL - 5} y={Y(v) + 3} textAnchor="end" fontSize={9} fill="currentColor" opacity={0.7}>{num(v)}</text>
            ))}
          </g>
        );
      })}
      <g fontSize={9} fill="currentColor" opacity={0.7} textAnchor="middle">
        {[0, 0.25, 0.5, 0.75, 1].map((t) => (<text key={t} x={X(t * L)} y={H - 6}>{num(t * L)} m</text>))}
      </g>
    </svg>
  );
}
