import { ModalDefinitionDialog, type ModalDefinitionKind } from '@/features/fea/shared/ModalDefinitionDialog';
import { ModalLayer2D } from '@/features/fea/shared/ModalLayer2D';
import { pDeltaCaseIds } from '@/lib/backend/pdeltaProject';
import { InspectionNavigation, useInspectionNavigation } from '@/features/fea/shared/InspectionNavigation';
import { WorkspaceViews, viewCommands, useNarrowWorkspace } from '@/features/fea/shared/WorkspaceViews';
import { fitResultBounds2D } from '@/features/fea/shared/resultFit';
import { ModelCheckSummary } from '@/features/fea/shared/ModelCheckSummary';
import { sourceAreaPath } from '@/features/fea/shared/meshDefinition';
import { MeshPanel } from '@/features/fea/shared/MeshPanel';
import { ResultCaption, ResultLayer } from '@/features/fea/shared/ResultLayer';
import { GeometryEditPanel } from '@/features/fea/shared/GeometryEditPanel';
import { editGeometry, geometricSelection, type GeometryEdit } from '@/features/fea/shared/geometryEditing';
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { useFEAAnalysis } from '@/features/fea/shared/useFEAAnalysis';
import { AnalysisPanel } from '@/features/fea/shared/AnalysisPanel';
import { ServerModelDialog } from '@/features/fea/shared/ServerModelDialog';
import { ModelEditScope } from '@/features/fea/shared/ModelEditScope';
import { backupLocalWorkspace } from '@/lib/backend/serverModels';
import { issueEntity } from '@/lib/backend/staticPlan';
import { useAppDispatch, useAppSelector } from '@/app/store/hooks';
import { defaultPropertyLibrary, replacePropertyLibrary, type PropertiesState } from '@/app/store/slices/propertiesSlice';
import { setModelingMode, setFeaCoordinateUnit, toggleRightPanel, toggleLeftPanel, toggleGrid, toggleFeaGridSnap } from '@/app/store/slices/uiSlice';
import { ResizablePanel } from '@/components/layout/ResizablePanel';
import { InspectorPanel } from '@/components/editor/InspectorPanel';
import { EditorStatusBar } from '@/components/editor/EditorStatusBar';
import { StructureTree, type StructureBranch } from '@/components/structure/StructureTree';
import { Button } from '@/components/ui/button';
import { frameStyle } from '@/features/fea/shared/frameStyle';
import { surfaceStyle } from '@/features/fea/shared/surfaceStyle';
import { DrawingFeedback } from '@/features/fea/shared/DrawingOverlay';
import { nearbyNode, type DrawingPoint } from '@/features/fea/shared/drawingFeedback';
import { pickExistingNode } from '@/features/fea/shared/drawingEvents';
import { useDrawingCommandMemory } from '@/features/fea/shared/useDrawingCommandMemory';
import { useDrawingKeys } from '@/features/fea/shared/useDrawingKeys';
import { FEAChrome } from '@/features/fea/shared/FEAChrome';
import { structuralAgentAction, type FEACommands } from '@/features/fea/shared/menuConfig';
import { useWorkspaceAgent } from '@/features/structural-agent/useWorkspaceAgent';
import { LoadCombinationsDialog } from '@/features/fea/shared/LoadCombinationsDialog';
import { AnalysisDefinitionDialog, type AnalysisCategory } from '@/features/fea3d/AnalysisDefinitionDialog';
import { emptyModel as emptySpatialModel } from '@/features/fea3d/model';
import { defaultDefinitions2D } from './definitions';
import { LoadSymbols } from './LoadSymbols';
import { NodeSupport } from './NodeSupport';
import { snapToGrid, canvasToModel, modelToCanvas, GRID_STEP, CANVAS_SCALE, CANVAS_ORIGIN } from './grid';
import { TwoObjectInspector } from './TwoObjectInspector';
import { TwoDefinitionDialog } from './TwoDefinitionDialog';
import { TwoAssignmentPanel, type Assignment2D } from './TwoAssignmentPanel';
import { addArea, addFrame, checkModel2D, deleteSelection, emptyModel2D, ensureNode, parseModel2D, parseProject2D, serializeModel2D, type Model2D, type Selection2D } from './model';

type Tool = 'select' | 'node' | 'frame' | 'area';
const tools: { id: Tool; label: string; hint: string }[] = [
  { id:'select',label:'Select',hint:'Click a node or element to inspect it.' },
  { id:'node',label:'Node',hint:'Click the XY plane to create a node. View → Snap to Grid uses 0.5 m intersections.' },
  { id:'frame',label:'Frame',hint:'Pick existing nodes. Each end node starts the next frame. Right-click exits Draw.' },
  { id:'area',label:'Area element',hint:'Pick 3 or 4 existing boundary nodes. Enter closes the area and exits Draw; right-click cancels.' },
];
type ProjectSnapshot2D = { model: Model2D; library: PropertiesState };
function readInitial(key: string): ProjectSnapshot2D & { error: string } {
  try {
    const value = localStorage.getItem(key);
    const loaded = value ? parseProject2D(value) : { model: emptyModel2D() };
    return { model: loaded.model, library: loaded.library ?? defaultPropertyLibrary, error: '' };
  } catch (e) {
    return { model: emptyModel2D(), library: defaultPropertyLibrary, error: `Saved 2D project could not be loaded: ${String(e)}. Import a valid project to replace it.` };
  }
}
export function TwoWorkspace() {
  return <InspectionNavigation><TwoProject key={window.location.pathname} storageKey={`test-pdf:fea2d:${window.location.pathname}`} /></InspectionNavigation>;
}
function TwoProject({storageKey}:{storageKey:string}) {
  const {navigate}=useInspectionNavigation();
  const dispatch=useAppDispatch();
  const library=useAppSelector(s=>s.properties);
  const leftPanelOpen=useAppSelector(s=>s.ui.leftPanelOpen);
  const showGrid=useAppSelector(s=>s.ui.showGrid);
  const snapEnabled=useAppSelector(s=>s.ui.feaSnapToGrid);
  const rightPanelOpen=useAppSelector(s=>s.ui.rightPanelOpen);
  const [initial]=useState(()=>readInitial(storageKey));
  const [model,setModel]=useState(initial.model);
  const [libraryReady, setLibraryReady] = useState(false);
  const snapshot = useRef<ProjectSnapshot2D>(initial);
  const savedLibrary = libraryReady ? library : initial.library;
  const analysisSource = useMemo(() => serializeModel2D(model, undefined,
    savedLibrary === defaultPropertyLibrary ? undefined : savedLibrary), [model, savedLibrary]);
  const analysis=useFEAAnalysis(2,analysisSource,'frontend-fea2d-v1');
  const locked = analysis.modelLock.locked;
  const lockedRef = useRef(locked); lockedRef.current = locked;
  const [modalDefinition,setModalDefinition]=useState<ModalDefinitionKind|null>(null);
  const openModalDefinition=(kind:ModalDefinitionKind)=>{analysis.setOpen(false);setModalDefinition(kind);};
  const [serverOpen, setServerOpen] = useState(() => analysis.profile === 'cloud' && window.location.pathname.startsWith('/editor/'));
  const [resultLeft,setResultLeft]=useState<HTMLDivElement|null>(null);
  const [resultRight,setResultRight]=useState<HTMLDivElement|null>(null);
  const [resultBottom,setResultBottom]=useState<HTMLDivElement|null>(null);
  const [displayPattern,setDisplayPattern]=useState('');
  const narrow=useNarrowWorkspace();
  const post=analysis.postprocessing;
  useEffect(()=>{if(post || locked){setEditing(null);setTool('select');setPending([]);setPanelMode('properties');}},[post,locked]);
  const [readError,setReadError]=useState(initial.error);
  const [storageError,setStorageError]=useState('');
  const [history,setHistory]=useState<ProjectSnapshot2D[]>([]),[future,setFuture]=useState<ProjectSnapshot2D[]>([]);
  const [editing,setEditing]=useState<GeometryEdit|null>(null);
  const [tool,setTool]=useState<Tool>('select');
  const [panelMode,setPanelMode]=useState<'properties'|'drawing'|'assignment'>('properties');
  const [assignment,setAssignment]=useState<Assignment2D>('restraints');
  const checkItems = useMemo(() => checkModel2D(model), [model]);
  const [definitionDialog,setDefinitionDialog]=useState<'patterns'|'areaSections'|null>(null);
  const [analysisCategory,setAnalysisCategory]=useState<AnalysisCategory|null>(null);
  const [combinationsOpen,setCombinationsOpen]=useState(false);
  const [showLabels,setShowLabels]=useState(true),[showAssignments,setShowAssignments]=useState(true);
  const [nodeXY,setNodeXY]=useState(['0','0']);
  const definitions=model.definitions??defaultDefinitions2D();
  const [pending,setPending]=useState<number[]>([]);
  const [focusedLoad,setFocusedLoad]=useState<number>();
  const [selections,setSelections]=useState<Selection2D[]>([]);
  const [inspectionReturn,setInspectionReturn]=useState<Selection2D[]>([]);
  const selection=selections.length===1?selections[0]:null;
  const setSelection=(value:Selection2D|null)=>setSelections(value?[value]:[]);
  const [tab,setTab]=useState<'structure'|'properties'>('structure');
  const [message,setMessage]=useState('');
  const [cursor,setCursor]=useState<{x:number;y:number}|null>(null);
  const [drawingPointer,setDrawingPointer]=useState<DrawingPoint|null>(null);
  const [originMode,setOriginMode]=useState(false);
  useEffect(()=>{if(locked){setDefinitionDialog(null);setAnalysisCategory(null);setCombinationsOpen(false);setOriginMode(false);}},[locked]);
  useEffect(()=>setDrawingPointer(null),[tool,originMode]);
  const unit=useAppSelector(s=>s.ui.feaCoordinateUnit);
  const unitFactor=unit==='m'?1:unit==='cm'?100:1000;
  const spaceRef=useRef(false);
  const panRef=useRef<{x:number;y:number;vx:number;vy:number;sx:number;sy:number}|null>(null);
  const draggedRef=useRef(false);
  const pointerStartRef=useRef({x:0,y:0});
  useEffect(()=>{
    const down=(e:KeyboardEvent)=>{if((e.target as HTMLElement).closest('input,textarea,select'))return;if(e.code==='Space'){e.preventDefault();spaceRef.current=true;}if(e.key==='Escape')setOriginMode(false);};
    const up=()=>{spaceRef.current=false;};
    window.addEventListener('keydown',down);window.addEventListener('keyup',up);window.addEventListener('blur',up);
    return()=>{window.removeEventListener('keydown',down);window.removeEventListener('keyup',up);window.removeEventListener('blur',up);};
  },[]);
  const [view,setView]=useState({x:0,y:0,width:1000,height:650});
  const modelView=useRef(view);
  useEffect(()=>{if(!post)modelView.current=view;},[post,view]);
  const svgRef=useRef<SVGSVGElement>(null),fileRef=useRef<HTMLInputElement>(null);
  useLayoutEffect(() => {
    dispatch(replacePropertyLibrary(initial.library));
    setLibraryReady(true);
  }, [dispatch, initial]);
  useEffect(() => {
    if (!libraryReady || snapshot.current.library === library) return;
    const previous = snapshot.current;
    snapshot.current = { model, library };
    setHistory(items => [...items.slice(-49), previous]);
    setFuture([]);
  }, [library, libraryReady, model]);
  useEffect(()=>{
    if(readError || !libraryReady)return;
    try {localStorage.setItem(storageKey,analysisSource);setStorageError('');}
    catch(e){setStorageError(`Unable to save locally: ${String(e)}`);}
  },[analysisSource,libraryReady,storageKey,readError]);
  useEffect(()=>{
    const svg=svgRef.current;if(!svg)return;
    const observer=new ResizeObserver(()=>{if(post&&(analysis.viewer.scene||analysis.modalViewer.geometry)){fit();return;}const rect=svg.getBoundingClientRect();if(rect.width&&rect.height)setView(v=>({...v,height:v.width*rect.height/rect.width}));});
    observer.observe(svg);return()=>observer.disconnect();
  },[post,analysis.viewer.scene,analysis.modalViewer.geometry]);
  function replaceSnapshot(next: ProjectSnapshot2D) {
    snapshot.current = next;
    setModel(next.model);
    if (next.library !== library) dispatch(replacePropertyLibrary(next.library));
  }
  function commit(next:Model2D, nextLibrary = library) {
    if (lockedRef.current) { setMessage('Model locked. Unlock before editing.'); return; }
    // Apply the same validation used by import before committing edits.
    parseModel2D(JSON.stringify(next));
    setHistory(h=>[...h.slice(-49),{ model, library }]);setFuture([]);
    replaceSnapshot({ model: next, library: nextLibrary });
    setMessage('');
  }
  function perform(action:()=>void) {try{action();}catch(e){setMessage(e instanceof Error?e.message:String(e));}}
  function inspect(value:Selection2D) {navigate(()=>{analysis.setOpen(false);setEditing(null);setSelection(value);if(panelMode!=='drawing')setPanelMode('properties');if(!leftPanelOpen)dispatch(toggleLeftPanel());});}
  function switchTool(value:Tool) {if(locked && value!=='select')return;analysis.viewer.hide();analysis.setOpen(false);setEditing(null);setTool(value);setPending([]);setMessage('');setPanelMode(value==='select'?'properties':'drawing');if(value!=='select')setSelection(null);if(!leftPanelOpen)dispatch(toggleLeftPanel());}
  function choosePoint(x:number,y:number,id?:number) {
    if(draggedRef.current)return;
    if(originMode){perform(()=>{const next=structuredClone(model);next.nodes.forEach(n=>{n.x-=x;n.y-=y;});commit(next);setView(v=>({...v,x:v.x-x*50,y:v.y+y*50}));setOriginMode(false);});return;}
    if(tool==='select'){if(id)inspect({type:'node',id});else navigate(()=>setSelection(null));return;}
    perform(()=>{
      if(tool==='node'){
        if(id!==undefined){setTool('select');setPanelMode('properties');inspect({type:'node',id});return;}
        const next=structuredClone(model);
        ensureNode(next,x,y);
        if(next.nodes.length!==model.nodes.length)commit(next);
        setSelection(null);return;
      }
      const step=pickExistingNode(tool,pending,id,model.nodes.map(n=>n.id),4);
      if(step.ignored){setMessage(id===undefined?'Select an existing node. Create nodes with Draw → Node first.':tool==='area'?'Choose another boundary node, or press Enter to close.':'Choose a different end node.');return;}
      if(step.closeArea){finishArea();return;}
      if(step.segment){
        const next=structuredClone(model);addFrame(next,...step.segment);commit(next);
        setPending(step.pending);inspect({type:'frame',id:next.frames[next.frames.length-1].id});
      }else{setPending(step.pending);setMessage('');}
    });
  }
  function stopDrawing(){setTool('select');setPending([]);setMessage('');setPanelMode('properties');}
  function finishArea(){perform(()=>{
    const next=structuredClone(model);addArea(next,pending);commit(next);
    stopDrawing();inspect({type:'area',id:next.areas[next.areas.length-1].id});
  });}
  const currentCommands=useRef<FEACommands>({});
  const repeatDrawing=useDrawingCommandMemory({command:tool==='select'?null:tool,onCancel:stopDrawing,onRepeat:switchTool});
  useDrawingKeys({tool,onFinishArea:finishArea,onCancel:stopDrawing});
  function undo(){if(lockedRef.current || !history.length)return;setEditing(null);setFuture(f=>[{model,library},...f]);replaceSnapshot(history[history.length-1]);setHistory(history.slice(0,-1));setPending([]);setSelection(null);}
  function redo(){if(lockedRef.current || !future.length)return;setEditing(null);setHistory(h=>[...h,{model,library}]);replaceSnapshot(future[0]);setFuture(future.slice(1));setPending([]);setSelection(null);}
  function fit(widthOnly=false, target?: { x: number; y: number }[]){
    const modal=post?analysis.modalViewer.geometry:null;
    const padding=modal?modal.span*analysis.modalViewer.settings.amplitude/100:0;
    const points=target??(modal?modal.nodes.flatMap(n=>[-1,1].map(sign=>modelToCanvas(n.origin[0]+sign*padding,n.origin[1]+sign*padding))):(post?analysis.viewer.scene:null)?.bounds.map(p=>modelToCanvas(p[0],p[1]))??model.nodes.map(n=>modelToCanvas(n.x,n.y)));
    if(!points.length){setView({x:0,y:0,width:1000,height:650});return;}
    const xs=points.map(p=>p.x),ys=points.map(p=>p.y);
    const box=svgRef.current?.getBoundingClientRect();
    const ratio=box&&box.height>0?box.width/box.height:1000/650;
    if(modal||(post?analysis.viewer.scene:null)){const fitted=fitResultBounds2D(points,ratio);if(fitted)setView(fitted);return;}
    const width=Math.max(200,Math.max(...xs)-Math.min(...xs)+160);
    const height=Math.max(160,Math.max(...ys)-Math.min(...ys)+160);
    const fittedWidth=widthOnly?width:Math.max(width,height*ratio);
    setView({x:(Math.min(...xs)+Math.max(...xs)-fittedWidth)/2,y:(Math.min(...ys)+Math.max(...ys)-fittedWidth/ratio)/2,width:fittedWidth,height:fittedWidth/ratio});
  }
  const visibleResult=post?analysis.viewer.scene:null;
  const resultKey=visibleResult?JSON.stringify([analysis.overview?.result_id,visibleResult.settings.mode,visibleResult.settings.caseId,visibleResult.settings.field,visibleResult.settings.component,visibleResult.settings.entity,visibleResult.settings.side,visibleResult.settings.scale,visibleResult.settings.scaleMode,visibleResult.settings.ordinate,visibleResult.displayFactor]):'';
  useEffect(()=>{if(resultKey)fit();},[resultKey]);
  const modalFitKey=post&&analysis.modalViewer.geometry?JSON.stringify([analysis.modalViewer.geometry.resultId,analysis.modalViewer.geometry.modeId,analysis.modalViewer.settings.amplitude]):'';
  useEffect(()=>{if(modalFitKey)fit();},[modalFitKey]);
  function zoom(factor:number){setView(v=>({x:v.x+v.width*(1-factor)/2,y:v.y+v.height*(1-factor)/2,width:v.width*factor,height:v.height*factor}));}
  const point=(id:number)=>{const n=model.nodes.find(n=>n.id===id)!;return modelToCanvas(n.x,n.y);};
  const drawingActive=(tool==='frame'||tool==='area')&&!originMode;
  function candidateAt(clientX:number,clientY:number){
    const ctm=svgRef.current?.getScreenCTM();if(!ctm)return;
    return nearbyNode(model.nodes.map(n=>{const p=point(n.id);return {id:n.id,x:ctm.a*p.x+ctm.c*p.y+ctm.e,y:ctm.b*p.x+ctm.d*p.y+ctm.f};}),{x:clientX,y:clientY});
  }
  const nearby=drawingActive&&drawingPointer?candidateAt(drawingPointer.x,drawingPointer.y):undefined;
  const candidate=nearby?{id:nearby.id,...point(nearby.id)}:undefined;
  const previewPointer=drawingPointer?screenPoint(drawingPointer.x,drawingPointer.y):null;
  const gridPoint=previewPointer?canvasToModel(previewPointer.x,previewPointer.y):null;
  const gridTarget=gridPoint&&tool==='node'&&snapEnabled&&!originMode?snapToGrid(gridPoint.x,gridPoint.y):null;
  const gridPreview=gridTarget?modelToCanvas(gridTarget.x,gridTarget.y):null;
  const selected=(type:Selection2D['type'],id:number)=>selections.some(s=>s.type===type&&s.id===id);
  const selectedKeys=selections.map(s=>`${s.type}:${s.id}`);
  const openAgent = useWorkspaceAgent({
    workspace: 'fea2d', analysis, source: analysisSource, selected: selectedKeys,
    readFrame(ref) {
      const frame = model.frames.find(value => ref === `frame:${value.id}`);
      if (!frame) return;
      return {
        id: ref, name: `F${frame.id}`, endpoints: frame.nodes.map(node => `N${node}`),
        sectionId: frame.sectionSource?.id ?? null,
        sectionName: frame.sectionSource?.name ?? 'Custom (saved values)',
        properties: { A: frame.A, Iz: frame.I },
      };
    },
    focusFrame(ref) {
      const frame = model.frames.find(value => ref === `frame:${value.id}`);
      const nodes = frame?.nodes.map(id => model.nodes.find(node => node.id === id));
      if (!frame || !nodes || !nodes.every(node => node !== undefined)) {
        return { status: 'stale', message: `${ref} or one of its endpoints is missing.` };
      }
      if (!svgRef.current) return { status: 'unsupported', message: 'The 2D view is unavailable.' };
      setTool('select');
      setPending([]);
      setOriginMode(false);
      setTab('structure');
      selectTargets([ref], false);
      fit(false, nodes.map(node => modelToCanvas(node.x, node.y)));
      return { status: 'shown', message: `Located F${frame.id} in the 2D view.` };
    },
  });
  const branches:StructureBranch[]=[
    {id:'nodes',label:'Nodes',items:model.nodes.map(n=>({id:`node:${n.id}`,label:`N${n.id}`,detail:`(${n.x*unitFactor}, ${n.y*unitFactor}) ${unit}`}))},
    {id:'frames',label:'Frame Members',items:model.frames.map(f=>({id:`frame:${f.id}`,label:`F${f.id}`,detail:`N${f.nodes[0]} → N${f.nodes[1]}`}))},
    {id:'areas',label:'Area Elements',items:model.areas.map(a=>({id:`area:${a.id}`,label:`A${a.id}`,detail:`${a.nodes.length} nodes · ${a.behavior}`}))},
    {id:'restraints',label:'Restraints',items:model.nodes.filter(n=>Object.values(n.restraints).some(Boolean)).map(n=>({id:`restraint:${n.id}`,objects:[`node:${n.id}`],label:`Restraint · N${n.id}`,detail:Object.entries(n.restraints).filter(([,on])=>on).map(([dof])=>dof.toUpperCase()).join(', ')}))},
    {id:'loads',label:'Load Assignments',items:(model.loads??[]).map(l=>({id:`load:${l.id}`,objects:[l.target],label:`L${l.id} · ${l.target}`,detail:definitions.patterns.find(p=>p.id===l.patternId)?.name}))},
  ];
  function selectFromTree(keys:string[],multi:boolean){navigate(()=>selectTargets(keys,multi));}
  function selectTargets(keys:string[],multi:boolean){
    if(post)return;
    setInspectionReturn([]);
    if((tool==='frame'||tool==='area')&&keys.every(k=>k.startsWith('node:'))){keys.forEach(key=>{const n=model.nodes.find(n=>n.id===Number(key.split(':')[1]));if(n)choosePoint(n.x,n.y,n.id);});return;}
    if(keys.length)analysis.setOpen(false);
    setEditing(null);
    if(tool==='node')setTool('select');
    setPanelMode('properties');
    const values=keys.map(key=>{const [type,id]=key.split(':');return {type:type as Selection2D['type'],id:Number(id)};});
    setSelections(previous=>multi?values.reduce((result,value)=>result.some(s=>s.type===value.type&&s.id===value.id)?result.filter(s=>s.type!==value.type||s.id!==value.id):[...result,value],previous):values);
    if(!leftPanelOpen)dispatch(toggleLeftPanel());
  }
  const objectProperties=<TwoObjectInspector focusedLoad={focusedLoad} onAssignSection={()=>navigate(()=>openAssignment(selections[0]?.type==='frame'?'frames':'areas'))} onAssignLoads={()=>navigate(()=>openAssignment(selections[0]?.type==='node'?'jointLoads':selections[0]?.type==='frame'?'frameLoads':'areaLoads'))} model={model} selection={selections} onCommit={commit} onSelectNode={id=>navigate(()=>{selectTargets(['node:'+id],false);setInspectionReturn(selections);})} onDelete={()=>{let next=model;selections.forEach(item=>{next=deleteSelection(next,item);});commit(next);setSelection(null);setPending([]);}}/>;
  function screenPoint(clientX:number,clientY:number){const svg=svgRef.current,ctm=svg?.getScreenCTM();if(!svg||!ctm)return null;const p=svg.createSVGPoint();p.x=clientX;p.y=clientY;return p.matrixTransform(ctm.inverse());}
  function openAssignment(value:Assignment2D){analysis.setOpen(false);setEditing(null);setTool('select');setPending([]);setAssignment(value);setPanelMode('assignment');if(!leftPanelOpen)dispatch(toggleLeftPanel());}
  function exportModel(){const url=URL.createObjectURL(new Blob([serializeModel2D(model,2,savedLibrary===defaultPropertyLibrary?undefined:savedLibrary)],{type:'application/json'}));const link=document.createElement('a');link.href=url;link.download='fea2d-project.json';link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
  function clearModel(){if(!window.confirm('Replace the current 2D model with an empty model? Export JSON first if you need a backup.'))return;commit(emptyModel2D());setSelection(null);setPending([]);setReadError('');switchTool('select');}
  function openPanel(value:typeof panelMode){analysis.setOpen(false);setEditing(null);setPanelMode(value);if(!leftPanelOpen)dispatch(toggleLeftPanel());}
  const canEdit=geometricSelection(model,selectedKeys),frameOnly=canEdit&&selectedKeys.every(key=>key.startsWith('frame:'));
  const commands:FEACommands={
    'file.server': { run: () => setServerOpen(true), disabled: analysis.busy },
    'file.save': { run: () => { void navigate(analysis.save); }, disabled: analysis.busy || locked },
    'define.modal': {run:()=>{switchTool('select');openModalDefinition('modes');}},
    'analysis.open':{run:()=>{switchTool('select');analysis.openAnalysis();}},
    'analysis.results':{run:analysis.openResults},
    ...Object.fromEntries((['move','multiple','split','combine'] as const).map(operation=>[`edit.${operation}`,{disabled:!canEdit||((operation==='split'||operation==='combine')&&!frameOnly)||(operation==='combine'&&selectedKeys.length<2),run:()=>{switchTool('select');setEditing(operation);}}])),
    ...Object.fromEntries((['m','cm','mm'] as const).map(value=>[`units.${value}`,{run:()=>dispatch(setFeaCoordinateUnit(value)),checked:unit===value}])),
    'select':{run:()=>switchTool('select')},
    'file.new':{run:clearModel},'file.back':{run:()=>dispatch(setModelingMode('start'))},'file.import':{run:()=>fileRef.current?.click()},'file.export':{run:exportModel},
    'edit.undo':{run:undo,disabled:!history.length},'edit.redo':{run:redo,disabled:!future.length},
    'edit.delete':{disabled:!selections.length,run:()=>{setEditing(null);let next=model;selections.forEach(s=>{next=deleteSelection(next,s);});commit(next);setSelection(null);setPending([]);}},
    'edit.deselect':{run:()=>{setEditing(null);setSelection(null);},disabled:!selections.length},
    'view.fit':{run:()=>fit()},'view.reset':{run:()=>{const box=svgRef.current?.getBoundingClientRect();setView({x:0,y:0,width:1000,height:box&&box.width?1000*box.height/box.width:650});}},
    'view.grid':{run:()=>dispatch(toggleGrid()),checked:showGrid},'view.labels':{run:()=>setShowLabels(v=>!v),checked:showLabels},'view.assignments':{run:()=>setShowAssignments(v=>!v),checked:showAssignments},
    'view.left':{run:()=>dispatch(toggleLeftPanel()),checked:leftPanelOpen},'view.right':{run:()=>{if(narrow&&leftPanelOpen)dispatch(toggleLeftPanel());if(!rightPanelOpen)dispatch(toggleRightPanel());else if(!narrow)dispatch(toggleRightPanel());},checked:rightPanelOpen&&(!narrow||!leftPanelOpen)},
    'draw.node':{run:()=>switchTool('node')},'draw.frame':{run:()=>switchTool('frame')},'draw.area':{run:()=>switchTool('area')},
    'define.areas':{run:()=>setDefinitionDialog('areaSections')},'define.patterns':{run:()=>setDefinitionDialog('patterns')},
    'define.cases':{run:()=>setAnalysisCategory('loadCases')},'define.mass':{run:()=>{switchTool('select');openModalDefinition('mass');}},'define.spectrum':{run:()=>setAnalysisCategory('spectrum')},'define.history':{run:()=>setAnalysisCategory('history')},'define.combinations':{run:()=>setCombinationsOpen(true)},
    ...Object.fromEntries((['restraints','frames','areas','jointLoads','frameLoads','areaLoads'] as const).map(kind=>[`assign.${kind}`,{run:()=>openAssignment(kind),disabled:!selections.length||!selections.every(item=>item.type===(kind==='restraints'||kind==='jointLoads'?'node':kind==='frames'||kind==='frameLoads'?'frame':'area'))}])),
    'tools.check':{run:()=>{switchTool('select');analysis.openAnalysis('check');}},'tools.snap':{run:()=>dispatch(toggleFeaGridSnap()),checked:snapEnabled},
    ...(openAgent && { [structuralAgentAction]: { run: openAgent } }),
  };
  const analysisModel={...emptySpatialModel(),patterns:definitions.patterns,massSources:definitions.massSources,functions:definitions.functions,loadCases:definitions.loadCases,combinations:definitions.combinations};
  currentCommands.current=viewCommands(commands,post,locked);
  return <ModelEditScope readOnly={locked || post}><div className="flex flex-col flex-1 min-h-0 min-w-0 bg-editor-workspace" data-fea2d-workspace>
    <ServerModelDialog dimension={2} storageKey={storageKey} boundModel={analysis.session.binding?.model} open={serverOpen} onOpenChange={setServerOpen} blocked={analysis.busy} onLoad={async (loaded, signal) => {
      const next = parseProject2D(loaded.revision.source_document);
      await analysis.restoreServerModel(loaded, signal, () => backupLocalWorkspace(localStorage, storageKey, readError ? undefined : analysisSource));
      replaceSnapshot({ model: next.model, library: next.library ?? defaultPropertyLibrary }); setHistory([]); setFuture([]); setReadError(''); setSelection(null); setPending([]); setEditing(null); setTool('select'); setPanelMode('properties'); setDisplayPattern('');
      setMessage('Server revision loaded. Further edits stay local until Save revision succeeds.');
    }}/>
    <FEAChrome mode="2d" readOnly={post || locked} commands={Object.fromEntries(Object.entries(viewCommands(commands,post,locked)).map(([id,command])=>[id,{...command,run:()=>{if(id.startsWith('view.')||id.startsWith('units.')||id===structuralAgentAction)currentCommands.current[id]?.run();else navigate(()=>currentCommands.current[id]?.run());}}]))} selecting={tool==='select'} leftOpen={leftPanelOpen} rightOpen={rightPanelOpen&&(!narrow||!leftPanelOpen)}>
      <WorkspaceViews patterns={definitions.patterns} patternId={displayPattern} onPattern={id=>{setDisplayPattern(id);setShowAssignments(true);}} analysis={analysis} onModel={()=>navigate(()=>{setView(modelView.current);analysis.exitResults();})} onResults={()=>navigate(()=>{setTool('select');setPending([]);setEditing(null);setPanelMode('properties');analysis.openResults();if(!leftPanelOpen)dispatch(toggleLeftPanel());if(!rightPanelOpen)dispatch(toggleRightPanel());})}/>
    </FEAChrome>
      <input ref={fileRef} type="file" accept=".json,application/json" className="hidden" onChange={async e=>{const file=e.target.files?.[0];e.target.value='';if(!file)return;try{const next=parseProject2D(await file.text());if(lockedRef.current)return;setEditing(null);commit(next.model,next.library);setReadError('');setPending([]);setSelection(null);setView({x:0,y:0,width:1000,height:650});}catch(error){setMessage(String(error));}}}/>
    {(readError||storageError||message)&&<div role="status" className="text-xs px-3 py-2 border-b bg-amber-50 text-amber-900">{[readError,storageError,message].filter(Boolean).join(' • ')}</div>}
    <AnalysisPanel inputSupports={model.nodes.map(n=>({node_id:`node:${n.id}`,fixed_dofs:(['ux','uy','rz'] as const).filter(dof=>n.restraints[dof]).map(dof=>({ux:'UX',uy:'UY',rz:'RZ'} as const)[dof])}))} inputCases={[...pDeltaCaseIds(definitions)].map(id=>({id,kind:id.startsWith('combination:')?'linear_add':'linear_static'}))} modelCheckItems={checkItems.map(message=>({message,severity:/^(GRAVITY_REQUIRED|MASS_DENSITY_REQUIRED)/.test(message)?'error' as const:'warning' as const}))} modelCheckErrors={checkItems.some(message=>/^(GRAVITY_REQUIRED|MASS_DENSITY_REQUIRED)/.test(message))} selfWeightPatterns={definitions.patterns} resultTargets={{left:resultLeft,right:resultRight,bottom:resultBottom,onSelect:()=>{if(!leftPanelOpen)dispatch(toggleLeftPanel());}}} modelChecks={<ModelCheckSummary issues={checkItems.map(message => {
      const node = message.match(/Node (\d+)/)?.[1];
      return { message, severity: /^(GRAVITY_REQUIRED|MASS_DENSITY_REQUIRED)/.test(message) ? 'error' as const : undefined, inspect: node ? () => { analysis.setOpen(false); setTool('select'); setPanelMode('properties'); selectFromTree([`node:${node}`], false); } : undefined };
    })}/>} analysis={analysis} dimension={2} modalInput={model.modalAnalysis} modalNodes={model.nodes.map(n=>`node:${n.id}`)} modalPatterns={definitions.patterns.map(p=>`pattern:${p.id}`)} openLoadCases={()=>{analysis.setOpen(false);setAnalysisCategory('loadCases');}} meshEditor={<MeshPanel key={analysisSource} model={model} onApply={commit} analysis={analysis} onLocate={id=>{analysis.setOpen(false);setTool('select');setPending([]);selectFromTree([id],false);}}/>} gravity={model.gravity} applyGravity={value=>commit({...model,gravity:value})} locateIssue={issue=>{const key=issueEntity(issue,analysis.revision?.canonical_model,analysisSource);if(key){analysis.setOpen(false);setTool('select');setPending([]);selectFromTree([key],false);}}}/>
    <div data-editor-workspace="true" className="relative flex flex-1 min-h-0 min-w-0 overflow-hidden bg-editor-workspace">
      <ResizablePanel keepMounted isOpen={leftPanelOpen} defaultWidth={280} minWidth={240} maxWidth={400} side="left" storageKey="test-pdf:left-panel-width" onCollapse={()=>{if(leftPanelOpen)dispatch(toggleLeftPanel());}} onExpand={()=>{if(!leftPanelOpen)dispatch(toggleLeftPanel());}}>
        <div ref={setResultLeft} hidden={!post} className="h-full overflow-y-auto"/>
        <aside hidden={post} aria-label="2D modeling inputs" className="h-full min-h-0 overflow-y-auto bg-editor-panel p-3">
          {editing?<GeometryEditPanel key={editing} operation={editing} dimension={2} unit={unit} selectedCount={selections.length} onCancel={()=>setEditing(null)} onApply={parameters=>{const result=editGeometry(model,selectedKeys,editing,parameters);commit(result.model);setSelections(result.selection.map(key=>{const [type,id]=key.split(':');return {type:type as Selection2D['type'],id:Number(id)};}));setEditing(null);setPanelMode('properties');setPending([]);}}/>:panelMode==='assignment'?<TwoAssignmentPanel key={assignment} kind={assignment} model={model} selection={selections} onCommit={next=>{commit(next);setPanelMode('properties');}}/>:
           panelMode==='drawing'&&tool==='node'?<div className="space-y-3">{nodeXY.map((value,i)=><label key={i} className="block space-y-1 text-xs"><span className="text-muted-foreground">{'XY'[i]} ({unit})</span><input className="w-full min-w-0 rounded border bg-background px-2 py-1.5 text-xs" type="number" step="any" aria-label={`New node ${'XY'[i]}`} value={value} onChange={e=>setNodeXY(nodeXY.map((v,j)=>i===j?e.target.value:v))}/></label>)}<Button className="w-full" size="sm" onClick={()=>perform(()=>{if(nodeXY.some(v=>!v.trim()))throw new Error('Enter finite XY coordinates.');const next=structuredClone(model);ensureNode(next,...nodeXY.map(v=>Number(v)/unitFactor) as [number,number]);commit(next);setSelection(null);})}>Add Node</Button></div>:<>{!!inspectionReturn.length&&<button className="mb-2 text-xs text-accent" onClick={()=>navigate(()=>{selectTargets(inspectionReturn.map(item=>item.type+':'+item.id),false);setInspectionReturn([]);})}>Back to previous object</button>}{objectProperties}</>}
        </aside>
      </ResizablePanel>
      <div className="flex-1 relative min-w-0 min-h-0 overflow-hidden select-none bg-white shadow-sm">

        <svg ref={svgRef} tabIndex={0} viewBox={`${view.x} ${view.y} ${view.width} ${view.height}`} className="w-full h-full touch-none" aria-label="2D finite element XY canvas" style={{cursor:originMode?'crosshair':tool==='select'?'default':'crosshair'}}
          onWheel={e=>{if(e.ctrlKey){e.preventDefault();zoom(e.deltaY>0?1.1:1/1.1);}}}
          onPointerDown={e=>{pointerStartRef.current={x:e.clientX,y:e.clientY};e.currentTarget.focus({preventScroll:true});draggedRef.current=false;if(e.button===1||spaceRef.current){e.preventDefault();const ctm=svgRef.current?.getScreenCTM();if(!ctm)return;setDrawingPointer(null);panRef.current={x:e.clientX,y:e.clientY,vx:view.x,vy:view.y,sx:ctm.a,sy:ctm.d};e.currentTarget.setPointerCapture(e.pointerId);}}}
          onPointerMove={e=>{setDrawingPointer(panRef.current?null:{x:e.clientX,y:e.clientY});const p=screenPoint(e.clientX,e.clientY);if(p){const raw=canvasToModel(p.x,p.y);setCursor(tool==='node'&&snapEnabled&&!originMode?snapToGrid(raw.x,raw.y):raw);}const pan=panRef.current;if(pan){draggedRef.current=true;setView(v=>({...v,x:pan.vx-(e.clientX-pan.x)/pan.sx,y:pan.vy-(e.clientY-pan.y)/pan.sy}));}}}
          onPointerUp={e=>{panRef.current=null;if(e.currentTarget.hasPointerCapture(e.pointerId))e.currentTarget.releasePointerCapture(e.pointerId);}}
          onContextMenu={e=>{e.preventDefault();if(post)return;if(!draggedRef.current&&Math.hypot(e.clientX-pointerStartRef.current.x,e.clientY-pointerStartRef.current.y)<4){if(originMode)setOriginMode(false);else repeatDrawing();}}}
          onPointerCancel={()=>{panRef.current=null;setDrawingPointer(null);}} onPointerLeave={()=>{setCursor(null);setDrawingPointer(null);}}
          onClick={e=>{if(post||draggedRef.current)return;if(drawingActive){const node=candidateAt(e.clientX,e.clientY);choosePoint(0,0,node?.id);return;}const p=screenPoint(e.clientX,e.clientY);if(!p)return;const raw=canvasToModel(p.x,p.y),target=tool==='node'&&snapEnabled&&!originMode?snapToGrid(raw.x,raw.y):raw;choosePoint(target.x,target.y);}}>
          <defs><marker id="fea2d-load-arrow" markerWidth="6" markerHeight="6" refX="5" refY="3" orient="auto"><path d="M 0 0 L 6 3 L 0 6 z" fill="#dc2626"/></marker><pattern id="fea2d-grid" width={GRID_STEP*CANVAS_SCALE} height={GRID_STEP*CANVAS_SCALE} x={CANVAS_ORIGIN.x} y={CANVAS_ORIGIN.y} patternUnits="userSpaceOnUse"><path d={`M ${GRID_STEP*CANVAS_SCALE} 0 L 0 0 0 ${GRID_STEP*CANVAS_SCALE}`} fill="none" stroke="#cbd5e1" strokeWidth="0.5" /></pattern></defs>
          <rect x={view.x} y={view.y} width={view.width} height={view.height} fill="white"/>{showGrid&&<rect x={view.x} y={view.y} width={view.width} height={view.height} fill="url(#fea2d-grid)"/>}
          {!(post&&(analysis.viewer.scene||analysis.modalViewer.geometry))&&<><path d={`M ${view.x} 600 H ${view.x+view.width} M 40 ${view.y} V ${view.y+view.height}`} stroke="#94a3b8" strokeWidth="1"/><text x="50" y="620" fontSize="12" fill="#64748b">O · X → · Y ↑</text></>}
          <g visibility={(post&&(analysis.viewer.scene||analysis.modalViewer.geometry))?'hidden':'visible'}>
          {model.areas.map(a=>{const points=a.nodes.map(id=>{const n=model.nodes.find(n=>n.id===id)!;return [n.x,n.y,0];});const outline=sourceAreaPath(points,a.openings,p=>modelToCanvas(p[0],p[1]));return <g key={`a${a.id}`} onClick={e=>{if(!post&&tool==='select'&&!originMode&&!draggedRef.current){e.stopPropagation();selectFromTree([`area:${a.id}`],e.ctrlKey||e.metaKey||e.shiftKey);}}}><path d={outline.path} fillRule="evenodd" data-testid="area-element" data-area-id={a.id} fill={outline.valid?surfaceStyle(selected('area',a.id)).fill:'none'} fillOpacity={surfaceStyle(selected('area',a.id)).opacity} stroke={surfaceStyle(selected('area',a.id)).edge} strokeWidth="2"/><text x={a.nodes.reduce((s,id)=>s+point(id).x,0)/a.nodes.length} y={a.nodes.reduce((s,id)=>s+point(id).y,0)/a.nodes.length} fontSize="12" className={showLabels?'':'hidden'} pointerEvents="none">A{a.id}</text></g>;})}
          {model.frames.map(f=>{const a=point(f.nodes[0]),b=point(f.nodes[1]);return <g key={`f${f.id}`} onClick={e=>{if(!post&&tool==='select'&&!originMode&&!draggedRef.current){e.stopPropagation();selectFromTree([`frame:${f.id}`],e.ctrlKey||e.metaKey||e.shiftKey);}}}><line x1={a.x} y1={a.y} x2={b.x} y2={b.y} stroke="transparent" strokeWidth="14"/><line x1={a.x} y1={a.y} x2={b.x} y2={b.y} stroke={frameStyle(selected('frame',f.id)).color} strokeWidth={frameStyle(selected('frame',f.id)).width} pointerEvents="none"/><text x={(a.x+b.x)/2+5} y={(a.y+b.y)/2-6} fontSize="12" className={showLabels?'':'hidden'} pointerEvents="none">F{f.id}</text></g>;})}
          {showAssignments&&(model.loads??[]).filter(load=>String(load.patternId)===displayPattern).map(load=>{
            const [kind,raw]=load.target.split(':'),id=Number(raw);
            const ids=kind==='node'?[id]:kind==='frame'?model.frames.find(f=>f.id===id)?.nodes:model.areas.find(a=>a.id===id)?.nodes;
            if(!ids?.length)return null;
            const anchor=ids.reduce((sum,id)=>{const p=point(id);return {x:sum.x+p.x/ids.length,y:sum.y+p.y/ids.length};},{x:0,y:0});
            return <LoadSymbols key={load.id} load={load} anchor={anchor} showLabels={showLabels}/>;
          })}
          {model.nodes.map(n=>{const p=point(n.id),r=n.restraints;return <g key={`n${n.id}`} onClick={e=>{if(post||drawingActive)return;e.stopPropagation();if(draggedRef.current)return;if(tool==='select'&&!originMode)selectFromTree([`node:${n.id}`],e.ctrlKey||e.metaKey||e.shiftKey);else choosePoint(n.x,n.y,n.id);}}>
            {showAssignments&&<NodeSupport x={p.x} y={p.y} restraints={r}/>}
            <circle cx={p.x} cy={p.y} r="11" fill="transparent"/><circle cx={p.x} cy={p.y} r="4.5" fill={selected('node',n.id)||pending.includes(n.id)?'#f97316':'#0f172a'} pointerEvents="none"/><text x={p.x+8} y={p.y-8} fontSize="12" className={showLabels?'':'hidden'} pointerEvents="none">N{n.id}</text>
          </g>;})}
          </g>
          {post&&analysis.modalViewer.geometry&&<ModalLayer2D viewer={analysis.modalViewer} project={modelToCanvas}/>}
          {(post?analysis.viewer.scene:null)&&<ResultLayer pixelsPerUnit={(svgRef.current?.clientWidth||view.width)/view.width} scene={analysis.viewer.scene!} project={p=>modelToCanvas(p[0],p[1])} probe={analysis.viewer.probe} onProbe={row=>{void analysis.viewer.select(row);if(!leftPanelOpen)dispatch(toggleLeftPanel());}}/>}
          {gridPreview&&<g data-testid="grid-snap-preview" data-model-x={gridTarget!.x} data-model-y={gridTarget!.y} pointerEvents="none" transform={`translate(${gridPreview.x} ${gridPreview.y})`}><circle r="7" fill="#dbeafe" stroke="#2563eb" vectorEffect="non-scaling-stroke"/><path d="M -11 0 H 11 M 0 -11 V 11" stroke="#2563eb" vectorEffect="non-scaling-stroke"/></g>}
          {drawingActive&&<DrawingFeedback points={pending.filter(id=>model.nodes.some(n=>n.id===id)).map(point)} pointer={previewPointer} candidate={candidate} area={tool==='area'} pixelScale={Math.abs(svgRef.current?.getScreenCTM()?.a??1)}/> }
        </svg>
        {post&&analysis.modalViewer.geometry&&<p className="absolute bottom-3 left-3 rounded bg-white/90 p-2 text-xs">Normalized modal shape · {analysis.modalViewer.geometry.modeId} · {analysis.modalViewer.geometry.frequency.toPrecision(8)} Hz · display amplitude {analysis.modalViewer.settings.amplitude}%</p>}
        {(post?analysis.viewer.scene:null)&&<ResultCaption scene={analysis.viewer.scene!} oldResult={analysis.oldResult}/>}
      </div>
      <ResizablePanel keepMounted isOpen={rightPanelOpen&&(!narrow||!leftPanelOpen)} defaultWidth={280} minWidth={240} maxWidth={400} side="right" storageKey="test-pdf:right-panel-width" onCollapse={()=>{if(rightPanelOpen)dispatch(toggleRightPanel());}} onExpand={()=>{if(narrow&&leftPanelOpen)dispatch(toggleLeftPanel());if(!rightPanelOpen)dispatch(toggleRightPanel());}}>
        <div ref={setResultRight} hidden={!post} className="h-full overflow-y-auto"/><div hidden={post} className="h-full"><InspectorPanel definitionUsage={(kind,id)=>({live:0,snapshots:[...model.frames,...model.areas].filter(element=>(kind==='material'?element.materialSource:element.sectionSource)?.id===id).length})} propertiesContent={<StructureTree branches={[{id:'area-sections',label:'Area Sections',items:definitions.areaSections.map(a=>({id:String(a.id),label:a.name,detail:`${a.thickness} m`}))}]} selected={[]} onSelect={()=>setDefinitionDialog('areaSections')} onInspect={()=>setDefinitionDialog('areaSections')}/> } showStorey={false} requestedTab={tab} onTabChange={setTab}
          structureContent={<><h2 className="mb-2 text-sm font-semibold">Structural Model</h2>
            <StructureTree onSelectItem={id=>setFocusedLoad(id.startsWith('load:')?Number(id.split(':')[1]):undefined)} branches={branches} selected={selectedKeys} onSelect={selectFromTree} onInspect={()=>{analysis.setOpen(false);setTool('select');setPanelMode('properties');if(!leftPanelOpen)dispatch(toggleLeftPanel());}} />
          </>}
        /></div>
      </ResizablePanel>
    </div>
    {modalDefinition&&<ModalDefinitionDialog key={modalDefinition} kind={modalDefinition} value={model.modalAnalysis} nodes={model.nodes.map(n=>`node:${n.id}`)} patterns={definitions.patterns.map(p=>({id:`pattern:${p.id}`,name:p.name}))} dimension={2} freeCloud={analysis.profile==='cloud'} disabled={analysis.busy||locked||post} staticCases={[...pDeltaCaseIds(definitions)]} onApply={value=>commit({...model,modalAnalysis:value})} onClose={()=>setModalDefinition(null)} onMass={()=>setModalDefinition('mass')}/>}
    {definitionDialog&&<TwoDefinitionDialog key={definitionDialog} category={definitionDialog} model={model} onCommit={commit} onClose={()=>setDefinitionDialog(null)}/>}
    {analysisCategory&&<AnalysisDefinitionDialog planar key={analysisCategory} category={analysisCategory} model={analysisModel} onClose={()=>setAnalysisCategory(null)} onCommit={value=>commit({...model,definitions:{...definitions,patterns:value.patterns,massSources:value.massSources,functions:value.functions,loadCases:value.loadCases}})}/>}
    {combinationsOpen&&<LoadCombinationsDialog combinations={definitions.combinations} cases={definitions.loadCases} onClose={()=>setCombinationsOpen(false)} onCommit={combinations=>commit({...model,definitions:{...definitions,combinations}})}/>}
    <div ref={setResultBottom} hidden={!post||!!analysis.overview} className="max-h-[35dvh] shrink-0 overflow-auto border-t"/>
    <EditorStatusBar onFitWidth={()=>fit(true)} onFitPage={()=>fit()} modelView={{label:`${tools.find(t=>t.id===tool)?.label} · ${selections.length} selected`,scale:1000/view.width,unit,cursor:cursor?{x:cursor.x*unitFactor,y:cursor.y*unitFactor}:null,onZoom:value=>zoom((1000/view.width)/value),onSetOrigin:locked?undefined:()=>setOriginMode(true),onCancelOrigin:()=>setOriginMode(false),originMode}} />
  </div></ModelEditScope>;
}
