import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { APIError, type FEAApi } from '@/lib/backend/api';
import type { ModalOverview, ModalShapeRow, RevisionDetail } from '@/lib/backend/contracts';
import { loadModalGeometry, modalBinding, modalPhase, TAU, type ModalGeometry, type ModalMotion } from './modalView';

const initialMotion = (): ModalMotion => ({ amplitude: 10, playing: false, phase: Math.PI / 2, rate: .5, startedAt: 0 });
export function useModalViewer(api: FEAApi, project: string, identity: string, jobId: string | null, overview: ModalOverview | null, revision: RevisionDetail | null, panelOpen: boolean) {
  const binding = useMemo(() => modalBinding(identity, project, jobId, overview, revision), [identity, project, jobId, overview, revision]);
  const current = useRef(binding); current.current = binding;
  const cache = useMemo(() => ({entries:new Map<string, {geometry:ModalGeometry;bytes:number}>(), bytes:0}),[binding,api]);
  const request = useRef<AbortController | null>(null), epoch = useRef(0);
  const [data, setData] = useState<{ binding: string; geometry: ModalGeometry } | null>(null);
  const [probe, setProbe] = useState<{ binding: string; rows: ModalShapeRow[] } | null>(null);
  const [status, setStatus] = useState('idle'), [error, setError] = useState('');
  const motion = useRef(initialMotion());
  const [settings, setSettings] = useState(initialMotion);
  const configure = useCallback((patch: Partial<Pick<ModalMotion, 'amplitude' | 'rate' | 'playing' | 'phase'>>) => {
    const now = performance.now(), next = { ...motion.current, phase: modalPhase(motion.current, now), startedAt: now, ...patch };
    if (!Number.isFinite(next.amplitude) || next.amplitude < 0 || next.amplitude > 100 || !Number.isFinite(next.rate) || next.rate < .1 || next.rate > 2 || !Number.isFinite(next.phase) || next.phase < 0 || next.phase > TAU) return;
    motion.current = next; setSettings(next);
  }, []);
  const hide = useCallback(() => {
    epoch.current++; request.current?.abort(); setData(null); setProbe(null); setError(''); setStatus('idle');
    motion.current = initialMotion(); setSettings(motion.current);
  }, []);
  useEffect(() => { hide(); return () => { epoch.current++; request.current?.abort(); }; }, [binding, api, hide]);
  useEffect(() => {
    const pause = () => { if (document.hidden) configure({ playing: false }); };
    document.addEventListener('visibilitychange', pause);
    return () => document.removeEventListener('visibilitychange', pause);
  }, [configure]);
  useEffect(() => { if (!panelOpen) configure({ playing: false }); }, [panelOpen, configure]);
  const execute = async (modeId: string, nodeId?: string) => {
    if (!binding || !overview || !revision) return;
    request.current?.abort(); const controller = new AbortController(), version = ++epoch.current, active = binding;
    request.current = controller;
    setError(''); setStatus(nodeId ? 'probing' : 'loading'); setProbe(null);
    if (!nodeId) { setData(null); motion.current = initialMotion(); setSettings(motion.current); }
    else configure({ playing: false });
    const timeout = setTimeout(() => controller.abort(new DOMException('Modal view timed out', 'TimeoutError')), 20000);
    try {
      const hit=cache.entries.get(modeId);
      const geometry = hit?.geometry ?? await loadModalGeometry((query, signal) => api.modalShapes(project, overview.result_id, query, signal), overview, revision, modeId, controller.signal, signal => api.modalGeometry(project, overview.result_id, signal));
      if (data?.binding === active && data.geometry.mappingHash && geometry.mappingHash !== data.geometry.mappingHash) throw new Error('MODAL_VIEW_BINDING_INVALID');
      controller.signal.throwIfAborted();
      if (nodeId && !geometry.nodes.some(n => n.id === nodeId)) throw new Error('MODAL_PROBE_UNAVAILABLE');
      if (current.current === active && version === epoch.current) {
        if(!hit){
          const bytes=new TextEncoder().encode(JSON.stringify(geometry)).length;
          if(bytes<=8*1048576){
            while(cache.entries.size>=6||cache.bytes+bytes>8*1048576){const key=cache.entries.keys().next().value;if(key===undefined)break;cache.bytes-=cache.entries.get(key)!.bytes;cache.entries.delete(key);}
            cache.entries.set(modeId,{geometry,bytes});cache.bytes+=bytes;
          }
        }
        setData({ binding: active, geometry });
        setProbe(nodeId ? { binding: active, rows: geometry.nodes.find(n => n.id === nodeId)!.rows } : null);
        setStatus('ready');
      }
    } catch (failure) {
      if (current.current === active && version === epoch.current) {
        setData(null); setProbe(null); motion.current = initialMotion(); setSettings(motion.current);
        setStatus(controller.signal.aborted && controller.signal.reason?.name !== 'TimeoutError' ? 'cancelled' : 'error');
        setError(controller.signal.aborted ? controller.signal.reason?.name === 'TimeoutError' ? 'MODAL_VIEW_TIMEOUT' : '' : failure instanceof APIError ? failure.code : failure instanceof Error ? failure.message : 'MODAL_VIEW_FAILED');
      }
    } finally { clearTimeout(timeout); controller.abort(); if (request.current === controller) request.current = null; }
  };
  const geometry = data?.binding === binding && binding ? data.geometry : null;
  return { geometry, motion, settings, configure, hide, status: binding ? status : 'idle', error: binding ? error : '',
    load: (modeId: string) => execute(modeId), probeNode: (nodeId: string) => geometry ? execute(geometry.modeId, nodeId) : Promise.resolve(),
    probe: probe?.binding === binding ? probe.rows : null,
    cancel: () => { hide(); setStatus('cancelled'); } };
}
export type ModalViewer = ReturnType<typeof useModalViewer>;
