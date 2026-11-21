export const profile: 'local' | 'cloud' = import.meta.env.VITE_FEA_PROFILE === 'local' ? 'local'
  : import.meta.env.VITE_FEA_PROFILE === 'cloud' || import.meta.env.VITE_SUPABASE_URL ? 'cloud' : 'local';
export const apiOrigin = import.meta.env.VITE_FEA_API_URL || window.location.origin;
export const apiProjects = profile === 'local' || import.meta.env.VITE_FEA_PROJECT_PROVIDER === 'api';
export const configuredTenant = import.meta.env.VITE_FEA_TENANT_ID || '';
