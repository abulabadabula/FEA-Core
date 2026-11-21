import { useState, type FormEvent } from 'react';
import { useLocation } from 'wouter';
import { useAuth } from '@/contexts/AuthContext';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { configuredTenant } from '@/lib/backend/config';
import { RuntimeStatus } from '@/features/fea/shared/RuntimeStatus';

export default function LocalAuth() {
  const { connectLocal } = useAuth();
  const [, navigate] = useLocation();
  const [token, setToken] = useState('');
  const [tenant, setTenant] = useState(configuredTenant);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function submit(event: FormEvent) {
    event.preventDefault(); setBusy(true); setError('');
    try { await connectLocal(token.trim(), tenant.trim()); setToken(''); navigate('/projects'); }
    catch (failure) { setError(failure instanceof Error ? failure.message : 'Connection failed'); }
    finally { setBusy(false); }
  }
  return <main className="mx-auto max-w-md p-8 space-y-4">
    <h1 className="text-xl font-semibold">Connect to local FEA backend</h1>
    <p className="text-sm text-muted-foreground">Use an operator-issued credential and your tenant ID. After a refresh, reconnect to restore your server jobs. Credentials stay in memory.</p>
    <RuntimeStatus/>
    <form onSubmit={submit} className="space-y-4">
      <label className="block text-sm">Tenant ID<Input aria-label="Tenant ID" value={tenant} onChange={event => setTenant(event.target.value)} required /></label>
      <label className="block text-sm">Access token<Input aria-label="Access token" type="password" autoComplete="off" value={token} onChange={event => setToken(event.target.value)} required /></label>
      {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
      <Button type="submit" disabled={busy}>{busy ? 'Connecting…' : 'Connect'}</Button>
    </form>
    <Button variant="outline" onClick={() => navigate('/')}>Back to Home</Button>
  </main>;
}
