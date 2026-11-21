import type { ModalContext, ModalContributionPage, ModalInput, ModalOverview, RevisionDetail } from './contracts';
import { canonical } from '../../features/fea/shared/modalView.ts';
import { modalChoice } from './modalPlan.ts';

export function checkModalContext(value: ModalContext, expected: ModalOverview): void {
  if (new TextEncoder().encode(JSON.stringify(value)).length > 1048576 || ['result_id', 'job_id', 'revision_id', 'plan_id', 'attempt_id'].some(key => value[key as keyof ModalContext] !== expected[key as keyof ModalOverview]) || canonical(value.provenance) !== canonical(expected.provenance) || value.quality !== 'passed' || value.analysis !== 'modal') throw new Error('MODAL_CONTEXT_BINDING_INVALID');
}
export function checkContributionPage(page: ModalContributionPage, context: ModalContext, offset: number): void {
  if (new TextEncoder().encode(JSON.stringify(page)).length > 1048576 || canonical(page.context) !== canonical(context) || !context.mass || page.rows.length > 100 || page.rows.some((r, i) => r.index !== offset + i || !Number.isFinite(r.mass_kg) || r.mass_kg < 0 || !['density', 'load', 'nodal'].includes(r.origin) || !['nodal_translation', 'elastic_end_lumps', 'surface_shape_lumps', 'rigid_line'].includes(r.distribution))) throw new Error('MODAL_CONTRIBUTION_BINDING_INVALID');
  const end = offset + page.rows.length;
  if (end > context.mass.contribution_count || (page.next_offset === null ? end !== context.mass.contribution_count : !page.rows.length || page.next_offset !== end || end >= context.mass.contribution_count)) throw new Error('MODAL_CONTRIBUTION_CURSOR_INVALID');
}
export function checkModalReference(context: ModalContext, revision: RevisionDetail | null, input: ModalInput | undefined, dirty: boolean): void {
  if (!context.mass || dirty || !revision || !input || context.revision_id !== revision.metadata.revision_id || context.provenance.revision_hash !== revision.metadata.content_hash) throw new Error('MODAL_REFERENCE_REQUIRES_CURRENT_REVISION');
  const s = context.provenance.summary;
  if (modalChoice(input) !== modalChoice({ case_id: s.case_id, mass: s.mass_definition, settings: s.settings, ...(context.mass.coverage ? { coverage: context.mass.coverage.policy } : {}) })) throw new Error('MODAL_REFERENCE_PARAMETERS_CHANGED');
}
