// Section properties: area, centroid, second moment of area, section moduli,
// radii of gyration, plastic moduli and first moments, for standard shapes, a
// composite of rectangles and circles, or any polygon.
//
// Laid out like a spreadsheet: yellow cells are inputs, everything else is
// calculated. Styles come from src/styles/spreadsheet-ui.

import { useMemo, useState } from 'react';
import { Check, Copy, Plus, Trash2 } from 'lucide-react';

import { gridKeyDown } from '../../gridKeyDown';
import { useToolCheckInputs, useToolState, type ToolProps } from '../../useToolState';
import {
  LENGTH_UNITS,
  formatNumber,
  parseNumber,
  toMm,
  unitLabel,
  type LengthUnit,
} from '../../units';
import {
  computeSection,
  isSectionError,
  type Part,
  type SectionResult,
} from './sectionCalc';
import { SHAPES, SHAPE_BY_ID } from './shapes';

// ---------------------------------------------------------------------------
// State
// ---------------------------------------------------------------------------

interface PartRow {
  kind: 'rect' | 'circle';
  sign: 1 | -1;
  /** Width (rect) or diameter (circle). */
  a: string;
  /** Height (rect). */
  h: string;
  /** Lower-left corner (rect) or centre (circle). */
  x: string;
  y: string;
}

interface VertexRow {
  x: string;
  y: string;
}

interface ToolState {
  shape: string;
  unitIn: LengthUnit;
  unitOut: LengthUnit;
  values: Record<string, Record<string, string>>;
  parts: PartRow[];
  verts: VertexRow[];
}

const defaultValues = (): ToolState['values'] =>
  Object.fromEntries(
    SHAPES.map((shape) => [
      shape.id,
      Object.fromEntries(shape.params.map((param) => [param.key, String(param.value)])),
    ]),
  );

const defaultState = (): ToolState => ({
  shape: 'isection',
  unitIn: 'mm',
  unitOut: 'mm',
  values: defaultValues(),
  parts: [
    { kind: 'rect', sign: 1, a: '300', h: '20', x: '0', y: '0' },
    { kind: 'rect', sign: 1, a: '20', h: '260', x: '140', y: '20' },
    { kind: 'rect', sign: 1, a: '300', h: '20', x: '0', y: '280' },
    { kind: 'circle', sign: -1, a: '40', h: '', x: '150', y: '150' },
  ],
  verts: [
    { x: '0', y: '0' },
    { x: '100', y: '0' },
    { x: '100', y: '10' },
    { x: '10', y: '10' },
    { x: '10', y: '100' },
    { x: '0', y: '100' },
  ],
});

function loadState(storageKey: string): ToolState {
  const base = defaultState();

  try {
    const raw = window.localStorage.getItem(storageKey);
    if (!raw) return base;

    const saved = JSON.parse(raw) as Partial<ToolState>;
    const values = defaultValues();

    for (const id of Object.keys(values)) {
      Object.assign(values[id], saved.values?.[id] ?? {});
    }

    return {
      shape: saved.shape && (saved.shape === 'composite' || saved.shape === 'polygon' || SHAPE_BY_ID.has(saved.shape))
        ? saved.shape
        : base.shape,
      unitIn: LENGTH_UNITS.some((u) => u.id === saved.unitIn) ? saved.unitIn! : base.unitIn,
      unitOut: LENGTH_UNITS.some((u) => u.id === saved.unitOut) ? saved.unitOut! : base.unitOut,
      values,
      parts: Array.isArray(saved.parts) && saved.parts.length ? saved.parts : base.parts,
      verts: Array.isArray(saved.verts) && saved.verts.length ? saved.verts : base.verts,
    };
  } catch {
    return base;
  }
}

// ---------------------------------------------------------------------------
// Turning the inputs into parts
// ---------------------------------------------------------------------------

type PartsOrError = { parts: Part[] } | { error: string };

function buildParts(state: ToolState): PartsOrError {
  if (state.shape === 'composite') {
    const parts: Part[] = [];

    for (let i = 0; i < state.parts.length; i += 1) {
      const row = state.parts[i];
      const a = parseNumber(row.a);
      const x = parseNumber(row.x);
      const y = parseNumber(row.y);
      const h = parseNumber(row.h);

      if (![a, x, y].every(Number.isFinite) || (row.kind === 'rect' && !Number.isFinite(h))) {
        return { error: `Part ${i + 1}: fill in every cell.` };
      }

      if (!(a > 0) || (row.kind === 'rect' && !(h > 0))) {
        return { error: `Part ${i + 1}: sizes must be greater than zero.` };
      }

      parts.push(
        row.kind === 'rect'
          ? { kind: 'rect', sign: row.sign, x, y, w: a, h }
          : { kind: 'circle', sign: row.sign, cx: x, cy: y, d: a },
      );
    }

    // Voids last, so they are drawn over the solid parts.
    parts.sort((p, q) => q.sign - p.sign);
    return { parts };
  }

  if (state.shape === 'polygon') {
    const pts = [];

    for (let i = 0; i < state.verts.length; i += 1) {
      const x = parseNumber(state.verts[i].x);
      const y = parseNumber(state.verts[i].y);
      if (!Number.isFinite(x) || !Number.isFinite(y)) {
        return { error: `Vertex ${i + 1}: fill in x and y.` };
      }
      pts.push({ x, y });
    }

    if (pts.length < 3) return { error: 'A polygon needs at least 3 vertices.' };
    return { parts: [{ kind: 'poly', sign: 1, pts }] };
  }

  const shape = SHAPE_BY_ID.get(state.shape);
  if (!shape) return { error: 'Unknown shape.' };

  const numbers: Record<string, number> = {};
  for (const param of shape.params) {
    const value = parseNumber(state.values[shape.id]?.[param.key] ?? '');
    if (!Number.isFinite(value)) return { error: `Enter a number for ${param.symbol}.` };
    numbers[param.key] = value;
  }

  const built = shape.build(numbers);
  return Array.isArray(built) ? { parts: built } : built;
}

// ---------------------------------------------------------------------------
// Result rows
// ---------------------------------------------------------------------------

type ResultRow =
  | { group: string }
  | {
      label: string;
      symbol: string;
      /** Power of length in the unit: 1 for mm, 2 for mm², 4 for mm⁴; 0 for none. */
      power: number;
      unit?: string;
      get: (r: SectionResult) => number;
    };

const RESULT_ROWS: ResultRow[] = [
  { group: 'Geometry' },
  { label: 'Area', symbol: 'A', power: 2, get: (r) => r.A },
  { label: 'Centroid from origin, x', symbol: 'x̄', power: 1, get: (r) => r.xc },
  { label: 'Centroid from origin, y', symbol: 'ȳ', power: 1, get: (r) => r.yc },
  { label: 'Overall width', symbol: 'B', power: 1, get: (r) => r.width },
  { label: 'Overall depth', symbol: 'D', power: 1, get: (r) => r.depth },

  { group: 'Second moment of area (about centroid)' },
  { label: 'About the x axis', symbol: 'Ix', power: 4, get: (r) => r.Ix },
  { label: 'About the y axis', symbol: 'Iy', power: 4, get: (r) => r.Iy },
  { label: 'Product of area', symbol: 'Ixy', power: 4, get: (r) => r.Ixy },
  { label: 'Polar (Ix + Iy)', symbol: 'Ip', power: 4, get: (r) => r.Ip },
  { label: 'Principal, major', symbol: 'I1', power: 4, get: (r) => r.I1 },
  { label: 'Principal, minor', symbol: 'I2', power: 4, get: (r) => r.I2 },
  { label: 'Angle of major axis from x', symbol: 'θ', power: 0, unit: '°', get: (r) => r.thetaDeg },

  { group: 'Radius of gyration' },
  { label: 'About the x axis', symbol: 'rx', power: 1, get: (r) => r.rx },
  { label: 'About the y axis', symbol: 'ry', power: 1, get: (r) => r.ry },
  { label: 'Major principal axis', symbol: 'r1', power: 1, get: (r) => r.r1 },
  { label: 'Minor principal axis', symbol: 'r2', power: 1, get: (r) => r.r2 },

  { group: 'Elastic section modulus' },
  { label: 'x axis, top fibre', symbol: 'Zx,t', power: 3, get: (r) => r.ZxTop },
  { label: 'x axis, bottom fibre', symbol: 'Zx,b', power: 3, get: (r) => r.ZxBot },
  { label: 'y axis, left fibre', symbol: 'Zy,l', power: 3, get: (r) => r.ZyLeft },
  { label: 'y axis, right fibre', symbol: 'Zy,r', power: 3, get: (r) => r.ZyRight },

  { group: 'Plastic section modulus' },
  { label: 'About the x axis', symbol: 'Sx', power: 3, get: (r) => r.Sx },
  { label: 'About the y axis', symbol: 'Sy', power: 3, get: (r) => r.Sy },
  { label: 'Shape factor, x', symbol: 'Sx/Zx', power: 0, get: (r) => r.Sx / Math.min(r.ZxTop, r.ZxBot) },
  { label: 'Shape factor, y', symbol: 'Sy/Zy', power: 0, get: (r) => r.Sy / Math.min(r.ZyLeft, r.ZyRight) },
  { label: 'Plastic neutral axis, y', symbol: 'yp', power: 1, get: (r) => r.yPna },
  { label: 'Plastic neutral axis, x', symbol: 'xp', power: 1, get: (r) => r.xPna },

  { group: 'First moment of area' },
  { label: 'About x axis through origin (A·ȳ)', symbol: 'Qx0', power: 3, get: (r) => r.Qx0 },
  { label: 'About y axis through origin (A·x̄)', symbol: 'Qy0', power: 3, get: (r) => r.Qy0 },
  { label: 'Half section above centroid', symbol: 'Qx', power: 3, get: (r) => r.QxHalf },
  { label: 'Half section right of centroid', symbol: 'Qy', power: 3, get: (r) => r.QyHalf },
];

// ---------------------------------------------------------------------------
// Pieces
// ---------------------------------------------------------------------------

function NumberCell({
  value,
  onChange,
  row,
  col,
  disabled = false,
  invalid,
  onPaste,
}: {
  value: string;
  onChange: (value: string) => void;
  row: number;
  col: string;
  disabled?: boolean;
  invalid?: boolean;
  onPaste?: (event: React.ClipboardEvent<HTMLInputElement>) => void;
}) {
  const bad = invalid ?? (!disabled && !Number.isFinite(parseNumber(value)));

  return (
    <td className="sx-edit">
      <input
        className="sx-cell"
        value={value}
        disabled={disabled}
        inputMode="decimal"
        spellCheck={false}
        aria-invalid={bad}
        data-r={row}
        data-c={col}
        onChange={(event) => onChange(event.target.value)}
        onFocus={(event) => event.target.select()}
        onPaste={onPaste}
      />
    </td>
  );
}

function Preview({ parts, result }: { parts: Part[]; result: SectionResult }) {
  const minX = Math.min(result.xmin, 0);
  const maxX = Math.max(result.xmax, 0);
  const minY = Math.min(result.ymin, 0);
  const maxY = Math.max(result.ymax, 0);
  const size = Math.max(maxX - minX, maxY - minY, 1e-9);
  const pad = size * 0.12;
  const axisLen = Math.max(result.width, result.depth) * 0.75;
  const mark = size * 0.04;

  const theta = (result.thetaDeg * Math.PI) / 180;
  const ux = Math.cos(theta);
  const uy = Math.sin(theta);

  const drawn = [...parts].sort((p, q) => q.sign - p.sign);

  const shapeOf = (part: Part, index: number) => {
    const className = part.sign === 1 ? 'sx-shape' : 'sx-void';
    const common = { className, vectorEffect: 'non-scaling-stroke' as const };

    if (part.kind === 'rect') {
      return <rect key={index} x={part.x} y={part.y} width={part.w} height={part.h} {...common} />;
    }

    if (part.kind === 'circle') {
      return <circle key={index} cx={part.cx} cy={part.cy} r={part.d / 2} {...common} />;
    }

    return (
      <polygon key={index} points={part.pts.map((p) => `${p.x},${p.y}`).join(' ')} {...common} />
    );
  };

  return (
    <svg
      className="sx-preview"
      viewBox={`${minX - pad} ${-(maxY + pad)} ${maxX - minX + 2 * pad} ${maxY - minY + 2 * pad}`}
      preserveAspectRatio="xMidYMid meet"
      role="img"
      aria-label="Section preview"
    >
      <g transform="scale(1 -1)">
        {drawn.map(shapeOf)}

        <line
          className="sx-axis"
          vectorEffect="non-scaling-stroke"
          x1={result.xc - ux * axisLen}
          y1={result.yc - uy * axisLen}
          x2={result.xc + ux * axisLen}
          y2={result.yc + uy * axisLen}
        />
        <line
          className="sx-axis"
          vectorEffect="non-scaling-stroke"
          x1={result.xc + uy * axisLen}
          y1={result.yc - ux * axisLen}
          x2={result.xc - uy * axisLen}
          y2={result.yc + ux * axisLen}
        />

        <path
          className="sx-centroid"
          vectorEffect="non-scaling-stroke"
          d={`M ${result.xc - mark} ${result.yc} H ${result.xc + mark} M ${result.xc} ${result.yc - mark} V ${result.yc + mark}`}
        />
        <path
          className="sx-origin"
          vectorEffect="non-scaling-stroke"
          d={`M ${-mark} 0 H ${mark} M 0 ${-mark} V ${mark}`}
        />
      </g>
    </svg>
  );
}

// ---------------------------------------------------------------------------
// The tool
// ---------------------------------------------------------------------------

export default function SectionPropertiesTool({ storageKey, agentSection }: ToolProps) {
  const [state, setState] = useToolState(storageKey, key => {
    if (!agentSection) return loadState(key);
    const initial = defaultState();
    initial.shape = agentSection.shape;
    if (agentSection.shape === 'rectangle') {
      initial.values.rectangle = { b: String(agentSection.widthMm), d: String(agentSection.depthMm) };
    } else {
      initial.values.circle = { D: String(agentSection.diameterMm) };
    }
    return initial;
  });
  const [copied, setCopied] = useState(false);

  const shape = SHAPE_BY_ID.get(state.shape);
  const isComposite = state.shape === 'composite';
  const isPolygon = state.shape === 'polygon';

  const built = useMemo(() => buildParts(state), [state]);
  const computed = useMemo(
    () => ('parts' in built ? computeSection(built.parts) : null),
    [built],
  );

  const error = 'error' in built
    ? built.error
    : computed && isSectionError(computed)
      ? computed.error
      : null;
  const result = computed && !isSectionError(computed) ? computed : null;
  useToolCheckInputs(state, result !== null);

  // Calculated in the input unit; shown in the output unit.
  const factor = toMm(state.unitIn) / toMm(state.unitOut);
  const shown = (row: Extract<ResultRow, { label: string }>) =>
    result ? row.get(result) * factor ** row.power : Number.NaN;
  const unitOf = (row: Extract<ResultRow, { label: string }>) =>
    row.unit ?? unitLabel(state.unitOut, row.power);

  const patch = (changes: Partial<ToolState>) => setState((s) => ({ ...s, ...changes }));

  const setParam = (key: string, value: string) =>
    setState((s) => ({
      ...s,
      values: { ...s.values, [s.shape]: { ...s.values[s.shape], [key]: value } },
    }));

  const setPart = (index: number, changes: Partial<PartRow>) =>
    setState((s) => ({
      ...s,
      parts: s.parts.map((row, i) => (i === index ? { ...row, ...changes } : row)),
    }));

  const setVertex = (index: number, changes: Partial<VertexRow>) =>
    setState((s) => ({
      ...s,
      verts: s.verts.map((row, i) => (i === index ? { ...row, ...changes } : row)),
    }));

  /** Paste columns copied from a spreadsheet into the vertex table. */
  const pasteVertices = (event: React.ClipboardEvent<HTMLInputElement>, start: number) => {
    const text = event.clipboardData.getData('text');
    const rows = text
      .trim()
      .split(/\r?\n/)
      .map((line) => line.split(/\t|,|;|\s+/).filter(Boolean));

    if (rows.length === 1 && rows[0].length < 2) return; // a single value: normal paste

    event.preventDefault();

    setState((s) => {
      const verts = [...s.verts];
      rows.forEach((cells, i) => {
        const index = start + i;
        while (verts.length <= index) verts.push({ x: '', y: '' });
        verts[index] = { x: cells[0] ?? '', y: cells[1] ?? '' };
      });
      return { ...s, verts };
    });
  };

  const copyResults = async () => {
    if (!result) return;

    const lines = ['Property\tSymbol\tValue\tUnit'];
    for (const row of RESULT_ROWS) {
      if ('group' in row) lines.push(row.group);
      else lines.push([row.label, row.symbol, shown(row), unitOf(row)].join('\t'));
    }

    try {
      await navigator.clipboard.writeText(lines.join('\n'));
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      // Clipboard access can be refused; nothing else to do.
    }
  };

  const lengthUnit = state.unitIn;

  return (
    <>
      <div className="sx-toolbar">
        <label className="sx-field">
          Shape
          <select
            className="sx-select"
            aria-label="Shape"
            value={state.shape}
            onChange={(event) => patch({ shape: event.target.value })}
          >
            {SHAPES.map((item) => (
              <option key={item.id} value={item.id}>
                {item.label}
              </option>
            ))}
            <option value="composite">Composite (rectangles and circles)</option>
            <option value="polygon">Polygon (vertices)</option>
          </select>
        </label>

        <label className="sx-field">
          Input unit
          <select
            className="sx-select"
            value={state.unitIn}
            onChange={(event) => patch({ unitIn: event.target.value as LengthUnit })}
          >
            {LENGTH_UNITS.map((unit) => (
              <option key={unit.id} value={unit.id}>
                {unit.id}
              </option>
            ))}
          </select>
        </label>

        <label className="sx-field">
          Result unit
          <select
            className="sx-select"
            value={state.unitOut}
            onChange={(event) => patch({ unitOut: event.target.value as LengthUnit })}
          >
            {LENGTH_UNITS.map((unit) => (
              <option key={unit.id} value={unit.id}>
                {unit.id}
              </option>
            ))}
          </select>
        </label>
      </div>

      <div className="sx-layout">
        <div className="sx-stack">
          <section className="sx-panel">
            <h3 className="sx-panel-title">
              {isComposite ? 'Parts' : isPolygon ? 'Vertices' : 'Dimensions'}
              <span className="sx-panel-actions">
                {isComposite && (
                  <button
                    type="button"
                    className="sx-btn"
                    onClick={() =>
                      setState((s) => ({
                        ...s,
                        parts: [...s.parts, { kind: 'rect', sign: 1, a: '', h: '', x: '0', y: '0' }],
                      }))
                    }
                  >
                    <Plus size={12} />
                    Add part
                  </button>
                )}
                {isPolygon && (
                  <button
                    type="button"
                    className="sx-btn"
                    onClick={() =>
                      setState((s) => ({ ...s, verts: [...s.verts, { x: '', y: '' }] }))
                    }
                  >
                    <Plus size={12} />
                    Add vertex
                  </button>
                )}
              </span>
            </h3>

            <div className="sx-scroll" onKeyDown={gridKeyDown}>
              {shape && (
                <table className="sx-table">
                  <thead>
                    <tr>
                      <th>Dimension</th>
                      <th>Symbol</th>
                      <th className="sx-num">Value</th>
                      <th>Unit</th>
                    </tr>
                  </thead>
                  <tbody>
                    {shape.params.map((param, index) => (
                      <tr key={param.key}>
                        <td>{param.label}</td>
                        <td className="sx-sym">{param.symbol}</td>
                        <NumberCell
                          value={state.values[shape.id]?.[param.key] ?? ''}
                          onChange={(value) => setParam(param.key, value)}
                          row={index}
                          col="v"
                        />
                        <td className="sx-unit">{lengthUnit}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}

              {isComposite && (
                <table className="sx-table">
                  <thead>
                    <tr>
                      <th />
                      <th>Type</th>
                      <th>Add / void</th>
                      <th className="sx-num">b or D</th>
                      <th className="sx-num">h</th>
                      <th className="sx-num">x</th>
                      <th className="sx-num">y</th>
                      <th />
                    </tr>
                  </thead>
                  <tbody>
                    {state.parts.map((row, index) => (
                      <tr key={index}>
                        <td className="sx-rownum">{index + 1}</td>
                        <td className="sx-edit">
                          <select
                            className="sx-cell sx-cell-text"
                            value={row.kind}
                            onChange={(event) =>
                              setPart(index, { kind: event.target.value as PartRow['kind'] })
                            }
                          >
                            <option value="rect">Rectangle</option>
                            <option value="circle">Circle</option>
                          </select>
                        </td>
                        <td className="sx-edit">
                          <select
                            className="sx-cell sx-cell-text"
                            value={row.sign}
                            onChange={(event) =>
                              setPart(index, { sign: Number(event.target.value) as 1 | -1 })
                            }
                          >
                            <option value={1}>Add</option>
                            <option value={-1}>Void</option>
                          </select>
                        </td>
                        <NumberCell value={row.a} onChange={(v) => setPart(index, { a: v })} row={index} col="a" />
                        <NumberCell
                          value={row.kind === 'rect' ? row.h : ''}
                          onChange={(v) => setPart(index, { h: v })}
                          row={index}
                          col="h"
                          disabled={row.kind === 'circle'}
                        />
                        <NumberCell value={row.x} onChange={(v) => setPart(index, { x: v })} row={index} col="x" />
                        <NumberCell value={row.y} onChange={(v) => setPart(index, { y: v })} row={index} col="y" />
                        <td className="sx-rownum">
                          <button
                            type="button"
                            className="sx-btn sx-btn-icon"
                            title="Delete part"
                            disabled={state.parts.length <= 1}
                            onClick={() =>
                              setState((s) => ({ ...s, parts: s.parts.filter((_, i) => i !== index) }))
                            }
                          >
                            <Trash2 size={11} />
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}

              {isPolygon && (
                <table className="sx-table">
                  <thead>
                    <tr>
                      <th />
                      <th className="sx-num">x</th>
                      <th className="sx-num">y</th>
                      <th />
                    </tr>
                  </thead>
                  <tbody>
                    {state.verts.map((row, index) => (
                      <tr key={index}>
                        <td className="sx-rownum">{index + 1}</td>
                        <NumberCell
                          value={row.x}
                          onChange={(v) => setVertex(index, { x: v })}
                          row={index}
                          col="x"
                          onPaste={(event) => pasteVertices(event, index)}
                        />
                        <NumberCell
                          value={row.y}
                          onChange={(v) => setVertex(index, { y: v })}
                          row={index}
                          col="y"
                          onPaste={(event) => pasteVertices(event, index)}
                        />
                        <td className="sx-rownum">
                          <button
                            type="button"
                            className="sx-btn sx-btn-icon"
                            title="Delete vertex"
                            disabled={state.verts.length <= 3}
                            onClick={() =>
                              setState((s) => ({ ...s, verts: s.verts.filter((_, i) => i !== index) }))
                            }
                          >
                            <Trash2 size={11} />
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>

            {isComposite && (
              <p className="sx-note">
                Coordinates are in {lengthUnit}, x to the right and y up. For a rectangle x, y is its
                lower-left corner; for a circle it is the centre. Voids are subtracted.
              </p>
            )}
            {isPolygon && (
              <p className="sx-note">
                Outline in {lengthUnit}, x to the right and y up, in either direction. Paste two
                columns copied from a spreadsheet into any cell.
              </p>
            )}
            {!isComposite && !isPolygon && (
              <p className="sx-note">
                Measured from the bottom-left of the section, x to the right and y up. Fillets are
                not included.
              </p>
            )}
            {error && <p className="sx-note sx-error">{error}</p>}
          </section>

          <section className="sx-panel">
            <h3 className="sx-panel-title">Preview</h3>
            {result && 'parts' in built ? (
              <>
                <Preview parts={built.parts} result={result} />
                <div className="sx-legend">
                  <span>+ centroid</span>
                  <span>Dashed: principal axes</span>
                  <span>Grey cross: origin</span>
                </div>
              </>
            ) : (
              <p className="sx-note">Nothing to draw yet.</p>
            )}
          </section>
        </div>

        <section className="sx-panel">
          <h3 className="sx-panel-title">
            Results
            <span className="sx-panel-actions">
              <button type="button" className="sx-btn" disabled={!result} onClick={copyResults}>
                {copied ? <Check size={12} /> : <Copy size={12} />}
                {copied ? 'Copied' : 'Copy to spreadsheet'}
              </button>
            </span>
          </h3>

          <div className="sx-scroll">
            <table className="sx-table">
              <thead>
                <tr>
                  <th>Property</th>
                  <th>Symbol</th>
                  <th className="sx-num">Value</th>
                  <th>Unit</th>
                </tr>
              </thead>
              <tbody>
                {RESULT_ROWS.map((row) =>
                  'group' in row ? (
                    <tr key={row.group} className="sx-group">
                      <td colSpan={4}>{row.group}</td>
                    </tr>
                  ) : (
                    <tr key={row.symbol}>
                      <td>{row.label}</td>
                      <td className="sx-sym">{row.symbol}</td>
                      <td className={result ? 'sx-num sx-value' : 'sx-num sx-na'}>
                        {result ? formatNumber(shown(row)) : '-'}
                      </td>
                      <td className="sx-unit">{unitOf(row)}</td>
                    </tr>
                  ),
                )}
              </tbody>
            </table>
          </div>

          <p className="sx-note">
            Axes x (right) and y (up) pass through the centroid. Z uses the extreme fibres of the
            solid parts. Q of the half section is the first moment used for shear stress at the
            neutral axis.
          </p>
        </section>
      </div>
    </>
  );
}
