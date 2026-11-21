import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { FEAApi } from '@/lib/backend/api';
import type { ModalContext, ModalContributionPage, ModalInput, ModalOverview, RevisionDetail } from '@/lib/backend/contracts';
import { checkContributionPage, checkModalContext, checkModalReference } from '@/lib/backend/modalContext';
import { canonical } from './modalView';

export function useModalMass(api: FEAApi, project: string, identity: string, job: string | null, overview: ModalOverview | null, source: string, onFailure: () => void) {
  const binding = useMemo(() => overview ? canonical([identity, project, job, overview, source]) : '', [identity, project, job, overview, source]);
  const active = useRef(binding); active.current = binding;
  const request = useRef<AbortController | null>(null), epoch = useRef(0);
  const [data, setData] = useState<{ binding: string; context: ModalContext; page: ModalContributionPage | null; verified: boolean } | null>(null);
  const [state, setState] = useState({ binding: '', status: 'idle', error: '' });
  const clear = useCallback(() => { epoch.current++; request.current?.abort(); setData(null); setState({ binding: '', status: 'idle', error: '' }); }, []);
  useEffect(() => { clear(); return () => { epoch.current++; request.current?.abort(); }; }, [binding, api, clear]);
  const invalidateVerification = useCallback(() => setData(previous => previous?.verified ? { ...previous, verified: false } : previous), []);
  const read = async (offset?: number, verify?: { revision: RevisionDetail | null; input?: ModalInput; dirty: boolean }) => {
    if (!binding || !overview) return;
    request.current?.abort(); const controller = new AbortController(), version = ++epoch.current; request.current = controller;
    setState({ binding, status: 'loading', error: '' }); setData(null);
    const timer = setTimeout(() => controller.abort(new DOMException('Modal mass read timed out', 'TimeoutError')), 20000);
    try {
      const [context, page] = await Promise.all([api.modalContext(project, overview.result_id, controller.signal), offset === undefined ? null : api.modalContributions(project, overview.result_id, { offset, limit: 100 }, controller.signal)]);
      checkModalContext(context, overview);
      if (data?.binding === binding && canonical(context.mass) !== canonical(data.context.mass)) throw new Error('MODAL_CONTEXT_BINDING_INVALID');
      if (page) checkContributionPage(page, context, offset!);
      if (verify) {
        checkModalReference(context, verify.revision, verify.input, verify.dirty);
        const checked = await api.verifyModalReference(project, overview.result_id, { revision_id: verify.revision!.metadata.revision_id, input: verify.input!, input_hash: context.mass!.input_hash, mass_hash: context.mass!.mass_hash, dependency_hash: context.mass!.dependency_hash, compiled_hash: context.provenance.compiled_hash, mesh_hash: context.provenance.mesh?.mesh_hash ?? null, implementation_hash: context.provenance.implementation_hash }, controller.signal);
        checkModalContext(checked, overview);
        if (canonical(checked) !== canonical(context)) throw new Error('MODAL_CONTEXT_BINDING_INVALID');
      }
      controller.signal.throwIfAborted();
      if (active.current === binding && version === epoch.current) { setData({ binding, context, page, verified: !!verify }); setState({ binding, status: 'ready', error: '' }); }
    } catch (failure) {
      if (active.current === binding && version === epoch.current) { setData(null); onFailure(); setState({ binding, status: controller.signal.aborted && controller.signal.reason?.name !== 'TimeoutError' ? 'cancelled' : 'error', error: failure instanceof Error ? failure.message : 'MODAL_MASS_READ_FAILED' }); }
    } finally { clearTimeout(timer); controller.abort(); if (request.current === controller) request.current = null; }
  };
  return { invalidateVerification, context: data?.binding === binding ? data.context : null, page: data?.binding === binding ? data.page : null, verified: data?.binding === binding && data.verified, status: state.binding === binding ? state.status : 'idle', error: state.binding === binding ? state.error : '', read: () => read(), pageAt: (offset: number) => read(offset), verify: (revision: RevisionDetail | null, input: ModalInput | undefined, dirty: boolean) => read(undefined, { revision, input, dirty }), cancel: () => { clear(); setState({ binding, status: 'cancelled', error: '' }); } };
}
