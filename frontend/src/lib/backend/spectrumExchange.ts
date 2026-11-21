import type { SpectrumExportMetadata, SpectrumStatus } from './contracts';
import { canonical } from '../../features/fea/shared/modalView.ts';

export const SPECTRUM_EXCHANGE_BYTES = 67_108_864 + 2_097_152 + 128;
export async function checkSpectrumExchange(bytes: ArrayBuffer, status: SpectrumStatus): Promise<void> {
  const data = new Uint8Array(bytes), boundary = data.indexOf(10);
  if (data.length > SPECTRUM_EXCHANGE_BYTES || boundary < 0 || boundary >= 2_097_152 || data[data.length - 2] !== 125 || data[data.length - 1] !== 10) throw new Error('SPECTRUM_EXPORT_FRAMING_INVALID');
  const header = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(data.subarray(0, boundary)) + 'null}') as { schema_version: string; metadata: SpectrumExportMetadata; receipt: null };
  const m = header.metadata, source = m?.source;
  if (header.schema_version !== 'fea-spectrum-exchange/1' || header.receipt !== null || m?.schema_version !== 'fea-spectrum-export-metadata/1' || m.analysis !== 'response_spectrum' || m.dtype !== 'float64' || m.unsigned_scalar_peaks !== true || m.simultaneous_signed_vector !== false || !source?.output || source.job.kind !== 'response_spectrum' || source.job.state !== 'succeeded' || status.job.state !== 'succeeded' || source.job.job_id !== status.job.job_id || source.job.project_id !== status.job.project_id || source.job.revision_id !== status.job.revision_id || source.job.plan_id !== status.job.plan_id || source.job.plan_hash !== status.job.plan_hash || canonical(source.source) !== canonical(status.source) || canonical(source.output) !== canonical(status.output)) throw new Error('SPECTRUM_EXPORT_BINDING_INVALID');
  const raw = data.subarray(boundary + 1, data.length - 2), ref = source.output.artifact;
  if (ref.byte_length < 1 || ref.byte_length > 67_108_864 || raw.byteLength !== ref.byte_length) throw new Error('SPECTRUM_EXPORT_LENGTH_INVALID');
  const checksum = 'sha256:' + Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', raw))).map(v => v.toString(16).padStart(2, '0')).join('');
  if (checksum !== ref.checksum) throw new Error('SPECTRUM_EXPORT_CHECKSUM_INVALID');
}
