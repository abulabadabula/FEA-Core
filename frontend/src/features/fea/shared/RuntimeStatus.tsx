import { useEffect, useRef, useState } from 'react';
import { useAuth } from '@/contexts/AuthContext';
import { Button } from '@/components/ui/button';
import { APIError } from '@/lib/backend/api';
import { apiOrigin } from '@/lib/backend/config';
import type { RuntimeReadiness } from '@/lib/backend/contracts';

export function RuntimeStatus({ engines }: { engines?: string[] }) {
  const { api } = useAuth();
  const [report, setReport] = useState<RuntimeReadiness | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const request = useRef<AbortController | null>(null);
  useEffect(() => {
    setReport(null); setError(''); setBusy(false);
    return () => { request.current?.abort(); request.current = null; };
  }, [api]);
  async function check() {
    if (request.current) return;
    const controller = new AbortController(); request.current = controller;
    setBusy(true); setReport(null); setError('');
    try {
      const value = await api.runtimeStatus(controller.signal);
      if (!controller.signal.aborted) setReport(value);
    } catch (failure) {
      if (!controller.signal.aborted) setError(failure instanceof APIError ? failure.code : 'BACKEND_UNREACHABLE');
    } finally {
      if (request.current === controller) request.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  }
  return <section aria-label="Backend runtime" className="space-y-2 rounded border p-2 text-xs">
    <p className="break-all">API connection: <span aria-label="Backend API origin">{new URL(apiOrigin).origin}</span></p>
    <Button type="button" size="sm" variant="outline" onClick={() => void check()} disabled={busy}>{busy ? 'Checking runtime…' : 'Check backend runtime'}</Button>
    <p role="status" aria-label="Backend runtime status">{report ? `${report.status.replace(/_/g, ' ')} · ${report.mode === 'analysis' ? 'analysis services' : 'modeling only; analysis engines disabled'}` : error || 'Runtime not checked'}</p>
    {report && <ul aria-label="Backend runtime checks">{Object.entries(report.checks).map(([key, value]) => <li key={key}>{key}: {value.replace(/_/g, ' ')}</li>)}</ul>}
    {engines && <p>Observed project engines: {engines.length ? engines.join(', ') : 'not loaded or none available'}</p>}
    {report?.status === 'not_ready' && <p>Check the reported service and run the operator doctor command for details. Model editing remains available.</p>}
  </section>;
}
