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
    const context: WorkspaceAgentContext = {
      projectId: route?.projectId ?? null,
      workspace, viewInstance, modelId, branchId, revisionId, editGeneration: editGeneration.current,
      selected: [...selected],
      caseId: post ? analysis.viewer.scene?.settings.caseId ?? null : null,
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
    });
    return () => { latest.current = null; register(null); };
  }, [navigate, register, viewInstance]);
  return agent?.openAgent;
}
