// Timber screw connection, single-shear timber-to-timber lap splice, load parallel to grain,
// ported from NZS_AS1720_Timber_Screw_Connection.xlsx (NZS AS 1720.1:2022 design format
// N* <= Nd with Nd = phi.k1.k_m.n_ef.Q_k, plus a net-section tension check of each member).
//
// Q_k per screw is the Johansen / European yield model (six failure modes, no rope effect),
// unless a tabulated Q_k is typed into the optional override.
//
// Units: kN, mm, MPa (N.mm for the screw yield moment). Every row keeps the sheet's equation
// text and a live substitution string so a result can be traced by hand.

export interface ScrewInput {
  N: number;        // design axial action N* (kN, magnitude)
  k1: number;       // duration of load factor
  phiJ: number;     // capacity factor, joints
  phiM: number;     // capacity factor, members in tension
  tA: number; bA: number; tB: number; bB: number;
  ftA: number; rhoA: number; ftB: number; rhoB: number;
  km: number;       // joint moisture factor
  d: number; L: number; fu: number;
  pre: number;      // 1 = pre-drilled, 0 = not
  Qopt: number;     // optional tabulated Q_k (kN); NaN = use the yield model
  nx: number; ny: number; sx: number; sy: number; ex: number; kef: number;
  ko: number;       // other factors k_o for the net-section check
  /** Detailing limits in multiples of d: [s_x, s_y, e_x, e_y] for not pre-drilled / pre-drilled. */
  limNP: [number, number, number, number];
  limPD: [number, number, number, number];
  /** Minimum pointside penetration, multiples of d (same for both). */
  limPen: number;
}

export type Status = 'OK' | 'NG';

export interface CalcRow {
  ref: string; label: string; symbol: string; eq: string; sub: string;
  value: number; unit: string; note?: string;
  /** Present on check rows: value is then the utilisation (demand / capacity). */
  status?: Status;
}

export interface DetailRow {
  label: string; symbol: string; provided: number; required: number; status: Status;
}

export interface SummaryRow { no: number; label: string; clause: string; util: number | null; status: Status }

export interface ModeRow { id: string; label: string; value: number; governs: boolean }

export interface ScrewResult {
  error?: undefined;
  // derived inputs
  My: number; nTot: number; nEf: number; lap: number; ey: number;
  t1: number; t2: number; fh1: number; fh2: number; beta: number; ratio: number;
  modes: ModeRow[]; Fvk: number; governing: string; Qk: number;
  Nd: number; utilGroup: number;
  detail: DetailRow[]; detailOk: boolean;
  AnetA: number; NdtA: number; utilA: number;
  AnetB: number; NdtB: number; utilB: number;
  summary: SummaryRow[]; allOk: boolean; overall: 'PASS' | 'FAIL';
  step2: CalcRow[]; step3: CalcRow[]; step4: CalcRow[]; step5: CalcRow[];
  step6: CalcRow[]; step7: CalcRow[]; step9: CalcRow[];
}

export interface ScrewError { error: string }

export const isScrewError = (r: ScrewResult | ScrewError): r is ScrewError => r.error !== undefined;

const g = (v: number) => (Number.isFinite(v) ? String(Number(v.toPrecision(5))) : '-');

const MODE_LABELS: [string, string][] = [
  ['(a)', 'Mode (a): member B embedment'],
  ['(b)', 'Mode (b): member A embedment'],
  ['(c)', 'Mode (c): rigid rotation'],
  ['(d)', 'Mode (d): one plastic hinge in B'],
  ['(e)', 'Mode (e): one plastic hinge in A'],
  ['(f)', 'Mode (f): two plastic hinges'],
];

export function solveScrew(inp: ScrewInput): ScrewResult | ScrewError {
  const {
    N, k1, phiJ, phiM, tA, bA, tB, bB, ftA, rhoA, ftB, rhoB, km, d, L, fu,
    nx, ny, sx, sy, ex, kef, ko,
  } = inp;
  const pre = inp.pre === 1;

  const positive: [number, string][] = [
    [N, 'design action N*'], [k1, 'k1'], [phiJ, 'phi (joints)'], [phiM, 'phi (members)'],
    [tA, 't_A'], [bA, 'b_A'], [tB, 't_B'], [bB, 'b_B'], [ftA, "member A f't"], [ftB, "member B f't"],
    [rhoA, 'member A rho_k'], [rhoB, 'member B rho_k'], [km, 'k_m'], [d, 'screw diameter'],
    [L, 'screw length'], [fu, 'f_u'], [sx, 's_x'], [sy, 's_y'], [ex, 'e_x'], [kef, 'k_ef'], [ko, 'k_o'],
  ];
  for (const [v, name] of positive) {
    if (!(v > 0) || !Number.isFinite(v)) return { error: `Enter a positive value for ${name}.` };
  }
  if (!Number.isInteger(nx) || nx < 1 || nx > 8) return { error: 'Screws per row along grain n_x must be a whole number from 1 to 8.' };
  if (!Number.isInteger(ny) || ny < 1 || ny > 6) return { error: 'Rows across grain n_y must be a whole number from 1 to 6.' };
  if (kef > 1) return { error: 'Row efficiency exponent k_ef cannot exceed 1.' };
  if (bA - ny * d <= 0 || bB - ny * d <= 0) return { error: 'The screw holes use up the whole member width (b - n_y.d <= 0).' };
  if (Number.isFinite(inp.Qopt) && !(inp.Qopt > 0)) return { error: 'The optional tabulated Q_k must be positive, or left blank.' };

  // Screw arrangement (section 5)
  const My = 0.3 * fu * d ** 2.6;
  const nTot = nx * ny;
  const nEf = ny * nx ** kef;
  const lap = 2 * ex + (nx - 1) * sx;
  const ey = (Math.min(bA, bB) - (ny - 1) * sy) / 2;

  // Lateral capacity per screw (section 6)
  const t1 = tB;
  const t2 = Math.max(1, Math.min(L - tB, tA));
  const fh = (rho: number) => (pre ? 0.082 * (1 - 0.01 * d) * rho : 0.082 * rho * d ** -0.3);
  const fh1 = fh(rhoB);
  const fh2 = fh(rhoA);
  const beta = fh2 / fh1;
  const ratio = t2 / t1;

  const a = fh1 * t1 * d / 1000;
  const b = fh2 * t2 * d / 1000;
  const c = (fh1 * t1 * d) / (1 + beta)
    * (Math.sqrt(beta + 2 * beta ** 2 * (1 + ratio + ratio ** 2) + beta ** 3 * ratio ** 2) - beta * (1 + ratio)) / 1000;
  const dm = (1.05 * fh1 * t1 * d) / (2 + beta)
    * (Math.sqrt(2 * beta * (1 + beta) + (4 * beta * (2 + beta) * My) / (fh1 * d * t1 ** 2)) - beta) / 1000;
  const e = (1.05 * fh1 * t2 * d) / (1 + 2 * beta)
    * (Math.sqrt(2 * beta ** 2 * (1 + beta) + (4 * beta * (1 + 2 * beta) * My) / (fh1 * d * t2 ** 2)) - beta) / 1000;
  const fm = 1.15 * Math.sqrt((2 * beta) / (1 + beta)) * Math.sqrt(2 * My * fh1 * d) / 1000;
  const values = [a, b, c, dm, e, fm];
  const Fvk = Math.min(...values);
  const govIdx = values.findIndex((v) => v === Fvk);
  const governing = MODE_LABELS[govIdx][0];
  const modes: ModeRow[] = MODE_LABELS.map(([id, label], k) => ({ id, label, value: values[k], governs: k === govIdx }));
  const useOpt = Number.isFinite(inp.Qopt);
  const Qk = useOpt ? inp.Qopt : Fvk;

  // Design capacity (section 7)
  const Nd = phiJ * k1 * km * nEf * Qk;
  const utilGroup = N / Nd;

  // Detailing (section 8)
  const lim = pre ? inp.limPD : inp.limNP;
  const rowD = (label: string, symbol: string, provided: number, required: number): DetailRow => ({
    label, symbol, provided, required, status: provided >= required ? 'OK' : 'NG',
  });
  const detail: DetailRow[] = [
    rowD('Spacing along grain', 's_x', sx, lim[0] * d),
    rowD('Spacing across grain', 's_y', sy, lim[1] * d),
    rowD('End distance', 'e_x', ex, lim[2] * d),
    rowD('Edge distance', 'e_y', ey, lim[3] * d),
    rowD('Pointside penetration (L - t_B)', 'L - t_B', L - tB, inp.limPen * d),
    rowD('Screw stays inside member A: t_A >= L - t_B', 't_A', tA, L - tB),
  ];
  const detailOk = detail.every((r) => r.status === 'OK');

  // Net-section tension (section 9)
  const AnetA = tA * (bA - ny * d);
  const NdtA = (phiM * k1 * ko * ftA * AnetA) / 1000;
  const AnetB = tB * (bB - ny * d);
  const NdtB = (phiM * k1 * ko * ftB * AnetB) / 1000;
  const utilA = N / NdtA;
  const utilB = N / NdtB;

  const st = (u: number): Status => (u <= 1 ? 'OK' : 'NG');
  const detailUtil = Math.max(...detail.map((r) => (r.provided > 0 ? r.required / r.provided : Infinity)));
  const summary: SummaryRow[] = [
    { no: 1, label: 'Screw group: N* / Nd', clause: 'Section 7', util: utilGroup, status: st(utilGroup) },
    { no: 2, label: 'Member A net-section tension: N* / Ndt', clause: 'Section 9', util: utilA, status: st(utilA) },
    { no: 3, label: 'Member B net-section tension: N* / Ndt', clause: 'Section 9', util: utilB, status: st(utilB) },
    { no: 4, label: 'Detailing checks (spacing, edge / end, penetration)', clause: 'Section 8', util: detailUtil, status: detailOk ? 'OK' : 'NG' },
  ];
  const allOk = summary.every((r) => r.status === 'OK');

  const row = (
    ref: string, label: string, symbol: string, eq: string, sub: string, value: number, unit: string,
    note?: string, status?: Status,
  ): CalcRow => ({ ref, label, symbol, eq, sub, value, unit, note, status });

  const step2: CalcRow[] = [
    row('2.1', 'Design axial action', 'N*', 'input', g(N), N, 'kN', 'From AS/NZS 1170.0 combination; tension or compression'),
    row('2.2', 'Duration of load factor', 'k1', 'Tables sheet', g(k1), k1, '-', 'AS 1720.1 Section 2 (verify table)'),
    row('2.3', 'Capacity factor, joints', 'phi_j', 'input', g(phiJ), phiJ, '-', 'AS 1720.1 Table 2.1 - VERIFY'),
    row('2.4', 'Capacity factor, members in tension', 'phi_m', 'input', g(phiM), phiM, '-', 'AS 1720.1 Table 2.1 - VERIFY'),
  ];

  const step3: CalcRow[] = [
    row('3.1', "Member A f't", "f't,A", 'Tables sheet', g(ftA), ftA, 'MPa'),
    row('3.2', 'Member A rho_k', 'rho_A', 'Tables sheet', g(rhoA), rhoA, 'kg/m3'),
    row('3.3', "Member B f't", "f't,B", 'Tables sheet', g(ftB), ftB, 'MPa'),
    row('3.4', 'Member B rho_k', 'rho_B', 'Tables sheet', g(rhoB), rhoB, 'kg/m3'),
    row('3.5', 'Joint moisture factor', 'k_m', 'Tables sheet', g(km), km, '-', 'AS 1720.1 Section 4 joint factors - VERIFY'),
  ];

  const step4: CalcRow[] = [
    row('4.1', 'Yield moment of screw', 'M_y', '0.3 f_u d^2.6', `0.3 x ${g(fu)} x ${g(d)}^2.6`, My, 'N.mm', 'Round-wire / screw yield moment (EC5 expression)'),
  ];

  const step5: CalcRow[] = [
    row('5.1', 'Total screws', 'n', 'n_x . n_y', `${nx} x ${ny}`, nTot, 'no.'),
    row('5.2', 'Effective number of screws', 'n_ef', 'n_y . n_x^k_ef', `${ny} x ${nx}^${g(kef)}`, nEf, 'no.', 'Row efficiency exponent: 1.0 = no reduction (conservative default 0.9)'),
    row('5.3', 'Lap length', 'L_lap', '2 e_x + (n_x - 1) s_x', `2 x ${g(ex)} + (${nx} - 1) x ${g(sx)}`, lap, 'mm'),
    row('5.4', 'Edge distance (narrower member)', 'e_y', '(min(b_A, b_B) - (n_y - 1) s_y) / 2', `(${g(Math.min(bA, bB))} - (${ny} - 1) x ${g(sy)}) / 2`, ey, 'mm'),
  ];

  const step6: CalcRow[] = [
    row('6.1', 'Headside penetration (= t_B)', 't1', 't_B', g(tB), t1, 'mm'),
    row('6.2', 'Pointside penetration', 't2', 'max(1, min(L - t_B, t_A))', `max(1, min(${g(L)} - ${g(tB)}, ${g(tA)}))`, t2, 'mm', 'L - t_B, limited to t_A'),
    row('6.3', 'Embedment strength, member B', 'f_h1',
      pre ? '0.082 (1 - 0.01 d) rho_B' : '0.082 rho_B d^-0.3',
      pre ? `0.082 x (1 - 0.01 x ${g(d)}) x ${g(rhoB)}` : `0.082 x ${g(rhoB)} x ${g(d)}^-0.3`, fh1, 'MPa', 'EC5-type expression from rho_k'),
    row('6.4', 'Embedment strength, member A', 'f_h2',
      pre ? '0.082 (1 - 0.01 d) rho_A' : '0.082 rho_A d^-0.3',
      pre ? `0.082 x (1 - 0.01 x ${g(d)}) x ${g(rhoA)}` : `0.082 x ${g(rhoA)} x ${g(d)}^-0.3`, fh2, 'MPa'),
    row('6.5', 'Embedment ratio', 'beta', 'f_h2 / f_h1', `${g(fh2)} / ${g(fh1)}`, beta, '-'),
    row('6.6', 'Penetration ratio', 't2 / t1', 't2 / t1', `${g(t2)} / ${g(t1)}`, ratio, '-'),
    row('6.7', MODE_LABELS[0][1], 'F_a', 'f_h1 t1 d', `${g(fh1)} x ${g(t1)} x ${g(d)} / 1000`, a, 'kN'),
    row('6.8', MODE_LABELS[1][1], 'F_b', 'f_h2 t2 d', `${g(fh2)} x ${g(t2)} x ${g(d)} / 1000`, b, 'kN'),
    row('6.9', MODE_LABELS[2][1], 'F_c', 'f_h1 t1 d/(1+b) [sqrt(b + 2b^2(1 + r + r^2) + b^3 r^2) - b(1 + r)]', `beta = ${g(beta)}, r = ${g(ratio)}`, c, 'kN'),
    row('6.10', MODE_LABELS[3][1], 'F_d', '1.05 f_h1 t1 d/(2+b) [sqrt(2b(1+b) + 4b(2+b) M_y/(f_h1 d t1^2)) - b]', `M_y = ${g(My)}, t1 = ${g(t1)}`, dm, 'kN'),
    row('6.11', MODE_LABELS[4][1], 'F_e', '1.05 f_h1 t2 d/(1+2b) [sqrt(2b^2(1+b) + 4b(1+2b) M_y/(f_h1 d t2^2)) - b]', `M_y = ${g(My)}, t2 = ${g(t2)}`, e, 'kN'),
    row('6.12', MODE_LABELS[5][1], 'F_f', '1.15 sqrt(2b/(1+b)) sqrt(2 M_y f_h1 d)', `1.15 x sqrt(2 x ${g(beta)} / (1 + ${g(beta)})) x sqrt(2 x ${g(My)} x ${g(fh1)} x ${g(d)}) / 1000`, fm, 'kN'),
    row('6.13', 'Yield-model capacity (min of modes)', 'F_v,k', 'min(F_a ... F_f)', values.map(g).join(', '), Fvk, 'kN', 'No rope (withdrawal) contribution'),
    row('6.14', 'Characteristic capacity per screw used', 'Q_k', useOpt ? 'tabulated override' : 'F_v,k',
      useOpt ? `override ${g(inp.Qopt)}` : g(Fvk), Qk, 'kN', useOpt ? 'Override from section 4 in use' : `Governing mode ${governing}`),
  ];

  const step7: CalcRow[] = [
    row('7.1', 'Design capacity of screw group', 'N_d', 'phi_j . k1 . k_m . n_ef . Q_k', `${g(phiJ)} x ${g(k1)} x ${g(km)} x ${g(nEf)} x ${g(Qk)}`, Nd, 'kN', 'AS 1720.1 Section 4 design-capacity form (Type 1 joint)'),
    row('7.2', 'Utilisation', 'N* / N_d', 'N* / N_d', `${g(N)} / ${g(Nd)}`, utilGroup, '-', undefined, st(utilGroup)),
  ];

  const step9: CalcRow[] = [
    row('9.1', 'Other factors', 'k_o', 'input', g(ko), ko, '-', 'Moisture / temperature / stability factors (k4, k6, k12 ...) - VERIFY'),
    row('9.2', 'Member A net area', 'A_net,A', 't_A (b_A - n_y d)', `${g(tA)} x (${g(bA)} - ${ny} x ${g(d)})`, AnetA, 'mm2'),
    row('9.3', 'Member A tension capacity', 'N_dt,A', "phi_m . k1 . k_o . f't . A_net", `${g(phiM)} x ${g(k1)} x ${g(ko)} x ${g(ftA)} x ${g(AnetA)} / 1000`, NdtA, 'kN'),
    row('9.4', 'Member A utilisation', 'N* / N_dt', 'N* / N_dt,A', `${g(N)} / ${g(NdtA)}`, utilA, '-', undefined, st(utilA)),
    row('9.5', 'Member B net area', 'A_net,B', 't_B (b_B - n_y d)', `${g(tB)} x (${g(bB)} - ${ny} x ${g(d)})`, AnetB, 'mm2'),
    row('9.6', 'Member B tension capacity', 'N_dt,B', "phi_m . k1 . k_o . f't . A_net", `${g(phiM)} x ${g(k1)} x ${g(ko)} x ${g(ftB)} x ${g(AnetB)} / 1000`, NdtB, 'kN'),
    row('9.7', 'Member B utilisation', 'N* / N_dt', 'N* / N_dt,B', `${g(N)} / ${g(NdtB)}`, utilB, '-', undefined, st(utilB)),
  ];

  return {
    My, nTot, nEf, lap, ey, t1, t2, fh1, fh2, beta, ratio, modes, Fvk, governing, Qk,
    Nd, utilGroup, detail, detailOk, AnetA, NdtA, utilA, AnetB, NdtB, utilB,
    summary, allOk, overall: allOk ? 'PASS' : 'FAIL',
    step2, step3, step4, step5, step6, step7, step9,
  };
}
