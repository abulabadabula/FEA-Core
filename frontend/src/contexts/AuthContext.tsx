import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import type { Session } from '@supabase/supabase-js';
import { getSupabase } from '@/lib/supabase';
import { FEAApi } from '@/lib/backend/api';
import { apiOrigin, apiProjects, configuredTenant, profile } from '@/lib/backend/config';
import { APIProjects, SupabaseProjects, type ProjectProvider } from '@/lib/backend/projects';

interface AuthContextValue {
  user: { id: string; email?: string } | null;
  session: Session | null;
  loading: boolean;
  profile: 'local' | 'cloud';
  api: FEAApi;
  tenantId: string;
  projects: ProjectProvider;
  connectLocal: (token: string, tenant: string) => Promise<void>;
  signIn: (email: string, password: string) => Promise<{ error: Error | null }>;
  signUp: (email: string, password: string) => Promise<{ error: Error | null; needsEmailConfirmation: boolean }>;
  signOut: () => Promise<{ error: Error | null }>;
}
const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null>(null);
  const [user, setUser] = useState<AuthContextValue['user']>(null);
  const [loading, setLoading] = useState(profile === 'cloud');
  const [tenantId, setTenantId] = useState(configuredTenant);
  const credential = useRef<string | null>(null);
  const [api] = useState(() => new FEAApi(apiOrigin, () => credential.current));
  const projects = useMemo(() => apiProjects ? new APIProjects(api, tenantId) : new SupabaseProjects(), [api, tenantId]);
  useEffect(() => {
    if (profile !== 'cloud') return;
    let alive = true;
    let authEpoch = 0;
    let unsubscribe = () => {};
    const update = (next: Session | null) => {
      if (!alive) return;
      credential.current = next?.access_token ?? null;
      setSession(next); setUser(next?.user ?? null); setLoading(false);
    };
    void getSupabase().then(async client => {
      if (!alive) return;
      const { data: { subscription } } = client.auth.onAuthStateChange((_event, next) => { authEpoch++; update(next); });
      unsubscribe = () => subscription.unsubscribe();
      const epoch = authEpoch;
      const { data } = await client.auth.getSession();
      if (epoch === authEpoch) update(data.session);
    }).catch(() => { if (alive) { setLoading(false); setUser(null); } });
    return () => { alive = false; unsubscribe(); };
  }, []);
  const connectLocal = useCallback(async (token: string, tenant: string) => {
    if (profile !== 'local') throw new Error('Local identity is disabled in cloud mode');
    if (!/^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i.test(tenant)) throw new Error('Enter a valid tenant UUID');
    const identity = await new FEAApi(apiOrigin, () => token).identity();
    credential.current = token;
    setTenantId(tenant); setUser({ id: identity.principal_id, email: 'Local backend' });
  }, []);
  const signIn = useCallback(async (email: string, password: string) => {
    const { error } = await (await getSupabase()).auth.signInWithPassword({ email: email.trim(), password });
    return { error: error ? new Error(error.message) : null };
  }, []);
  const signUp = useCallback(async (email: string, password: string) => {
    const { data, error } = await (await getSupabase()).auth.signUp({ email: email.trim(), password, options: { emailRedirectTo: window.location.origin } });
    return { error: error ? new Error(error.message) : null, needsEmailConfirmation: !error && !data.session && !!data.user };
  }, []);
  const signOut = useCallback(async () => {
    if (profile === 'cloud') {
      const { error } = await (await getSupabase()).auth.signOut();
      if (error) return { error: new Error(error.message) };
    }
    credential.current = null; setUser(null); setSession(null);
    return { error: null };
  }, []);
  return <AuthContext.Provider value={{ user, session, loading, profile, api, tenantId, projects, connectLocal, signIn, signUp, signOut }}>{children}</AuthContext.Provider>;
}
export function useAuth() {
  const value = useContext(AuthContext);
  if (!value) throw new Error('useAuth must be used inside AuthProvider');
  return value;
}
