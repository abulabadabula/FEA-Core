import type { FEAApi } from '@/lib/backend/api';
import type { ToolCheck, ToolCheckInput, ToolCheckPage, ToolCheckSummary } from '@/lib/backend/contracts';

export const projectPath = (projectId: string) => `/editor/${encodeURIComponent(projectId)}`;
export const toolboxPath = (projectId: string) => `${projectPath(projectId)}/toolbox`;
export const formatCheckNumber = (number: number) => `CHK-${String(number).padStart(4, '0')}`;

export const targetKinds = [
  { id: 'component', label: 'Component' },
  { id: 'substructure', label: 'Substructure' },
  { id: 'project', label: 'Whole project' },
] as const;

export type TargetKind = ToolCheckInput['target_kind'];
export type ToolInputs = ToolCheckInput['inputs'];
export type { ToolCheck as SavedCheck, ToolCheckInput as CheckInput, ToolCheckSummary as CheckSummary };

const apiPath = (api: FEAApi, project: string) => `${api.root(project)}/tool-checks`;

export async function listChecks(api: FEAApi, project: string, signal: AbortSignal, before?: number, limit = 25) {
  const cursor = before === undefined ? '' : `&before=${before}`;
  const page = await api.json<ToolCheckPage>(`${apiPath(api, project)}?limit=${limit}${cursor}`, { signal });
  if (page.project_id !== project) throw new Error('The returned history belongs to another project.');
  return page;
}

export async function getCheck(api: FEAApi, project: string, number: number, signal: AbortSignal) {
  const value = await api.json<ToolCheck>(`${apiPath(api, project)}/${number}`, { signal });
  if (value.project_id !== project || value.number !== number || value.input_version !== 1)
    throw new Error('The saved check could not be verified.');
  return value;
}

export async function saveCheck(api: FEAApi, project: string, input: ToolCheckInput, key: string, signal: AbortSignal) {
  const value = await api.post<ToolCheck>(apiPath(api, project), input, {
    signal, headers: { 'Idempotency-Key': key },
  });
  if (value.project_id !== project || value.tool_id !== input.tool_id
      || value.target_kind !== input.target_kind || value.target_reference !== input.target_reference
      || value.input_version !== input.input_version || !Number.isSafeInteger(value.number) || value.number <= 0)
    throw new Error('The check receipt could not be verified. Open the project history or retry.');
  return value;
}
