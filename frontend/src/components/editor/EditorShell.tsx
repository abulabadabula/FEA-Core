import React, { useLayoutEffect, useRef, useState } from 'react';
import { TooltipProvider } from '@/components/ui/tooltip';
import { PdfProvider } from '@/features/pdf-viewer/usePdfDocument';
import { AppHeader } from './AppHeader';
import { EditorToolbar } from './EditorToolbar';
import { EditorWorkspace } from './EditorWorkspace';
import { EditorStatusBar } from './EditorStatusBar';
import { useAppDispatch, useAppSelector } from '@/app/store/hooks';
import { setModelingMode } from '@/app/store/slices/uiSlice';
import { useAuth } from '@/contexts/AuthContext';
import { useRoute } from 'wouter';
import { AgentProvider } from '@/features/structural-agent/AgentDock';
import { apiOrigin } from '@/lib/backend/config';

export function EditorShell() {
  const { user, tenantId, profile } = useAuth();
  const [, params] = useRoute('/editor/:projectId');
  const scope = JSON.stringify([profile, apiOrigin, tenantId, user?.id, params?.projectId]);
  return params ? <ProjectEditor key={scope} projectId={params.projectId} /> : null;
}

function ProjectEditor({ projectId }: { projectId: string }) {
  const dispatch = useAppDispatch();
  const [entered, setEntered] = useState(false);
  useLayoutEffect(() => {
    dispatch(setModelingMode('start'));
    setEntered(true);
  }, [dispatch]);
  const pdfViewerRef = useRef<{ handleFitWidth: () => void; handleFitPage: () => void }>(null);

  const toolbarCollapsed = useAppSelector((state) => state.ui.toolbarCollapsed);
  const mode = useAppSelector((state) => state.ui.modelingMode);
  const hasPdf = useAppSelector((state) => state.pdf.totalPages > 0 && !state.ui.pdfWorkspaceHidden);
  // Do not mount the previous project's workspace before resetting its global mode.
  if (!entered) return <div role="status">Opening project…</div>;
  
  return (
    <TooltipProvider>
      {/* 包裹整个应用，确保 Sidebar 和 PdfViewer 共享同一个 document 实例 */}
      <PdfProvider>
        <div className="flex flex-col h-screen w-screen overflow-hidden bg-editor-background text-foreground font-sans">
          <AgentProvider>
            <AppHeader />
            {!toolbarCollapsed && mode === 'start' && hasPdf && <EditorToolbar />}
            <EditorWorkspace projectId={projectId} viewerRef={pdfViewerRef} />
            {mode === 'start' && hasPdf && <EditorStatusBar
              onFitWidth={() => pdfViewerRef.current?.handleFitWidth()}
              onFitPage={() => pdfViewerRef.current?.handleFitPage()}
            />}
          </AgentProvider>
        </div>
      </PdfProvider>
    </TooltipProvider>
  );
}
