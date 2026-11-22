import { startStatusPolling } from '@/lib/backend/statusPolling';
import { profile } from '@/lib/backend/config';
import { useEffect, useRef, useState } from 'react';
import { useRoute } from 'wouter';
import { useAuth } from '@/contexts/AuthContext';
import { Button } from '@/components/ui/button';
import { APIError, type FEAApi } from '@/lib/backend/api';
import type { ExportRequest, ExportStatus, ResultOverview } from '@/lib/backend/contracts';

const terminal = new Set(['succeeded', 'failed', 'cancelled']);
const input = 'mt-1 w-full rounded border bg-background p-1';
type Pending = { key: string; request: ExportRequest; jobId: string | null };
const uuid = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i;

function restore(key: string): Pending | null {
  try {
    const text = localStorage.getItem(key);
    if (!text || text.length > 8192) return null;
    const value = JSON.parse(text) as Pending;
    if (!uuid.test(value.key) || (value.jobId !== null && !uuid.test(value.jobId)) ||
        !['csv', 'json'].includes(value.request.format) || typeof value.request.query.field !== 'string') return null;
    return value;
  } catch { return null; }
}

export function ServerResultExportPanel({ overview }: { overview: ResultOverview }) {
  const { api, user } = useAuth();
  const [, params] = useRoute('/editor/:projectId');
  const project = params?.projectId ?? '';
  const key = `fea-export/1:${user?.id}:${project}:${overview.result_id}`;
  return <ExportControls key={key} storageKey={key} api={api} project={project} overview={overview}/>;
}

function ExportControls({ api, project, overview, storageKey }: {
  api: FEAApi; project: string; overview: ResultOverview; storageKey: string;
}) {
  const fields = [...new Set(overview.summary.extrema.map(row => row.field))];
  const [pending, setPending] = useState(() => restore(storageKey));
  const [field, setField] = useState(pending?.request.query.field ?? fields[0] ?? 'nodal_translation');
  const [caseId, setCase] = useState(pending?.request.query.case_ids?.[0] ?? '');
  const [component, setComponent] = useState(pending?.request.query.components?.[0] ?? '');
  const [entity, setEntity] = useState(pending?.request.query.entity_ids?.[0] ?? '');
  const [format, setFormat] = useState<ExportRequest['format']>(pending?.request.format ?? 'csv');
  const [status, setStatus] = useState<ExportStatus | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [epoch, setEpoch] = useState(0);
  const operation = useRef<AbortController | null>(null);
  const active = useRef(true);
  const working = !!pending && (!status || !terminal.has(status.job.state));
  const components = [...new Set(overview.summary.extrema.filter(row => row.field === field).map(row => row.component))];

  useEffect(() => { active.current = true; return () => { active.current = false; operation.current?.abort(); }; }, [api]);
  useEffect(() => {
    if (!pending?.jobId) return;
    return startStatusPolling(async signal => {
        const value = await api.exportStatus(project, pending.jobId!, signal);
        signal.throwIfAborted();
        if (value.source.source_result_id !== overview.result_id || value.job.job_id !== pending.jobId) throw new APIError('API_PROTOCOL_INVALID');
        setStatus(value); setError('');
        return terminal.has(value.job.state);
      }, failure => { setStatus(null); setError(failure instanceof APIError ? failure.code : 'EXPORT_STATUS_FAILED'); },
      () => setError('Automatic refresh paused. Use Refresh status to continue.'), profile === 'cloud');
  }, [api, project, pending?.jobId, overview.result_id, epoch]);

  async function run(work: (signal: AbortSignal) => Promise<void>) {
    if (operation.current) return;
    const controller = new AbortController(); operation.current = controller;
    setBusy(true); setError('');
    try { await work(controller.signal); }
    catch (failure) { if (active.current && !controller.signal.aborted) setError(failure instanceof APIError ? failure.code : 'EXPORT_REQUEST_FAILED'); }
    finally { if (operation.current === controller) operation.current = null; if (active.current) setBusy(false); }
  }
  function persist(value: Pending) {
    localStorage.setItem(storageKey, JSON.stringify(value));
    setPending(value);
  }
  const submit = () => void run(async signal => {
    if ((!pending || pending.jobId) && entity.trim() && !/^[A-Za-z][A-Za-z0-9_.:-]{0,127}$/.test(entity.trim())) throw new APIError('EXPORT_ENTITY_INVALID');
    const value: Pending = pending && !pending.jobId ? pending : {
      key: crypto.randomUUID(), jobId: null,
      request: { format, query: { field: field as ExportRequest['query']['field'], case_ids: caseId ? [caseId] : [],
        components: component ? [component] : [], entity_ids: entity.trim() ? [entity.trim()] : [], limit: 200 } },
    };
    persist(value); setStatus(null);
    const result = await api.submitExport(project, overview.result_id, value.request, value.key, signal);
    signal.throwIfAborted();
    if (result.source.source_result_id !== overview.result_id) throw new APIError('API_PROTOCOL_INVALID');
    persist({ ...value, jobId: result.job.job_id }); setStatus(result);
  });
  const cancel = () => void run(async signal => {
    if (!pending?.jobId) return;
    await api.cancel(project, pending.jobId, signal);
    signal.throwIfAborted(); setEpoch(value => value + 1);
  });
  const download = () => void run(async signal => {
    if (!pending?.jobId) return;
    const current = await api.exportStatus(project, pending.jobId, signal);
    if (current.source.source_result_id !== overview.result_id || current.job.state !== 'succeeded' || !current.output) throw new APIError('EXPORT_UNAVAILABLE');
    const blob = await api.downloadExport(project, current.output.artifact, signal);
    signal.throwIfAborted();
    const url = URL.createObjectURL(blob), anchor = document.createElement('a');
    anchor.href = url; anchor.download = `static-result-${overview.result_id}.${current.source.request.format}`;
    anchor.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
  return <section aria-label="Result export" className="space-y-2 rounded border p-2">
    <h4 className="font-semibold">Export frozen static results</h4>
    <p>Result {overview.result_id} · revision {overview.revision_id}</p>
    <fieldset disabled={busy || working} className="space-y-2">
      <label className="block">Export field<select aria-label="Export field" className={input} value={field} onChange={event => { setField(event.target.value); setComponent(''); }}>{fields.map(value => <option key={value}>{value}</option>)}</select></label>
      <label className="block">Export case<select aria-label="Export case" className={input} value={caseId} onChange={event => setCase(event.target.value)}><option value="">All static cases</option>{overview.summary.case_ids.map(value => <option key={value}>{value}</option>)}</select></label>
      <label className="block">Export component<select aria-label="Export component" className={input} value={component} onChange={event => setComponent(event.target.value)}><option value="">All components</option>{components.map(value => <option key={value}>{value}</option>)}</select></label>
      <label className="block">Export source entity<input aria-label="Export source entity" className={input} value={entity} onChange={event => setEntity(event.target.value)} placeholder="All source entities" maxLength={128}/></label>
      <label className="block">Export format<select aria-label="Export format" className={input} value={format} onChange={event => setFormat(event.target.value as ExportRequest['format'])}><option value="csv">CSV · typed field table</option><option value="json">JSON · engineering exchange report</option></select></label>
    </fieldset>
    {profile === 'cloud' && <p>Cloud background tasks are disabled. Existing completed files remain available.</p>}
    <div className="flex flex-wrap gap-2">
      <Button size="sm" onClick={submit} disabled={profile === 'cloud' || busy || (!!pending?.jobId && working) || !fields.length}>{pending && !pending.jobId ? 'Retry export submission' : 'Create result export'}</Button>
      <Button size="sm" variant="outline" onClick={cancel} disabled={busy || !pending?.jobId || !working}>Cancel export task</Button>
      <Button size="sm" variant="outline" onClick={() => setEpoch(value => value + 1)} disabled={busy || !pending?.jobId}>Refresh export status</Button>
      <Button size="sm" variant="outline" onClick={download} disabled={busy || status?.job.state !== 'succeeded' || !status.output || !!error}>Download verified export</Button>
      {busy && <Button size="sm" variant="outline" onClick={() => operation.current?.abort()}>Stop export request</Button>}
    </div>
    <p role="status" aria-label="Export task status">{status ? `${status.job.state}${status.job.error_code ? ` · ${status.job.error_code}` : ''}` : pending ? 'Awaiting export status' : 'No export task'}{status?.output && ` · ${status.output.rows} field rows · ${status.output.artifact.byte_length} bytes`}</p>
    {pending && <p>Task scope: {pending.request.format} · {pending.request.query.field} · {pending.request.query.case_ids?.join(', ') || 'all cases'} · {pending.request.query.components?.join(', ') || 'all components'} · {pending.request.query.entity_ids?.join(', ') || 'all entities'}</p>}
    {error && <p role="alert">{error} · Retry uses the saved submission key. Refresh checks current access.</p>}
    {status?.output && <p className="break-all">SHA-256: {status.output.artifact.checksum}</p>}
    <p>All matching normalized float64 rows, SI units and availability are retained. Reports identify sampling, full-source extrema and uncovered checks. No design-code compliance conclusion is generated.</p>
  </section>;
}
