import { useEffect, useRef, useState } from 'react';
import { useRoute } from 'wouter';
import { useAuth } from '@/contexts/AuthContext';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { analysisErrorFeedback } from '@/lib/backend/errorFeedback';
import type { Branch, StoredModel } from '@/lib/backend/contracts';
import { checkServerBranches, checkServerModels, checkServerRevision, SERVER_MODEL_PAGE_SIZE, type LoadedServerModel } from '@/lib/backend/serverModels';

export function ServerModelDialog({ dimension, open, onOpenChange, onLoad, blocked, storageKey, boundModel }: {
  dimension: 2 | 3; open: boolean; onOpenChange: (open: boolean) => void;
  onLoad: (loaded: LoadedServerModel, signal: AbortSignal) => void | Promise<void>; blocked: boolean; storageKey: string; boundModel?: StoredModel;
}) {
  const { api, user, tenantId, profile } = useAuth();
  const [, params] = useRoute('/editor/:projectId');
  const project = params?.projectId ?? '';
  const scope = `${user?.id}:${tenantId}:${project}:${dimension}`;
  const current = useRef({ scope, open }); current.current = { scope, open };
  const lifetime = useRef<AbortController | null>(null);
  const [models, setModels] = useState<StoredModel[]>([]);
  const [model, setModel] = useState<StoredModel | null>(null);
  const [branches, setBranches] = useState<Branch[]>([]);
  const [branchId, setBranchId] = useState('');
  const [offset, setOffset] = useState(0);
  const [more, setMore] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [hasBackup, setHasBackup] = useState(false);
  function active(signal: AbortSignal) { return !signal.aborted && current.current.open && current.current.scope === scope; }
  const boundModelRef = useRef(boundModel);
  boundModelRef.current = boundModel;

  async function readBranches(selected: StoredModel, signal: AbortSignal) {
    setModel(selected); setBranches([]); setBranchId('');
    const values = checkServerBranches(await api.branches(project, selected.model_id, signal), selected);
    if (active(signal)) {
      setBranches(values);
      setBranchId(values.find(b => b.name === 'main' && b.head_revision_id)?.branch_id ?? values.find(b => b.head_revision_id)?.branch_id ?? '');
    }
  }

  function report(failure: unknown) {
    const code = failure instanceof Error ? failure.message : 'SERVER_MODEL_READ_FAILED';
    if (['CLEAR_BATCH_BEFORE_LOADING_MODEL', 'BATCH_RESOLVE_CURRENT_TASK_FIRST', 'RESOLVE_CURRENT_TASK_BEFORE_LOADING_MODEL'].includes(code)) {
      setError('A saved analysis task still needs to finish or be cancelled before the workspace can be replaced. Choose Keep current local draft, then open Analyze → Run Analysis to check the existing task.');
      return;
    }
    setError(code === 'IDENTITY_UNAVAILABLE' ? analysisErrorFeedback(code) : code);
  }
  useEffect(() => {
    if (!open || !project || !user) return;
    const currentModel = boundModelRef.current;
    const boundId = currentModel?.project_id === project && currentModel.dimension === dimension ? currentModel.model_id : undefined;
    const controller = new AbortController(); lifetime.current = controller;
    setModels([]); setModel(null); setBranches([]); setBranchId(''); setError(''); setMore(false); setOffset(0); setBusy(true);
    try { setHasBackup(localStorage.getItem(storageKey + ':before-server-load') !== null); } catch { setHasBackup(false); }
    void api.models(project, 0, controller.signal).then(async page => {
      const checked = checkServerModels(page, project);
      if (!active(controller.signal)) return;
      const bound = checked.find(m => m.model_id === boundId && m.dimension === dimension)
        ?? (boundId && currentModel?.model_id === boundId ? checkServerModels([currentModel], project)[0] : undefined);
      const selected = bound ?? checked.find(m => m.dimension === dimension);
      setModels(bound && !checked.includes(bound) ? [bound, ...checked] : checked);
      setOffset(page.length); setMore(page.length === SERVER_MODEL_PAGE_SIZE);
      if (selected) await readBranches(selected, controller.signal);
    }).catch(failure => { if (active(controller.signal)) report(failure); })
      .finally(() => { if (active(controller.signal)) setBusy(false); });
    return () => { controller.abort(); if (lifetime.current === controller) lifetime.current = null; };
  }, [open, api, scope, project, storageKey, dimension]);
  function downloadBackup() {
    try {
      const text = localStorage.getItem(storageKey + ':before-server-load');
      if (text === null || new TextEncoder().encode(text).length > 4_194_304) throw new Error('LOCAL_MODEL_BACKUP_UNAVAILABLE');
      const url = URL.createObjectURL(new Blob([text], { type: 'application/json' }));
      const link = document.createElement('a'); link.href = url; link.download = `fea${dimension}d-before-server-load.json`; link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (failure) { report(failure); }
  }
  function close(value: boolean) {
    if (!value) lifetime.current?.abort();
    onOpenChange(value);
  }
  async function selectModel(id: string) {
    const selected = models.find(m => m.model_id === id && m.dimension === dimension);
    const signal = lifetime.current?.signal;
    if (!selected || !signal || !active(signal) || busy) return;
    setBusy(true); setError('');
    try { await readBranches(selected, signal); } catch (failure) { if (active(signal)) report(failure); }
    finally { if (active(signal)) setBusy(false); }
  }
  async function moreModels() {
    const signal = lifetime.current?.signal;
    if (!signal || !active(signal) || busy) return;
    setBusy(true); setError('');
    try {
      const page = checkServerModels(await api.models(project, offset, signal), project);
      if (!active(signal)) return;
      setModels(previous => [...previous, ...page.filter(m => !previous.some(p => p.model_id === m.model_id))]);
      setOffset(offset + page.length); setMore(page.length === SERVER_MODEL_PAGE_SIZE);
      const selected = page.find(m => m.dimension === dimension);
      if (!model && selected) await readBranches(selected, signal);
    } catch (failure) { if (active(signal)) report(failure); }
    finally { if (active(signal)) setBusy(false); }
  }
  async function load() {
    const branch = branches.find(b => b.branch_id === branchId), signal = lifetime.current?.signal;
    if (!model || !branch?.head_revision_id || busy || blocked || !signal || !active(signal)) return;
    setBusy(true); setError('');
    try {
      const revision = await api.revision(project, branch.head_revision_id, signal);
      const loaded = await checkServerRevision(project, dimension, model, branch, revision);
      if (!active(signal)) return;
      await onLoad(loaded, signal);
      if (active(signal)) close(false);
    } catch (failure) { if (active(signal)) report(failure); }
    finally { if (active(signal)) setBusy(false); }
  }
  const visible = models.filter(m => m.dimension === dimension);
  return <Dialog open={open} onOpenChange={close}><DialogContent className="max-h-[90dvh] overflow-y-auto"><DialogHeader><DialogTitle>Open saved {dimension}D model</DialogTitle></DialogHeader>
    <p className="text-sm">Models saved with Save revision are available on other devices. Editing alone saves only in this browser. Choose a server model and branch to load its latest saved revision.</p>
    {error && <p role="alert" className="break-words text-sm text-destructive">{error} · Close and reopen to retry. Your current model has not been replaced.</p>}
    {busy && <p role="status">Reading saved model…</p>}
    <label className="space-y-1 text-sm">Server model<select aria-label="Server model" className="block w-full rounded border bg-background p-2" value={model?.model_id ?? ''} disabled={busy} onChange={event => void selectModel(event.target.value)}><option value="" disabled>Choose a saved model</option>{visible.map(m => <option key={m.model_id} value={m.model_id}>{m.name} · {m.model_id.slice(0, 8)}</option>)}</select></label>
    {!busy && !visible.length && <p className="text-sm">No {dimension}D models on this page. {more ? 'Load more models to continue searching.' : 'If this project has never saved a revision, its draft may exist only on the original computer.'}</p>}
    {more && <Button variant="outline" disabled={busy} onClick={() => void moreModels()}>Load more models</Button>}
    {model && <label className="space-y-1 text-sm">Branch<select aria-label="Saved model branch" className="block w-full rounded border bg-background p-2" value={branchId} disabled={busy} onChange={event => setBranchId(event.target.value)}><option value="">Choose a branch</option>{branches.map(b => <option key={b.branch_id} value={b.branch_id} disabled={!b.head_revision_id}>{b.name} · {b.head_revision_id?.slice(0, 8) ?? 'No saved revision'}</option>)}</select></label>}
    <p className="text-xs text-muted-foreground">Loading replaces the workspace and keeps one local backup of the previous draft.</p>
    <div className="flex flex-wrap gap-2"><Button disabled={busy || blocked || !branchId} onClick={() => void load()}>Load saved revision</Button><Button variant="outline" onClick={() => close(false)}>Keep current local draft</Button></div>
    {hasBackup && <Button variant="outline" onClick={downloadBackup}>Download previous local draft</Button>}
    <p className="text-xs text-muted-foreground">{profile === 'cloud' && 'Opening a saved model clears its interrupted runs and their results when the server confirms they can be stopped. '}A later Save revision continues on the selected branch with the server’s concurrency check.</p>
  </DialogContent></Dialog>;
}
