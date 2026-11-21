import type { SpectrumSettings, SpectrumPeakPage, SpectrumStatus } from './contracts';

const identifier = /^[A-Za-z][A-Za-z0-9_.:-]{0,127}$/;
function keys(value: object, allowed: string[]) {
  if (Object.keys(value).some(key => !allowed.includes(key))) throw new Error('SPECTRUM_UNKNOWN_FIELD');
}
export function parseSpectrum(text: string): SpectrumSettings {
  if (new TextEncoder().encode(text).length > 1048576) throw new Error('SPECTRUM_INPUT_TOO_LARGE');
  const s = JSON.parse(text) as SpectrumSettings;
  if (!s || !identifier.test(s.id) || !['SRSS', 'CQC'].includes(s.modal_combination) || !['SRSS', 'ABS'].includes(s.direction_combination) || !Array.isArray(s.excitations) || s.excitations.length < 1 || s.excitations.length > 3 || !(Number.isFinite(s.minimum_mass_ratio) && s.minimum_mass_ratio! > 0 && s.minimum_mass_ratio! <= 1) || !['reject', 'warn'].includes(s.insufficient_mass!)) throw new Error('SPECTRUM_SETTINGS_INVALID');
  keys(s, ['id', 'excitations', 'modal_combination', 'direction_combination', 'minimum_mass_ratio', 'insufficient_mass']);
  const directions = new Set<string>();
  for (const e of s.excitations) {
    const f = e?.function;
    if (!e || !['UX', 'UY', 'UZ'].includes(e.direction) || directions.has(e.direction) || !(Number.isFinite(e.scale_m_s2) && e.scale_m_s2 > 0) || !['reject', 'constant'].includes(e.extrapolation) || (e.ordinate !== undefined && e.ordinate !== 'dimensionless_pseudo_acceleration') || (e.interpolation !== undefined && e.interpolation !== 'linear_period') || !f || !identifier.test(f.id) || f.kind !== 'response_spectrum' || !Number.isFinite(f.damping) || f.damping < 0 || f.damping >= 1 || !Array.isArray(f.points) || f.points.length < 2 || f.points.length > 10000) throw new Error('SPECTRUM_EXCITATION_INVALID');
    directions.add(e.direction);
    keys(e, ['direction', 'function', 'scale_m_s2', 'ordinate', 'interpolation', 'extrapolation']);
    keys(f, ['id', 'kind', 'damping', 'points']);
    for (let i = 0; i < f.points.length; i++) {
      const p = f.points[i];
      if (!Array.isArray(p) || p.length !== 2 || !p.every(Number.isFinite) || p[0] < 0 || p[1] < 0 || (i > 0 && p[0] <= f.points[i - 1][0])) throw new Error('SPECTRUM_FUNCTION_ORDER_OR_ORDINATE');
    }
    e.ordinate ??= 'dimensionless_pseudo_acceleration';
    e.interpolation ??= 'linear_period';
  }
  return s;
}

export function checkSpectrumPage(page: SpectrumPeakPage, status: SpectrumStatus, offset: number): void {
  const settings = status.source.query.settings;
  if (!status.output || status.job.state !== 'succeeded' || page.job_id !== status.job.job_id || page.source_result_id !== status.source.source_result_id || page.artifact_checksum !== status.output.artifact.checksum || JSON.stringify(page.settings) !== JSON.stringify(settings) || page.simultaneous_signed_vector !== false || page.rows.length > 100 || page.direction_mass_ratios.length !== settings.excitations.length || page.direction_mass_ratios.some(v => !Number.isFinite(v) || v < 0 || v > 1.00000001) || new TextEncoder().encode(JSON.stringify(page)).length > 1048576) throw new Error('SPECTRUM_PAGE_BINDING_INVALID');
  if (page.rows.some((r, i) => r.index !== offset + i || !Number.isFinite(r.peak) || r.peak < 0 || r.directional_peaks.length !== settings.excitations.length || r.directional_peaks.some(v => !Number.isFinite(v) || v < 0)) || (page.next_offset !== null && (!page.rows.length || page.next_offset !== offset + page.rows.length))) throw new Error('SPECTRUM_PAGE_CURSOR_INVALID');
}
