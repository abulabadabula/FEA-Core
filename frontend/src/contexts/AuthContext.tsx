import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import type { Session } from '@supabase/supabase-js';
import { getSupabase } from '@/lib/supabase';
import { FEAApi } from '@/lib/backend/api';
import { apiOrigin, apiProjects, configuredTenant, profile } from '@/lib/backend/config';
import { APIProjects, SupabaseProjects, type ProjectProvider } from '@/lib/backend/projects';
import { ProjectListCache } from '@/lib/backend/projectListCache';

interface AuthContextValue {
  user: { id: string; email?: string } | null;
  session: Session | null;
  loading: boolean;
  profile: 'local' | 'cloud';
  api: FEAApi;
  tenantId: string;
  projects: ProjectProvider;
  projectListCache: ProjectListCache;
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
  const pacingIdentity=useRef<string|null>(null);
  const credential = useRef<string | null>(null);
  const [projectListCache] = useState(() => new ProjectListCache());
  const [api] = useState(() => new FEAApi(apiOrigin, () => credential.current,{cloud:profile==='cloud',identity:()=>pacingIdentity.current}));
  const projects = useMemo(() => apiProjects ? new APIProjects(api, tenantId) : new SupabaseProjects(), [api, tenantId]);
  useEffect(() => {
    if (profile !== 'cloud') return;
    let alive = true;
    let authEpoch = 0;
    let unsubscribe = () => {};
    const update = (next: Session | null) => {
      if (!alive) return;
      projectListCache.setIdentity(next?.user.id ?? null);
      pacingIdentity.current=next?.user.id??null;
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
    }).catch(() => { if (alive) { projectListCache.setIdentity(null); setLoading(false); setUser(null); } });
    return () => { alive = false; unsubscribe(); projectListCache.setIdentity(null); };
  }, [projectListCache]);
  const connectLocal = useCallback(async (token: string, tenant: string) => {
    if (profile !== 'local') throw new Error('Local identity is disabled in cloud mode');
    if (!/^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i.test(tenant)) throw new Error('Enter a valid tenant UUID');
    const identity = await new FEAApi(apiOrigin, () => token).identity();
    projectListCache.clear();
    projectListCache.setIdentity(identity.principal_id);
    credential.current = token;
    setTenantId(tenant); setUser({ id: identity.principal_id, email: 'Local backend' });
  }, [projectListCache]);
  const signIn = useCallback(async (email: string, password: string) => {
    const { error } = await (await getSupabase()).auth.signInWithPassword({ email: email.trim(), password });
    return { error: error ? new Error(error.message) : null };
  }, []);
  // FEA is invite-only. Never invoke shared-project registration or email sending.
  const signUp = useCallback(async () => ({
    error: new Error('This workspace is invite-only. Ask the workspace owner for access.'),
    needsEmailConfirmation: false,
  }), []);
  const signOut = useCallback(async () => {
    if (profile === 'cloud') {
      const { error } = await (await getSupabase()).auth.signOut();
      if (error) return { error: new Error(error.message) };
    }
    projectListCache.setIdentity(null);
    credential.current = null; setUser(null); setSession(null);
    return { error: null };
  }, [projectListCache]);
  return <AuthContext.Provider value={{ user, session, loading, profile, api, tenantId, projects, projectListCache, connectLocal, signIn, signUp, signOut }}>{children}</AuthContext.Provider>;
}
export function useAuth() {
  const value = useContext(AuthContext);
  if (!value) throw new Error('useAuth must be used inside AuthProvider');
  return value;
}
