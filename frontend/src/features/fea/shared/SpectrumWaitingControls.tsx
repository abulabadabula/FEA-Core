import { startStatusPolling } from '@/lib/backend/statusPolling';
import { profile } from '@/lib/backend/config';
import { useEffect, useRef, useState } from 'react';
import { useAuth } from '@/contexts/AuthContext';
import { Button } from '@/components/ui/button';
import { APIError, type FEAApi } from '@/lib/backend/api';
import type { FrozenPlan, JobResponse, SpectrumSettings, SpectrumWaitingStatus, SpectrumWaitingSubmission } from '@/lib/backend/contracts';
import { parseSpectrum } from '@/lib/backend/spectrumView';
import { waitingRejectionIsDefinite, beginWaitingAttempt, rejectWaitingAttempt, checkWaitingPlan, checkWaitingStatus, emptyWaitingDraft, finishWaitingPending, prepareWaitingPending, readWaitingDraft, readWaitingPending, saveWaitingDraft, type WaitingDraft } from '@/lib/backend/spectrumWaiting';
import { SpectrumCurve } from './SpectrumControls';
import { canonical } from './modalView';

const terminal = new Set(['succeeded', 'failed', 'cancelled']);
const inputClass = 'w-full rounded border bg-background p-1';
export function SpectrumWaitingControls(props: { parent: JobResponse; definitions: SpectrumSettings[]; blocked: boolean; selectedId?: string | null; onOpen: (id: string) => void }) {
  const { api, user } = useAuth();
  const scope = `fea-spectrum-wait/1:${user?.id}:${props.parent.project_id}:${props.parent.job_id}:${props.parent.plan_hash}`;
  return <WaitingControls key={scope} {...props} api={api} scope={scope}/>;
}

function WaitingControls({ api, scope, parent, definitions, blocked, selectedId, onOpen }: {
  api: FEAApi; scope: string; parent: JobResponse; definitions: SpectrumSettings[];
  blocked: boolean; selectedId?: string | null; onOpen: (id: string) => void;
}) {
  const [initial] = useState(() => {
    try { return { draft: readWaitingDraft(localStorage, scope), pending: readWaitingPending(localStorage, scope), error: '' }; }
    catch { return { draft: emptyWaitingDraft(), pending: null, error: 'SPECTRUM_WAIT_STORAGE_UNAVAILABLE' }; }
  });
  const [draft, setDraft] = useState(initial.draft), [pending, setPending] = useState(initial.pending);
  const [plan, setPlan] = useState<FrozenPlan | null>(null);
  const [rawStatus, setStatus] = useState<SpectrumWaitingStatus | null>(null);
  const [review, setReview] = useState<string | null>(null);
  const [error, setError] = useState(''), [busy, setBusy] = useState(false), [epoch, setEpoch] = useState(0);
  const operation = useRef<AbortController | null>(null);
  const project = parent.project_id, jobId = selectedId || pending?.jobId;
  const status = rawStatus?.job.job_id === jobId ? rawStatus : null;
  const working = !!jobId && (!status || !terminal.has(status.job.state));
  useEffect(() => () => operation.current?.abort(), []);
  useEffect(() => {
    const controller = new AbortController();
    void api.frozenPlan(project, parent.plan_id, controller.signal).then(value => {
      if (controller.signal.aborted) return;
      if (value.plan.request.kind !== 'modal') return;
      checkWaitingPlan(value, parent, project); setPlan(value);
    }).catch(failure => { if (!controller.signal.aborted) { setPlan(null); setError(failure instanceof Error ? failure.message : 'SPECTRUM_WAIT_PLAN_FAILED'); } });
    return () => controller.abort();
  }, [api, project, parent.job_id, parent.plan_id, parent.plan_hash, parent.revision_id]);
  useEffect(() => {
    if (!jobId || !plan) return;
    return startStatusPolling(async signal => {
        const value = await api.spectrumDependencyStatus(project, jobId, signal);
        signal.throwIfAborted();
        checkWaitingStatus(value, parent, jobId, plan); setStatus(value); setError('');
        return terminal.has(value.job.state);
      }, failure => { setStatus(null); setError(failure instanceof Error ? failure.message : 'SPECTRUM_WAIT_STATUS_FAILED'); },
      () => setError('Automatic refresh paused. Use Refresh status to continue.'), profile === 'cloud');
  }, [api, project, jobId, parent.job_id, parent.plan_id, parent.plan_hash, parent.revision_id, plan, epoch]);

  const wallLimit = Math.min(120, plan?.plan.execution?.budgets.wall_time_seconds ?? 0);
  const memoryLimit = Math.min(2048, plan?.plan.execution?.budgets.memory_mib ?? 0);
  let settings: SpectrumSettings | null = null, body: SpectrumWaitingSubmission | null = null, diagnostic = '';
  try {
    if (draft.text) settings = parseSpectrum(draft.text);
    const wall = Number(draft.wall), memory = Number(draft.memory);
    if (settings && wallLimit > 0 && memoryLimit >= 32 && Number.isInteger(wall) && wall > 0 && wall <= wallLimit && Number.isInteger(memory) && memory >= 32 && memory <= memoryLimit) body = { expected_plan_hash: parent.plan_hash, settings, wall_time_seconds: wall, memory_mib: memory };
  } catch (failure) { diagnostic = failure instanceof Error ? failure.message : 'SPECTRUM_INPUT_INVALID'; }
  const serialized = body ? JSON.stringify(body) : null;
  const reviewed = !!serialized && serialized === review;
  function edit(patch: Partial<WaitingDraft>) {
    const next = { ...draft, ...patch }; setDraft(next); setReview(null);
    try { saveWaitingDraft(localStorage, scope, next); setError(''); }
    catch { setError('SPECTRUM_WAIT_STORAGE_UNAVAILABLE'); }
  }
  async function run(work: (signal: AbortSignal) => Promise<void>) {
    if (operation.current) return;
    const controller = new AbortController(); operation.current = controller;
    setBusy(true); setError('');
    try { await work(controller.signal); }
    catch (failure) { if (!controller.signal.aborted) setError(failure instanceof Error ? failure.message : 'SPECTRUM_WAIT_REQUEST_FAILED'); }
    finally { if (operation.current === controller) operation.current = null; if (!controller.signal.aborted) setBusy(false); }
  }
  const submit = (recover: boolean) => void run(async signal => {
    if (!navigator.locks) throw new Error('SPECTRUM_WAIT_LOCK_UNAVAILABLE');
    await navigator.locks.request(scope, { signal }, async () => {
      const previous = readWaitingPending(localStorage, scope);
      setPending(previous);
      let restart: SpectrumWaitingStatus | undefined;
      if (recover && (!previous || previous.jobId)) throw new Error('SPECTRUM_WAIT_RECOVERY_REQUIRED');
      if (!recover && (blocked || !body || !reviewed || initial.error)) throw new Error('SPECTRUM_WAIT_REVIEW_REQUIRED');
      if (previous?.jobId) {
        const current = await api.spectrumDependencyStatus(project, previous.jobId, signal);
        signal.throwIfAborted(); checkWaitingStatus(current, parent, previous.jobId, plan ?? undefined);
        if (!terminal.has(current.job.state)) { setPending(previous); setStatus(current); return; }
        if (['failed', 'cancelled'].includes(current.job.state)) restart = current;
      }
      const value = recover ? previous! : prepareWaitingPending(localStorage, scope, body!, () => crypto.randomUUID(), restart);
      const request = JSON.parse(value.body) as SpectrumWaitingSubmission;
      if (request.expected_plan_hash !== parent.plan_hash) throw new Error('SPECTRUM_WAIT_PARENT_INVALID');
      setPending(value);
      const mayReject = beginWaitingAttempt(localStorage, scope, value.key);
      try {
        const result = await api.submitWaitingSpectrum(project, parent.job_id, request, value.key, signal);
        signal.throwIfAborted(); checkWaitingStatus(result, parent, undefined, plan ?? undefined);
        if (canonical(result.dependency.query.settings) !== canonical(request.settings) || result.dependency.wall_time_seconds !== request.wall_time_seconds || result.dependency.memory_mib !== request.memory_mib) throw new Error('SPECTRUM_WAIT_REQUEST_BINDING_INVALID');
        setPending(finishWaitingPending(localStorage, scope, value.key, result.job.job_id)); setStatus(result);
      } catch (failure) {
        if (mayReject && failure instanceof APIError && waitingRejectionIsDefinite(failure.code, failure.status)) rejectWaitingAttempt(localStorage, scope, value.key);
        if (!signal.aborted) setPending(readWaitingPending(localStorage, scope));
        throw failure;
      }
    });
  });
  if (!plan) return error ? <p role="alert">{error}</p> : null;
  return <fieldset aria-label="Waiting spectrum workflow" className="min-w-0 space-y-2 rounded border p-2"><legend>Spectrum · wait for selected modal job</legend>
    <p className="break-all">Parent {parent.job_id} · revision {parent.revision_id} · plan {parent.plan_hash}</p>
    <p>Freeze this modal plan and explicit spectrum settings now. Coverage and period compatibility are checked after modal publication; failures stop the spectrum job. Cancelling this request leaves the modal job running.</p>
    <label className="block">Waiting project spectrum<select aria-label="Waiting project spectrum" className={inputClass} value="" disabled={busy} onChange={event => { const value = definitions.find(d => d.id === event.target.value); if (value) edit({ text: JSON.stringify(value, null, 2) }); }}><option value="">Load saved parameters</option>{definitions.map(value => <option key={value.id}>{value.id}</option>)}</select></label>
    <label className="block">Waiting spectrum JSON<textarea aria-label="Waiting spectrum JSON" className={`${inputClass} h-32 font-mono`} maxLength={1048576} value={draft.text} disabled={busy} onChange={event => edit({ text: event.target.value })}/></label>
    {settings && <SpectrumCurve settings={settings}/>}
    <label className="block">Waiting spectrum wall budget<input aria-label="Waiting spectrum wall budget" className={inputClass} type="number" min={1} max={wallLimit} value={draft.wall} disabled={busy} onChange={event => edit({ wall: event.target.value })}/></label>
    <label className="block">Waiting spectrum memory budget<input aria-label="Waiting spectrum memory budget" className={inputClass} type="number" min={32} max={memoryLimit} value={draft.memory} disabled={busy} onChange={event => edit({ memory: event.target.value })}/></label>
    {profile === 'cloud' && <p>Cloud background tasks are disabled. Existing completed files remain available.</p>}
    <div className="flex flex-wrap gap-2">
      <Button size="sm" variant="outline" disabled={busy || blocked || !body || !!initial.error} onClick={() => setReview(serialized)}>Review waiting spectrum request</Button>
      <Button size="sm" disabled={profile === 'cloud' || busy || blocked || !reviewed || working || !!selectedId || !!initial.error || (!!pending && !pending.jobId && !pending.rejected) || ['failed', 'cancelled', 'cancel_requested'].includes(parent.state)} onClick={() => submit(false)}>Queue spectrum after modal</Button>
      {pending && !pending.jobId && !pending.rejected && !selectedId && <Button size="sm" disabled={profile === 'cloud' || busy || !!initial.error} onClick={() => submit(true)}>Recover waiting spectrum submission</Button>}
      <Button size="sm" variant="outline" disabled={busy || !jobId || !working || !status || !!error} onClick={() => void run(async signal => { const current = await api.spectrumDependencyStatus(project, jobId!, signal); checkWaitingStatus(current, parent, jobId!, plan); await api.cancel(project, jobId!, signal); signal.throwIfAborted(); setEpoch(v => v + 1); })}>Cancel waiting spectrum</Button>
      <Button size="sm" variant="outline" disabled={busy || !jobId} onClick={() => setEpoch(v => v + 1)}>Refresh waiting spectrum status</Button>
      <Button size="sm" variant="outline" disabled={busy || status?.job.state !== 'succeeded' || !status.output} onClick={() => onOpen(status!.job.job_id)}>Open completed spectrum</Button>
    </div>
    <p role="status" aria-label="Waiting spectrum review">{reviewed ? 'Waiting spectrum request reviewed for this parent and these parameters.' : 'Review required before a new submission.'}</p>
    <p role="status" aria-label="Waiting spectrum status">{status ? `${!status.resolved && status.job.state === 'queued' ? 'Waiting for modal result · ' : ''}${status.job.state} · attempts ${status.job.attempt_count} · reserved ${status.job.reserved_ms} ms${status.job.error_code ? ` · ${status.job.error_code}` : ''}` : pending && !pending.jobId && !pending.rejected ? 'Submission acknowledgement missing; recover the original request.' : 'No waiting spectrum task'}</p>
    {status && <details><summary>Frozen waiting spectrum request</summary><pre className="overflow-auto whitespace-pre-wrap break-all">{JSON.stringify(status.dependency, null, 2)}</pre></details>}
    {pending && !pending.jobId && <p>Recovery resends the original saved parameters for this modal job.</p>}
    {blocked && <p>New requests require the current saved model and unchanged modal inputs.</p>}
    {(diagnostic || initial.error || error) && <p role="alert">{diagnostic || initial.error || error}</p>}
  </fieldset>;
}
