import React, { lazy, Suspense, useEffect } from 'react';
import { useAppSelector, useAppDispatch } from '@/app/store/hooks';
import { setModelingMode, showPdfWorkspace, toggleLeftPanel, toggleRightPanel } from '@/app/store/slices/uiSlice';
import { ResizablePanel } from '@/components/layout/ResizablePanel';
import { PageSidebar } from '@/features/page-sidebar/PageSidebar';
import { PdfDropZone } from '@/features/pdf-viewer/PdfDropZone';
import { usePdfDocument } from '@/features/pdf-viewer/usePdfDocument';
import { PdfViewer } from '@/features/pdf-viewer/PdfViewer';
import { InspectorPanel } from './InspectorPanel';
import { ContextToolbar } from './ContextToolbar';
const TwoWorkspace = lazy(() => import('@/features/fea2d/TwoWorkspace').then(module => ({ default: module.TwoWorkspace })));
const ThreeWorkspace = lazy(() => import('@/features/fea3d/ThreeWorkspace').then(module => ({ default: module.ThreeWorkspace })));

export function EditorWorkspace({
  viewerRef,
}: {
  viewerRef: React.RefObject<{
    handleFitWidth: () => void;
    handleFitPage: () => void;
  }>;
}) {
  const dispatch = useAppDispatch();
  const mode = useAppSelector((state) => state.ui.modelingMode);
  const {loadPdf}=usePdfDocument();
  const pdfHidden=useAppSelector(s=>s.ui.pdfWorkspaceHidden);
  const hasPdf = useAppSelector((state) => state.pdf.totalPages > 0);
  const moduleActive = mode !== 'start' || (hasPdf&&!pdfHidden);
  const leftPanelOpen = useAppSelector((state) => state.ui.leftPanelOpen);
  const rightPanelOpen = useAppSelector((state) => state.ui.rightPanelOpen);

  useEffect(() => {
    if (moduleActive && !rightPanelOpen) dispatch(toggleRightPanel());
    // Open the inspector on module entry; allow manual collapse afterwards.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [moduleActive, mode, dispatch]);

  if (mode === '2d') return <Suspense fallback={<div className="flex-1 grid place-items-center">Loading 2D view…</div>}><TwoWorkspace /></Suspense>;

  if (mode === '3d') return <Suspense fallback={<div className="flex-1 grid place-items-center">Loading 3D view…</div>}><ThreeWorkspace /></Suspense>;

  if(!hasPdf||pdfHidden)return <div className="flex-1 min-h-0"><PdfDropZone onFileSelect={file=>{void loadPdf(file);}} onBlankCanvas={()=>dispatch(setModelingMode('2d'))} on3DCanvas={()=>dispatch(setModelingMode('3d'))} onResumePdf={hasPdf?()=>dispatch(showPdfWorkspace()):undefined}/></div>;

  return (
    <div data-editor-workspace="true" className="relative flex flex-1 min-w-0 min-h-0 overflow-hidden bg-editor-workspace">
      {/* =====================================================
          LEFT PANEL
          ===================================================== */}
      <ResizablePanel
        isOpen={leftPanelOpen}
        defaultWidth={280}
        minWidth={240}
        maxWidth={400}
        side="left"
        storageKey="test-pdf:left-panel-width"
        onCollapse={() => {
          if (leftPanelOpen) dispatch(toggleLeftPanel());
        }}
        onExpand={() => {
          if (!leftPanelOpen) dispatch(toggleLeftPanel());
        }}
      >
        <PageSidebar />
      </ResizablePanel>

      {/* =====================================================
          MAIN PDF WORKSPACE
          ===================================================== */}
      <div className="relative flex flex-1 flex-col min-w-0 min-h-0 overflow-hidden">
        {moduleActive && <ContextToolbar />}
        <div className="relative flex-1 min-w-0 min-h-0 overflow-hidden">
          <PdfViewer ref={viewerRef} />
        </div>
      </div>

      {/* =====================================================
          RIGHT PANEL
          ===================================================== */}
      {moduleActive && <ResizablePanel
        isOpen={rightPanelOpen}
        defaultWidth={280}
        minWidth={240}
        maxWidth={400}
        side="right"
        storageKey="test-pdf:right-panel-width"
        onCollapse={() => {
          if (rightPanelOpen) dispatch(toggleRightPanel());
        }}
        onExpand={() => {
          if (!rightPanelOpen) dispatch(toggleRightPanel());
        }}
      >
        <InspectorPanel key={mode} showStorey={hasPdf && mode === 'start'} />
      </ResizablePanel>}
    </div>
  );
}
