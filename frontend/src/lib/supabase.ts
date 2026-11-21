import type { SupabaseClient } from '@supabase/supabase-js';

let client: Promise<SupabaseClient> | undefined;
/** Cloud-only lazy boundary: local startup never creates or contacts Supabase. */
export function getSupabase(): Promise<SupabaseClient> {
  if (!client) client = (async () => {
    const url = import.meta.env.VITE_SUPABASE_URL;
    const key = import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY;
    if (!url || !key) throw new Error('Cloud identity is not configured');
    const { createClient } = await import('@supabase/supabase-js');
    return createClient(url, key, { auth: { persistSession: true, autoRefreshToken: true, detectSessionInUrl: true } });
  })();
  return client;
}
