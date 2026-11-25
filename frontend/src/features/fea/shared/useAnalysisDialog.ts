import { useCallback, useRef, useState } from 'react';

export type AnalysisStep = 'check' | 'configure' | 'submit';
type AnalysisDialog = { view: 'analysis' | 'results' | 'tasks'; step: AnalysisStep } | null;

/** Presentation state only. Opening or closing a dialog never submits or cancels work. */
export function useAnalysisDialog(hasSubmission: boolean) {
  const submission = useRef(hasSubmission);
  submission.current = hasSubmission;
  const [postprocessing, setPostprocessing] = useState(false);
  const [dialog, setDialog] = useState<AnalysisDialog>(null);
  const openAnalysis = useCallback((step?: AnalysisStep) => {
    setPostprocessing(false);
    setDialog({ view: 'analysis', step: step ?? (submission.current ? 'submit' : 'check') });
  }, []);
  const openResults = useCallback(() => { setPostprocessing(true); setDialog({ view: 'results', step: 'submit' }); }, []);
  const openTasks = useCallback(() => { setPostprocessing(false); setDialog({ view: 'tasks', step: 'submit' }); }, []);
  const exitResults = useCallback(() => { setPostprocessing(false); setDialog(null); }, []);
  const setOpen = useCallback((value: boolean) => {
    setDialog(value ? { view: 'analysis', step: 'check' } : null);
  }, []);
  return { postprocessing, exitResults, dialog, open: dialog !== null, openAnalysis, openTasks, openResults, setOpen };
}
