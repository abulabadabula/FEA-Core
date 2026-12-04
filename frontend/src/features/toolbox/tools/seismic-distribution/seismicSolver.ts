// Seismic load distribution to lateral force resisting members, ported from the Calc sheet of
// Seismic_Load_Distribution_AS-NZS1170_4_v5.xlsm.
//
// Equivalent static base shear (AS 1170.4 cl 6.2), vertical distribution, then each storey is
// solved separately as a rigid diaphragm with 3 DOF (X, Y, rotation) about the centre of mass.
// Accidental eccentricity +/-ea.b and the 100% + 30% rule give the design shear of each member.
// Units: kN, m, mm (K in kN/mm, displacements in mm, rotations in mrad).

import { SPECTRUM, type Family } from './seismicLibrary.ts';

export const MAX_LEVELS = 12;
export const MAX_VERTICES = 20;
export const MAX_MEMBERS = 150;

export interface TypeDef { name: string; family: Family; k: number; n: number; kt: number; mu: number; sp: number }
export interface LevelDef { name: string; h: number; G: number; Q: number; psi: number; clad: number }
export interface MemberDef {
  id: string; type: string; level: number; active: boolean;
  x1: number; y1: number; x2: number; y2: number; // NaN when blank
  kOverride: number; g: number; gc: number;
}
export interface DirOverride { mu: number; sp: number; kt: number; t1: number } // NaN = use library

export interface SeismicInput {
  Z: number; kp: number; siteClass: string; ea: number; comb: number; driftLimit: number;
  typeX: string; typeY: string; overX: DirOverride; overY: DirOverride;
  levels: LevelDef[]; outline: [number, number][]; library: TypeDef[]; members: MemberDef[];
}

export interface DirResult {
  typeName: string; typeFound: boolean; mu: number; sp: number; kt: number; T1: number;
  Ch: number; kpZ: number; Cd: number; k: number; V: number;
}

export interface LevelResult {
  index: number; name: string; active: boolean; h: number; H: number; W: number;
  Fx: number; Fy: number; Vx: number; Vy: number; count: number; stable: boolean;
  xR: number; yR: number; Kt: number;
  dX: number; dY: number; rot: number; ratioX: number; ratioY: number; uX: number; uY: number;
  vertX: number; vertY: number; check: string;
}

export interface MemberResult {
  row: number; id: string; type: string; family: Family | ''; point: boolean; status: string;
  active: boolean; level: number; x1: number; y1: number; x2: number; y2: number;
  L: number; K: number; cos: number; sin: number;
  design1: number; design2: number; noAcc1: number; noAcc2: number;
  M: number; T: number; G: number; Gc: number; down: number; up: number;
}

export interface SeismicResult {
  area: number; perimeter: number; Cx: number; Cy: number; xmin: number; xmax: number; ymin: number; ymax: number;
  bX: number; bY: number; eaX: number; eaY: number; Wt: number; hn: number;
  X: DirResult; Y: DirResult;
  levels: LevelResult[]; members: MemberResult[];
  warnings: string[]; limit: number;
}

const num = (v: number) => (Number.isFinite(v) ? v : 0);

function chOf(T: number, cls: string): number {
  const s = SPECTRUM[cls] ?? SPECTRUM.Ce;
  if (T <= 0.1) return s.a0 + s.a1 * T;
  if (T <= 1.5) return Math.min(s.cap, s.b / T);
  return s.c / (T * T);
}

function direction(
  typeName: string, lib: TypeDef[], o: DirOverride, inp: SeismicInput, hn: number, Wt: number,
): DirResult {
  const t = lib.find((x) => x.name === typeName);
  const mu = Number.isFinite(o.mu) ? o.mu : t ? t.mu : 1;
  const sp = Number.isFinite(o.sp) ? o.sp : t ? t.sp : 1;
  const kt = Number.isFinite(o.kt) ? o.kt : t ? t.kt : 0.05;
  const T1 = Number.isFinite(o.t1) ? o.t1 : 1.25 * kt * hn ** 0.75;
  const Ch = chOf(T1, inp.siteClass);
  const kpZ = inp.kp * inp.Z;
  const Cd = mu > 0 ? (kpZ * Ch * sp) / mu : 0;
  const k = T1 <= 0.5 ? 1 : T1 >= 2.5 ? 2 : 1 + (T1 - 0.5) / 2;
  return { typeName, typeFound: !!t, mu, sp, kt, T1, Ch, kpZ, Cd, k, V: Cd * Wt };
}

export function solveSeismic(inp: SeismicInput): SeismicResult {
  const c = inp.comb;
  // ---- outline (shoelace)
  const pts = inp.outline;
  const n = pts.length;
  let A2 = 0, sx = 0, sy = 0, per = 0;
  for (let i = 0; i < n; i++) {
    const [x, y] = pts[i];
    const [x2, y2] = pts[(i + 1) % n];
    const cross = x * y2 - x2 * y;
    A2 += cross / 2; sx += (x + x2) * cross; sy += (y + y2) * cross;
    per += Math.hypot(x2 - x, y2 - y);
  }
  if (n < 3) { A2 = 0; sx = 0; sy = 0; }
  const area = Math.abs(A2);
  const Cx = area > 0 ? sx / (6 * A2) : 0;
  const Cy = area > 0 ? sy / (6 * A2) : 0;
  const xs = pts.map((p) => p[0]); const ys = pts.map((p) => p[1]);
  const xmin = n ? Math.min(...xs) : 0, xmax = n ? Math.max(...xs) : 0;
  const ymin = n ? Math.min(...ys) : 0, ymax = n ? Math.max(...ys) : 0;
  const bX = ymax - ymin, bY = xmax - xmin;
  const eaX = inp.ea * bX, eaY = inp.ea * bY;

  // ---- levels
  const lv = Array.from({ length: MAX_LEVELS }, (_, i) => inp.levels[i]
    ?? { name: '', h: 0, G: 0, Q: 0, psi: 0, clad: 0 });
  const act = lv.map((l) => l.h > 0);
  const W = lv.map((l, i) => (act[i] ? area * (l.G + l.psi * l.Q) + per * l.clad : 0));
  const Wt = W.reduce((a, b) => a + b, 0);
  const hn = Math.max(0, ...lv.map((l) => l.h));
  const H = lv.map((l, i) => (act[i] ? l.h - (i > 0 ? lv[i - 1].h : 0) : 0));

  const X = direction(inp.typeX, inp.library, inp.overX, inp, hn, Wt);
  const Y = direction(inp.typeY, inp.library, inp.overY, inp, hn, Wt);

  const dist = (d: DirResult) => {
    const J = lv.map((l, i) => (act[i] ? W[i] * l.h ** d.k : 0));
    const sum = J.reduce((a, b) => a + b, 0);
    const F = J.map((j) => (sum > 0 ? (d.V * j) / sum : 0));
    const V = F.map((_, i) => (act[i] ? F.slice(i).reduce((a, b) => a + b, 0) : 0));
    return { F, V };
  };
  const dx = dist(X), dy = dist(Y);

  // ---- members
  const ms: MemberResult[] = inp.members.slice(0, MAX_MEMBERS).map((m, row) => {
    const t = inp.library.find((x) => x.name === m.type);
    const family: Family | '' = t ? t.family : '';
    const point = family === 'Column';
    const x1 = num(m.x1), y1 = num(m.y1);
    const x2 = point ? x1 : num(m.x2), y2 = point ? y1 : num(m.y2);
    const L = point ? 1 : Math.hypot(x2 - x1, y2 - y1);
    const coordsOk = Number.isFinite(m.x1) && Number.isFinite(m.y1)
      && (point || (Number.isFinite(m.x2) && Number.isFinite(m.y2)));
    const lvl = Number.isInteger(m.level) && m.level >= 1 && m.level <= MAX_LEVELS ? m.level : 0;
    const typeOk = !!t;
    const hasId = m.id !== '';
    const levelUsed = lvl > 0 && act[lvl - 1];
    const on = m.active && hasId && typeOk && coordsOk && L > 0 && lvl >= 1 && levelUsed;
    const status = !m.active ? 'Inactive' : !hasId ? 'No ID' : lvl === 0 ? 'Bad level'
      : !levelUsed ? 'Level not used' : !typeOk ? 'Type not found' : !coordsOk ? 'Coordinates?'
        : L <= 0 ? 'Zero length' : 'OK';
    const cs = on ? (point ? 1 : (x2 - x1) / L) : 0;
    const sn = on ? (point ? 0 : (y2 - y1) / L) : 0;
    const K = on ? (Number.isFinite(m.kOverride) ? m.kOverride : (t ? t.k : 0) * L ** (t ? t.n : 1)) : 0;
    return {
      row, id: m.id, type: m.type, family, point, status, active: on, level: lvl, x1, y1, x2, y2, L, K,
      cos: cs, sin: sn, design1: 0, design2: 0, noAcc1: 0, noAcc2: 0,
      M: 0, T: 0, G: num(m.g), Gc: num(m.gc), down: 0, up: 0,
    };
  });

  // ---- per-level diaphragm
  const levels: LevelResult[] = [];
  const unit: Record<number, { X0: number[]; Xp: number[]; Xm: number[]; Y0: number[]; Yp: number[]; Ym: number[] }> = {};
  for (let li = 0; li < MAX_LEVELS; li++) {
    const on = ms.filter((m) => m.active && m.level === li + 1);
    let k11 = 0, k12 = 0, k13 = 0, k22 = 0, k23 = 0, k33 = 0;
    const geo = on.map((m) => {
      const ddx = (m.x1 + m.x2) / 2 - Cx, ddy = (m.y1 + m.y2) / 2 - Cy;
      const g = m.sin * ddx - m.cos * ddy;
      const g2 = m.point ? m.cos * ddx + m.sin * ddy : 0;
      const S = m.point ? m.K : 0;
      k11 += m.K * m.cos * m.cos + S * m.sin * m.sin;
      k12 += (m.K - S) * m.cos * m.sin;
      k13 += m.K * m.cos * g - S * m.sin * g2;
      k22 += m.K * m.sin * m.sin + S * m.cos * m.cos;
      k23 += m.K * m.sin * g + S * m.cos * g2;
      k33 += m.K * g * g + S * g2 * g2;
      return { m, g, g2, S };
    });
    const det = k11 * (k22 * k33 - k23 ** 2) - k12 * (k12 * k33 - k23 * k13) + k13 * (k12 * k23 - k22 * k13);
    const stable = k11 > 0 && k22 > 0 && k33 > 0 && det > 1e-9 * k11 * k22 * k33;
    const i11 = stable ? (k22 * k33 - k23 ** 2) / det : 0;
    const i12 = stable ? (k13 * k23 - k12 * k33) / det : 0;
    const i13 = stable ? (k12 * k23 - k13 * k22) / det : 0;
    const i22 = stable ? (k11 * k33 - k13 ** 2) / det : 0;
    const i23 = stable ? (k12 * k13 - k11 * k23) / det : 0;
    const i33 = stable ? (k11 * k22 - k12 ** 2) / det : 0;
    const xR = i33 > 0 ? Cx - i23 / i33 : Cx;
    const yR = i33 > 0 ? Cy + i13 / i33 : Cy;
    const Kt = i33 > 0 ? 1 / i33 : 0;
    const d = (fx: number, fy: number, mz: number) =>
      [i11 * fx + i12 * fy + i13 * mz, i12 * fx + i22 * fy + i23 * mz, i13 * fx + i23 * fy + i33 * mz];
    const u = { X0: d(1, 0, 0), Xp: d(1, 0, -eaX), Xm: d(1, 0, eaX), Y0: d(0, 1, 0), Yp: d(0, 1, eaY), Ym: d(0, 1, -eaY) };
    unit[li] = u;
    const Vx = dx.V[li], Vy = dy.V[li];
    // member forces for unit storey shear
    for (const { m, g, g2, S } of geo) {
      const f1 = (q: number[]) => m.K * (m.cos * q[0] + m.sin * q[1] + g * q[2]);
      const f2 = (q: number[]) => S * (-m.sin * q[0] + m.cos * q[1] + g2 * q[2]);
      const env = (a: number, b: number) => Math.max(a * Vx + c * b * Vy, c * a * Vx + b * Vy);
      const aJ = Math.max(Math.abs(f1(u.Xp)), Math.abs(f1(u.Xm)));
      const aK = Math.max(Math.abs(f1(u.Yp)), Math.abs(f1(u.Ym)));
      const aL = Math.max(Math.abs(f2(u.Xp)), Math.abs(f2(u.Xm)));
      const aM = Math.max(Math.abs(f2(u.Yp)), Math.abs(f2(u.Ym)));
      m.design1 = env(aJ, aK); m.design2 = env(aL, aM);
      m.noAcc1 = env(Math.abs(f1(u.X0)), Math.abs(f1(u.Y0)));
      m.noAcc2 = env(Math.abs(f2(u.X0)), Math.abs(f2(u.Y0)));
    }
    // drift at every outline vertex
    let dX = 0, dY = 0, vX = 0, vY = 0;
    if (act[li]) {
      pts.forEach(([px, py], j) => {
        const ux = (q: number[]) => q[0] - q[2] * (py - Cy);
        const uy = (q: number[]) => q[1] + q[2] * (px - Cx);
        const comb = (fn: (q: number[]) => number) => {
          let best = 0;
          for (const a of [u.Xp, u.Xm]) for (const b of [u.Yp, u.Ym]) {
            const A = Math.abs(Vx * fn(a)), B = Math.abs(Vy * fn(b));
            best = Math.max(best, A + c * B, c * A + B);
          }
          return best;
        };
        const sx2 = comb(ux), sy2 = comb(uy);
        if (sx2 > dX) { dX = sx2; vX = j + 1; }
        if (sy2 > dY) { dY = sy2; vY = j + 1; }
      });
    }
    const ratioX = H[li] > 0 ? dX / (H[li] * 1000) : 0;
    const ratioY = H[li] > 0 ? dY / (H[li] * 1000) : 0;
    const uX = X.sp > 0 ? (ratioX * X.mu) / X.sp : 0;
    const uY = Y.sp > 0 ? (ratioY * Y.mu) / Y.sp : 0;
    const limit = inp.driftLimit / 100;
    levels.push({
      index: li + 1, name: lv[li].name, active: act[li], h: lv[li].h, H: H[li], W: W[li],
      Fx: dx.F[li], Fy: dy.F[li], Vx, Vy, count: on.length, stable, xR, yR, Kt,
      dX, dY, rot: act[li] ? Math.max(Vx * Math.abs(u.Xp[2]), Vx * Math.abs(u.Xm[2]), Vy * Math.abs(u.Yp[2]), Vy * Math.abs(u.Ym[2])) : 0,
      ratioX, ratioY, uX, uY, vertX: vX, vertY: vY,
      check: act[li] ? (Math.max(uX, uY) <= limit ? 'OK' : 'EXCEEDS') : '',
    });
  }

  // ---- overturning and end loads (same ID, this level and above)
  for (const m of ms) {
    if (!m.active || m.point) continue;
    const same = ms.filter((o) => o.active && o.id === m.id && o.level >= m.level);
    m.M = same.reduce((s, o) => s + (o.point ? 0 : o.design1) * H[o.level - 1], 0);
    m.T = m.L > 0 ? m.M / m.L : 0;
    m.G = same.reduce((s, o) => s + o.G, 0);
    m.Gc = same.reduce((s, o) => s + o.Gc, 0);
    m.down = m.Gc / 2 + m.T;
    m.up = Math.max(0, m.T - (0.9 * m.G) / 2);
  }

  // ---- warnings
  const w: string[] = [];
  if (n < 3) w.push('Outline needs at least 3 vertices.');
  if (Wt <= 0) w.push('No seismic weight (check levels and loads).');
  if (!X.typeFound || !Y.typeFound) w.push('System type for X or Y not found in library.');
  for (const l of levels) {
    if (l.active && !l.stable) w.push(`Level ${l.name}: lateral system unstable or missing stiffness in X, Y or torsion.`);
  }
  if (inp.members.some((m, i) => m.active && m.id !== '' && !ms[i]?.active)) {
    w.push('Some active members are excluded (see Status on Members).');
  }

  return {
    area, perimeter: per, Cx, Cy, xmin, xmax, ymin, ymax, bX, bY, eaX, eaY, Wt, hn, X, Y,
    levels, members: ms, warnings: w, limit: inp.driftLimit / 100,
  };
}
