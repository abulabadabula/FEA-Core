import { useEffect, useRef, useState } from 'react';
import { APIError, type FEAApi } from '@/lib/backend/api';
import type { ModalInput, ModalOverview, RevisionDetail, SpectrumDependencyQuery, SpectrumDependencyReview, SpectrumPeakPage, SpectrumStatus, SpectrumSubmission } from '@/lib/backend/contracts';
import { beginSpectrumAttempt, rejectSpectrumAttempt, finishSpectrumPending, prepareSpectrumPending, readSpectrumPending, type SpectrumPending } from '@/lib/backend/spectrumSession';
import { checkModalContext, checkModalReference } from '@/lib/backend/modalContext';
import { parseSpectrum, checkSpectrumPage } from '@/lib/backend/spectrumView';
import { checkSpectrumStatus } from '@/lib/backend/spectrumHistory';
import { loadSpectrumMap, sameSpectrum, type SpectrumMap, type SpectrumComponent } from '@/lib/backend/spectrumMap';
import type { SpectrumPeakRow } from '@/lib/backend/contracts';
import { canonical } from './modalView';

export function useSpectrum(api: FEAApi, project: string, identity: string, source: string, overview: ModalOverview | null, revision: RevisionDetail | null, selectedJob: string | null = null) {
  const binding = JSON.stringify([identity, project, source, overview?.result_id, revision?.metadata.revision_id, selectedJob]);
  const scope = `fea-spectrum/1:${identity}:${project}:${overview?.result_id ?? ''}`;
  const current = useRef(binding); current.current = binding;
  const request = useRef<AbortController | null>(null), epoch = useRef(0);
  const [data, setData] = useState<{ binding: string; review?: SpectrumDependencyReview; query?: SpectrumDependencyQuery; status?: SpectrumStatus; page?: SpectrumPeakPage; map?: SpectrumMap; mapProbe?: SpectrumPeakRow }>({ binding });
  const [activity, setActivity] = useState({ binding, busy: false, error: '' });
  const [journal, setJournal] = useState<{ scope: string; pending: SpectrumPending | null }>({ scope, pending: null });
  useEffect(() => {
    epoch.current++; request.current?.abort(); setData({ binding }); setActivity({ binding, busy: false, error: '' });
    try { setJournal({ scope, pending: readSpectrumPending(localStorage, scope) }); }
    catch { setJournal({ scope, pending: null }); setActivity({ binding, busy: false, error: 'SPECTRUM_RECOVERY_STORAGE_UNAVAILABLE' }); }
    if (overview && selectedJob) void run(async signal => {
      const status = await api.spectrumStatus(project, selectedJob, signal);
      checkSpectrumStatus(status, project, overview.result_id, selectedJob);
      return { status };
    });
    return () => { epoch.current++; request.current?.abort(); };
  }, [binding, scope, api]);
  const visible = data.binding === binding ? data : null;
  async function run(work: (signal: AbortSignal) => Promise<Partial<typeof data>>) {
    request.current?.abort(); const controller = new AbortController(), version = ++epoch.current; request.current = controller;
    setActivity({ binding, busy: true, error: '' });
    const timer = setTimeout(() => controller.abort(new DOMException('Spectrum request timed out', 'TimeoutError')), 20000);
    try {
      const result = await work(controller.signal); controller.signal.throwIfAborted();
      if (current.current === binding && epoch.current === version) setData(previous => ({ ...(previous.binding === binding ? previous : { binding }), ...result }));
    } catch (failure) {
      if (current.current === binding && epoch.current === version) { setData({ binding }); setActivity({ binding, busy: false, error: failure instanceof Error ? failure.message : 'SPECTRUM_REQUEST_FAILED' }); }
    } finally { clearTimeout(timer); if (current.current === binding && epoch.current === version) setActivity(previous => ({ ...previous, busy: false })); if (request.current === controller) request.current = null; }
  }
  function invalidate() { epoch.current++; request.current?.abort(); setData({ binding }); setActivity({ binding, busy: false, error: '' }); }
  async function send(pending: SpectrumPending, signal: AbortSignal) {
    if (!overview) throw new Error('SPECTRUM_MODAL_PARENT_REQUIRED');
    if (!navigator.locks) throw new Error('SPECTRUM_RECOVERY_LOCK_UNAVAILABLE');
    return navigator.locks.request(scope, { signal }, async () => {
      const mayReject = beginSpectrumAttempt(localStorage, scope, pending.key);
      try {
        const status = await api.submitSpectrum(project, overview.result_id, JSON.parse(pending.body) as SpectrumSubmission, pending.key, signal);
        if (status.source.source_result_id !== overview.result_id || status.job.kind !== 'response_spectrum') throw new Error('SPECTRUM_STATUS_BINDING_INVALID');
        finishSpectrumPending(localStorage, scope, pending.key, status.job.job_id);
        if (current.current === binding) setJournal({ scope, pending: readSpectrumPending(localStorage, scope) });
        return { status, page: undefined, map: undefined, mapProbe: undefined };
      } catch (error) {
        // Earlier ambiguous sends may already have committed, even if this retry is denied.
        if (mayReject && !pending.jobId && error instanceof APIError && error.status >= 400 && error.status < 500 && error.status !== 408) rejectSpectrumAttempt(localStorage, scope, pending.key);
        if (current.current === binding) setJournal({ scope, pending: readSpectrumPending(localStorage, scope) });
        throw error;
      }
    });
  }
  const pending = journal.scope === scope ? journal.pending : null;
  return { scope, pending, query: visible?.query, review: visible?.review, status: visible?.status, page: visible?.page, map: visible?.map, mapProbe: visible?.mapProbe, busy: activity.binding === binding && activity.busy, error: activity.binding === binding ? activity.error : '', invalidate,
    hideMap: () => { epoch.current++; request.current?.abort(); setData(previous => ({ ...previous, map: undefined, mapProbe: undefined })); setActivity({ binding, busy: false, error: '' }); },
    loadMap: (component: SpectrumComponent) => run(async signal => {
      if (!visible?.status || !overview) throw new Error('SPECTRUM_RESULT_NOT_READY');
      const map = await loadSpectrumMap(api, project, visible.status, overview, component, signal);
      return { map, mapProbe: undefined };
    }),
    probeMap: (nodeId: string) => run(async signal => {
      const expected = visible?.status, node = visible?.map?.nodes.find(n => n.id === nodeId);
      if (!expected || !node?.row) throw new Error('SPECTRUM_MAP_PROBE_UNAVAILABLE');
      const status = await api.spectrumStatus(project, expected.job.job_id, signal);
      sameSpectrum(status, expected);
      const page = await api.spectrumPeaks(project, expected.job.job_id, { offset: node.row.index, limit: 1 }, signal);
      checkSpectrumPage(page, expected, node.row.index);
      if (page.rows.length !== 1 || canonical(page.rows[0]) !== canonical(node.row)) throw new Error('SPECTRUM_MAP_PROBE_INVALID');
      sameSpectrum(await api.spectrumStatus(project, expected.job.job_id, signal), expected);
      return { status, mapProbe: page.rows[0] };
    }),
    reviewInput: (text: string, input: ModalInput | undefined, dirty: boolean) => run(async signal => {
      if (!overview) throw new Error('SPECTRUM_MODAL_PARENT_REQUIRED');
      const settings = parseSpectrum(text), context = await api.modalContext(project, overview.result_id, signal);
      checkModalContext(context, overview); checkModalReference(context, revision, input, dirty);
      const query: SpectrumDependencyQuery = { settings, modal: { revision_id: revision!.metadata.revision_id, input: input!, input_hash: context.mass!.input_hash, mass_hash: context.mass!.mass_hash, dependency_hash: context.mass!.dependency_hash, compiled_hash: context.provenance.compiled_hash, mesh_hash: context.provenance.mesh?.mesh_hash ?? null, implementation_hash: context.provenance.implementation_hash } };
      const review = await api.spectrumDependency(project, overview.result_id, query, signal);
      checkModalContext(review.context, overview);
      return { review, query, status: undefined, page: undefined, map: undefined, mapProbe: undefined };
    }),
    submit: (wall: number, memory: number) => run(async signal => {
      if (!overview || !visible?.review || !visible.query) throw new Error('SPECTRUM_REVIEW_REQUIRED');
      if (!Number.isInteger(wall) || wall < 1 || wall > 120 || !Number.isInteger(memory) || memory < 32 || memory > 2048) throw new Error('SPECTRUM_RESOURCE_BUDGET_INVALID');
      const body = { query: visible.query, expected_review_hash: visible.review.review_hash, wall_time_seconds: wall, memory_mib: memory };
      if (!navigator.locks) throw new Error('SPECTRUM_RECOVERY_LOCK_UNAVAILABLE');
      const pending = await navigator.locks.request(scope, { signal }, () => {
        signal.throwIfAborted();
        return prepareSpectrumPending(localStorage, scope, body, () => crypto.randomUUID());
      });
      if (current.current === binding) setJournal({ scope, pending });
      signal.throwIfAborted();
      return send(pending, signal);
    }),
    recover: () => run(async signal => {
      const pending = readSpectrumPending(localStorage, scope);
      if (!pending) throw new Error('SPECTRUM_PENDING_SUBMISSION_NOT_FOUND');
      return send(pending, signal);
    }),
    refresh: (id: string) => run(async signal => {
      const status = await api.spectrumStatus(project, id, signal);
      if (!overview) throw new Error('SPECTRUM_MODAL_PARENT_REQUIRED');
      checkSpectrumStatus(status, project, overview.result_id, id);
      return { status, page: undefined, map: undefined, mapProbe: undefined };
    }),
    peaks: (offset: number) => run(async signal => {
      if (!visible?.status) throw new Error('SPECTRUM_JOB_REQUIRED');
      const status = await api.spectrumStatus(project, visible.status.job.job_id, signal);
      const page = await api.spectrumPeaks(project, status.job.job_id, { offset, limit: 20 }, signal);
      checkSpectrumPage(page, status, offset); return { status, page };
    }),
    download: () => run(async signal => {
      if (!visible?.status || visible.status.job.state !== 'succeeded') throw new Error('SPECTRUM_RESULT_NOT_READY');
      const job = visible.status.job.job_id, blob = await api.downloadSpectrum(project, job, signal);
      signal.throwIfAborted(); if (current.current !== binding) throw new Error('SPECTRUM_EXPORT_BINDING_INVALID');
      const url = URL.createObjectURL(blob);
      try { const link = document.createElement('a'); link.href = url; link.download = `spectrum-${job}.json`; link.click(); }
      finally { URL.revokeObjectURL(url); }
      return {};
    }),
    cancelJob: () => run(async signal => {
      if (!visible?.status) throw new Error('SPECTRUM_JOB_REQUIRED');
      await api.cancel(project, visible.status.job.job_id, signal);
      return { status: await api.spectrumStatus(project, visible.status.job.job_id, signal), page: undefined };
    }),
  };
}
