import { startStatusPolling } from '@/lib/backend/statusPolling';
import { profile } from '@/lib/backend/config';
import { useEffect, useRef, useState } from 'react';
import { useAuth } from '@/contexts/AuthContext';
import { Button } from '@/components/ui/button';
import { APIError, type FEAApi } from '@/lib/backend/api';
import type { SpectrumExportStatus, SpectrumStatus } from '@/lib/backend/contracts';

type Pending = { key: string; jobId: string | null };
const uuid = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i;
const terminal = new Set(['succeeded', 'failed', 'cancelled']);
function restore(scope: string): Pending | null {
  const raw = localStorage.getItem(scope);
  if (!raw) return null;
  if (raw.length > 512) throw new APIError('SPECTRUM_CSV_RECOVERY_INVALID');
  const value = JSON.parse(raw) as Pending;
  if (!value || !uuid.test(value.key) || (value.jobId !== null && !uuid.test(value.jobId))) throw new APIError('SPECTRUM_CSV_RECOVERY_INVALID');
  return value;
}

export function SpectrumCSVControls({ source }: { source: SpectrumStatus }) {
  const { api, user } = useAuth();
  const scope = `fea-spectrum-csv/1:${user?.id}:${source.job.project_id}:${source.job.job_id}:${source.output!.artifact.checksum}`;
  return <CSVControls key={scope} api={api} source={source} scope={scope}/>;
}

function CSVControls({ api, source, scope }: { api: FEAApi; source: SpectrumStatus; scope: string }) {
  const [initial] = useState(() => {
    try { return { pending: restore(scope), error: '' }; }
    catch { return { pending: null, error: 'SPECTRUM_CSV_RECOVERY_INVALID' }; }
  });
  const [pending, setPending] = useState(initial.pending);
  const [status, setStatus] = useState<SpectrumExportStatus | null>(null);
  const [error, setError] = useState(initial.error);
  const [busy, setBusy] = useState(false);
  const [epoch, setEpoch] = useState(0);
  const operation = useRef<AbortController | null>(null);
  const project = source.job.project_id, job = source.job.job_id;
  const checksum = source.output!.artifact.checksum;
  const working = !!pending && (!status || !terminal.has(status.job.state));
  useEffect(() => () => operation.current?.abort(), []);

  function validate(value: SpectrumExportStatus) {
    if (value.job.kind !== 'spectrum_export' || value.job.project_id !== project ||
        value.source.source_job_id !== job || value.source.request.expected_receipt_checksum !== checksum) throw new APIError('API_PROTOCOL_INVALID');
    return value;
  }
  useEffect(() => {
    if (!pending?.jobId) return;
    return startStatusPolling(async signal => {
        const value = await api.spectrumExportStatus(project, pending.jobId!, signal);
        signal.throwIfAborted();
        if (value.job.job_id !== pending.jobId) throw new APIError('API_PROTOCOL_INVALID');
        setStatus(validate(value)); setError('');
        return terminal.has(value.job.state);
      }, failure => { setStatus(null); setError(failure instanceof APIError ? failure.code : 'SPECTRUM_CSV_STATUS_FAILED'); },
      () => setError('Automatic refresh paused. Use Refresh status to continue.'), profile === 'cloud');
  }, [api, project, job, checksum, pending?.jobId, epoch]);

  async function run(work: (signal: AbortSignal) => Promise<void>) {
    if (operation.current) return;
    const controller = new AbortController(); operation.current = controller;
    setBusy(true); setError('');
    try { await work(controller.signal); }
    catch (failure) { if (!controller.signal.aborted) setError(failure instanceof APIError ? failure.code : 'SPECTRUM_CSV_REQUEST_FAILED'); }
    finally { if (operation.current === controller) operation.current = null; if (!controller.signal.aborted) setBusy(false); }
  }
  function persist(value: Pending) {
    localStorage.setItem(scope, JSON.stringify(value)); setPending(value);
  }
  const submit = () => void run(async signal => {
    if (!navigator.locks) throw new APIError('SPECTRUM_CSV_LOCK_UNAVAILABLE');
    await navigator.locks.request(scope, { signal }, async () => {
      let value = restore(scope);
      if (value?.jobId) {
        const current = validate(await api.spectrumExportStatus(project, value.jobId, signal));
        if (!['failed', 'cancelled'].includes(current.job.state)) { setPending(value); setStatus(current); return; }
        value = null;
      }
      value ??= { key: crypto.randomUUID(), jobId: null };
      // Persist the exact source-bound key before HTTP so lost responses recover safely.
      persist(value);
      const result = validate(await api.submitSpectrumCSV(project, job, { format: 'csv', expected_receipt_checksum: checksum }, value.key, signal));
      signal.throwIfAborted();
      persist({ ...value, jobId: result.job.job_id }); setStatus(result);
    });
  });
  const download = () => void run(async signal => {
    if (!pending?.jobId) return;
    const current = validate(await api.spectrumExportStatus(project, pending.jobId, signal));
    if (current.job.state !== 'succeeded' || !current.output) throw new APIError('SPECTRUM_CSV_NOT_READY');
    const blob = await api.downloadExport(project, current.output.artifact, signal);
    validate(await api.spectrumExportStatus(project, pending.jobId, signal));
    signal.throwIfAborted();
    const url = URL.createObjectURL(blob), anchor = document.createElement('a');
    anchor.href = url; anchor.download = `spectrum-${job}.csv`; anchor.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
  return <section aria-label="Spectrum CSV export" className="space-y-2 rounded border p-2">
    <p>CSV preserves all scalar peaks, directions, units and frozen metadata. Components are non simultaneous.</p>
    {profile === 'cloud' && <p>Cloud background tasks are disabled. Existing completed files remain available.</p>}
    <div className="flex flex-wrap gap-2">
      <Button size="sm" onClick={submit} disabled={profile === 'cloud' || busy || !!initial.error || (!!pending?.jobId && working)}>{pending && !pending.jobId ? 'Recover spectrum CSV task' : 'Create spectrum CSV task'}</Button>
      <Button size="sm" variant="outline" disabled={busy || !pending?.jobId || !working} onClick={() => void run(async signal => { await api.cancel(project, pending!.jobId!, signal); signal.throwIfAborted(); setEpoch(v => v + 1); })}>Cancel spectrum CSV task</Button>
      <Button size="sm" variant="outline" disabled={busy || !pending?.jobId} onClick={() => setEpoch(v => v + 1)}>Refresh spectrum CSV status</Button>
      <Button size="sm" variant="outline" disabled={busy || status?.job.state !== 'succeeded' || !status.output || !!error} onClick={download}>Download spectrum CSV</Button>
    </div>
    <p role="status" aria-label="Spectrum CSV status">{status ? `${status.job.state}${status.job.error_code ? ` · ${status.job.error_code}` : ''}` : pending ? 'Awaiting spectrum CSV status' : 'No spectrum CSV task'}{status?.output && ` · ${status.output.conversion.rows} scalar rows`}</p>
    {error && <p role="alert">{error}</p>}
  </section>;
}
