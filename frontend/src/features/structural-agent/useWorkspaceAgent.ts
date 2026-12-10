import { useLayoutEffect, useRef, useState } from 'react';
import { useRoute } from 'wouter';
import { useInspectionNavigation } from '@/features/fea/shared/InspectionNavigation';
import type { FEAAnalysis } from '@/features/fea/shared/useFEAAnalysis';
import { useStructuralAgent } from './AgentDock';
import type { FocusReceipt, FrameReference, WorkspaceAgentContext, WorkspaceAgentPort } from './WorkspaceAgentPort';

const stale: FocusReceipt = {
  status: 'stale',
  message: 'The referenced workspace or model has changed. Reference the selection again.',
};

export function useWorkspaceAgent({
  workspace, analysis, source, selected, readFrame, focusFrame,
}: {
  workspace: 'fea2d' | 'fea3d';
  analysis: FEAAnalysis;
  source: string;
  selected: readonly string[];
  readFrame: (ref: string) => FrameReference | undefined;
  focusFrame: (ref: string) => FocusReceipt;
}) {
  const agent = useStructuralAgent();
  const register = agent?.register;
  const { navigate } = useInspectionNavigation();
  const [, route] = useRoute('/editor/:projectId');
  const [viewInstance] = useState(() => crypto.randomUUID());
  const editGeneration = useRef(0);
  const latest = useRef<WorkspaceAgentPort | null>(null);
  const modelId = analysis.session.binding?.model.model_id ?? null;
  const branchId = analysis.session.binding?.branch.branch_id ?? null;
  const revisionId = modelId && branchId ? analysis.revision?.metadata.revision_id ?? null : null;
  useLayoutEffect(() => { editGeneration.current += 1; }, [source, modelId, branchId, revisionId]);

  const post = analysis.postprocessing;
  useLayoutEffect(() => {
    const staticResult = analysis.overview?.revision_id === revisionId ? analysis.overview : null;
    const modalResult = analysis.modalOverview?.revision_id === revisionId ? analysis.modalOverview : null;
    const resultId = modalResult && analysis.modalViewer.geometry?.resultId === modalResult.result_id
      ? modalResult.result_id
      : staticResult?.result_id ?? modalResult?.result_id;
    const currentStatic = post && staticResult?.result_id === resultId ? staticResult : null;
    const { settings, probe } = analysis.viewer;
    const resultEntity = currentStatic ? probe?.entity_id || settings.entity : '';
    const targets = resultEntity
      ? (/^[a-z][a-z-]*:[A-Za-z0-9_.:-]{1,100}$/.test(resultEntity) ? [resultEntity] : [])
      : [...selected];
    const context: WorkspaceAgentContext = {
      projectId: route?.projectId ?? null,
      workspace, viewInstance, modelId, branchId, revisionId, editGeneration: editGeneration.current,
      selected: targets,
      caseId: currentStatic?.summary.case_ids.includes(settings.caseId) ? settings.caseId
        : (currentStatic?.summary.case_ids.length === 1 ? currentStatic.summary.case_ids[0] : null),
      resultId: post ? resultId ?? null : null,
      jobId: analysis.job && analysis.job.revision_id === revisionId ? analysis.job.job_id : null,
      dirty: !revisionId || analysis.dirty,
      stage: post ? 'postprocessing' : 'preprocessing',
      supportedUiActions: post ? [] : ['focus'],
    };
    const applicable = (reference: WorkspaceAgentContext) =>
      reference.projectId === context.projectId && reference.workspace === workspace && (
        reference.viewInstance === viewInstance && reference.editGeneration === editGeneration.current ||
        !reference.dirty && !context.dirty && !!revisionId && reference.revisionId === revisionId &&
          reference.modelId === modelId && reference.branchId === branchId
      );
    const sameSavedHead = (reference: WorkspaceAgentContext) =>
      !context.dirty && !reference.dirty && !!revisionId && context.projectId === reference.projectId &&
      workspace === reference.workspace && revisionId === reference.revisionId &&
      modelId === reference.modelId && branchId === reference.branchId;
    latest.current = {
      readContext() {
        const frames: FrameReference[] = [];
        const issues: string[] = [];
        if (post) issues.push('Switch to Preprocessing to reference selected frames.');
        else if (!selected.length) issues.push('Select a frame in the Structure tree or view.');
        else for (const ref of selected) {
          const frame = readFrame(ref);
          if (frame) frames.push(frame);
          else issues.push(ref.startsWith('frame:') ? `Frame ${ref} is missing from this model.` : `${ref} is not a frame reference.`);
        }
        return { context, frames, issues };
      },
      focus(reference, ref, report) {
        if (!applicable(reference)) return report(stale);
        if (post) return report({ status: 'unsupported', message: 'Switch to Preprocessing to locate this frame.' });
        report(focusFrame(ref));
      },
      openAnalysis(reference, card, notify) {
        if (!sameSavedHead(reference) || analysis.busy || analysis.modelLock.unresolved) {
          notify('Open the referenced saved model when its workspace is ready.');
          return;
        }
        if (revisionId) analysis.openAgentReview(revisionId, card);
      },
      openTaskResults(reference, card, notify) {
        if (!sameSavedHead(reference) || card.revisionId !== revisionId ||
            analysis.busy || analysis.modelLock.unresolved) {
          notify('Open the referenced revision and resolve pending analysis work first.');
          return;
        }
        if (card.state !== 'succeeded') {
          notify('Refresh the task after it completes to open its results.');
          return;
        }
        void analysis.selectJob(card.jobId, true);
      },
      canRestore(reference, etag) {
        return sameSavedHead(reference) && !post && !analysis.busy && !analysis.modelLock.locked &&
          !analysis.modelLock.checking && analysis.session.binding?.etag === etag;
      },
    };
  });

  useLayoutEffect(() => {
    if (!register) return;
    register({
      readContext: () => latest.current?.readContext() ?? null,
      focus: (reference, ref, report) => {
        const current = latest.current?.readContext()?.context;
        if (!current || reference.workspace !== current.workspace || reference.projectId !== current.projectId ||
            (reference.dirty && (reference.viewInstance !== viewInstance || reference.editGeneration !== editGeneration.current))) {
          report(stale);
          return;
        }
        navigate(() => latest.current?.focus(reference, ref, report),
          () => report({ status: 'dismissed', message: 'Location cancelled.' }));
      },
      openAnalysis: (reference, card, notify) => navigate(
        () => latest.current?.openAnalysis?.(reference, card, notify),
        () => notify('Analysis review cancelled.'),
      ),
      openTaskResults: (reference, card, notify) => navigate(
        () => latest.current?.openTaskResults?.(reference, card, notify),
        () => notify('Opening task results was cancelled.'),
      ),
      canRestore: (reference, etag) => latest.current?.canRestore?.(reference, etag) ?? false,
    });
    return () => { latest.current = null; register(null); };
  }, [navigate, register, viewInstance]);
  return agent?.openAgent;
}
