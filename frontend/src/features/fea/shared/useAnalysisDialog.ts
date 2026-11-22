import { useCallback, useRef, useState } from 'react';

export type AnalysisStep = 'check' | 'configure' | 'submit';
type AnalysisDialog = { view: 'analysis' | 'results'; step: AnalysisStep } | null;

/** Presentation state only. Opening or closing a dialog never submits or cancels work. */
export function useAnalysisDialog(hasSubmission: boolean) {
  const submission = useRef(hasSubmission);
  submission.current = hasSubmission;
  const [dialog, setDialog] = useState<AnalysisDialog>(null);
  const openAnalysis = useCallback((step?: AnalysisStep) => {
    setDialog({ view: 'analysis', step: step ?? (submission.current ? 'submit' : 'check') });
  }, []);
  const openResults = useCallback(() => setDialog({ view: 'results', step: 'submit' }), []);
  const setOpen = useCallback((value: boolean) => {
    setDialog(value ? { view: 'analysis', step: 'check' } : null);
  }, []);
  const resultReady = useCallback(() => {
    // Completion advances only the visible submission window. Do not interrupt modeling.
    setDialog(value => value?.view === 'analysis' && value.step === 'submit'
      ? { view: 'results', step: 'submit' } : value);
  }, []);
  return { dialog, open: dialog !== null, openAnalysis, openResults, setOpen, resultReady };
}
