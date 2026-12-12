import { flushSync } from 'react-dom';
import { PdfButton } from './PdfButton';
import { captureSheet } from './snapshot';

interface Props {
  title: string;
  id: string;
  project: string;
  reference: string;
  ready: boolean;
  setReporting?: (on: boolean) => void;
}

export function SheetButton({ title, id, project, reference, ready, setReporting }: Props) {
  return <PdfButton disabled={!ready} filename={id + '-calculation.pdf'} capture={button => {
    const root = button.closest<HTMLElement>('[data-calculation]');
    if (!root) throw new Error('Calculation unavailable.');
    try {
      if (setReporting) flushSync(() => setReporting(true));
      return captureSheet(root, title, project, reference);
    } finally {
      if (setReporting) flushSync(() => setReporting(false));
    }
  }} />;
}