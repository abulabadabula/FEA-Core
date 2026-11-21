import type { Project } from './contracts';
import { FEAApi } from './api.ts';
import { getSupabase } from '../supabase.ts';

export interface UIProject { id: string; name: string; user_id: string; created_at: string }
export interface ProjectProvider {
  list(user: string, signal?: AbortSignal): Promise<UIProject[]>;
  create(name: string, user: string): Promise<UIProject>;
  remove(id: string): Promise<void>;
  rename(id: string, name: string): Promise<void>;
}
const display = (p: Project): UIProject => ({ id: p.project_id, name: p.name, user_id: p.created_by, created_at: p.created_at });
export class APIProjects implements ProjectProvider {
  private api: FEAApi; private tenant: string;
  constructor(api: FEAApi, tenant: string) { this.api = api; this.tenant = tenant; }
  async list(_user: string, signal?: AbortSignal) { return (await this.api.projects(this.tenant, signal)).map(display); }
  async create(name: string, _user: string) { return display(await this.api.post<Project>('/api/v1/projects', { tenant_id: this.tenant, name })); }
  async remove(id: string) { await this.api.json(this.api.root(id), { method: 'DELETE' }); }
  async rename(id: string, name: string) { await this.api.json(this.api.root(id), { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name }) }); }
}
/** Existing cloud projects remain available; migration is explicit configuration. */
export class SupabaseProjects implements ProjectProvider {
  async list(user: string, signal?: AbortSignal): Promise<UIProject[]> {
    let query = (await getSupabase()).from('projects').select('*').eq('user_id', user).order('created_at', { ascending: false });
    if (signal) query = query.abortSignal(signal);
    const { data, error } = await query;
    if (error) throw new Error(error.message);
    return data || [];
  }
  async create(name: string, user: string): Promise<UIProject> {
    const { data, error } = await (await getSupabase()).from('projects').insert([{ name, user_id: user }]).select().single();
    if (error) throw new Error(error.message);
    return data;
  }
  async remove(id: string) {
    const { error } = await (await getSupabase()).from('projects').delete().eq('id', id);
    if (error) throw new Error(error.message);
  }
  async rename(id: string, name: string) {
    const { error } = await (await getSupabase()).from('projects').update({ name }).eq('id', id);
    if (error) throw new Error(error.message);
  }
}
