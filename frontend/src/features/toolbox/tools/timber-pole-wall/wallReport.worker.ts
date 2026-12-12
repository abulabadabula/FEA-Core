import init, { TypstCompilerBuilder } from '@myriaddreamin/typst-ts-web-compiler';
import wasm from '@myriaddreamin/typst-ts-web-compiler/wasm?url';
import regular from '../../../reports/fonts/Lato-Regular.ttf?url';
import bold from '../../../reports/fonts/Lato-Bold.ttf?url';
import math from '../../../reports/fonts/STIXTwoMath-Regular.ttf?url';
import template from './wallReport.typ?raw';
import type { TimberPoleResult } from './timberPoleCalc';
import type { Header } from './timberPoleFields';

import sheetTemplate from '../../reports/sheet.typ?raw';
import type { SheetSnapshot } from '../../reports/snapshot';

interface Snapshot {
  kind?: 'wall';
  header: Header;
  result: TimberPoleResult;
  drawings: Record<string, string>;
  labels: Record<string, Uint8Array>;
}

function wallData({ header, result, labels }: Snapshot) {
  const { selected, rows, input, scope, derived, capacities, badHeights } = result;
  const data = JSON.stringify({
    header, selected, input, scope, derived, rail: capacities.rail, badHeights,
    pole: capacities.poles.find(p => p.size === selected.pass2.pole),
    rows: rows.map(({ H, poleMin, holeMin, Le, poleLength, rails, uGov, status }) =>
      ({ H, poleMin, holeMin, Le, poleLength, rails: rails.label, uGov, status })),
    labelKeys: Object.keys(labels),
  }, (_, value) => {
    if (typeof value === 'number' && !Number.isFinite(value)) throw new Error('Non-finite calculation result');
    return value;
  });

  return data;
}

async function compile(snapshot: Snapshot | SheetSnapshot) {
  const { drawings, labels } = snapshot;
  const data = snapshot.kind === 'sheet' ? JSON.stringify(snapshot.report) : wallData(snapshot);
  await init({ module_or_path: wasm });
  const builder = new TypstCompilerBuilder();
  builder.set_dummy_access_model();
  const fonts = await Promise.all([regular, bold, math].map(async url => {
    const response = await fetch(url);
    if (!response.ok) throw new Error('Font unavailable');
    return new Uint8Array(await response.arrayBuffer());
  }));
  for (const font of fonts) await builder.add_raw_font(font);
  const compiler = await builder.build();
  const encoder = new TextEncoder();
  compiler.add_source('/wall.typ', snapshot.kind === 'sheet' ? sheetTemplate : template);
  compiler.map_shadow('/wall.json', encoder.encode(data));
  for (const [name, svg] of Object.entries(drawings)) compiler.map_shadow('/' + name + '.svg', encoder.encode(svg));
  for (const [key, bytes] of Object.entries(labels)) compiler.map_shadow('/' + key + '.png', bytes);
  const output = compiler.compile('/wall.typ', undefined, 'pdf', 2);
  if (!output.result) {
    console.error('Typst diagnostics', output.diagnostics);
    throw new Error('PDF compilation failed');
  }
  return output.result as Uint8Array;
}

// A single export owns this worker and its WASM memory until completion or cancellation.
self.onmessage = async (event: MessageEvent<Snapshot | SheetSnapshot>) => {
  try {
    const pdf = await compile(event.data);
    self.postMessage({ pdf }, { transfer: [pdf.buffer] });
  } catch (error) {
    console.error(error);
    self.postMessage({ error: 'PDF generation failed. Check the inputs and retry.' });
  }
};
