// 3D N-M interaction diagram (three.js, no extra dependency): the biaxial capacity surface in
// the first quadrant, the two uniaxial curves, the control points and the design action.
// Axes: x = Mx, y = My, vertical = N. Orbit with the mouse or touch; the preset buttons give
// the N-Mx, N-My and Mx-My views. The scene is drawn on demand (no animation loop).

import { useEffect, useRef, useState } from 'react';
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { Line2 } from 'three/addons/lines/Line2.js';
import { LineGeometry } from 'three/addons/lines/LineGeometry.js';
import { LineMaterial } from 'three/addons/lines/LineMaterial.js';

import type { NMPoint, Surface } from './concreteColumnCalc.ts';

export interface NMChartPoint { name: string; short: string; N: number; Mx: number; My: number }

export interface NMChartData {
  surface: Surface;
  curveX: NMPoint[];
  curveY: NMPoint[];
  controlPoints: NMChartPoint[];
  design: { N: number; Mx: number; My: number; ok: boolean };
}

type View = 'iso' | 'nmx' | 'nmy' | 'plan';

const COLORS = {
  curveX: '#d32f2f',
  curveY: '#1565c0',
  control: '#ff6f00',
  ok: '#2e7d32',
  fail: '#c62828',
};

/** Viridis-like ramp, t in [0, 1]. */
const RAMP = ['#440154', '#3b528b', '#21918c', '#5ec962', '#fde725'].map((c) => new THREE.Color(c));
function ramp(t: number): THREE.Color {
  const x = Math.min(Math.max(t, 0), 1) * (RAMP.length - 1);
  const i = Math.min(Math.floor(x), RAMP.length - 2);
  return RAMP[i].clone().lerp(RAMP[i + 1], x - i);
}

function niceStep(range: number, target = 5): number {
  if (!(range > 0)) return 1;
  const raw = range / target;
  const mag = Math.pow(10, Math.floor(Math.log10(raw)));
  const f = raw / mag;
  return (f < 1.5 ? 1 : f < 3 ? 2 : f < 7 ? 5 : 10) * mag;
}

const fmt = (v: number) => String(Number(v.toPrecision(4)));

function makeLabel(text: string, color: string, px = 28, bold = false): THREE.Sprite {
  const canvas = document.createElement('canvas');
  const ctx = canvas.getContext('2d');
  const font = `${bold ? '600 ' : ''}${px}px ui-sans-serif, system-ui, sans-serif`;
  if (ctx) {
    ctx.font = font;
    canvas.width = Math.ceil(ctx.measureText(text).width) + 8;
    canvas.height = Math.ceil(px * 1.4);
    ctx.font = font;
    ctx.fillStyle = color;
    ctx.textBaseline = 'middle';
    ctx.fillText(text, 4, canvas.height / 2);
  }
  const texture = new THREE.CanvasTexture(canvas);
  const material = new THREE.SpriteMaterial({ map: texture, transparent: true, depthTest: false });
  const sprite = new THREE.Sprite(material);
  const worldH = 0.05;
  sprite.scale.set((worldH * canvas.width) / canvas.height, worldH, 1);
  sprite.renderOrder = 10;
  return sprite;
}

function disposeTree(root: THREE.Object3D) {
  root.traverse((object) => {
    const o = object as THREE.Mesh;
    o.geometry?.dispose();
    const materials = Array.isArray(o.material) ? o.material : o.material ? [o.material] : [];
    materials.forEach((m) => {
      (m as THREE.SpriteMaterial).map?.dispose();
      m.dispose();
    });
  });
}

interface Rig {
  renderer: THREE.WebGLRenderer;
  scene: THREE.Scene;
  camera: THREE.PerspectiveCamera;
  controls: OrbitControls;
  content: THREE.Group;
  lineMaterials: LineMaterial[];
  render: () => void;
  setView: (view: View) => void;
}

export function NMChart3D({ data }: { data: NMChartData }) {
  const host = useRef<HTMLDivElement>(null);
  const rig = useRef<Rig | null>(null);
  const [error, setError] = useState('');
  const [theme, setTheme] = useState(0);

  // Renderer, camera and controls: created once.
  useEffect(() => {
    const el = host.current;
    if (!el) return undefined;
    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    } catch {
      setError('The 3D view needs WebGL, which is not available in this browser.');
      return undefined;
    }
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.domElement.style.display = 'block';
    renderer.domElement.style.width = '100%';
    renderer.domElement.style.height = '100%';
    el.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(38, 1, 0.05, 50);
    camera.up.set(0, 0, 1);
    const content = new THREE.Group();
    scene.add(content);
    scene.add(new THREE.AmbientLight(0xffffff, 0.85));
    const sun = new THREE.DirectionalLight(0xffffff, 0.7);
    sun.position.set(2, -3, 4);
    scene.add(sun);

    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = false;
    controls.screenSpacePanning = true;

    const lineMaterials: LineMaterial[] = [];
    const render = () => renderer.render(scene, camera);
    controls.addEventListener('change', render);

    const place = (x: number, y: number, z: number) => {
      camera.position.set(x, y, z);
      controls.target.set(0, 0, 0);
      controls.update();
      render();
    };
    const setView = (view: View) => {
      if (view === 'iso') place(1.45, -1.65, 1.1);
      else if (view === 'nmx') place(0, -2.9, 0.02);
      else if (view === 'nmy') place(2.9, 0, 0.02);
      else place(0.001, -0.001, 3.1);
    };

    const resize = () => {
      const w = Math.max(el.clientWidth, 1);
      const h = Math.max(el.clientHeight, 1);
      renderer.setSize(w, h, false);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      lineMaterials.forEach((m) => m.resolution.set(w, h));
      render();
    };
    const observer = new ResizeObserver(resize);
    observer.observe(el);

    // Colours depend on the page theme (a .dark / data-theme ancestor), so redraw when it flips.
    const themeObserver = new MutationObserver(() => setTheme((t) => t + 1));
    themeObserver.observe(document.documentElement, { attributes: true, attributeFilter: ['class', 'data-theme'] });

    rig.current = { renderer, scene, camera, controls, content, lineMaterials, render, setView };
    setView('iso');
    resize();

    return () => {
      observer.disconnect();
      themeObserver.disconnect();
      controls.removeEventListener('change', render);
      controls.dispose();
      disposeTree(content);
      renderer.dispose();
      renderer.domElement.remove();
      rig.current = null;
    };
  }, []);

  // Scene contents: rebuilt when the data or the theme changes.
  useEffect(() => {
    const r = rig.current;
    const el = host.current;
    if (!r || !el) return;

    r.content.children.slice().forEach((child) => {
      r.content.remove(child);
      disposeTree(child);
    });
    r.lineMaterials.length = 0;

    const style = getComputedStyle(el);
    const fg = style.color || '#1d2433';
    const muted = style.getPropertyValue('--sx-fg-muted').trim() || '#627089';
    const grid = new THREE.Color(style.getPropertyValue('--sx-grid').trim() || '#cfd6e0');

    const { surface, curveX, curveY, controlPoints, design } = data;
    const flat = (m: number[][]) => m.flat();
    const zs = flat(surface.Z);
    const zLo = Math.min(0, design.N, ...zs);
    const zHi = Math.max(design.N, ...zs, 1);
    const xHi = Math.max(design.Mx, ...flat(surface.X), 1);
    const yHi = Math.max(design.My, ...flat(surface.Y), 1);

    const stepX = niceStep(xHi);
    const stepY = niceStep(yHi);
    const stepZ = niceStep(zHi - zLo);
    const xTop = Math.ceil(xHi / stepX) * stepX;
    const yTop = Math.ceil(yHi / stepY) * stepY;
    const zTop = Math.ceil(zHi / stepZ) * stepZ;
    const zBot = Math.floor(zLo / stepZ) * stepZ;

    // Data to scene: the bounding box is a unit cube centred on the origin.
    const P = (x: number, y: number, z: number): [number, number, number] => [
      x / xTop - 0.5, y / yTop - 0.5, (z - zBot) / (zTop - zBot) - 0.5,
    ];
    const v3 = (x: number, y: number, z: number) => new THREE.Vector3(...P(x, y, z));

    // ---- grid on the floor, box edges and axes ----
    const gridPts: THREE.Vector3[] = [];
    for (let x = 0; x <= xTop + 1e-9; x += stepX) gridPts.push(v3(x, 0, zBot), v3(x, yTop, zBot));
    for (let y = 0; y <= yTop + 1e-9; y += stepY) gridPts.push(v3(0, y, zBot), v3(xTop, y, zBot));
    r.content.add(new THREE.LineSegments(
      new THREE.BufferGeometry().setFromPoints(gridPts),
      new THREE.LineBasicMaterial({ color: grid, transparent: true, opacity: 0.8 }),
    ));
    const edgePts = [
      v3(0, 0, zBot), v3(0, 0, zTop), v3(xTop, 0, zBot), v3(xTop, 0, zTop),
      v3(0, yTop, zBot), v3(0, yTop, zTop), v3(xTop, yTop, zBot), v3(xTop, yTop, zTop),
      v3(0, 0, zTop), v3(xTop, 0, zTop), v3(0, 0, zTop), v3(0, yTop, zTop),
      v3(xTop, yTop, zTop), v3(xTop, 0, zTop), v3(xTop, yTop, zTop), v3(0, yTop, zTop),
    ];
    r.content.add(new THREE.LineSegments(
      new THREE.BufferGeometry().setFromPoints(edgePts),
      new THREE.LineBasicMaterial({ color: grid, transparent: true, opacity: 0.55 }),
    ));
    // N = 0 plane marker when the box extends into tension.
    if (zBot < 0) {
      r.content.add(new THREE.LineLoop(
        new THREE.BufferGeometry().setFromPoints([v3(0, 0, 0), v3(xTop, 0, 0), v3(xTop, yTop, 0), v3(0, yTop, 0)]),
        new THREE.LineBasicMaterial({ color: grid, transparent: true, opacity: 0.9 }),
      ));
    }

    const label = (text: string, at: THREE.Vector3, color = muted, px = 26, bold = false) => {
      const sprite = makeLabel(text, color, px, bold);
      sprite.position.copy(at);
      r.content.add(sprite);
    };
    for (let x = 0; x <= xTop + 1e-9; x += stepX) label(fmt(x), v3(x, 0, zBot).add(new THREE.Vector3(0, -0.05, -0.03)));
    for (let y = 0; y <= yTop + 1e-9; y += stepY) label(fmt(y), v3(0, y, zBot).add(new THREE.Vector3(-0.07, 0, -0.03)));
    for (let z = zBot; z <= zTop + 1e-9; z += stepZ) label(fmt(z), v3(0, 0, z).add(new THREE.Vector3(-0.09, -0.04, 0)));
    label('Mx (kN·m)', v3(xTop / 2, 0, zBot).add(new THREE.Vector3(0, -0.14, -0.05)), fg, 30, true);
    label('My (kN·m)', v3(0, yTop / 2, zBot).add(new THREE.Vector3(-0.2, 0, -0.05)), fg, 30, true);
    label('N (kN)', v3(0, 0, zTop).add(new THREE.Vector3(-0.1, -0.06, 0.06)), fg, 30, true);

    // ---- capacity surface ----
    const nL = surface.X.length;
    const nA = surface.X[0].length;
    const positions: number[] = [];
    const colors: number[] = [];
    for (let k = 0; k < nL; k++) {
      for (let j = 0; j < nA; j++) {
        positions.push(...P(surface.X[k][j], surface.Y[k][j], surface.Z[k][j]));
        const c = ramp((surface.Z[k][j] - zLo) / Math.max(zHi - zLo, 1e-9));
        colors.push(c.r, c.g, c.b);
      }
    }
    const index: number[] = [];
    const wire: number[] = [];
    for (let k = 0; k < nL - 1; k++) {
      for (let j = 0; j < nA - 1; j++) {
        const a = k * nA + j;
        const b = a + 1;
        const c2 = a + nA;
        const d = c2 + 1;
        index.push(a, b, d, a, d, c2);
      }
    }
    for (let k = 0; k < nL; k += 3) {
      for (let j = 0; j < nA - 1; j++) {
        const a = k * nA + j;
        wire.push(positions[a * 3], positions[a * 3 + 1], positions[a * 3 + 2],
          positions[(a + 1) * 3], positions[(a + 1) * 3 + 1], positions[(a + 1) * 3 + 2]);
      }
    }
    for (let j = 0; j < nA; j += 4) {
      for (let k = 0; k < nL - 1; k++) {
        const a = k * nA + j;
        const b = a + nA;
        wire.push(positions[a * 3], positions[a * 3 + 1], positions[a * 3 + 2],
          positions[b * 3], positions[b * 3 + 1], positions[b * 3 + 2]);
      }
    }
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
    geometry.setAttribute('color', new THREE.Float32BufferAttribute(colors, 3));
    geometry.setIndex(index);
    geometry.computeVertexNormals();
    r.content.add(new THREE.Mesh(geometry, new THREE.MeshLambertMaterial({
      vertexColors: true, transparent: true, opacity: 0.74, side: THREE.DoubleSide,
    })));
    const wireGeometry = new THREE.BufferGeometry();
    wireGeometry.setAttribute('position', new THREE.Float32BufferAttribute(wire, 3));
    r.content.add(new THREE.LineSegments(
      wireGeometry, new THREE.LineBasicMaterial({ color: 0x1f2937, transparent: true, opacity: 0.25 }),
    ));

    // ---- uniaxial curves ----
    const size = new THREE.Vector2(el.clientWidth || 1, el.clientHeight || 1);
    const addCurve = (pts: NMPoint[], axis: 'x' | 'y', color: string) => {
      const inside = pts.filter((p) => p.N >= zBot - 1e-9 && p.N <= zTop + 1e-9);
      if (inside.length < 2) return;
      const flatPts: number[] = [];
      inside.forEach((p) => flatPts.push(...(axis === 'x' ? P(p.M, 0, p.N) : P(0, p.M, p.N))));
      const lg = new LineGeometry();
      lg.setPositions(flatPts);
      const lm = new LineMaterial({ color: new THREE.Color(color).getHex(), linewidth: 3, resolution: size });
      r.lineMaterials.push(lm);
      r.content.add(new Line2(lg, lm));
    };
    addCurve(curveX, 'x', COLORS.curveX);
    addCurve(curveY, 'y', COLORS.curveY);

    // ---- control points ----
    const ball = (x: number, y: number, z: number, radius: number, color: string) => {
      const mesh = new THREE.Mesh(
        new THREE.SphereGeometry(radius, 16, 12),
        new THREE.MeshBasicMaterial({ color: new THREE.Color(color) }),
      );
      mesh.position.set(...P(x, y, z));
      r.content.add(mesh);
      return mesh;
    };
    controlPoints.forEach((p) => {
      if (p.N < zBot - 1e-9 || p.N > zTop + 1e-9) return;
      ball(p.Mx, p.My, p.N, 0.011, COLORS.control);
      label(p.short, v3(p.Mx, p.My, p.N).add(new THREE.Vector3(0, 0, 0.04)), fg, 22);
    });

    // ---- design action ----
    const dc = design.ok ? COLORS.ok : COLORS.fail;
    ball(design.Mx, design.My, design.N, 0.02, dc);
    label('N*, M*', v3(design.Mx, design.My, design.N).add(new THREE.Vector3(0, 0, 0.055)), dc, 26, true);
    const drop = new THREE.LineSegments(
      new THREE.BufferGeometry().setFromPoints([v3(design.Mx, design.My, design.N), v3(design.Mx, design.My, zBot)]),
      new THREE.LineDashedMaterial({ color: new THREE.Color(dc), dashSize: 0.015, gapSize: 0.012 }),
    );
    drop.computeLineDistances();
    r.content.add(drop);

    r.render();
  }, [data, theme]);

  const views: [View, string, string][] = [
    ['iso', 'Iso', 'Isometric view'],
    ['nmx', 'N-Mx', 'Look along the y axis: the Mx curve'],
    ['nmy', 'N-My', 'Look along the x axis: the My curve'],
    ['plan', 'Mx-My', 'Plan view: the interaction contour'],
  ];

  return (
    <div>
      <div className="sx-toolbar" style={{ borderTop: 0 }}>
        <span className="sx-panel-actions">
          {views.map(([id, text, title]) => (
            <button key={id} type="button" className="sx-btn" title={title} onClick={() => rig.current?.setView(id)}>
              {text}
            </button>
          ))}
        </span>
      </div>
      {error ? (
        <p className="sx-note sx-error" role="status">{error}</p>
      ) : (
        <div ref={host} className="cc-3d" role="img" aria-label="3D N-M interaction diagram" />
      )}
    </div>
  );
}
