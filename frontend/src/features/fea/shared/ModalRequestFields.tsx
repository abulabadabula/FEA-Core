import { Button } from '@/components/ui/button';
import type { ModalDraft } from '@/lib/backend/modalPlan';

type Props = { freeCloud?: boolean; draft: ModalDraft; onChange: (value: ModalDraft) => void; onApply: () => void; changed: boolean; error: string; disabled: boolean; nodes: string[]; patterns: string[] };
export function ModalRequestFields({ draft, onChange, onApply, changed, error, disabled, nodes, patterns, freeCloud = false }: Props) {
  const field = (key: keyof ModalDraft, value: string | boolean) => onChange({ ...draft, [key]: value });
  return <fieldset disabled={disabled} aria-label="Modal request inputs" className="space-y-2 rounded border p-2">
    <legend>Explicit modal request</legend>
    <label className="block">Modal method and version<select aria-label="Modal method and version" className="w-full rounded border bg-background p-1" value={draft.method} onChange={e => field('method', e.target.value)}><option value="">Dense legacy default (method omitted)</option><option value="reciprocal_symmetric_dense/1">Dense reciprocal / version 1</option><option value="reciprocal_sparse_coordinate/1" disabled={freeCloud}>Sparse coordinate-mass reciprocal / version 1</option></select></label>
    <label className="block">Independent verification<select aria-label="Modal verification and version" className="w-full rounded border bg-background p-1" value={draft.verification} onChange={e => field('verification', e.target.value)}><option value="">Dense spectral (legacy default)</option><option value="dense_spectral/1">Dense spectral / version 1</option><option value="sparse_inertia/1" disabled={freeCloud || draft.method !== 'reciprocal_sparse_coordinate/1'}>Sparse inertia / version 1 (experimental)</option></select></label>
    {draft.verification === 'sparse_inertia/1' && <p role="note">Sparse verification allows at most 32 requested modes and 67 factorizations. Inertia uncertainty, unsupported mass ranges or storage/work excess refuse the result. Shape, residual, orthogonality and mass checks remain required; there is no dense fallback.</p>}
    <p>Normalization: maximum global translation equals +1 (translations 1, rotations 1/m). This is the supported fixed normalization.</p>
    <label className="block">Modal case ID<input aria-label="Modal case ID" className="w-full rounded border bg-background p-1" value={draft.caseId} onChange={e => field('caseId', e.target.value)}/></label>
    <label className="block">Mode count<input aria-label="Modal mode count" type="number" min={1} max={freeCloud?6:256} className="w-full rounded border bg-background p-1" value={draft.modes} onChange={e => field('modes', e.target.value)}/></label>
    <label className="block">Reduced DOF budget<input aria-label="Modal reduced DOF budget" type="number" min={1} max={freeCloud?600:1200} className="w-full rounded border bg-background p-1" value={draft.budget} onChange={e => field('budget', e.target.value)}/></label>
    <label className="block"><input type="checkbox" checked={draft.selfMass} onChange={e => field('selfMass', e.target.checked)}/> Element self mass from explicit material density</label>
    <label className="block">Concentrated modal masses (one node ID, kg per line)<textarea aria-label="Concentrated modal masses" className="w-full rounded border bg-background p-1" rows={3} value={draft.nodal} onChange={e => field('nodal', e.target.value)}/></label>
    <p className="break-all">Node IDs: {nodes.slice(0, 20).join(', ')}{nodes.length > 20 ? ' …' : ''}</p>
    <details><summary>Load-derived mass</summary>
      <p>Select explicit load patterns, positive factors, global unit projection and gravity in SI. No gravity or mass is inferred from a static case.</p>
      <label className="block">Mass load patterns (one pattern ID, factor per line)<textarea aria-label="Modal mass load patterns" className="w-full rounded border bg-background p-1" rows={2} value={draft.patterns} onChange={e => field('patterns', e.target.value)}/></label>
      <p className="break-all">Pattern IDs: {patterns.join(', ')}</p>
      <label className="block">Global unit projection (X, Y, Z)<input aria-label="Modal mass projection" className="w-full rounded border bg-background p-1" value={draft.projection} onChange={e => field('projection', e.target.value)}/></label>
      <label className="block">Gravity (m/s²)<input aria-label="Modal mass gravity" className="w-full rounded border bg-background p-1" value={draft.gravity} onChange={e => field('gravity', e.target.value)}/></label>
    </details>
    <details open={draft.coverageEnabled}><summary>Modal mass coverage criterion</summary>
      <label className="block"><input type="checkbox" checked={draft.coverageEnabled} onChange={e => field('coverageEnabled', e.target.checked)}/> Require an explicit accessible mass criterion</label>
      {draft.coverageEnabled && <>
        <label className="block">Global directions (UX, UY, UZ)<input aria-label="Modal coverage directions" className="w-full rounded border bg-background p-1" value={draft.coverageDirections} onChange={e => field('coverageDirections', e.target.value)}/></label>
        <label className="block">Minimum captured / accessible mass ratio (0–1)<input aria-label="Modal minimum mass ratio" type="number" min={0} max={1} step="any" className="w-full rounded border bg-background p-1" value={draft.coverageRatio} onChange={e => field('coverageRatio', e.target.value)}/></label>
        <label className="block">If a direction is insufficient or unavailable<select aria-label="Modal insufficient mass action" className="w-full rounded border bg-background p-1" value={draft.coverageAction} onChange={e => field('coverageAction', e.target.value)}><option value="">Choose warn or reject</option><option value="warn">Publish with a coverage warning</option><option value="reject">Reject publication</option></select></label>
      </>}
      <p>No coverage threshold is inferred. Unavailable excitation directions cannot meet a criterion. Increasing mode count requires a new reviewed plan; complete repeated-root groups remain required.</p>
    </details>
    {freeCloud?<p>Free cloud: at most 6 modes and 600 reduced DOFs; one explicit 2D/3D modal case, dense solving and independent dense verification, 30 seconds / 512 MiB / 1 MiB. Shares existing static quotas.</p>:<p>Default 600, maximum 1200 reduced DOFs; at most 6000 physical DOFs, 2000 elements, 32 compiled static cases and 256 modes. Repeated eigenvalue groups must be requested completely.</p>}
    {draft.method === 'reciprocal_sparse_coordinate/1' && <p role="note">Sparse requires at least 4 reduced DOFs and fewer than n−1 requested modes. Physical factor columns are limited to 2400; assembly/admission storage budgets are at most 200000 entries, with separate factor-fill and reconstruction limits. Dependent active mass directions, unresolved stability/frequency bounds and nonconvergence are refused. Verification is selected explicitly; model limits are unchanged. Failure never switches methods.</p>}
    <p>Homogeneous supports only. Unsupported formulations, dynamic cases and spectrum/time history are rejected during review. Mechanisms and invalid numerical results cannot be published. An approved mesh retains its frozen compiler policy.</p>
    {error && <p role="alert">{error}</p>}
    {changed && <p role="status">Apply these inputs, then use Run Analysis to save, review and submit.</p>}
    <Button size="sm" variant="outline" disabled={disabled || !changed || !!error} onClick={onApply}>Apply modal request</Button>
  </fieldset>;
}
