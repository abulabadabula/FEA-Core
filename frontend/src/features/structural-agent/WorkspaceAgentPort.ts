import type { AnalysisCard, AgentSectionProperties, TaskCard } from '@/lib/backend/contracts';

export type WorkspaceAgentContext = {
  projectId: string | null;
  workspace: 'fea2d' | 'fea3d' | 'pdf';
  viewInstance: string;
  modelId: string | null;
  branchId: string | null;
  revisionId: string | null;
  editGeneration: number;
  selected: readonly string[];
  caseId: string | null;
  resultId?: string | null;
  jobId?: string | null;
  dirty: boolean;
  stage: 'preprocessing' | 'postprocessing';
  supportedUiActions: readonly 'focus'[];
};

export type FrameReference = {
  id: string;
  name: string;
  endpoints: readonly string[];
  sectionId: string | null;
  sectionName: string | null;
  properties?: AgentSectionProperties;
};

export type SelectionReference = {
  context: WorkspaceAgentContext;
  frames: readonly FrameReference[];
  issues: readonly string[];
};

export type FocusReceipt = {
  status: 'shown' | 'dismissed' | 'stale' | 'unsupported';
  message: string;
};

export interface WorkspaceAgentPort {
  readContext(): SelectionReference | null;
  focus(context: WorkspaceAgentContext, ref: string, report: (receipt: FocusReceipt) => void): void;
  openAnalysis?(context: WorkspaceAgentContext, card: AnalysisCard, notify: (text: string) => void): void;
  openTaskResults?(context: WorkspaceAgentContext, card: TaskCard, notify: (text: string) => void): void;
  canRestore?(context: WorkspaceAgentContext, etag: string): boolean;
}
