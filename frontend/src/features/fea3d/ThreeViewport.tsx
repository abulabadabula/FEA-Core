import type { PDeltaMemberScene } from '../fea/shared/pdeltaMember';
import type { PDeltaDeformationScene } from '../fea/shared/pdeltaDeformation';
import { addDirectObjects } from './directObjects';
import type { DirectMotionScene } from '../fea/shared/directMotion';
import { useEffect, useRef, useState, type MutableRefObject } from 'react';
import * as THREE from 'three';
import { Line2 } from 'three/addons/lines/Line2.js';
import { LineGeometry } from 'three/addons/lines/LineGeometry.js';
import { LineMaterial } from 'three/addons/lines/LineMaterial.js';
import { LoadValueLabel } from '@/features/fea/shared/LoadValueLabel';
import { layoutLoadLabels, type LoadLabelSource } from '@/features/fea/shared/loadLabelLayout';
import { createLoadSymbols } from './loadSymbols';
import { surfaceLoadVector } from './surfaceSemantics';
import { createNodeSupport } from './supportSymbols';
import { frameStyle } from '@/features/fea/shared/frameStyle';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { surfaceStyle } from '@/features/fea/shared/surfaceStyle';
import { DrawingFeedback } from '@/features/fea/shared/DrawingOverlay';
import { nearbyNode, type DrawingPoint, type DrawingCandidate } from '@/features/fea/shared/drawingFeedback';
import { shellGeometry, type Model, type ObjectKey } from './model';
import type { ResultField } from '@/lib/backend/contracts';
import { ResultCaption, ResultSample } from '@/features/fea/shared/ResultLayer';
import { rowIdentity, type ResultScene } from '@/features/fea/shared/resultGeometry';
import { addResultObjects } from './resultObjects';
import { addModalObjects } from './modalObjects';
import { addSpectrumObjects } from './spectrumObjects';
import { SpectrumPeakLayer } from '../fea/shared/SpectrumPeakLayer';
import type { SpectrumMap } from '@/lib/backend/spectrumMap';
import type { ModalViewer } from '@/features/fea/shared/useModalViewer';
import { modalPhase, modalPosition, type ModalGeometry } from '@/features/fea/shared/modalView';

function disposeTree(root: THREE.Object3D) {
  root.traverse(object => {
    const mesh = object as THREE.Mesh;
    mesh.geometry?.dispose();
    (Array.isArray(mesh.material) ? mesh.material : [mesh.material]).forEach(material => {
      if (material && 'map' in material) (material.map as THREE.Texture | null)?.dispose();
      material?.dispose();
    });
  });
}
export type FocusViewport = (points: readonly { x: number; y: number; z: number }[]) => boolean;

export function ThreeViewport({ postprocessing=false, model, selected, onPick, fitVersion, focusRef, view, showLabels, showAssignments, showGrid=true, onDrawingContextMenu, nodePickingOnly=false, drawingKind, drawingNodes=[], resultScene: staticScene=null, resultProbe: staticProbe=null, onResultProbe, oldResult=false, modalViewer: savedModalViewer, directMotion: historyMotion=null, pdeltaDeformation=null, pdeltaMember=null, spectrumMap: savedSpectrumMap=null, spectrumProbe=null, onSpectrumProbe }: {
  postprocessing?:boolean;
  spectrumMap?: SpectrumMap | null; spectrumProbe?: string | null; onSpectrumProbe?: (id: string) => void;
  modalViewer?: ModalViewer;
  directMotion?: DirectMotionScene | null; pdeltaDeformation?: PDeltaDeformationScene | null; pdeltaMember?: PDeltaMemberScene | null;
  resultScene?:ResultScene|null; resultProbe?:ResultField|null; onResultProbe?:(row:ResultField)=>void; oldResult?:boolean;
  drawingKind?: 'frame'|'area'; drawingNodes?: number[];
  nodePickingOnly?: boolean;
  showGrid?: boolean; onDrawingContextMenu?: () => void;
  model: Model; selected: string[]; onPick: (key: ObjectKey | null, multi: boolean) => void; fitVersion: number;
  focusRef?: MutableRefObject<FocusViewport | null>;
  view: 'ISO' | 'XY' | 'XZ' | 'YZ'; showLabels: boolean; showAssignments: boolean;
}) {
  const directMotion = pdeltaMember ? null : pdeltaDeformation ?? historyMotion;
  const resultScene = pdeltaMember ?? staticScene;
  const resultProbe = pdeltaMember ? null : staticProbe;
  const spectrumMap = pdeltaMember ? null : savedSpectrumMap;
  const modalViewer = pdeltaMember ? undefined : savedModalViewer;
  const drawing=useRef({kind:drawingKind,nodes:drawingNodes,model});drawing.current={kind:drawingKind,nodes:drawingNodes,model};
  const pointer=useRef<DrawingPoint|null>(null);
  const [feedback,setFeedback]=useState<{points:DrawingPoint[];pointer:DrawingPoint|null;candidate?:DrawingCandidate}>({points:[],pointer:null});
  useEffect(()=>{pointer.current=null;},[drawingKind]);
  const host = useRef<HTMLDivElement>(null);
  const loadSources=useRef<{id:string;position:THREE.Vector3;lines:string[]}[]>([]);
  const loadVisible=useRef(showAssignments&&showLabels);loadVisible.current=showAssignments&&showLabels;
  const [loadLabels,setLoadLabels]=useState<ReturnType<typeof layoutLoadLabels>>([]);
  const pickNodesOnly=useRef(nodePickingOnly);pickNodesOnly.current=nodePickingOnly;
  const drawingContextMenu = useRef(onDrawingContextMenu); drawingContextMenu.current=onDrawingContextMenu;
  const gridRef = useRef<THREE.GridHelper>();
  const group = useRef<THREE.Group>();
  const frameMaterials=useRef(new Set<LineMaterial>());
  const cameraControls=useRef<{camera:THREE.PerspectiveCamera;controls:OrbitControls}>();
  const modelCamera=useRef<{position:THREE.Vector3;target:THREE.Vector3;up:THREE.Vector3}>();
  const fit = useRef<() => void>(() => {});
  const pick = useRef(onPick); pick.current = onPick;
  const direction = useRef(view); direction.current = view;
  const [error,setError] = useState('');
  const spectrumRef = useRef(spectrumMap); spectrumRef.current = spectrumMap;
  const [spectrumPoints, setSpectrumPoints] = useState<{index:number;x:number;y:number}[]>([]);
  const directRef = useRef(directMotion); directRef.current = directMotion;
  const directGPU = useRef<{geometry: DirectMotionScene['geometry']; update: ReturnType<typeof addDirectObjects>} | null>(null);
  const modalRef = useRef(modalViewer); modalRef.current = modalViewer;
  const modalGPU = useRef<{geometry: ModalGeometry; update: ReturnType<typeof addModalObjects>} | null>(null);
  const modalOverlay = useRef<SVGSVGElement>(null), modalMarker = useRef<SVGCircleElement>(null);
  const resultRef=useRef(resultScene);resultRef.current=resultScene;
  const [resultPoints,setResultPoints]=useState<{id:string;index:number;x:number;y:number}[]>([]);
  useEffect(() => {
    const container = host.current!;
    let renderer: THREE.WebGLRenderer;
    try { renderer = new THREE.WebGLRenderer({ antialias: true }); }
    catch { setError('Unable to create the WebGL view. Enable browser hardware acceleration and try again.'); return; }
    renderer.setPixelRatio(Math.min(window.devicePixelRatio,2));
    renderer.domElement.setAttribute('aria-label','3D Structural Model View');
    renderer.domElement.tabIndex=0;
    container.appendChild(renderer.domElement);
    const scene = new THREE.Scene(); scene.background = new THREE.Color('#eef2f7');
    const camera = new THREE.PerspectiveCamera(45,1,0.001,1e7); camera.up.set(0,0,1);
    const controls = new OrbitControls(camera, renderer.domElement); controls.enableDamping = true;cameraControls.current={camera,controls};
    const objects = new THREE.Group(); group.current = objects; scene.add(objects);
    const grid = new THREE.GridHelper(100,100,'#94a3b8','#d4dce6'); grid.rotation.x = Math.PI/2;
    gridRef.current=grid;grid.visible=showGrid;
    scene.add(grid,new THREE.AxesHelper(5));
    const fitBounds = (target?: THREE.Box3) => {
      const direct = directRef.current;
      if (direct && directGPU.current?.geometry === direct.geometry) directGPU.current.update(direct.frame, direct.scale);
      const modal = modalRef.current, geometry = modal?.geometry;
      const result = resultRef.current;
      const bounds = target ?? (result && !direct && !spectrumRef.current && !geometry ? new THREE.Box3().setFromPoints(result.bounds.map(p=>new THREE.Vector3(...p))) : direct ? new THREE.Box3().setFromObject(objects) : spectrumRef.current ? new THREE.Box3().setFromPoints(spectrumRef.current.nodes.map(n => new THREE.Vector3(...n.position))) : geometry && modal ? new THREE.Box3().setFromPoints(geometry.nodes.flatMap(n => {
        const amplitude = geometry.span * modal.motion.current.amplitude / 100;
        return [-1, 1].map(sign => new THREE.Vector3(...n.origin.map((v, i) => v + sign * amplitude * Math.abs(n.translation[i])) as [number,number,number]));
      })) : new THREE.Box3().setFromObject(objects));
      const center = bounds.isEmpty() ? new THREE.Vector3() : bounds.getCenter(new THREE.Vector3());
      const extent = bounds.isEmpty() ? 0 : bounds.getSize(new THREE.Vector3()).length();
      const resultFitting = !target && !!result && !direct && !spectrumRef.current && !geometry;
      const size = bounds.isEmpty() ? 12 : resultFitting ? extent || 1 : Math.max(extent, target ? 0.05 : 4);
      const vector = direction.current === 'XY' ? new THREE.Vector3(0,0,1) : direction.current === 'XZ' ? new THREE.Vector3(0,-1,0) : direction.current === 'YZ' ? new THREE.Vector3(1,0,0) : new THREE.Vector3(1,-1,1).normalize();
      camera.up.set(0,direction.current === 'XY' ? 1 : 0,direction.current === 'XY' ? 0 : 1);
      camera.position.copy(center).addScaledVector(vector,size*1.8/Math.min(1,camera.aspect));
      camera.near = resultFitting ? Math.max(Number.MIN_VALUE,size/10000) : Math.max(0.001,size/10000); camera.far = resultFitting ? size*100 : Math.max(10000,size*100); camera.updateProjectionMatrix();
      controls.target.copy(center); controls.update();
    };
    fit.current = () => fitBounds();
    if (focusRef) focusRef.current = points => {
      if (!points.length || points.some(({ x, y, z }) => ![x, y, z].every(Number.isFinite))) return false;
      const { width, height } = container.getBoundingClientRect();
      if (width <= 0 || height <= 0) return false;
      camera.aspect = width / height;
      const damping = controls.enableDamping;
      controls.enableDamping = false;
      controls.update();
      fitBounds(new THREE.Box3().setFromPoints(points.map(({ x, y, z }) => new THREE.Vector3(x, y, z))));
      controls.enableDamping = damping;
      return true;
    };
    const resize = new ResizeObserver(() => {
      const {width,height} = container.getBoundingClientRect();
      renderer.setSize(Math.max(width,1),Math.max(height,1)); camera.aspect = Math.max(width,1)/Math.max(height,1); camera.updateProjectionMatrix();
      frameMaterials.current.forEach(material=>material.resolution.set(Math.max(width,1),Math.max(height,1)));
    }); resize.observe(container);
    const raycaster = new THREE.Raycaster(); raycaster.params.Line.threshold = 0.12;
    // Project the existing nodes to CSS pixels; picking and the visible halo share this list.
    const projectedNodes=()=>{
      const rect=renderer.domElement.getBoundingClientRect();
      return drawing.current.model.nodes.flatMap(n=>{
        const p=new THREE.Vector3(n.x,n.y,n.z).project(camera);
        if(p.z < -1 || p.z > 1 || Math.abs(p.x)>1 || Math.abs(p.y)>1)return [];
        return [{id:n.id,x:(p.x+1)*rect.width/2,y:(1-p.y)*rect.height/2}];
      });
    };
    const pointerAt=(e:PointerEvent)=>{const rect=renderer.domElement.getBoundingClientRect();return {x:e.clientX-rect.left,y:e.clientY-rect.top};};
    const move=(e:PointerEvent)=>{pointer.current=pointerAt(e);};
    const leave=()=>{pointer.current=null;};
    let start = { x: 0,y: 0 };
    const down = (e: PointerEvent) => { renderer.domElement.focus({preventScroll:true}); start = {x:e.clientX,y:e.clientY}; };
    const up = (e: PointerEvent) => {
      if(directRef.current || spectrumRef.current || resultRef.current || modalRef.current?.geometry)return;
      if (e.button !== 0 || Math.hypot(e.clientX-start.x,e.clientY-start.y) > 4) return;
      if(pickNodesOnly.current){const node=nearbyNode(projectedNodes(),pointerAt(e));pick.current(node?`node:${node.id}`:null,e.ctrlKey||e.metaKey||e.shiftKey);return;}
      const rect = renderer.domElement.getBoundingClientRect();
      raycaster.setFromCamera(new THREE.Vector2((e.clientX-rect.left)/rect.width*2-1,-(e.clientY-rect.top)/rect.height*2+1),camera);
      const hit = raycaster.intersectObjects(objects.children,true).find(hit => hit.object.userData.key&&(!pickNodesOnly.current||String(hit.object.userData.key).startsWith('node:')));
      pick.current(hit?.object.userData.key ?? null,e.ctrlKey||e.metaKey||e.shiftKey);
    };
    const context = (e: MouseEvent) => {e.preventDefault();if(!directRef.current&&!spectrumRef.current&&!resultRef.current&&!modalRef.current?.geometry&&Math.hypot(e.clientX-start.x,e.clientY-start.y)<4)drawingContextMenu.current?.();};
    renderer.domElement.addEventListener('contextmenu',context);
    renderer.domElement.addEventListener('pointerdown',down); renderer.domElement.addEventListener('pointerup',up);
    renderer.domElement.addEventListener('pointermove',move);
    renderer.domElement.addEventListener('pointerleave',leave);
    renderer.domElement.addEventListener('pointercancel',leave);
    let feedbackSignature='',loadSignature='',cameraSignature='';
    let lastResult:ResultScene|null=null;
    let lastSpectrum: SpectrumMap | null = null;
    renderer.setAnimationLoop(() => {
      controls.update();
      const direct = directRef.current;
      if (direct && directGPU.current?.geometry === direct.geometry) directGPU.current.update(direct.frame, direct.scale);
      const modal = modalRef.current, geometry = modal?.geometry;
      if (geometry && modal && modalGPU.current?.geometry === geometry) {
        const phase = modalPhase(modal.motion.current, performance.now());
        modalGPU.current.update(modal.motion.current.amplitude, phase);
        modalOverlay.current?.setAttribute('data-phase', String(phase));
        const node = geometry.nodes.find(n => n.id === modal.probe?.[0]?.node_id) ?? geometry.nodes.find(n => n.translation.some(v => v !== 0)) ?? geometry.nodes[0];
        if (node && modalMarker.current) {
          const position = modalPosition(node, geometry.span, modal.motion.current.amplitude, phase);
          const p = new THREE.Vector3(...position).project(camera), rect = renderer.domElement.getBoundingClientRect();
          const marker = modalMarker.current;
          marker.setAttribute('cx', String((p.x + 1) * rect.width / 2)); marker.setAttribute('cy', String((1 - p.y) * rect.height / 2));
          marker.setAttribute('visibility', p.z >= -1 && p.z <= 1 ? 'visible' : 'hidden');
          marker.setAttribute('data-node-id', node.id); marker.setAttribute('data-analysis-id', node.analysisId ?? ''); marker.setAttribute('data-source-id', node.sourceId ?? ''); marker.setAttribute('data-origin', node.origin.join(','));
          marker.setAttribute('data-position', position.join(',')); marker.setAttribute('data-translation', node.translation.join(','));
        }
      }
      renderer.render(scene,camera);
      const rect=renderer.domElement.getBoundingClientRect();
      const activeResult=resultRef.current;
      const nextCamera=[...camera.matrixWorld.elements,...camera.projectionMatrix.elements,rect.width,rect.height].join(',');
      if(activeResult!==lastResult||lastSpectrum!==spectrumRef.current||nextCamera!==cameraSignature){
        lastSpectrum = spectrumRef.current;
        setSpectrumPoints(lastSpectrum ? lastSpectrum.nodes.flatMap((node,index) => {
          const p = new THREE.Vector3(...node.position).project(camera);
          return p.z>=-1&&p.z<=1&&Math.abs(p.x)<=1&&Math.abs(p.y)<=1 ? [{index,x:(p.x+1)*rect.width/2,y:(1-p.y)*rect.height/2}] : [];
        }) : []);
        lastResult=activeResult;cameraSignature=nextCamera;
        setResultPoints(activeResult?activeResult.markers.flatMap((marker,index)=>{
          const p=new THREE.Vector3(...marker.position).project(camera);
          return p.z>=-1&&p.z<=1&&Math.abs(p.x)<=1&&Math.abs(p.y)<=1?[{id:marker.id,index,x:(p.x+1)*rect.width/2,y:(1-p.y)*rect.height/2}]:[];
        }):[]);
      }
      const sources:LoadLabelSource[]=loadVisible.current?loadSources.current.flatMap(label=>{const p=label.position.clone().project(camera);return p.z>=-1&&p.z<=1&&Math.abs(p.x)<=1&&Math.abs(p.y)<=1?[{id:label.id,lines:label.lines,x:(p.x+1)*rect.width/2,y:(1-p.y)*rect.height/2}]:[];}):[];
      const labels=layoutLoadLabels(sources,rect.width,rect.height),labelSignature=JSON.stringify(labels);
      if(labelSignature!==loadSignature){loadSignature=labelSignature;setLoadLabels(labels);}
      if(!drawing.current.kind || geometry || spectrumRef.current)return;
      const nodes=projectedNodes();
      const points=drawing.current.nodes.flatMap(id=>{
        const n=drawing.current.model.nodes.find(n=>n.id===id);if(!n)return [];
        const p=new THREE.Vector3(n.x,n.y,n.z).project(camera);
        const rect=renderer.domElement.getBoundingClientRect();
        return p.z>=-1&&p.z<=1?[{x:(p.x+1)*rect.width/2,y:(1-p.y)*rect.height/2}]:[];
      });
      const next={points,pointer:pointer.current,candidate:pointer.current?nearbyNode(nodes,pointer.current):undefined};
      const signature=JSON.stringify(next);
      if(signature!==feedbackSignature){feedbackSignature=signature;setFeedback(next);}
    });
    return () => { if (focusRef) focusRef.current = null; renderer.setAnimationLoop(null); resize.disconnect(); controls.dispose(); renderer.domElement.removeEventListener('pointermove',move); renderer.domElement.removeEventListener('pointerleave',leave); renderer.domElement.removeEventListener('pointercancel',leave); renderer.domElement.removeEventListener('contextmenu',context); renderer.domElement.removeEventListener('pointerdown',down); renderer.domElement.removeEventListener('pointerup',up); disposeTree(scene); group.current = undefined; renderer.dispose(); renderer.domElement.remove(); };
  }, []);

  useEffect(()=>{if(gridRef.current)gridRef.current.visible=showGrid;},[showGrid]);

  useEffect(() => {
    const target = group.current; if (!target) return;
    frameMaterials.current.clear();loadSources.current=[];disposeTree(target); target.clear(); modalGPU.current = null; directGPU.current = null;
    if (directMotion) {
      const update = addDirectObjects(target, directMotion.geometry); update(directMotion.frame, directMotion.scale);
      directGPU.current = { geometry: directMotion.geometry, update }; return;
    }
    if (spectrumMap) { addSpectrumObjects(target, spectrumMap); return; }
    const modal = modalViewer?.geometry;
    if (modal) { const update = addModalObjects(target, modal); update(modalViewer.motion.current.amplitude, modalPhase(modalViewer.motion.current, performance.now())); modalGPU.current = {geometry: modal, update}; return; }
    if(resultScene){addResultObjects(target,resultScene,resultProbe);return;}
    if(postprocessing)return;
    const nodeVector = (id: number) => { const n = model.nodes.find(n => n.id === id)!; return new THREE.Vector3(n.x,n.y,n.z); };
    const addLabel = (text: string, position: THREE.Vector3, color='#0f172a') => {
      if (!showLabels) return;
      const canvas = document.createElement('canvas');
      const context = canvas.getContext('2d')!;context.font='26px Arial';
      canvas.width=Math.max(64,Math.ceil(context.measureText(text).width)+12);canvas.height=40;
      context.font='26px Arial';context.fillStyle=color;context.fillText(text,4,28);
      const sprite = new THREE.Sprite(new THREE.SpriteMaterial({map:new THREE.CanvasTexture(canvas),depthTest:false}));
      sprite.position.copy(position).add(new THREE.Vector3(0,0,0.25)); sprite.scale.set(canvas.width/128*1.2,0.375,1); target.add(sprite);
    };
    model.nodes.forEach(n => {
      const key: ObjectKey = `node:${n.id}`;
      const dot = new THREE.Mesh(new THREE.SphereGeometry(0.12,12,8),new THREE.MeshBasicMaterial({color:selected.includes(key)?'#f97316':'#2563eb'}));
      dot.position.copy(nodeVector(n.id)); dot.userData.key = key; target.add(dot); addLabel(`N${n.id}`,dot.position);
      if (showAssignments && n.restraints.length) {
        const support=createNodeSupport(n.restraints);
        support.position.copy(dot.position);target.add(support);
      }
    });
    model.frames.forEach(f => {
      const key: ObjectKey = `frame:${f.id}`;
      const points = f.nodes.map(nodeVector);
      const style=frameStyle(selected.includes(key));
      const rect=host.current!.getBoundingClientRect();
      const material=new LineMaterial({color:style.color,resolution:new THREE.Vector2(rect.width,rect.height)});material.linewidth=style.width;
      frameMaterials.current.add(material);
      const line=new Line2(new LineGeometry().setPositions(points.flatMap(p=>p.toArray())),material);
      line.userData.key = key; target.add(line); addLabel(`F${f.id}`,points[0].clone().add(points[1]).multiplyScalar(0.5));
    });
    model.shells.forEach(s => {
      try {
        const {points,triangles} = shellGeometry(s.nodes.map(id => model.nodes.find(n => n.id === id)!),s.openings);
        const key: ObjectKey = `shell:${s.id}`;
        const style=surfaceStyle(selected.includes(key));
        const geometry = new THREE.BufferGeometry().setFromPoints(points); geometry.setIndex(triangles.flat()); geometry.computeVertexNormals();
        const surface = new THREE.Mesh(geometry,new THREE.MeshBasicMaterial({color:style.fill,side:THREE.DoubleSide,transparent:true,opacity:style.opacity,depthWrite:false}));
        surface.userData.key = key; target.add(surface);
        const edge = new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(points),new THREE.LineBasicMaterial({color:style.edge})); edge.userData.key = key; target.add(edge);
        addLabel(`S${s.id}`,points.reduce((sum,p)=>sum.add(p),new THREE.Vector3()).divideScalar(points.length));
      } catch { /* Invalid boundaries are reported by Check Model. */ }
    });
    if (showAssignments) {
      model.constraints.forEach(c => {
        if (c.nodes.length < 2) return;
        const center = c.nodes.map(nodeVector).reduce((sum,p)=>sum.add(p),new THREE.Vector3()).divideScalar(c.nodes.length);
        c.nodes.forEach(id => { const line = new THREE.Line(new THREE.BufferGeometry().setFromPoints([center,nodeVector(id)]),new THREE.LineDashedMaterial({color:'#9333ea',dashSize:0.2,gapSize:0.1})); line.computeLineDistances(); target.add(line); });
      });
      model.loads.forEach(load => {
        const [kind,id] = load.target.split(':');
        const nodeIds = kind === 'node' ? [Number(id)] : kind === 'frame' ? model.frames.find(f=>f.id===Number(id))!.nodes : model.shells.find(s=>s.id===Number(id))!.nodes;
        const center = nodeIds.map(nodeVector).reduce((sum,p)=>sum.add(p),new THREE.Vector3()).divideScalar(nodeIds.length);
        try {
          const values=kind==='shell'?surfaceLoadVector(load,nodeIds.map(id=>model.nodes.find(n=>n.id===id)!)):load.values;
          const glyphs=createLoadSymbols(values,kind as 'node'|'frame'|'shell',center,load.id);
          const meaning=load.kind==='normal_pressure'?`p = ${load.values[0]} kN/m² · −normal`:load.coordinateSystem==='local'?'local traction → global components':'';
          target.add(glyphs.object);if(glyphs.labels.length)loadSources.current.push({id:`A${load.id}`,position:center.clone(),lines:[...glyphs.labels.map(label=>label.text),...(meaning?[meaning]:[])]});
        } catch { /* Invalid ordered axes remain a model-check issue, not a fabricated arrow. */ }
      });
    }
  }, [postprocessing,model,selected,showLabels,showAssignments,resultScene,resultProbe,modalViewer?.geometry,spectrumMap,directMotion?.geometry]);
  useEffect(()=>{
    const value=cameraControls.current;
    if(!value)return;
    if(postprocessing)modelCamera.current={position:value.camera.position.clone(),target:value.controls.target.clone(),up:value.camera.up.clone()};
    else if(modelCamera.current){value.camera.position.copy(modelCamera.current.position);value.camera.up.copy(modelCamera.current.up);value.controls.target.copy(modelCamera.current.target);value.controls.update();}
  },[postprocessing]);
  const resultKey=resultScene?JSON.stringify([resultScene.settings.mode,resultScene.settings.caseId,resultScene.settings.field,resultScene.settings.component,resultScene.settings.entity,resultScene.settings.side,resultScene.resultId,resultScene.settings.scale,resultScene.settings.scaleMode,resultScene.settings.ordinate,resultScene.displayFactor,pdeltaMember?.analysisId]):'';
  useEffect(()=>{if(resultKey)fit.current();},[resultKey]);
  useEffect(() => { if (spectrumMap) fit.current(); }, [spectrumMap]);
  useEffect(() => { if (directMotion?.geometry) fit.current(); }, [directMotion?.geometry]);
  const modalKey = modalViewer?.geometry ? JSON.stringify([modalViewer.geometry.resultId, modalViewer.geometry.modeId, modalViewer.settings.amplitude]) : '';
  useEffect(() => { if (modalKey) fit.current(); }, [modalKey]);
  useEffect(() => { fit.current(); }, [fitVersion,view]);
  return <div className="relative min-w-0 flex-1" data-testid="three-viewport"><div ref={host} className="absolute inset-0"/>
    {!pdeltaMember&&pdeltaDeformation&&<div role="status" className="pointer-events-none absolute bottom-3 left-3 max-w-[90%] rounded bg-white/95 p-2 text-xs text-slate-700">P-Delta / EB initial-force deformation<br/>Frozen revision {pdeltaDeformation.revisionId}; case {pdeltaDeformation.caseId}<br/>Display scale {pdeltaDeformation.scale}. Grey: original; blue: displaced node chords.<br/>Member curvature and force diagrams are not interpolated.</div>}
    {!pdeltaDeformation&&directMotion&&<div role="status" className="pointer-events-none absolute bottom-3 left-3 max-w-[90%] rounded bg-white/95 p-2 text-xs text-slate-700">Direct nonlinear history / sampled relative displacement<br/>Frozen revision {directMotion.revisionId}<br/>Internal step {directMotion.frame.step}; time {directMotion.frame.time.toPrecision(12)} s; display scale {directMotion.scale}<br/>Grey: original; blue: nodal chords. Between-node curvature and hinge rotations are not interpolated.</div>}

    {!directMotion&&spectrumMap && <SpectrumPeakLayer scene={spectrumMap} points={spectrumPoints} probe={spectrumProbe} onProbe={onSpectrumProbe} oldResult={oldResult}/>}
    {!directMotion&&!spectrumMap&&resultScene&&<><svg className="pointer-events-none absolute inset-0 h-full w-full" aria-label="Frozen result geometry" data-result-id={resultScene.resultId} data-revision-id={resultScene.revisionId} data-result-mode={resultScene.settings.mode} data-result-field={resultScene.settings.field} data-scale-mode={resultScene.deformationScale?.mode??'manual'} data-display-factor={resultScene.displayFactor}>{resultPoints.map(p=>{
      const marker=resultScene.markers[p.index];return marker&&marker.id===p.id?<ResultSample key={p.id} marker={marker} position={p} selected={!!resultProbe&&rowIdentity(resultProbe)===p.id} onProbe={row=>onResultProbe?.(row)}/>:null;
    })}</svg>{pdeltaMember ? <div role="status" className="pointer-events-none absolute bottom-3 left-3 max-w-[90%] rounded bg-white/95 p-2 text-xs text-slate-700">P-Delta / signed local generalized end actions<br/>{pdeltaMember.sourceId} · {pdeltaMember.analysisId}<br/>Frozen revision {pdeltaMember.revisionId}; case {pdeltaMember.settings.caseId}<br/>{pdeltaMember.settings.component} ({pdeltaMember.unit}); positive ordinate local {pdeltaMember.settings.ordinate}<br/>Red positive; blue negative. End values only; no interpolation.</div> : <ResultCaption scene={resultScene} oldResult={oldResult}/>}</>}
    {!directMotion&&!spectrumMap&&modalViewer?.geometry && <>
      <svg ref={modalOverlay} className="pointer-events-none absolute inset-0 h-full w-full" aria-label="Frozen modal geometry" data-result-id={modalViewer.geometry.resultId} data-revision-id={modalViewer.geometry.revisionId} data-mode-id={modalViewer.geometry.modeId} data-normalized="true" data-geometry-hash={modalViewer.geometry.mappingHash ?? undefined} data-mapping={modalViewer.geometry.mappingSource}>
        <circle ref={modalMarker} r={5} fill="#7c3aed" stroke="white" strokeWidth={1}/>
      </svg>
      <div aria-label="Normalized modal view legend" className="pointer-events-none absolute bottom-3 left-3 max-w-[90%] rounded border bg-white/95 p-2 text-[10px] text-slate-800">
        <p>Normalized modal nodal wireframe{oldResult ? ' / older revision' : ''} / {modalViewer.geometry.modeId} / {modalViewer.geometry.frequency.toPrecision(10)} Hz</p>
        <p className="break-all">Result {modalViewer.geometry.resultId} / revision {modalViewer.geometry.revisionId}</p>
        <p>Display amplitude {modalViewer.settings.amplitude}% of frozen span / {modalViewer.settings.playing ? 'Playing' : 'Paused'} / display rate {modalViewer.settings.rate} cycles/s</p>
        <p>Normalized translation 1, rotation 1/m. No physical displacement or response time. Gray frozen geometry / purple nodal FE edges and rigid links.</p>
      </div>
    </>}
    {!directMotion&&loadLabels.length>0&&<svg className="pointer-events-none absolute inset-0 h-full w-full" aria-label="Load component values">{loadLabels.map(label=><LoadValueLabel key={label.id} source={label} position={label.box}/>)}</svg>}
    {drawingKind&&!spectrumMap&&!modalViewer?.geometry&&<svg className="pointer-events-none absolute inset-0 h-full w-full overflow-hidden" aria-label="Drawing feedback"><DrawingFeedback {...feedback} area={drawingKind==='area'}/></svg>}
    {!directMotion&&!spectrumMap&&!resultScene&&!modalViewer?.geometry&&<div className="pointer-events-none absolute bottom-3 left-3 max-w-[90%] rounded bg-white/90 p-2 text-[10px] text-slate-700">Click to select · Ctrl-click for multiple<br/>Drag to orbit · Right-drag to pan · Scroll to zoom<br/>Z up · Green supports · Purple constraints · Red loads</div>}
    {error && <p role="alert" className="absolute inset-0 grid place-items-center bg-background p-4">{error}</p>}
  </div>;
}
