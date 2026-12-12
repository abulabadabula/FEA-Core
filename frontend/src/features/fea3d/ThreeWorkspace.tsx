import { nanoid } from 'nanoid';
import { importS2k, exportS2k, MAX_S2K_BYTES } from './s2k';
import { ModalDefinitionDialog, type ModalDefinitionKind } from '@/features/fea/shared/ModalDefinitionDialog';
import { InspectionNavigation, useInspectionNavigation } from '@/features/fea/shared/InspectionNavigation';
import { WorkspaceViews, viewCommands, useNarrowWorkspace } from '@/features/fea/shared/WorkspaceViews';
import { ModelCheckSummary } from '@/features/fea/shared/ModelCheckSummary';
import { pDeltaCaseIds, pDeltaSettingsForCase } from '@/lib/backend/pdeltaProject';
import { MeshPanel } from '@/features/fea/shared/MeshPanel';
import { validateConnectedInputs } from './connectedInputs';
import { BuildingDefinitionDialog } from './BuildingDefinitionDialog';
import { GeometryEditPanel } from '@/features/fea/shared/GeometryEditPanel';
import { editGeometry, geometricSelection, type GeometryEdit } from '@/features/fea/shared/geometryEditing';
import { useEffect, useMemo, useRef, useState } from 'react';
import { useFEAAnalysis } from '@/features/fea/shared/useFEAAnalysis';
import { AnalysisPanel } from '@/features/fea/shared/AnalysisPanel';
import { issueEntity } from '@/lib/backend/staticPlan';
import { Button } from '@/components/ui/button';
import { useAppDispatch, useAppSelector } from '@/app/store/hooks';
import { setModelingMode, setFeaCoordinateUnit, toggleLeftPanel, toggleRightPanel } from '@/app/store/slices/uiSlice';
import { defaultPropertyLibrary, replacePropertyLibrary } from '@/app/store/slices/propertiesSlice';
import { mergeProjectLibrary, type ProjectSnapshot } from './projectHistory';
import { ResizablePanel } from '@/components/layout/ResizablePanel';
import { InspectorPanel } from '@/components/editor/InspectorPanel';
import { StructureTree, type StructureBranch } from '@/components/structure/StructureTree';
import { PreprocessorPanel, type DrawTool, type Workflow } from './PreprocessorPanel';
import { ObjectInspector } from './ObjectInspector';
import { ThreeViewport, type FocusViewport } from './ThreeViewport';
import { checkModel, deleteObjects, emptyModel, hasObject, type Model, type ObjectKey } from './model';
import { pickExistingNode } from '@/features/fea/shared/drawingEvents';
import { useDrawingCommandMemory } from '@/features/fea/shared/useDrawingCommandMemory';
import { useDrawingKeys } from '@/features/fea/shared/useDrawingKeys';
import { FEAChrome } from '@/features/fea/shared/FEAChrome';
import { structuralAgentAction, type FEACommands } from '@/features/fea/shared/menuConfig';
import { LoadCombinationsDialog } from '@/features/fea/shared/LoadCombinationsDialog';
import { parseProject, readProject } from './projectStorage';
import { ServerModelDialog } from '@/features/fea/shared/ServerModelDialog';
import { ModelEditScope } from '@/features/fea/shared/ModelEditScope';
import { backupLocalWorkspace } from '@/lib/backend/serverModels';
import { useWorkspaceAgent } from '@/features/structural-agent/useWorkspaceAgent';

export function ThreeWorkspace() { return <InspectionNavigation><ThreeProject key={window.location.pathname} storageKey={`test-pdf:fea3d:${window.location.pathname}`}/></InspectionNavigation>; }
function ThreeProject({ storageKey }: { storageKey: string }) {
  const {navigate}=useInspectionNavigation();
  const focusViewport = useRef<FocusViewport | null>(null);
  const dispatch = useAppDispatch();
  const leftPanelOpen = useAppSelector(s=>s.ui.leftPanelOpen);
  const rightPanelOpen = useAppSelector(s=>s.ui.rightPanelOpen);
  const unit=useAppSelector(s=>s.ui.feaCoordinateUnit),unitFactor=unit==='m'?1:unit==='cm'?100:1000;
  const library = useAppSelector(s=>s.properties);
  const [initial] = useState(()=>readProject(storageKey));
  const [model,setModel] = useState(initial.model);
  const analysisSource=useMemo(()=>JSON.stringify({format:'Test-PDF 3D Preprocessor',units:{force:'kN',length:'m'},model,library}),[model,library]);
  const analysis=useFEAAnalysis(3,analysisSource,'frontend-fea3d-workspace-v1');
  const nonlinearCases = useMemo(() => model.loadCases.flatMap(item => {
    if (item.type !== 'Nonlinear Static') return [];
    const id = `case:${item.id}`;
    return [{id, name: item.name, settings: item.geometricNonlinearity === 'p_delta'
      ? pDeltaSettingsForCase(id, item.pDelta) : null}];
  }), [model.loadCases]);
  const locked = analysis.modelLock.locked;
  const lockedRef = useRef(locked); lockedRef.current = locked;
  const [modalDefinition,setModalDefinition]=useState<ModalDefinitionKind|null>(null);
  const openModalDefinition=(kind:ModalDefinitionKind)=>{analysis.setOpen(false);setModalDefinition(kind);};
  const [serverOpen, setServerOpen] = useState(() => analysis.profile === 'cloud' && window.location.pathname.startsWith('/editor/'));
  const checkItems = useMemo(() => checkModel(model, library.sections, library.materials), [model, library.sections, library.materials]);
  const [history,setHistory] = useState<ProjectSnapshot[]>([]);
  const [future,setFuture] = useState<ProjectSnapshot[]>([]);
  const snapshot = useRef<ProjectSnapshot>({ model, library });
  const historyReady = useRef(false);
  const [resultLeft,setResultLeft]=useState<HTMLDivElement|null>(null);
  const [resultRight,setResultRight]=useState<HTMLDivElement|null>(null);
  const [resultBottom,setResultBottom]=useState<HTMLDivElement|null>(null);
  const [displayPattern,setDisplayPattern]=useState('');
  const narrow=useNarrowWorkspace();
  const post=analysis.postprocessing;
  useEffect(()=>{if(post || locked){setEditing(null);setTool('select');setWorkflow('Draw');}},[post,locked]);
  const [readError,setReadError] = useState(initial.error??'');
  const [libraryReady,setLibraryReady] = useState(false);
  const [storageError,setStorageError] = useState('');
  const [buildingOpen,setBuildingOpen] = useState(false);
  const [editing,setEditing]=useState<GeometryEdit|null>(null);
  const [inspectionReturn,setInspectionReturn]=useState<string[]>([]);
  const [selection,setSelection] = useState<string[]>([]);
  const [workflow,setWorkflow] = useState<Workflow>('Draw');
  const [tool,setTool] = useState<DrawTool>('select');
  const [activeTab,setActiveTab] = useState<'structure'|'properties'>('structure');
  const [view,setView] = useState<'ISO'|'XY'|'XZ'|'YZ'>('ISO');
  const [fitVersion,setFitVersion] = useState(0);
  const [showLabels,setShowLabels] = useState(true);
  const [showAssignments,setShowAssignments] = useState(true);
  const [showGrid,setShowGrid]=useState(true);
  const [command,setCommand]=useState<{id:string;serial:number}>();
  const consumedDrawEvent=useRef(0);
  const [drawEvent,setDrawEvent]=useState<{kind:'finish'|'cancel';serial:number}>();
  const [combinationsOpen,setCombinationsOpen]=useState(false);
  useEffect(()=>{if(locked){setCombinationsOpen(false);setBuildingOpen(false);setCommand(undefined);}},[locked]);
  const importInput = useRef<HTMLInputElement>(null);
  const s2kInput = useRef<HTMLInputElement>(null);
  const s2kBlocked = useRef(false);
  s2kBlocked.current = locked || post || analysis.busy;
  const s2kRead = useRef(0);
  useEffect(() => () => { s2kRead.current++; }, []);
  useEffect(()=>{ dispatch(replacePropertyLibrary(initial.library ?? defaultPropertyLibrary)); setLibraryReady(true); },[dispatch,initial]);
  useEffect(()=>{
    if(!libraryReady||readError) return;
    try { localStorage.setItem(storageKey,JSON.stringify({model,library}));setStorageError(''); }
    catch {setStorageError('Unable to save in this browser. Export the model to keep a backup.');}
  },[model,library,libraryReady,readError,storageKey]);
  useEffect(()=>{
    if (!libraryReady) return;
    if (!historyReady.current) { historyReady.current=true; snapshot.current={model,library}; return; }
    if (snapshot.current.library !== library) {
      const previous=snapshot.current;
      setHistory(items=>[...items.slice(-49),previous]); setFuture([]);
    }
    snapshot.current={model,library};
  },[library,libraryReady,model]);
  function commit(next:Model, nextLibrary=library) {
    if (lockedRef.current) { setStorageError('Model locked. Unlock before editing.'); return; }
    setHistory(previous=>[...previous.slice(-49),{model,library}]);setFuture([]);
    snapshot.current={model:next,library:nextLibrary};setModel(next);
    if (nextLibrary !== library) dispatch(replacePropertyLibrary(nextLibrary));
  }
  function restore(value:ProjectSnapshot) {if(lockedRef.current)return;snapshot.current=value;setModel(value.model);dispatch(replacePropertyLibrary(value.library));setSelection([]);}
  function enterInspection() {analysis.setOpen(false);setEditing(null);setWorkflow('Draw');setTool('select');}
  function inspectSelection() {
    enterInspection();
    if(!leftPanelOpen)dispatch(toggleLeftPanel());
  }
  function select(keys:string[],multi=false) {
    if(keys.length&&!leftPanelOpen)dispatch(toggleLeftPanel());
    setSelection(previous=>multi?keys.reduce((result,key)=>result.includes(key)?result.filter(k=>k!==key):[...result,key],previous):keys);
  }
  const openAgent = useWorkspaceAgent({
    workspace: 'fea3d', analysis, source: analysisSource, selected: selection,
    readFrame(id) {
      const frame = model.frames.find(value => id === `frame:${value.id}`);
      if (!frame) return;
      const section = library.sections.find(value => value.id === frame.sectionId);
      return {
        id, name: `F${frame.id}`, endpoints: frame.nodes.map(node => `N${node}`),
        sectionId: frame.sectionId || null, sectionName: section?.name ?? null,
        properties: section && {
          A: section.area / 1e6, Iy: section.Ix / 1e12, Iz: section.Iy / 1e12,
          J: section.torsion ? section.torsion.J / 1e12 : undefined,
          Ay: section.shear ? section.shear.Ay / 1e6 : undefined,
          Az: section.shear ? section.shear.Az / 1e6 : undefined,
        },
      };
    },
    focusFrame(ref) {
      const frame = model.frames.find(value => ref === `frame:${value.id}`);
      const points = frame?.nodes.map(id => model.nodes.find(node => node.id === id));
      if (!frame || !points || !points.every(point => point !== undefined)) {
        return { status: 'stale', message: `${ref} or one of its endpoints is missing.` };
      }
      if (!focusViewport.current?.(points)) return { status: 'unsupported', message: 'The 3D view is unavailable.' };
      enterInspection();
      setInspectionReturn([]);
      setActiveTab('structure');
      select([ref]);
      return { status: 'shown', message: `Located F${frame.id} in the 3D view.` };
    },
  });
  function selectFromTree(keys:string[],multi:boolean){navigate(()=>selectTargets(keys,multi));}
  function selectTargets(keys:string[],multi:boolean) {
    if(post)return;
    setInspectionReturn([]);
    // Picking an existing object leaves coordinate entry and explicitly inspects it.
    if(workflow==='Draw'&&tool==='node'&&keys.length)setTool('select');
    if(workflow==='Draw'&&(tool==='frame'||tool==='shell')){
      // Frame/shell drawing only consumes existing node picks, from either surface.
      if(keys.length!==1||!keys[0].startsWith('node:'))return;
      const id=Number(keys[0].split(':')[1]);
      const previous=selection.filter(k=>k.startsWith('node:')).map(k=>Number(k.split(':')[1]));
      const step=pickExistingNode(tool==='frame'?'frame':'area',previous,id,model.nodes.map(n=>n.id));
      if(step.ignored)return;
      if(step.closeArea){finishDrawing();return;}
      const ids=step.segment??step.pending;
      setSelection(ids.map(id=>`node:${id}`));
      if(step.segment)finishDrawing();
      if(!leftPanelOpen)dispatch(toggleLeftPanel());
    }else{
      if(keys.length)enterInspection();
      select(keys,multi);
    }
  }
  function finishDrawing(){if(workflow==='Draw'&&(tool==='frame'||tool==='shell'))setDrawEvent(previous=>({kind:'finish',serial:(previous?.serial??0)+1}));}
  function stopDrawing(){if(workflow==='Draw'&&tool!=='select'){setTool('select');setSelection([]);setDrawEvent(previous=>({kind:'cancel',serial:(previous?.serial??0)+1}));}}
  function deleteSelection() {try{deleteSelectionChecked();}catch(error){setStorageError((error as Error).message);}}
  function deleteSelectionChecked() {
    validateConnectedInputs(model,new Set(selection));
    setEditing(null);
    let next=deleteObjects(model,selection.filter(key=>hasObject(model,key)) as ObjectKey[]);
    next={...next,constraints:next.constraints.filter(c=>!selection.includes(`constraint:${c.id}`)),groups:next.groups.filter(g=>!selection.includes(`group:${g.id}`)),loads:next.loads.filter(l=>!selection.includes(`load:${l.id}`)),nodes:next.nodes.map(n=>selection.includes(`restraint:${n.id}`)?{...n,restraints:[]}:n)};
    const deletedPatterns=model.patterns.filter(p=>selection.includes(`pattern:${p.id}`)).map(p=>p.id);
    if (model.massSources.some(s=>s.fromLoads&&s.patterns.some(p=>deletedPatterns.includes(p.patternId))) || model.loadCases.some(c=>(c.type==='Linear Static'||c.type==='Nonlinear Static')&&c.patterns.some(p=>deletedPatterns.includes(p.patternId)))) {
      setStorageError('A selected load pattern is used by a mass source or load case. Update its references before deleting.');return;
    }
    next.patterns=next.patterns.filter(p=>!deletedPatterns.includes(p.id));next.loads=next.loads.filter(l=>!deletedPatterns.includes(l.patternId));
    commit(next);setSelection([]);
  }
  async function importS2kFile(file: File) {
    const request = ++s2kRead.current;
    const previous = snapshot.current;
    if (s2kBlocked.current) return;
    try {
      if (file.size > MAX_S2K_BYTES) throw new Error('The S2K file exceeds 16 MiB.');
      const bytes = await file.arrayBuffer();
      if (request !== s2kRead.current || s2kBlocked.current || previous !== snapshot.current) return;
      let text: string;
      const bom = new Uint8Array(bytes, 0, Math.min(2, bytes.byteLength));
      try {
        const encoding = bom[0] === 0xff && bom[1] === 0xfe ? 'utf-16le'
          : bom[0] === 0xfe && bom[1] === 0xff ? 'utf-16be' : 'utf-8';
        text = new TextDecoder(encoding, { fatal: true }).decode(bytes);
      } catch {
        text = new TextDecoder('windows-1252').decode(bytes);
      }
      const project = importS2k(text, 's2k-' + nanoid());
      const omissions = project.warnings.length ? '\n\nReview data that could not be fully converted:\n' + project.warnings.join('\n') : '';
      if ((previous.model.nodes.length || omissions) &&
        !window.confirm('Import ' + file.name + ' into this 3D workspace? You can undo the import.' + omissions)) return;
      enterInspection();
      commit(project.model, mergeProjectLibrary(previous.library, project.library));
      setReadError('');
      setStorageError('');
      setSelection([]);
      setFitVersion(v => v + 1);
    } catch (error) {
      if (request === s2kRead.current) setStorageError('S2K import failed: ' + (error as Error).message);
    }
  }

  function exportS2kFile() {
    try {
      const current = snapshot.current;
      const result = exportS2k(current.model, current.library);
      if (result.warnings.length && !window.confirm('Export S2K with these conversion limits?\n\n' + result.warnings.join('\n'))) return;
      downloadModel(result.text, 'structural-model-3d.s2k', 'text/plain;charset=utf-8');
      setStorageError('');
    } catch (error) {
      setStorageError('S2K export failed: ' + (error as Error).message);
    }
  }

  function downloadModel(text: string, filename: string, mime: string) {
    const url = URL.createObjectURL(new Blob([text], { type: mime }));
    const link = document.createElement('a');
    link.href = url;
    link.download = filename;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function exportModel() {
    const text = JSON.stringify({ format: 'Test-PDF 3D Preprocessor', units: { force: 'kN', length: 'm' }, model, library }, null, 2);
    downloadModel(text, 'structural-model-3d.json', 'application/json');
  }
  const branches:StructureBranch[]=[
    {id:'nodes',label:'Nodes',items:model.nodes.map(n=>({id:`node:${n.id}`,label:`N${n.id}`,detail:`(${n.x*unitFactor}, ${n.y*unitFactor}, ${n.z*unitFactor}) ${unit}`}))},
    {id:'frames',label:'Frame Members',items:model.frames.map(f=>({id:`frame:${f.id}`,label:`F${f.id} · N${f.nodes[0]} → N${f.nodes[1]}`,detail:library.sections.find(s=>s.id===f.sectionId)?.name??'Unassigned'}))},
    {id:'shells',label:'Shells',items:model.shells.map(s=>({id:`shell:${s.id}`,label:`S${s.id} · ${s.nodes.length} nodes`,detail:model.shellSections.find(p=>String(p.id)===s.sectionId)?.name??'Unassigned'}))},
    {id:'restraints',label:'Restraints',items:model.nodes.filter(n=>n.restraints.length).map(n=>({id:`restraint:${n.id}`,label:`Restraint · N${n.id}`,detail:n.restraints.join(', ')}))},
    {id:'constraints',label:'Constraints',items:model.constraints.map(c=>({id:`constraint:${c.id}`,label:c.name,detail:`${c.type} · ${c.nodes.length} nodes`}))},
    {id:'groups',label:'Groups',items:model.groups.map(g=>({id:`group:${g.id}`,label:g.name,detail:`${g.objects.length} objects`}))},
    {id:'patterns',label:'Load Patterns',items:model.patterns.map(p=>({id:`pattern:${p.id}`,label:p.name,detail:`${p.type} · SW ${p.selfWeight}`}))},
    {id:'loads',label:'Load Assignments',items:model.loads.map(l=>({id:`load:${l.id}`,label:`A${l.id} · ${l.target}`,detail:model.patterns.find(p=>p.id===l.patternId)?.name}))},
  ];
  const visualSelection=[...selection];
  selection.forEach(key=>{const[kind,id]=key.split(':');if(kind==='restraint')visualSelection.push(`node:${id}`);if(kind==='constraint')visualSelection.push(...(model.constraints.find(c=>c.id===Number(id))?.nodes??[]).map(id=>`node:${id}`));if(kind==='group')visualSelection.push(...(model.groups.find(g=>g.id===Number(id))?.objects??[]));if(kind==='load'){const target=model.loads.find(l=>l.id===Number(id))?.target;if(target)visualSelection.push(target);}});
  const changeWorkflow=(value:Workflow)=>{analysis.setOpen(false);setEditing(null);setWorkflow(value);if(!leftPanelOpen)dispatch(toggleLeftPanel());if(value==='Assign')setTool('select');};
  function chooseTool(value:DrawTool){if(locked && value!=='select')return;analysis.viewer.hide();analysis.setOpen(false);setEditing(null);setWorkflow('Draw');setTool(value);if(value!=='select')setSelection([]);if(!leftPanelOpen)dispatch(toggleLeftPanel());}
  function sendCommand(id:string){analysis.setOpen(false);
    if(id==='define.combinations'){setCombinationsOpen(true);return;}
    if(id.startsWith('assign.'))changeWorkflow('Assign');
    else if(id.startsWith('define.'))changeWorkflow('Define');
    setCommand(previous=>({id,serial:(previous?.serial??0)+1}));
  }
  function clearModel(){if(!window.confirm('Replace the current 3D model with an empty model? Export JSON first if you need a backup.'))return;commit(emptyModel());setSelection([]);setReadError('');chooseTool('select');}
  const sameKind=(kind:string)=>!!selection.length&&selection.every(key=>key.startsWith(`${kind}:`)&&hasObject(model,key));
  const canEdit=geometricSelection(model,selection),frameOnly=canEdit&&selection.every(key=>key.startsWith('frame:'));
  const commands:FEACommands={
    'file.server': { run: () => setServerOpen(true), disabled: analysis.busy },
    'file.importS2k': { run: () => { if (!s2kBlocked.current) s2kInput.current?.click(); }, disabled: s2kBlocked.current },
    'file.exportS2k': { run: exportS2kFile },
    'file.save': { run: () => { void navigate(analysis.save); }, disabled: analysis.busy || locked },
    'define.modal':{run:()=>{chooseTool('select');openModalDefinition('modes');}},
    'define.mass':{run:()=>{chooseTool('select');openModalDefinition('mass');}},
    'define.building':{run:()=>setBuildingOpen(true)},
    'analysis.open':{run:()=>{chooseTool('select');analysis.openAnalysis();}},
    'analysis.results':{run:analysis.openResults},
    ...Object.fromEntries((['move','multiple','split','combine'] as const).map(operation=>[`edit.${operation}`,{disabled:!canEdit||((operation==='split'||operation==='combine')&&!frameOnly)||(operation==='combine'&&selection.length<2),run:()=>{chooseTool('select');setEditing(operation);}}])),
    ...Object.fromEntries((['m','cm','mm'] as const).map(value=>[`units.${value}`,{run:()=>dispatch(setFeaCoordinateUnit(value)),checked:unit===value}])),
    'select':{run:()=>chooseTool('select')},'file.back':{run:()=>dispatch(setModelingMode('start'))},'file.new':{run:clearModel},'file.import':{run:()=>importInput.current?.click()},'file.export':{run:exportModel},
    'edit.undo':{disabled:!history.length,run:()=>{setEditing(null);setFuture(previous=>[{model,library},...previous]);restore(history[history.length-1]);setHistory(history.slice(0,-1));}},
    'edit.redo':{disabled:!future.length,run:()=>{setEditing(null);setHistory(previous=>[...previous,{model,library}]);restore(future[0]);setFuture(future.slice(1));}},
    'edit.delete':{run:deleteSelection,disabled:!selection.length},'edit.deselect':{run:()=>{setEditing(null);setSelection([]);},disabled:!selection.length},
    'view.fit':{run:()=>setFitVersion(v=>v+1)},'view.reset':{run:()=>{setView('ISO');setFitVersion(v=>v+1);}},
    ...Object.fromEntries((['ISO','XY','XZ','YZ'] as const).map(value=>[`view.${value}`,{run:()=>{setView(value);setFitVersion(v=>v+1);},checked:view===value}])),
    'view.grid':{run:()=>setShowGrid(v=>!v),checked:showGrid},'view.labels':{run:()=>setShowLabels(v=>!v),checked:showLabels},'view.assignments':{run:()=>setShowAssignments(v=>!v),checked:showAssignments},
    'view.left':{run:()=>dispatch(toggleLeftPanel()),checked:leftPanelOpen},'view.right':{run:()=>{if(narrow&&leftPanelOpen)dispatch(toggleLeftPanel());if(!rightPanelOpen)dispatch(toggleRightPanel());else if(!narrow)dispatch(toggleRightPanel());},checked:rightPanelOpen&&(!narrow||!leftPanelOpen)},
    'draw.node':{run:()=>chooseTool('node')},'draw.frame':{run:()=>chooseTool('frame')},'draw.area':{run:()=>chooseTool('shell')},
    ...Object.fromEntries(['areas','constraints','groups','patterns','cases','spectrum','history','combinations'].map(key=>[`define.${key}`,{run:()=>sendCommand(`define.${key}`)}])),
    ...Object.fromEntries((['restraints','constraints','frames','releases','areas','jointLoads','frameLoads','areaLoads'] as const).map(key=>[`assign.${key}`,{run:()=>sendCommand(`assign.${key}`),disabled:!sameKind(key==='restraints'||key==='constraints'||key==='jointLoads'?'node':key==='frames'||key==='releases'||key==='frameLoads'?'frame':'shell')}])),
    'assign.groups':{run:()=>sendCommand('assign.groups'),disabled:!selection.length||!selection.every(key=>hasObject(model,key))},
    'tools.check':{run:()=>{chooseTool('select');analysis.openAnalysis('check');}},
    ...(openAgent && { [structuralAgentAction]: { run: openAgent } }),
  };
  const currentCommands=useRef<FEACommands>({});
  const displayedModel=useMemo(()=>({...model,loads:model.loads.filter(load=>String(load.patternId)===displayPattern)}),[model,displayPattern]);
  const repeatDrawing=useDrawingCommandMemory({command:workflow==='Draw'&&tool!=='select'?tool:null,onCancel:stopDrawing,onRepeat:chooseTool});
  useDrawingKeys({tool:workflow==='Draw'?tool:'select',onFinishArea:finishDrawing,onCancel:stopDrawing});
  currentCommands.current=viewCommands(commands,post,locked);
  return <ModelEditScope readOnly={locked || post}><div className="flex flex-1 min-h-0 min-w-0 flex-col">
    <ServerModelDialog dimension={3} storageKey={storageKey} boundModel={analysis.session.binding?.model} open={serverOpen} onOpenChange={setServerOpen} blocked={analysis.busy} onLoad={async (loaded, signal) => {
      const restored = parseProject(loaded.revision.source_document);
      await analysis.restoreServerModel(loaded, signal, () => backupLocalWorkspace(localStorage, storageKey, readError ? undefined : analysisSource));
      const restoredLibrary = restored.library ?? defaultPropertyLibrary;
      snapshot.current = { model: restored.model, library: restoredLibrary };
      setModel(restored.model); dispatch(replacePropertyLibrary(restoredLibrary)); setHistory([]); setFuture([]);
      setReadError(''); setStorageError(''); setSelection([]); setEditing(null); setWorkflow('Draw'); setTool('select'); setDisplayPattern(''); setFitVersion(v => v + 1);
    }}/>
    <FEAChrome mode="3d" readOnly={post || locked} commands={Object.fromEntries(Object.entries(viewCommands(commands,post,locked)).map(([id,command])=>[id,{...command,run:()=>{if(id.startsWith('view.')||id.startsWith('units.')||id===structuralAgentAction)currentCommands.current[id]?.run();else navigate(()=>currentCommands.current[id]?.run());}}]))} selecting={workflow!=='Draw'||tool==='select'} leftOpen={leftPanelOpen} rightOpen={rightPanelOpen&&(!narrow||!leftPanelOpen)}>
      <WorkspaceViews patterns={model.patterns} patternId={displayPattern} onPattern={id=>{setDisplayPattern(id);setShowAssignments(true);}} analysis={analysis} onModel={()=>navigate(()=>analysis.exitResults())} onResults={()=>navigate(()=>{setEditing(null);setWorkflow('Draw');setTool('select');analysis.openResults();if(!leftPanelOpen)dispatch(toggleLeftPanel());if(!rightPanelOpen)dispatch(toggleRightPanel());})}/>
    </FEAChrome>
    {buildingOpen&&<BuildingDefinitionDialog model={model} onApply={commit} onClose={()=>setBuildingOpen(false)}/>}
      <input ref={s2kInput} aria-label="Import SAP2000 S2K" type="file" accept=".s2k,.$2k" className="hidden" onChange={event => {
        const file = event.currentTarget.files?.[0];
        event.currentTarget.value = '';
        if (file) void importS2kFile(file);
      }}/>
      <input ref={importInput} aria-label="Import 3D model JSON" type="file" accept=".json,application/json" className="hidden" onChange={async e=>{const file=e.target.files?.[0];e.target.value='';if(!file)return;try{const project=parseProject(await file.text());setEditing(null);commit(project.model,project.library?mergeProjectLibrary(library,project.library):library);setReadError('');setStorageError('');setSelection([]);setFitVersion(v=>v+1);}catch(error){setStorageError(`Import failed: ${(error as Error).message}`);}}}/>
    {modalDefinition&&<ModalDefinitionDialog key={modalDefinition} kind={modalDefinition} value={model.modalAnalysis} nodes={model.nodes.map(n=>`node:${n.id}`)} patterns={model.patterns.map(p=>({id:`pattern:${p.id}`,name:p.name}))} dimension={3} freeCloud={analysis.profile==='cloud'} disabled={analysis.busy||locked||post} staticCases={[...pDeltaCaseIds(model)]} onApply={value=>commit({...model,modalAnalysis:value})} onClose={()=>setModalDefinition(null)} onMass={()=>setModalDefinition('mass')}/>}
    <AnalysisPanel inputSupports={model.nodes.map(n=>({node_id:`node:${n.id}`,fixed_dofs:n.restraints}))} inputCases={[...pDeltaCaseIds(model)].map(id=>({id,kind:id.startsWith('combination:')?'linear_add':'linear_static'}))} modelCheckItems={checkItems.map(issue=>({message:issue.text,severity:issue.severity}))} modelCheckErrors={checkItems.some(issue=>issue.severity==='error')} selfWeightPatterns={model.patterns} resultTargets={{left:resultLeft,right:resultRight,bottom:resultBottom,onSelect:()=>{if(!leftPanelOpen)dispatch(toggleLeftPanel());}}} modelChecks={<ModelCheckSummary issues={checkItems.map(issue => ({ message: issue.text, severity: issue.severity, inspect: issue.objects.length ? () => { enterInspection(); select(issue.objects); } : undefined }))}/>} analysis={analysis} dimension={3} nonlinearCases={nonlinearCases} openLoadCases={()=>sendCommand('define.cases')} sourceShells={model.shells.map(shell=>{const section=model.shellSections.find(s=>String(s.id)===shell.sectionId);return {id:`shell:${shell.id}`,thickness:section?.thickness??NaN,formulation:section?.behavior??'',nodeCount:shell.nodes.length,modified:!!shell.stiffnessModifiers,openings:!!shell.openings?.length};})} directHistory={model.directHistory} applyDirectHistory={value=>commit({...model,directHistory:value})} materialStaticPath={model.materialStaticPath} applyMaterialStaticPath={value=>commit({...model,materialStaticPath:value})} unilateralAnalysis={model.unilateralAnalysis} applyUnilateralAnalysis={value=>commit({...model,unilateralAnalysis:value})} sourceFrames={model.frames.map(f=>`frame:${f.id}`)} historyDefinitions={model.historyDefinitions} applyHistoryDefinitions={value=>commit({...model,historyDefinitions:value})} spectrumDefinitions={model.spectrumDefinitions} applySpectrumDefinitions={value=>commit({...model,spectrumDefinitions:value})} modalInput={model.modalAnalysis} modalNodes={model.nodes.map(n=>`node:${n.id}`)} modalPatterns={model.patterns.map(p=>`pattern:${p.id}`)} meshEditor={<MeshPanel key={analysisSource} model={model} onApply={commit} analysis={analysis} onLocate={id=>{enterInspection();select([id]);}}/>} gravity={model.gravity} applyGravity={value=>commit({...model,gravity:value})} locateIssue={issue=>{const key=issueEntity(issue,analysis.revision?.canonical_model,analysisSource);if(key){enterInspection();select([key]);}}}/>
    <div className="flex flex-1 min-h-0">
      <ResizablePanel keepMounted isOpen={leftPanelOpen} defaultWidth={260} minWidth={190} maxWidth={440} side="left" storageKey="test-pdf:3d-left-panel-width" onCollapse={()=>{if(leftPanelOpen)dispatch(toggleLeftPanel());}} onExpand={()=>{if(!leftPanelOpen)dispatch(toggleLeftPanel());}}>
        <div ref={setResultLeft} hidden={!post} className="h-full overflow-y-auto"/><div hidden={post} className="h-full min-h-0 overflow-y-auto bg-editor-panel" aria-label="3D left panel">

          {!editing&&workflow==='Draw'&&tool==='select'&&!selection.length&&<p className="p-3 text-xs text-muted-foreground">Select an object to inspect.</p>}
          {editing&&<div className="p-3"><GeometryEditPanel key={editing} operation={editing} dimension={3} unit={unit} selectedCount={selection.length} onCancel={enterInspection} onApply={parameters=>{const result=editGeometry(model,selection,editing,parameters);commit(result.model);setSelection(result.selection);enterInspection();}}/></div>}
          {!editing&&workflow==='Draw'&&tool==='select'&&!!selection.length&&<div className="p-3" aria-label="Selected entity properties">
            {!!inspectionReturn.length&&<button className="mb-2 text-xs text-accent" onClick={()=>navigate(()=>{selectTargets(inspectionReturn,false);setInspectionReturn([]);})}>Back to previous object</button>}
            <ObjectInspector onDelete={deleteSelection} onAssignSection={()=>navigate(()=>sendCommand(selection[0]?.startsWith('frame:')?'assign.frames':'assign.areas'))} onAssignLoads={()=>navigate(()=>sendCommand(selection[0]?.startsWith('node:')?'assign.jointLoads':selection[0]?.startsWith('frame:')?'assign.frameLoads':'assign.areaLoads'))} key={`${selection.join(',')}:${history.length}:${future.length}`} model={model} selection={selection} onCommit={commit} onSelectNode={id=>navigate(()=>{selectTargets(['node:'+id],false);setInspectionReturn(selection);})}/>
          </div>}
          <div className={editing||workflow==='Draw'&&tool==='select'?'hidden':undefined}>
        <PreprocessorPanel onModalDefinition={kind=>{void navigate(()=>openModalDefinition(kind));}} onAreaCreated={()=>{setWorkflow('Draw');setTool('select');}} command={workflow==='Define'||workflow==='Assign'?command:undefined} drawEvent={drawEvent} consumeDrawEvent={serial=>{if(serial<=consumedDrawEvent.current)return false;consumedDrawEvent.current=serial;return true;}} model={model} selection={selection} workflow={workflow} tool={tool} onTool={value=>{chooseTool(value);setActiveTab('structure');if(!rightPanelOpen)dispatch(toggleRightPanel());}} onCommit={commit} onSelect={select}/>
          </div>
        </div>
      </ResizablePanel>
      <ThreeViewport focusRef={focusViewport} postprocessing={post} drawingKind={!post&&workflow==='Draw'&&tool==='frame'?'frame':workflow==='Draw'&&tool==='shell'?'area':undefined} drawingNodes={selection.filter(key=>key.startsWith('node:')).map(key=>Number(key.split(':')[1]))} nodePickingOnly={!post&&workflow==='Draw'&&(tool==='frame'||tool==='shell')} showGrid={showGrid} onDrawingContextMenu={post || locked?undefined:repeatDrawing} model={displayedModel} selected={visualSelection} onPick={(key,multi)=>{if(post)return;if(workflow==='Draw'&&(tool==='frame'||tool==='shell')){if(key?.startsWith('node:'))selectFromTree([key],multi);return;}if(key)selectFromTree([key],multi);else if(!multi)select([]);}} fitVersion={fitVersion} view={view} showLabels={showLabels} showAssignments={showAssignments} spectrumMap={post?(analysis.spectrum.map ?? null):null} spectrumProbe={analysis.spectrum.mapProbe?.channel.entity_id ?? null} onSpectrumProbe={id=>{void analysis.spectrum.probeMap(id);}} pdeltaMember={post?(analysis.pdelta.memberScene):null} pdeltaDeformation={post?(analysis.pdelta.deformationScene):null} directMotion={post?(analysis.directHistory.motionScene):null} modalViewer={post?analysis.modalViewer:undefined} resultScene={post?(analysis.viewer.scene):null} resultProbe={analysis.viewer.probe} oldResult={analysis.oldResult} onResultProbe={row=>{void analysis.viewer.select(row);if(!leftPanelOpen)dispatch(toggleLeftPanel());}}/>
      <ResizablePanel keepMounted isOpen={rightPanelOpen&&(!narrow||!leftPanelOpen)} defaultWidth={300} minWidth={220} maxWidth={480} side="right" storageKey="test-pdf:3d-right-panel-width" onCollapse={()=>{if(rightPanelOpen)dispatch(toggleRightPanel());}} onExpand={()=>{if(narrow&&leftPanelOpen)dispatch(toggleLeftPanel());if(!rightPanelOpen)dispatch(toggleRightPanel());}}>
        <div ref={setResultRight} hidden={!post} className="h-full overflow-y-auto"/><div hidden={post} className="h-full"><InspectorPanel definitionUsage={(kind,id)=>({snapshots:0,live:model.frames.filter(frame=>kind==='section'?frame.sectionId===id:library.sections.find(section=>section.id===frame.sectionId)?.materialId===id).length+(kind==='material'?model.shells.filter(shell=>model.shellSections.find(section=>String(section.id)===shell.sectionId)?.materialId===id).length:0)})} propertiesContent={<StructureTree branches={[{id:'shell-sections',label:'Shell Sections',items:model.shellSections.map(section=>({id:String(section.id),label:section.name,detail:`${section.thickness} m`}))}]} selected={[]} onSelect={()=>sendCommand('define.areas')} onInspect={()=>sendCommand('define.areas')}/>} showStorey={false} requestedTab={activeTab} onTabChange={setActiveTab} structureContent={<>
          <h2 className="mb-2 text-sm font-semibold">Structural Model</h2>
          <StructureTree branches={branches} selected={selection} onSelect={selectFromTree} onInspect={()=>navigate(inspectSelection)}/>
          <div className="mt-3 flex flex-wrap gap-2"><Button size="sm" variant="outline" disabled={!selection.length} onClick={()=>navigate(inspectSelection)}>Inspect Selection</Button><Button size="sm" variant="outline" disabled={locked || !selection.length} onClick={()=>changeWorkflow('Assign')}>Assign...</Button></div>
          {selection.length===1&&selection[0].startsWith('group:')&&<Button className="mt-2" size="sm" variant="outline" onClick={()=>{enterInspection();select(model.groups.find(g=>`group:${g.id}`===selection[0])?.objects??[]);}}>Select Group Objects</Button>}
        </>}/></div>
      </ResizablePanel>
    </div>
    {combinationsOpen&&<LoadCombinationsDialog combinations={model.combinations??[]} cases={model.loadCases.filter(item=>item.type!=='Nonlinear Static')} onClose={()=>setCombinationsOpen(false)} onCommit={combinations=>commit({...model,combinations})}/>}
    <div ref={setResultBottom} hidden={!post||!!analysis.overview} className="max-h-[35dvh] shrink-0 overflow-auto border-t"/>
    <footer role="status" className="h-8 flex items-center justify-between px-3 bg-editor-toolbar border-t border-border text-xs text-muted-foreground shrink-0 gap-3">
      <span className="truncate">{readError||storageError||`${!post&&workflow==='Draw'?tool:workflow} · ${selection.length} selected · kN, ${unit} · ${!post&&workflow==='Draw'&&tool!=='select'?'Existing nodes only; frames chain; Enter closes shells; right-click exits.':'Saved locally'}`}</span>
      <div className="flex items-center gap-2 shrink-0"><select aria-label="View orientation" className="rounded border bg-background text-xs" value={view} onChange={e=>setView(e.target.value as typeof view)}>{['ISO','XY','XZ','YZ'].map(value=><option key={value}>{value}</option>)}</select><button onClick={()=>setFitVersion(v=>v+1)}>Fit View</button><button onClick={()=>{if(document.fullscreenElement)document.exitFullscreen();else document.documentElement.requestFullscreen().catch(()=>setStorageError('Fullscreen is unavailable.'));}}>Fullscreen</button></div>
    </footer>
  </div></ModelEditScope>;
}
