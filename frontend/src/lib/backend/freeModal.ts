import type { ModalInput } from './contracts';

export function freeModalIssue(input: ModalInput): string {
  if (input.settings.modes > 6 || (input.settings.max_reduced_dofs ?? 600) > 600)
    return 'Free cloud modal accepts at most 6 modes and 600 reduced DOFs.';
  if (input.settings.method && input.settings.method !== 'reciprocal_symmetric_dense/1' || input.settings.verification && input.settings.verification !== 'dense_spectral/1')
    return 'Free cloud modal requires dense reciprocal solving and independent dense spectral verification.';
  return '';
}
