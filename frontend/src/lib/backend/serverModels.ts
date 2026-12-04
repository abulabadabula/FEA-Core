import { APIError } from './api.ts';
import type { Branch, CleanedAnalysisRun, CreatedModel, RevisionDetail, StoredModel } from './contracts';

const uuid = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i;
export const SERVER_MODEL_PAGE_SIZE = 25;
export interface LoadedServerModel { binding: CreatedModel; revision: RevisionDetail }

export function checkServerModels(models: StoredModel[], project: string): StoredModel[] {
  if (!Array.isArray(models) || models.length > SERVER_MODEL_PAGE_SIZE || new Set(models.map(m => m?.model_id)).size !== models.length || models.some(m => !m || !uuid.test(m.model_id) || m.project_id !== project || ![2, 3].includes(m.dimension) || typeof m.name !== 'string')) throw new APIError('API_MODEL_BINDING_INVALID');
  return models;
}
export function checkServerBranches(branches: Branch[], model: StoredModel): Branch[] {
  if (!Array.isArray(branches) || new Set(branches.map(b => b?.branch_id)).size !== branches.length || branches.some(b => !b || !uuid.test(b.branch_id) || b.model_id !== model.model_id || typeof b.name !== 'string' || !Number.isSafeInteger(b.version) || b.version < 0 || b.head_revision_id !== null && !uuid.test(b.head_revision_id))) throw new APIError('API_MODEL_BINDING_INVALID');
  return branches;
}
export async function checkServerRevision(project: string, dimension: 2 | 3, model: StoredModel, branch: Branch, revision: RevisionDetail): Promise<LoadedServerModel> {
  checkServerModels([model], project); checkServerBranches([branch], model);
  const profiles = dimension === 2 ? ['frontend-fea2d-v1'] : ['frontend-fea3d-workspace-v1', 'frontend-fea3d-v2', 'frontend-fea3d-legacy-v0'];
  if (model.dimension !== dimension || !branch.head_revision_id || revision?.metadata?.revision_id !== branch.head_revision_id || revision.metadata.model_id !== model.model_id || revision.metadata.branch_id !== branch.branch_id || revision.canonical_model?.dimension !== dimension || !profiles.includes(revision.metadata.source_profile) || typeof revision.source_document !== 'string') throw new APIError('SERVER_MODEL_SOURCE_UNSUPPORTED');
  const bytes = new TextEncoder().encode(revision.source_document);
  if (bytes.length > 1_048_576) throw new APIError('SERVER_MODEL_SOURCE_TOO_LARGE');
  const digest = 'sha256:' + Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', bytes)), b => b.toString(16).padStart(2, '0')).join('');
  if (digest !== revision.metadata.source_hash) throw new APIError('SERVER_MODEL_SOURCE_CHECKSUM_INVALID');
  return { binding: { model, branch, etag: `"branch:${branch.branch_id}:${branch.version}"` }, revision };
}

export function checkModelRecovery(runs: CleanedAnalysisRun[], project: string, model: string) {
  if (!Array.isArray(runs) || runs.length > 5 || new Set(runs.map(run => run?.run_id)).size !== runs.length
    || runs.some(run => !run || !uuid.test(run.run_id) || run.project_id !== project || run.model_id !== model
      || !Array.isArray(run.job_ids) || run.job_ids.length > 5 || new Set(run.job_ids).size !== run.job_ids.length
      || run.job_ids.some(id => !uuid.test(id)))) throw new APIError('API_MODEL_BINDING_INVALID');
  return runs;
}

/** One bounded local recovery copy. Never write to the server while opening a model. */
export function backupLocalWorkspace(storage: Pick<Storage, 'getItem' | 'setItem'>, key: string, currentSource?: string): void {
  const previous = currentSource ?? storage.getItem(key);
  if (previous !== null) {
    if (new TextEncoder().encode(previous).length > 4_194_304) throw new APIError('LOCAL_MODEL_BACKUP_TOO_LARGE');
    storage.setItem(key + ':before-server-load', previous);
  }
}
