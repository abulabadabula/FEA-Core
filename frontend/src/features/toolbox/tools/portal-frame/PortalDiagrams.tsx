// SVG drawings for the portal frame tool:
//   FrameChart     frame, dimensions, supports, factored loads and reactions
//   FrameDiagram   bending moment, shear, axial force or deflected shape
// Colours follow the beam tool: loads red / orange, reactions green, supports blue.

import { NSEG, type CaseDef, type CaseResult, type Direction, type PortalInput, type PortalResult } from './portalSolver';

const COLOR = {
  frame: '#4b5563',
  support: '#1e3a5f',
  point: '#c02814',
  dist: '#f06e00',
  reaction: '#008032',
  moment: '#c02814',
  shear: '#2563eb',
  axial: '#7c3aed',
  defl: '#008032',
};

const fmt = (v: number) => {
  const a = Math.abs(v);
  if (a >= 100) return v.toFixed(1);
  if (a >= 1) return v.toFixed(2);
  return v.toFixed(3);
};
const num = (v: number) => String(Number(v.toFixed(2)));

type Pt = [number, number];

/** World (m, y up) to SVG pixels, fitted into a box. */
function fit(points: Pt[], W: number, H: number, pad: number) {
  const xs = points.map((p) => p[0]);
  const ys = points.map((p) => p[1]);
  const x0 = Math.min(...xs);
  const x1 = Math.max(...xs);
  const y0 = Math.min(...ys);
  const y1 = Math.max(...ys);
  const s = Math.min((W - 2 * pad) / Math.max(x1 - x0, 1e-9), (H - 2 * pad) / Math.max(y1 - y0, 1e-9));
  const ox = (W - s * (x1 - x0)) / 2 - s * x0;
  const oy = (H - s * (y1 - y0)) / 2 + s * y1;
  return { X: (x: number) => ox + s * x, Y: (y: number) => oy - s * y, s };
}

function Arrow({
  x1, y1, x2, y2, color, width = 1.4, head = 7,
}: { x1: number; y1: number; x2: number; y2: number; color: string; width?: number; head?: number }) {
  const len = Math.hypot(x2 - x1, y2 - y1);
  if (len < 1) return null;
  const ux = (x2 - x1) / len;
  const uy = (y2 - y1) / len;
  const hx = x2 - ux * head;
  const hy = y2 - uy * head;
  return (
    <g stroke={color} fill={color} strokeWidth={width}>
      <line x1={x1} y1={y1} x2={hx} y2={hy} />
      <polygon points={`${x2},${y2} ${hx - uy * head * 0.45},${hy + ux * head * 0.45} ${hx + uy * head * 0.45},${hy - ux * head * 0.45}`} stroke="none" />
    </g>
  );
}

/** Global unit direction of a load's force vector on a member. */
function loadDir(dir: Direction, ca: number, sa: number, isPoint: boolean): Pt {
  let kx: number;
  let ky: number;
  switch (dir) {
    case 'Grav-plan':
      [kx, ky] = isPoint ? [-sa, -ca] : [-sa * Math.abs(ca), -ca * Math.abs(ca)];
      break;
    case 'Glob X': [kx, ky] = [ca, -sa]; break;
    case 'Loc X': [kx, ky] = [1, 0]; break;
    case 'Loc Y': [kx, ky] = [0, 1]; break;
    default: [kx, ky] = [-sa, -ca];
  }
  // local (kx, ky) to global
  const gx = kx * ca - ky * sa;
  const gy = kx * sa + ky * ca;
  const mag = Math.hypot(gx, gy);
  return mag < 1e-12 ? [0, 0] : [gx / mag, gy / mag];
}

// ---------------------------------------------------------------------------

export function FrameChart({
  result, input, active,
}: { result: PortalResult; input: PortalInput; active: CaseDef }) {
  const { model } = result;
  const { nx, ny, members } = model;
  const res = result.cases[result.chosen];
  const W = 640;
  const H = 360;
  const lref = Math.max(input.span, ...ny);

  const box: Pt[] = [
    [nx[0] - 0.12 * lref, -0.18 * lref], [nx[4] + 0.12 * lref, -0.18 * lref],
    [nx[0] - 0.12 * lref, Math.max(...ny) + 0.3 * lref], [nx[4] + 0.12 * lref, Math.max(...ny) + 0.3 * lref],
  ];
  const { X, Y, s } = fit(box, W, H, 14);
  const maxLoad = Math.max(
    1e-9,
    ...model.points.map((p) => Math.abs(p.p * active.factors[p.caseIdx])),
    ...model.dists.map((d) => Math.max(Math.abs(d.wa), Math.abs(d.wb)) * Math.abs(active.factors[d.caseIdx])),
  );
  const arrowLen = (v: number) => 22 + 26 * (Math.abs(v) / maxLoad);

  const supSize = Math.max(8, Math.min(14, 0.035 * lref * s));
  const maxR = Math.max(1e-9, ...res.reactions.flatMap((r) => [Math.abs(r.rx), Math.abs(r.ry)]));

  return (
    <svg className="bf-svg" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Frame geometry, loads and reactions">
      {/* members */}
      {members.map((mem, i) => (
        <line
          key={i}
          x1={X(nx[mem.ni])} y1={Y(ny[mem.ni])} x2={X(nx[mem.nj])} y2={Y(ny[mem.nj])}
          stroke={COLOR.frame} strokeWidth={3} strokeLinecap="round"
        />
      ))}
      {nx.map((x, i) => (
        <g key={i}>
          <circle cx={X(x)} cy={Y(ny[i])} r={3} fill={COLOR.frame} />
          <text x={X(x) + (i < 2 ? -9 : i > 2 ? 9 : 0)} y={Y(ny[i]) + (i === 2 ? -9 : 14)} fontSize={9} fill="currentColor" opacity={0.6} textAnchor={i < 2 ? 'end' : i > 2 ? 'start' : 'middle'}>
            {i + 1}
          </text>
        </g>
      ))}

      {/* distributed loads */}
      {model.dists.map((d, k) => {
        const fac = active.factors[d.caseIdx];
        if (fac === 0) return null;
        const mem = members[d.member - 1];
        const [ux, uy] = loadDir(d.dir, mem.ca, mem.sa, false);
        if (ux === 0 && uy === 0) return null;
        const n = Math.max(3, Math.round(((d.bb - d.a) / mem.L) * 9));
        const tails: Pt[] = [];
        const els = [];
        for (let i = 0; i <= n; i++) {
          const t = i / n;
          const sg = d.a + (d.bb - d.a) * t;
          const w = (d.wa + (d.wb - d.wa) * t) * fac;
          const hx = X(nx[mem.ni] + sg * mem.ca);
          const hy = Y(ny[mem.ni] + sg * mem.sa);
          const len = arrowLen(w) * 0.7 * (Math.abs(w) < 1e-12 ? 0 : 1);
          const sign = w >= 0 ? 1 : -1;
          // arrow head sits on the member for positive values (load pushes onto the member)
          const tx = hx - sign * ux * len;
          const ty = hy + sign * uy * len;
          tails.push([tx, ty]);
          els.push(
            <Arrow key={i} x1={sign > 0 ? tx : hx} y1={sign > 0 ? ty : hy} x2={sign > 0 ? hx : tx} y2={sign > 0 ? hy : ty} color={COLOR.dist} width={1.1} head={5} />,
          );
        }
        const mid = tails[Math.floor(tails.length / 2)];
        const wa = d.wa * fac;
        const wb = d.wb * fac;
        return (
          <g key={`d${k}`}>
            <polyline points={tails.map((p) => p.join(',')).join(' ')} fill="none" stroke={COLOR.dist} strokeWidth={1.1} />
            {els}
            <text x={mid[0]} y={mid[1] - 4 - 10 * (k % 3)} fontSize={9} fontWeight={600} fill={COLOR.dist} textAnchor="middle">
              {wa === wb ? num(Math.abs(wa)) : `${num(Math.abs(wa))}-${num(Math.abs(wb))}`} kN/m
            </text>
          </g>
        );
      })}

      {/* point loads */}
      {model.points.map((p, k) => {
        const fac = active.factors[p.caseIdx];
        if (fac === 0) return null;
        const mem = members[p.member - 1];
        const [ux, uy] = loadDir(p.dir, mem.ca, mem.sa, true);
        if (ux === 0 && uy === 0) return null;
        const v = p.p * fac;
        const sign = v >= 0 ? 1 : -1;
        const hx = X(nx[mem.ni] + p.a * mem.ca);
        const hy = Y(ny[mem.ni] + p.a * mem.sa);
        const len = arrowLen(v);
        const tx = hx - sign * ux * len;
        const ty = hy + sign * uy * len;
        return (
          <g key={`p${k}`}>
            <Arrow
              x1={sign > 0 ? tx : hx} y1={sign > 0 ? ty : hy}
              x2={sign > 0 ? hx : tx} y2={sign > 0 ? hy : ty}
              color={COLOR.point} width={1.8} head={8}
            />
            <text x={tx} y={ty - 5} fontSize={10} fontWeight={600} fill={COLOR.point} textAnchor="middle">
              {num(Math.abs(v))} kN
            </text>
          </g>
        );
      })}

      {/* supports and reactions */}
      {[0, 4].map((ni, k) => {
        const fixed = k === 0 ? model.fixL : model.fixR;
        const x = X(nx[ni]);
        const y = Y(ny[ni]);
        const r = res.reactions[k];
        const dirX = k === 0 ? -1 : 1;
        return (
          <g key={ni}>
            {fixed ? (
              <rect x={x - supSize} y={y} width={2 * supSize} height={supSize * 0.8} fill={COLOR.support} fillOpacity={0.3} stroke={COLOR.support} strokeWidth={1.5} />
            ) : (
              <polygon points={`${x},${y} ${x - supSize},${y + supSize * 1.3} ${x + supSize},${y + supSize * 1.3}`} fill="none" stroke={COLOR.support} strokeWidth={1.5} />
            )}
            {Math.abs(r.ry) > 1e-9 && (
              <g>
                <Arrow
                  x1={x} y1={r.ry >= 0 ? y + supSize * 1.3 + 8 + 30 : y + supSize * 1.3 + 8}
                  x2={x} y2={r.ry >= 0 ? y + supSize * 1.3 + 8 : y + supSize * 1.3 + 8 + 30}
                  color={COLOR.reaction} width={1.6}
                />
                <text x={x} y={y + supSize * 1.3 + 56} fontSize={10} fontWeight={600} fill={COLOR.reaction} textAnchor="middle">
                  Ry {fmt(r.ry)} kN
                </text>
              </g>
            )}
            {Math.abs(r.rx) > 1e-9 && (() => {
              const len = 24 + 16 * (Math.abs(r.rx) / maxR);
              const sg = r.rx >= 0 ? 1 : -1;
              const ax = x + dirX * 14;
              return (
                <g>
                  <Arrow x1={ax - sg * len} y1={y - 2} x2={ax} y2={y - 2} color={COLOR.reaction} width={1.6} />
                  <text x={ax - (sg * len) / 2} y={y - 8} fontSize={10} fontWeight={600} fill={COLOR.reaction} textAnchor="middle">
                    Rx {fmt(r.rx)} kN
                  </text>
                </g>
              );
            })()}
            {fixed && (
              <text x={x} y={y + supSize * 1.3 + 69} fontSize={9} fill={COLOR.reaction} textAnchor="middle">
                M {fmt(r.m)} kNm
              </text>
            )}
          </g>
        );
      })}

      {/* dimensions */}
      <g fontSize={9} fill="currentColor" opacity={0.7} textAnchor="middle">
        <text x={(X(nx[0]) + X(nx[4])) / 2} y={H - 4}>L = {num(input.span)} m</text>
        <text x={X(nx[0]) - 24} y={(Y(0) + Y(ny[1])) / 2} transform={`rotate(-90 ${X(nx[0]) - 24} ${(Y(0) + Y(ny[1])) / 2})`}>H1 = {num(input.h1)} m</text>
        <text x={X(nx[4]) + 24} y={(Y(0) + Y(ny[3])) / 2} transform={`rotate(90 ${X(nx[4]) + 24} ${(Y(0) + Y(ny[3])) / 2})`}>H2 = {num(input.h2)} m</text>
      </g>
    </svg>
  );
}

// ---------------------------------------------------------------------------

export type DiagramKind = 'M' | 'V' | 'N' | 'D';

const KINDS: Record<DiagramKind, { title: string; unit: string; color: string }> = {
  M: { title: 'Bending moment M (plotted on the tension side)', unit: 'kNm', color: COLOR.moment },
  V: { title: 'Shear force V', unit: 'kN', color: COLOR.shear },
  N: { title: 'Axial force N (tension +)', unit: 'kN', color: COLOR.axial },
  D: { title: 'Deflected shape', unit: 'mm', color: COLOR.defl },
};

export function FrameDiagram({
  result, kind,
}: { result: PortalResult; kind: DiagramKind }) {
  const { model } = result;
  const { nx, ny, members } = model;
  const res: CaseResult = result.cases[result.chosen];
  const meta = KINDS[kind];
  const W = 460;
  const H = 250;
  const lref = Math.max(nx[4], ...ny);

  const values = (m: number): number[] =>
    kind === 'M' ? res.members[m].M : kind === 'V' ? res.members[m].V : kind === 'N' ? res.members[m].N : [];
  const gmax = Math.max(1e-12, ...members.map((_, m) => Math.max(...values(m).map(Math.abs), 0)));
  const sc = kind === 'D' ? result.deflScaleUsed : (0.12 * lref) / gmax;

  // plotted polyline per member
  const curves: Pt[][] = members.map((mem, m) => {
    const st = res.members[m];
    return st.x.map((x, i): Pt => {
      const bx = nx[mem.ni] + x * mem.ca;
      const by = ny[mem.ni] + x * mem.sa;
      if (kind === 'M') return [bx + sc * st.M[i] * mem.sa, by - sc * st.M[i] * mem.ca];
      if (kind === 'V') return [bx - sc * st.V[i] * mem.sa, by + sc * st.V[i] * mem.ca];
      if (kind === 'N') return [bx - sc * st.N[i] * mem.sa, by + sc * st.N[i] * mem.ca];
      return [bx + sc * st.ux[i], by + sc * st.uy[i]];
    });
  });

  const base: Pt[] = [...nx.map((x, i): Pt => [x, ny[i]]), [nx[0], -0.04 * lref], [nx[4], -0.04 * lref]];
  const { X, Y } = fit([...base, ...curves.flat()], W, H, 42);

  // value labels: peaks of each member and the member ends, once per spot
  const labels: { x: number; y: number; text: string }[] = [];
  const seen = new Set<string>();
  const addLabel = (pt: Pt, text: string) => {
    const key = `${Math.round(X(pt[0]) / 14)}_${Math.round(Y(pt[1]) / 14)}`;
    if (seen.has(key)) return;
    seen.add(key);
    labels.push({ x: X(pt[0]), y: Y(pt[1]), text });
  };
  const anchorOf = (x: number) => (x > W - 70 ? 'end' : 'start');
  if (kind === 'D') {
    let imax = 0;
    let mmax = 0;
    res.members.forEach((st, m) => st.ux.forEach((ux, i) => {
      const d = Math.hypot(ux, st.uy[i]);
      if (d > mmax) { mmax = d; imax = m * (NSEG + 1) + i; }
    }));
    if (mmax > 1e-12) {
      const m = Math.floor(imax / (NSEG + 1));
      addLabel(curves[m][imax % (NSEG + 1)], `${fmt(mmax * 1000)} mm`);
    }
    [1, 2, 3].forEach((i) => {
      const d = res.disp[i];
      addLabel([nx[i] + (sc * d.ux) / 1000, ny[i] + (sc * d.uy) / 1000], `${fmt(d.ux)}, ${fmt(d.uy)}`);
    });
  } else {
    members.forEach((_, m) => {
      const v = values(m);
      let iMax = 0;
      let iMin = 0;
      v.forEach((x, i) => { if (x > v[iMax]) iMax = i; if (x < v[iMin]) iMin = i; });
      [0, NSEG, iMax, iMin].forEach((i) => {
        if (Math.abs(v[i]) > 0.04 * gmax) addLabel(curves[m][i], fmt(v[i]));
      });
    });
  }

  return (
    <svg className="bf-svg" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={meta.title}>
      <text x={8} y={14} fontSize={11} fontWeight={600} fill={meta.color}>{meta.title} ({meta.unit})</text>
      {/* undeformed frame */}
      {members.map((mem, i) => (
        <line
          key={i}
          x1={X(nx[mem.ni])} y1={Y(ny[mem.ni])} x2={X(nx[mem.nj])} y2={Y(ny[mem.nj])}
          stroke={COLOR.frame} strokeWidth={kind === 'D' ? 1.2 : 2.2} strokeDasharray={kind === 'D' ? '4 3' : undefined}
          opacity={kind === 'D' ? 0.6 : 0.8}
        />
      ))}
      {[0, 4].map((ni, k) => {
        const x = X(nx[ni]);
        const y = Y(ny[ni]);
        const fixed = k === 0 ? model.fixL : model.fixR;
        return fixed ? (
          <rect key={ni} x={x - 8} y={y} width={16} height={7} fill={COLOR.support} fillOpacity={0.3} stroke={COLOR.support} />
        ) : (
          <polygon key={ni} points={`${x},${y} ${x - 8},${y + 11} ${x + 8},${y + 11}`} fill="none" stroke={COLOR.support} />
        );
      })}

      {kind !== 'D' &&
        members.map((mem, m) => {
          const poly = curves[m].map((p) => `${X(p[0])},${Y(p[1])}`).join(' ');
          const a: Pt = [nx[mem.ni], ny[mem.ni]];
          const b: Pt = [nx[mem.nj], ny[mem.nj]];
          return (
            <g key={m}>
              <polygon
                points={`${X(a[0])},${Y(a[1])} ${poly} ${X(b[0])},${Y(b[1])}`}
                fill={meta.color} fillOpacity={0.14} stroke="none"
              />
              <polyline points={poly} fill="none" stroke={meta.color} strokeWidth={1.8} strokeLinejoin="round" />
            </g>
          );
        })}
      {kind === 'D' && (
        <polyline
          points={curves.flatMap((c) => c.map((p) => `${X(p[0])},${Y(p[1])}`)).join(' ')}
          fill="none" stroke={meta.color} strokeWidth={2} strokeLinejoin="round"
        />
      )}

      {labels.map((l, i) => (
        <g key={i}>
          <circle cx={l.x} cy={l.y} r={2.5} fill={meta.color} />
          <text
            x={l.x + (anchorOf(l.x) === 'end' ? -5 : 5)} y={l.y - 5} fontSize={10} fontWeight={600}
            fill={meta.color} textAnchor={anchorOf(l.x)}
          >
            {l.text}
          </text>
        </g>
      ))}
      {kind === 'D' && (
        <text x={W - 8} y={H - 6} fontSize={9} fill="currentColor" opacity={0.7} textAnchor="end">
          drawn at {num(sc)} × true size
        </text>
      )}
    </svg>
  );
}
