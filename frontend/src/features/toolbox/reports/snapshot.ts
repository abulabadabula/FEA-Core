import { headerImages } from './PdfButton';

type Cell = { value: string; span: number; emphasis: boolean; warn: boolean };
type Block = { kind: 'legend'; items: { value: string; color: string }[] }
  | { kind: 'heading' | 'note' | 'warning' | 'chapter'; value: string }
  | { kind: 'figure'; file: string; caption: string }
  | { kind: 'table'; rows: Cell[][]; headers: number; widths: number[] };

function read(node: Node): string {
  if (node.nodeType === Node.TEXT_NODE) return node.textContent ?? '';
  if (!(node instanceof Element) || node.matches('svg,button,script,style,[hidden],.sx-check-feedback')) return '';
  if (node instanceof HTMLInputElement) {
    if (node.type === 'checkbox' || node.type === 'radio') return node.checked ? 'Yes' : 'No';
    return node.value || node.placeholder || '—';
  }
  if (node instanceof HTMLSelectElement) return node.selectedOptions[0]?.text || '—';
  if (node instanceof HTMLTextAreaElement) return node.value;
  if (node.matches('br')) return ' ';
  return Array.from(node.childNodes, read).join(' ').replace(/\s+/g, ' ').trim();
}

function tableBlock(table: HTMLTableElement): Block | null {
  const rows: Cell[][] = [];
  const carry: number[] = [];
  const widths: number[] = [];
  const empty = { value: '', span: 1, emphasis: false, warn: false };
  for (const row of Array.from(table.rows)) {
    const cells: Cell[] = [];
    let x = 0;
    function skipOccupied() {
      while (carry[x] > 0) {
        carry[x]--;
        cells.push(empty);
        x++;
      }
    }
    for (const td of Array.from(row.cells)) {
      skipOccupied();
      const span = td.colSpan;
      const value = read(td);
      const emphasis = td.tagName === 'TH' || row.classList.contains('sx-group');
      const warn = /\b(NG|FAIL|FAILED|CHECK|REVIEW)\b/.test(value) || td.matches('.bf-fail,.sx-error');
      cells.push({ value, span, emphasis, warn });
      for (let k = 0; k < span; k++, x++) {
        carry[x] = td.rowSpan - 1;
        widths[x] = Math.max(widths[x] ?? 4, span === 1 ? Math.min(value.length, 38) : 0);
      }
    }
    skipOccupied();
    rows.push(cells);
  }
  if (!widths.length) return null;
  for (const cells of rows) {
    const missing = widths.length - cells.reduce((sum, cell) => sum + cell.span, 0);
    if (missing) cells.push({ ...empty, span: missing });
  }
  return { kind: 'table', rows, widths, headers: table.tHead?.rows.length ?? 0 };
}

function standalone(svg: SVGSVGElement) {
  const copy = svg.cloneNode(true) as SVGSVGElement;
  copy.setAttribute('font-family', 'Lato');
  // The section viewer styles its geometry through the page stylesheet.
  // Standalone SVGs need those strokes in viewBox units, including the axes.
  if (svg.matches('.sx-preview')) {
    const scale = svg.viewBox.baseVal.height / 270;
    for (const part of copy.querySelectorAll('[class]')) {
      const shape = part.matches('.sx-shape,.sx-void');
      part.setAttribute('fill', shape ? part.matches('.sx-void') ? 'white' : '#d5e8f4' : 'none');
      part.setAttribute('stroke', shape ? '#225374' : part.matches('.sx-origin') ? '#657484' : '#bb2828');
      part.setAttribute('stroke-width', String(scale * (part.matches('.sx-centroid') ? 2 : 1)));
      if (part.matches('.sx-axis')) part.setAttribute('stroke-dasharray', [5 * scale, 3 * scale].join(' '));
    }
  }
  const colors: Record<string, string> = { 'sx-bg': '#ffffff', 'sx-grid': '#bacad2', 'sx-fg-muted': '#526677' };
  return new XMLSerializer().serializeToString(copy)
    .replace(/var\(--([\w-]+)\)/g, (_, key) => colors[key] ?? '#193949')
    .replace(/currentColor/g, '#193949');
}

export function captureSheet(root: HTMLElement, title: string, project: string, reference: string) {
  const blocks: Block[] = [];
  const drawings: Record<string, string> = {};
  const labels = headerImages({ project, reference });
  const selector = 'h2,h3,h4,table,svg[viewBox],p,li,.sx-legend,.sx-field,[role="status"],[role="alert"]';
  for (const node of root.querySelectorAll(selector)) {
    if (node.parentElement?.closest(selector) || node.closest('button,.sx-check-feedback,[hidden]')) continue;
    if (node.closest('.sx-toolbar') && (!node.matches('.sx-field') || node.matches('.sx-check-field'))) continue;
    if (node.matches('.sx-legend')) {
      const items = Array.from(node.children, child => {
        const color = child.querySelector<HTMLElement>('[style*="background"]')?.style.backgroundColor
          || (child as HTMLElement).style.color;
        const rgb = color?.match(/^rgb\((\d+), (\d+), (\d+)\)$/);
        return { value: read(child), color: rgb ? rgb.slice(1).map(v => Number(v).toString(16).padStart(2, '0')).join('') : '496375' };
      });
      if (items.length) blocks.push({ kind: 'legend', items });
    } else if (node instanceof HTMLTableElement) {
      const table = tableBlock(node);
      if (table) blocks.push(table);
    } else if (node instanceof SVGSVGElement) {
      const file = 'drawing-' + Object.keys(drawings).length;
      drawings[file] = standalone(node);
      blocks.push({ kind: 'figure', file, caption: node.getAttribute('aria-label') ?? '' });
    } else {
      const value = read(node);
      if (!value) continue;
      const kind = node.matches('h2') ? 'chapter' : node.matches('h3,h4') ? 'heading'
        : node.matches('.sx-error,[role="alert"]') ? 'warning' : 'note';
      blocks.push({ kind, value });
    }
  }
  if (!blocks.some(b => b.kind === 'table')) throw new Error('No calculation tables available.');
  return { kind: 'sheet' as const, drawings, labels,
    report: { title, project, reference, labelKeys: Object.keys(labels), blocks, date: new Date().toLocaleDateString('en-NZ') } };
}

export type SheetSnapshot = ReturnType<typeof captureSheet>;