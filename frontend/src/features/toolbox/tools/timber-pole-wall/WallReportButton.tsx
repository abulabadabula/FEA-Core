import type { RefObject } from 'react';
import { PdfButton, headerImages } from '../../reports/PdfButton';
import type { TimberPoleResult } from './timberPoleCalc';
import type { Header } from './timberPoleFields';

// Serialize only the tool's own SVGs. Resolve CSS colours before Typst reads the standalone files.
function figures(root: HTMLElement) {
  const images: Record<string, string> = {};
  for (const name of ['section', 'actions', 'sizes', 'elevation', 'plan']) {
    const svg = root.querySelector<SVGSVGElement>(`svg[data-wall-figure="${name}"]`);
    if (!svg) throw new Error('The wall drawings are not ready.');
    const copy = svg.cloneNode(true) as SVGSVGElement;
    copy.setAttribute('font-family', 'Lato');
    if (name === 'elevation' || name === 'plan') {
      // These views print side by side, at half the section's width.
      copy.querySelectorAll('text').forEach(t => t.setAttribute('font-size', '15'));
    }
    images[name] = new XMLSerializer().serializeToString(copy)
      .replace(/var\(--sx-bg\)/g, '#ffffff').replace(/currentColor/g, '#16354a');
  }
  return images;
}

interface Props {
  root: RefObject<HTMLDivElement>;
  header: Header;
  result: TimberPoleResult | null;
}

export function WallReportButton({ root, header, result }: Props) {
  return <PdfButton disabled={!result}
    filename={`Timber-pole-wall-H${result?.selected.H}m-Rev-${header.rev || 'draft'}.pdf`}
    capture={() => {
      if (!root.current || !result) throw new Error('No wall calculation available.');
      return { header, result, drawings: figures(root.current), labels: headerImages({ ...header }) };
    }} />;
}
