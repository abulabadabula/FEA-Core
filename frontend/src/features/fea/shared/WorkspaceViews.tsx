import type { FEAAnalysis } from './useFEAAnalysis';
import type { FEACommands } from './menuConfig';
import { useEffect, useState } from 'react';
import { ModelLockControls } from './ModelLockControls';

export function useNarrowWorkspace() {
  const [narrow,setNarrow]=useState(()=>window.matchMedia('(max-width: 900px)').matches);
  useEffect(()=>{
    const media=window.matchMedia('(max-width: 900px)');
    const update=()=>setNarrow(media.matches);
    media.addEventListener('change',update);
    return()=>media.removeEventListener('change',update);
  },[]);
  return narrow;
}

export function viewCommands(commands: FEACommands, postprocessing: boolean, locked = false): FEACommands {
  if (!postprocessing && !locked) return commands;
  return Object.fromEntries(Object.entries(commands).map(([key,value])=>[
    key, /^(edit\.|draw\.|define\.|assign\.|file\.(new|import|save)$)/.test(key) || postprocessing && key === 'file.server'
      ? { ...value, disabled: true, run: () => {} } : value,
  ]));
}
export function WorkspaceViews({analysis,onModel,onResults,patterns,patternId,onPattern}: {
  analysis:FEAAnalysis;onModel:()=>void;onResults:()=>void;
  patterns?:{id:number;name:string}[];patternId?:string;onPattern?:(id:string)=>void;
}) {
  const revision=analysis.directHistory.motionScene?.revisionId??analysis.pdelta.memberScene?.revisionId??analysis.pdelta.deformationScene?.revisionId??analysis.spectrum.map?.revisionId??analysis.modalViewer.geometry?.revisionId??analysis.overview?.revision_id;
  const resultStatus = `${analysis.oldResult ? 'Historical result · ' : ''}${revision ?? analysis.job?.state ?? 'Select a completed job to view results'}`;
  return <div role="group" className="flex min-w-0 flex-1 items-center gap-2 whitespace-nowrap text-xs" aria-label="Workspace views">
    <button type="button" aria-pressed={!analysis.postprocessing} className="h-8 shrink-0 rounded border px-2 aria-pressed:bg-editor-active" onClick={onModel}>Preprocessing</button>
    <button type="button" aria-pressed={analysis.postprocessing} disabled={!!analysis.modelLock && !analysis.modelLock.hasResults} className="h-8 shrink-0 rounded border px-2 aria-pressed:bg-editor-active disabled:opacity-40" onClick={onResults}>Postprocessing</button>
    <ModelLockControls analysis={analysis}/>
    {analysis.postprocessing&&<span role="status" title={resultStatus} className="min-w-0 truncate">{resultStatus}</span>}
    {!analysis.postprocessing&&analysis.job?.state==='succeeded'&&<button className="shrink-0 text-accent" onClick={onResults}>Analysis complete · View results</button>}
    {!analysis.postprocessing&&patterns&&<label className="ml-auto flex shrink-0 items-center gap-2">Load pattern<select aria-label="Displayed load pattern" className="h-8 max-w-48 rounded border bg-background p-1" value={patternId} onChange={event=>onPattern?.(event.target.value)}><option value="">Hide loads</option>{patterns.map(pattern=><option key={pattern.id} value={pattern.id}>{pattern.name}</option>)}</select></label>}
  </div>;
}
