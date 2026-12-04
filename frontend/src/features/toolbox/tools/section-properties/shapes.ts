// Parametric shapes for the section property tool. Each shape turns a set of
// dimensions into parts for the engine. Coordinates start at the bottom-left
// of the bounding box, x to the right and y up.

import type { Part } from './sectionCalc';

export interface ParamDef {
  key: string;
  label: string;
  symbol: string;
  value: number;
}

export type ShapeBuild = Part[] | { error: string };

export interface ShapeDef {
  id: string;
  label: string;
  params: ParamDef[];
  build: (v: Record<string, number>) => ShapeBuild;
}

const rect = (x: number, y: number, w: number, h: number, sign: 1 | -1 = 1): Part => ({
  kind: 'rect',
  sign,
  x,
  y,
  w,
  h,
});

const circle = (d: number, sign: 1 | -1 = 1): Part => ({
  kind: 'circle',
  sign,
  cx: d / 2,
  cy: d / 2,
  d,
});

const positive = (v: Record<string, number>, keys: string[]): string | null => {
  for (const key of keys) {
    if (!(v[key] > 0)) return 'All dimensions must be greater than zero.';
  }
  return null;
};

export const SHAPES: ShapeDef[] = [
  {
    id: 'rectangle',
    label: 'Rectangle',
    params: [
      { key: 'b', label: 'Width', symbol: 'b', value: 100 },
      { key: 'd', label: 'Depth', symbol: 'd', value: 200 },
    ],
    build: (v) => positive(v, ['b', 'd']) ? { error: 'All dimensions must be greater than zero.' } : [rect(0, 0, v.b, v.d)],
  },
  {
    id: 'rhs',
    label: 'Hollow rectangle (RHS / SHS)',
    params: [
      { key: 'b', label: 'Width', symbol: 'b', value: 100 },
      { key: 'd', label: 'Depth', symbol: 'd', value: 150 },
      { key: 't', label: 'Wall thickness', symbol: 't', value: 6 },
    ],
    build: (v) => {
      if (positive(v, ['b', 'd', 't'])) return { error: 'All dimensions must be greater than zero.' };
      if (2 * v.t >= Math.min(v.b, v.d)) return { error: 't must be less than half of b and d.' };
      return [rect(0, 0, v.b, v.d), rect(v.t, v.t, v.b - 2 * v.t, v.d - 2 * v.t, -1)];
    },
  },
  {
    id: 'circle',
    label: 'Circle',
    params: [{ key: 'D', label: 'Diameter', symbol: 'D', value: 100 }],
    build: (v) => (positive(v, ['D']) ? { error: 'The diameter must be greater than zero.' } : [circle(v.D)]),
  },
  {
    id: 'chs',
    label: 'Hollow circle (CHS)',
    params: [
      { key: 'D', label: 'Outer diameter', symbol: 'D', value: 114.3 },
      { key: 't', label: 'Wall thickness', symbol: 't', value: 4.5 },
    ],
    build: (v) => {
      if (positive(v, ['D', 't'])) return { error: 'All dimensions must be greater than zero.' };
      if (2 * v.t >= v.D) return { error: 't must be less than D / 2.' };
      const inner = v.D - 2 * v.t;
      return [circle(v.D), { kind: 'circle', sign: -1, cx: v.D / 2, cy: v.D / 2, d: inner }];
    },
  },
  {
    id: 'isection',
    label: 'I-section (equal flanges)',
    params: [
      { key: 'bf', label: 'Flange width', symbol: 'bf', value: 150 },
      { key: 'tf', label: 'Flange thickness', symbol: 'tf', value: 10 },
      { key: 'd', label: 'Overall depth', symbol: 'd', value: 300 },
      { key: 'tw', label: 'Web thickness', symbol: 'tw', value: 7 },
    ],
    build: (v) => {
      if (positive(v, ['bf', 'tf', 'd', 'tw'])) return { error: 'All dimensions must be greater than zero.' };
      if (2 * v.tf >= v.d) return { error: 'Flanges are deeper than the section (2 tf >= d).' };
      if (v.tw > v.bf) return { error: 'The web is wider than the flange (tw > bf).' };
      return [
        rect(0, 0, v.bf, v.tf),
        rect((v.bf - v.tw) / 2, v.tf, v.tw, v.d - 2 * v.tf),
        rect(0, v.d - v.tf, v.bf, v.tf),
      ];
    },
  },
  {
    id: 'tsection',
    label: 'T-section',
    params: [
      { key: 'bf', label: 'Flange width', symbol: 'bf', value: 150 },
      { key: 'tf', label: 'Flange thickness', symbol: 'tf', value: 12 },
      { key: 'd', label: 'Overall depth', symbol: 'd', value: 200 },
      { key: 'tw', label: 'Web thickness', symbol: 'tw', value: 10 },
    ],
    build: (v) => {
      if (positive(v, ['bf', 'tf', 'd', 'tw'])) return { error: 'All dimensions must be greater than zero.' };
      if (v.tf >= v.d) return { error: 'The flange is deeper than the section (tf >= d).' };
      if (v.tw > v.bf) return { error: 'The web is wider than the flange (tw > bf).' };
      return [rect((v.bf - v.tw) / 2, 0, v.tw, v.d - v.tf), rect(0, v.d - v.tf, v.bf, v.tf)];
    },
  },
  {
    id: 'channel',
    label: 'Channel (PFC)',
    params: [
      { key: 'bf', label: 'Flange width', symbol: 'bf', value: 75 },
      { key: 'tf', label: 'Flange thickness', symbol: 'tf', value: 9 },
      { key: 'd', label: 'Overall depth', symbol: 'd', value: 150 },
      { key: 'tw', label: 'Web thickness', symbol: 'tw', value: 6 },
    ],
    build: (v) => {
      if (positive(v, ['bf', 'tf', 'd', 'tw'])) return { error: 'All dimensions must be greater than zero.' };
      if (2 * v.tf >= v.d) return { error: 'Flanges are deeper than the section (2 tf >= d).' };
      if (v.tw >= v.bf) return { error: 'The web is as wide as the flange (tw >= bf).' };
      return [
        rect(0, 0, v.tw, v.d),
        rect(v.tw, 0, v.bf - v.tw, v.tf),
        rect(v.tw, v.d - v.tf, v.bf - v.tw, v.tf),
      ];
    },
  },
  {
    id: 'angle',
    label: 'Angle (L)',
    params: [
      { key: 'b', label: 'Horizontal leg', symbol: 'b', value: 100 },
      { key: 'd', label: 'Vertical leg', symbol: 'd', value: 75 },
      { key: 't', label: 'Thickness', symbol: 't', value: 8 },
    ],
    build: (v) => {
      if (positive(v, ['b', 'd', 't'])) return { error: 'All dimensions must be greater than zero.' };
      if (v.t >= Math.min(v.b, v.d)) return { error: 't must be less than both legs.' };
      return [rect(0, 0, v.b, v.t), rect(0, v.t, v.t, v.d - v.t)];
    },
  },
];

export const SHAPE_BY_ID = new Map(SHAPES.map((shape) => [shape.id, shape]));
