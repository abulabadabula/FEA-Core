import { useState } from 'react';
import { useAppSelector } from '@/app/store/hooks';
import { Button } from '@/components/ui/button';
import { defaultDefinitions2D, type Load2D } from './definitions';
import { nextId, type Model2D, type Selection2D } from './model';

export type Assignment2D = 'restraints' | 'frames' | 'areas' | 'jointLoads' | 'frameLoads' | 'areaLoads';
const style = 'w-full rounded border bg-background px-2 py-1.5 text-xs';
export function TwoAssignmentPanel({ kind, model, selection, onCommit }: {
  kind: Assignment2D; model: Model2D; selection: Selection2D[]; onCommit: (m: Model2D) => void;
}) {
  const library = useAppSelector(s => s.properties);
  const definitions = model.definitions ?? defaultDefinitions2D();
  const [section, setSection] = useState(''), [pattern, setPattern] = useState(String(definitions.patterns[0]?.id ?? ''));
  const [values, setValues] = useState([0, 0, 0]);
  const [restraints, setRestraints] = useState({ ux: true, uy: true, rz: false });
  const [message, setMessage] = useState('');
  const expected = kind === 'restraints' || kind === 'jointLoads' ? 'node' : kind === 'frames' || kind === 'frameLoads' ? 'frame' : 'area';
  const compatible = !!selection.length && selection.every(s => s.type === expected);
  function apply() {
    try {
      if (!compatible) throw new Error(`Select only ${expected} objects for this assignment.`);
      const next = structuredClone(model), ids = selection.map(s => s.id);
      if (kind === 'restraints') next.nodes.forEach(n => { if (ids.includes(n.id)) n.restraints = { ...restraints }; });
      else if (kind === 'frames') {
        const value = library.sections.find(s => s.id === section); if (!value) throw new Error('Choose a frame section.');
        const material = library.materials.find(m => m.id === value.materialId); if (!material) throw new Error('Section material is missing.');
        next.frames.forEach(f => { if (ids.includes(f.id)) Object.assign(f, { E: material.youngsModulus * 1000, A: value.area / 1e6, I: value.Ix / 1e12 }); });
      } else if (kind === 'areas') {
        const value = definitions.areaSections.find(s => String(s.id) === section); if (!value) throw new Error('Define and choose an area section first.');
        next.areas.forEach(a => { if (ids.includes(a.id)) Object.assign(a, { E: value.E, nu: value.nu, thickness: value.thickness, behavior: value.behavior }); });
      } else {
        if (!values.every(Number.isFinite)) throw new Error('Load components must be finite numbers.');
        if (!definitions.patterns.some(p => p.id === Number(pattern))) throw new Error('Choose a load pattern.');
        next.loads ??= [];
        for (const item of selection) {
          const target = `${item.type}:${item.id}` as const;
          const existing: Load2D | undefined = next.loads.find(l => l.target === target && l.patternId === Number(pattern));
          const load: Load2D = { id: existing?.id ?? nextId(next.loads), target, patternId: Number(pattern), values: [...values] as [number, number, number] };
          if (kind !== 'jointLoads') load.values[2] = 0;
          next.loads = [...next.loads.filter(l => l.id !== existing?.id), load];
        }
      }
      onCommit(next); setMessage('Assignments applied.');
    } catch (e) { setMessage((e as Error).message); }
  }
  const title = { restraints: 'Joint Restraints', frames: 'Frame Sections', areas: 'Area Sections', jointLoads: 'Joint Loads', frameLoads: 'Frame Uniform Loads', areaLoads: 'Area Body Forces' }[kind];
  return <section className="space-y-3" aria-label="2D assignment inputs"><h3 className="text-sm font-semibold">{title}</h3><p className="text-xs">{selection.length} selected</p>
    {!compatible && <p className="text-xs text-muted-foreground">Select only {expected} objects in the canvas or tree.</p>}
    {kind === 'restraints' && <>{(['ux', 'uy', 'rz'] as const).map(dof => <label key={dof} className="flex gap-2 text-xs"><input type="checkbox" checked={restraints[dof]} onChange={e => setRestraints({ ...restraints, [dof]: e.target.checked })} />{dof.toUpperCase()}</label>)}</>}
    {(kind === 'frames' || kind === 'areas') && <select aria-label="Assigned section" className={style} value={section} onChange={e => setSection(e.target.value)}><option value="">Choose section</option>{(kind === 'frames' ? library.sections : definitions.areaSections).map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</select>}
    {kind.endsWith('Loads') && <><label className="text-xs">Load pattern<select aria-label="Assigned load pattern" className={style} value={pattern} onChange={e => setPattern(e.target.value)}>{definitions.patterns.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label><p className="text-[10px] text-muted-foreground">Global XY axes. {kind === 'jointLoads' ? 'Forces: kN; moment: kN·m.' : kind === 'frameLoads' ? 'Uniform line loads: kN/m.' : 'In-plane body forces: kN/m³.'}</p>{values.slice(0, kind === 'jointLoads' ? 3 : 2).map((v, i) => <label key={i} className="text-xs">{['FX / qX / bX', 'FY / qY / bY', 'MZ'][i]}<input aria-label={`Planar load component ${i + 1}`} className={style} type="number" step="any" value={Number.isNaN(v) ? '' : v} onChange={e => setValues(values.map((n, j) => i === j ? e.target.value === '' ? NaN : Number(e.target.value) : n))} /></label>)}</>}
    <Button size="sm" disabled={!compatible} onClick={apply}>Apply to Selection</Button>{message && <p role="status" className="text-xs">{message}</p>}
  </section>;
}
