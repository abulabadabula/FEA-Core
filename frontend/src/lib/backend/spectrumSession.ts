import type { SpectrumSubmission } from './contracts';

type Store = Pick<Storage, 'getItem' | 'setItem'>;
export type SpectrumDraft = { text: string; wall: string; memory: string; jobId: string };
export type SpectrumPending = { version: 1; scope: string; body: string; key: string; jobId: string | null; attempted?: boolean; rejected?: boolean };
const bytes = (text: string) => new TextEncoder().encode(text).length;
const uuid = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i;
export const emptySpectrumDraft = (): SpectrumDraft => ({ text: '', wall: '', memory: '', jobId: '' });

export function readSpectrumDraft(store: Store, scope: string): SpectrumDraft {
  const text = store.getItem(scope + ':draft');
  if (!text) return emptySpectrumDraft();
  if (bytes(text) > 1049600) throw new Error('SPECTRUM_DRAFT_INVALID');
  const value = JSON.parse(text);
  if (value.version !== 1 || value.scope !== scope || !value.draft || Object.keys(emptySpectrumDraft()).some(k => typeof value.draft[k] !== 'string') || bytes(value.draft.text) > 1048576 || value.draft.wall.length > 16 || value.draft.memory.length > 16 || value.draft.jobId.length > 128) throw new Error('SPECTRUM_DRAFT_INVALID');
  return value.draft;
}
export function saveSpectrumDraft(store: Store, scope: string, draft: SpectrumDraft): void {
  const value = JSON.stringify({ version: 1, scope, draft });
  // Validate the same bounded envelope used on reload before writing it.
  readSpectrumDraft({ getItem: () => value, setItem: () => {} }, scope);
  store.setItem(scope + ':draft', value);
}
export function readSpectrumPending(store: Store, scope: string): SpectrumPending | null {
  const raw = store.getItem(scope + ':submission');
  if (!raw) return null;
  if (bytes(raw) > 4194304) throw new Error('SPECTRUM_RECOVERY_RECORD_INVALID');
  const value = JSON.parse(raw) as SpectrumPending;
  if (!value || value.version !== 1 || value.scope !== scope || typeof value.body !== 'string' || bytes(value.body) > 2097152 || !uuid.test(value.key) || (value.jobId !== null && (typeof value.jobId !== 'string' || !uuid.test(value.jobId)))) throw new Error('SPECTRUM_RECOVERY_RECORD_INVALID');
  if ((value.attempted !== undefined && typeof value.attempted !== 'boolean') || (value.rejected !== undefined && typeof value.rejected !== 'boolean') || (value.rejected && (!value.attempted || value.jobId !== null))) throw new Error('SPECTRUM_RECOVERY_RECORD_INVALID');
  const body = JSON.parse(value.body) as SpectrumSubmission;
  if (!body || !body.query?.settings || !body.query.modal || typeof body.expected_review_hash !== 'string' || !Number.isInteger(body.wall_time_seconds) || body.wall_time_seconds < 1 || body.wall_time_seconds > 120 || !Number.isInteger(body.memory_mib) || body.memory_mib < 32 || body.memory_mib > 2048) throw new Error('SPECTRUM_RECOVERY_RECORD_INVALID');
  return value;
}
export function prepareSpectrumPending(store: Store, scope: string, body: SpectrumSubmission, key: () => string): SpectrumPending {
  const serialized = JSON.stringify(body), previous = readSpectrumPending(store, scope);
  if (previous?.body === serialized) return previous;
  if (previous && !previous.jobId && !previous.rejected) throw new Error('SPECTRUM_PENDING_SUBMISSION_REQUIRES_RECOVERY');
  const pending: SpectrumPending = { version: 1, scope, body: serialized, key: key(), jobId: null, attempted: false, rejected: false };
  const raw = JSON.stringify(pending);
  readSpectrumPending({ getItem: () => raw, setItem: () => {} }, scope);
  store.setItem(scope + ':submission', raw);
  return pending;
}
export function finishSpectrumPending(store: Store, scope: string, key: string, jobId: string): void {
  const pending = readSpectrumPending(store, scope);
  if (!pending || pending.key !== key || !uuid.test(jobId) || (pending.jobId !== null && pending.jobId !== jobId)) throw new Error('SPECTRUM_RECOVERY_BINDING_INVALID');
  store.setItem(scope + ':submission', JSON.stringify({ ...pending, jobId, rejected: false }));
}

// Caller holds the origin-wide Web Lock through admission and acknowledgement.
export function beginSpectrumAttempt(store: Store, scope: string, key: string): boolean {
  const pending = readSpectrumPending(store, scope);
  if (!pending || pending.key !== key) throw new Error('SPECTRUM_RECOVERY_BINDING_INVALID');
  const mayReject = pending.attempted === false || pending.rejected === true;
  store.setItem(scope + ':submission', JSON.stringify({ ...pending, attempted: true, rejected: false }));
  return mayReject;
}
export function rejectSpectrumAttempt(store: Store, scope: string, key: string): void {
  const pending = readSpectrumPending(store, scope);
  if (!pending || pending.key !== key || pending.jobId !== null) throw new Error('SPECTRUM_RECOVERY_BINDING_INVALID');
  store.setItem(scope + ':submission', JSON.stringify({ ...pending, attempted: true, rejected: true }));
}
