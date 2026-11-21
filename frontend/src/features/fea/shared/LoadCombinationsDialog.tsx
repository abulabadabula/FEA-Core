import { useState } from 'react';
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/dialog';
import { Button } from '@/components/ui/button';
import { validateCombinations, type LoadCombination } from './combinations';

const input = 'w-full rounded border bg-background px-2 py-1.5 text-xs';
export function LoadCombinationsDialog({ combinations, cases, onCommit, onClose }: {
  combinations: LoadCombination[]; cases: { id: number; name: string }[];
  onCommit: (value: LoadCombination[]) => void; onClose: () => void;
}) {
  const [id, setId] = useState(0), [name, setName] = useState('');
  const [method, setMethod] = useState<LoadCombination['method']>('Linear Add');
  const [rows, setRows] = useState<LoadCombination['cases']>([]);
  const [error, setError] = useState('');
  function choose(value: number) {
    const item = combinations.find(c => c.id === value);
    setId(value); setName(item?.name ?? ''); setMethod(item?.method ?? 'Linear Add'); setRows(item ? structuredClone(item.cases) : []); setError('');
  }
  function apply(next: LoadCombination[]) {
    try { validateCombinations(next, cases); onCommit(next); setError('Saved.'); return true; } catch (e) { setError((e as Error).message); return false; }
  }
  return <Dialog open onOpenChange={open => { if (!open) onClose(); }}><DialogContent className="max-h-[85vh] overflow-y-auto"><DialogTitle>Load Combinations</DialogTitle><DialogDescription>Combine named load cases with scale factors.</DialogDescription>
    <label className="text-xs">Definition<select aria-label="Load combination definition" className={input} value={id} onChange={e => choose(Number(e.target.value))}><option value={0}>New combination</option>{combinations.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}</select></label>
    <label className="text-xs">Name<input aria-label="Combination name" className={input} value={name} onChange={e => setName(e.target.value)} /></label>
    <label className="text-xs">Method<select aria-label="Combination method" className={input} value={method} onChange={e => setMethod(e.target.value as typeof method)}><option>Linear Add</option><option>Envelope</option></select></label>
    {rows.map((row, index) => <div key={index} className="grid grid-cols-[1fr_100px_auto] gap-2"><select aria-label={`Combination case ${index + 1}`} className={input} value={row.caseId} onChange={e => setRows(rows.map((r, i) => i === index ? { ...r, caseId: Number(e.target.value) } : r))}><option value={0}>Choose load case</option>{cases.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}</select><input aria-label={`Combination factor ${index + 1}`} className={input} type="number" step="any" value={Number.isNaN(row.factor) ? '' : row.factor} onChange={e => setRows(rows.map((r, i) => i === index ? { ...r, factor: e.target.value === '' ? NaN : Number(e.target.value) } : r))} /><Button variant="outline" onClick={() => setRows(rows.filter((_, i) => i !== index))}>Remove</Button></div>)}
    <Button variant="outline" disabled={!cases.length} onClick={() => setRows([...rows, { caseId: cases.find(c => !rows.some(r => r.caseId === c.id))?.id ?? 0, factor: 1 }])}>Add Load Case</Button>
    {!cases.length && <p className="text-xs text-muted-foreground">Define a load case first.</p>}
    <div className="flex gap-2"><Button onClick={() => { const value = { id: id || Math.max(0, ...combinations.map(c => c.id)) + 1, name: name.trim(), method, cases: rows }; if (apply([...combinations.filter(c => c.id !== id), value])) setId(value.id); }}>Save Combination</Button><Button variant="outline" disabled={!id} onClick={() => { if (apply(combinations.filter(c => c.id !== id))) choose(0); }}>Delete</Button></div>
    {error && <p role="status" className="text-xs">{error}</p>}
  </DialogContent></Dialog>;
}
