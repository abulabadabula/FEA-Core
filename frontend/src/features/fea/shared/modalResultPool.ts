import type { FEAApi } from '../../../lib/backend/api';
import type { ModalGeometryOverview, ModalOverview, RevisionDetail } from '../../../lib/backend/contracts';
import { canonical, loadModalGeometry, type ModalGeometry } from './modalView.ts';

const modeKey = (overview: ModalOverview, mode: string) => canonical([
  overview.job_id, overview.revision_id, overview.result_id, overview.plan_id,
  overview.attempt_id, overview.provenance, mode,
]);

/** Owned by one revision's result collection, including while a static case is selected. */
export class ModalResultPool {
  private modes = new Map<string, ModalGeometry>();
  private pending = new Map<string, Promise<ModalGeometry>>();
  private bytes = 0;
  private disposed = false;

  get(overview: ModalOverview, mode: string) {
    return this.modes.get(modeKey(overview, mode));
  }

  async load(api: FEAApi, project: string, revision: RevisionDetail, overview: ModalOverview,
    mode: string, signal: AbortSignal, geometry?: () => Promise<ModalGeometryOverview>, preload = false) {
    signal.throwIfAborted();
    if (this.disposed || overview.revision_id !== revision.metadata.revision_id) throw new Error('RESULT_BINDING_INVALID');
    const key = modeKey(overview, mode);
    const cached = this.modes.get(key);
    if (cached) return cached;
    if (preload && this.modes.size >= 6) throw new Error('RESULT_SET_CAPACITY_EXCEEDED');
    let flight = this.pending.get(key);
    if (!flight) {
      flight = loadModalGeometry((query, s) => api.modalShapes(project, overview.result_id, query, s),
        overview, revision, mode, signal, geometry ?? (s => api.modalGeometry(project, overview.result_id, s)))
        .then(value => {
          signal.throwIfAborted();
          if (this.disposed) throw new Error('RESULT_SET_DISPOSED');
          const bytes = new TextEncoder().encode(JSON.stringify(value)).length;
          if (this.modes.size < 6 && this.bytes + bytes <= 8 * 1048576) {
            this.modes.set(key, value);
            this.bytes += bytes;
          }
          return value;
        }).finally(() => this.pending.delete(key));
      this.pending.set(key, flight);
    }
    const value = await flight;
    signal.throwIfAborted();
    if (preload && !this.modes.has(key)) throw new Error('RESULT_SET_CAPACITY_EXCEEDED');
    return value;
  }

  async preload(api: FEAApi, project: string, revision: RevisionDetail, overview: ModalOverview, signal: AbortSignal) {
    let packet: Promise<ModalGeometryOverview> | undefined;
    const readGeometry = () => packet ??= api.modalGeometry(project, overview.result_id, signal);
    const modes = overview.provenance.summary.modes;
    for (let start = 0; start < modes.length; start += 2) {
      await Promise.all(modes.slice(start, start + 2).map(mode =>
        this.load(api, project, revision, overview, mode.mode_id, signal, readGeometry, true)));
    }
  }

  dispose() { this.disposed = true; this.modes.clear(); this.bytes = 0; }
}
