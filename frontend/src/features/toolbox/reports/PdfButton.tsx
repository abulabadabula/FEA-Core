import { useEffect, useRef, useState, type MouseEvent } from 'react';
import { Download, LoaderCircle, X } from 'lucide-react';

// Keep ordinary text searchable. Use the system's glyphs for CJK project names
// without downloading a full CJK font or sending the title to a font service.
export function headerImages(header: Record<string, string>) {
  const images: Record<string, Uint8Array> = {};
  for (const [key, value] of Object.entries(header)) {
    if (!/[^\u0020-\u024f\u2000-\u206f]/u.test(value)) continue;
    const canvas = document.createElement('canvas');
    const ctx = canvas.getContext('2d');
    if (!ctx) throw new Error('Could not draw the project title.');
    ctx.font = '48px sans-serif';
    canvas.width = Math.min(8000, Math.ceil(ctx.measureText(value).width) + 8);
    canvas.height = 68;
    ctx.font = '48px sans-serif';
    ctx.fillStyle = '#16354a';
    ctx.fillText(value, 4, 51, canvas.width - 8);
    images[key] = Uint8Array.from(atob(canvas.toDataURL().split(',')[1]), c => c.charCodeAt(0));
  }
  return images;
}

interface Props {
  disabled: boolean;
  filename: string;
  capture: (button: HTMLButtonElement) => object;
}

export function PdfButton({ disabled, filename, capture }: Props) {
  const active = useRef<Worker | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  useEffect(() => () => active.current?.terminate(), []);

  function stop() {
    active.current?.terminate();
    active.current = null;
    setBusy(false);
  }

  function download(event: MouseEvent<HTMLButtonElement>) {
    if (disabled || active.current) return;
    setError('');
    try {
      const snapshot = capture(event.currentTarget);
      const worker = new Worker(new URL('../tools/timber-pole-wall/wallReport.worker.ts', import.meta.url), { type: 'module' });
      active.current = worker;
      setBusy(true);
      worker.onerror = () => {
        if (active.current !== worker) return;
        stop();
        setError('Could not load the PDF compiler. Please retry.');
      };
      worker.onmessage = ({ data }) => {
        if (active.current !== worker) return;
        stop();
        if (data.error) return setError(data.error);
        const url = URL.createObjectURL(new Blob([data.pdf], { type: 'application/pdf' }));
        const link = document.createElement('a');
        link.href = url;
        link.download = filename
          .replace(/[^\w.-]/g, '_');
        link.click();
        window.setTimeout(() => URL.revokeObjectURL(url), 30000);
      };
      // Capture inputs, status, drawings and results from the same React render.
      worker.postMessage(snapshot);
    } catch (e) {
      stop();
      setError(e instanceof Error ? e.message : 'Could not prepare the report.');
    }
  }

  return <>
    {error && <span className="sx-error" role="alert">{error}</span>}
    <button type="button" className="sx-btn" disabled={disabled || busy} onClick={download}
      title="Download the current calculation and drawings as a PDF on this device">
      {busy ? <LoaderCircle size={13} className="animate-spin" /> : <Download size={13} />}
      {busy ? 'Creating PDF…' : 'Export PDF'}
    </button>
    {busy && <button type="button" className="sx-btn" onClick={stop} aria-label="Cancel PDF export"><X size={13} />Cancel</button>}
  </>;
}
