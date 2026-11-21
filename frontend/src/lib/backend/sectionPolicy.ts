import type { CompileSettings } from './contracts';

/** Explicitly requested Timoshenko members require the existing connected native policy. */
export function sectionCompilerSettings(source: string, profile: string): CompileSettings | undefined {
  if (profile !== 'frontend-fea3d-workspace-v1') return undefined;
  const parsed = JSON.parse(source);
  return parsed.model?.frames?.some((frame: { formulation?: string }) => frame.formulation === 'timoshenko')
    ? { constraint_policy: 'spatial_rigid_3d' } : undefined;
}
