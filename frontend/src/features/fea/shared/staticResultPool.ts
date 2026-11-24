import type { FEAApi } from '../../../lib/backend/api';
import type { ResultOverview, ResultManifest } from '../../../lib/backend/contracts';
import { pause } from '../../../lib/backend/events.ts';
import { decodeResultData, RESULT_DATA_BYTES, type ResultData } from './resultData.ts';

export const RESULT_SET_LIMITS = { results: 20, bytes: 16 * 1024 * 1024, rows: 100000, decodedBytes: 64 * 1024 * 1024 } as const;
export const resultDataBinding = (overview: ResultOverview, manifest: ResultManifest) => JSON.stringify([overview.job_id, overview.result_id, overview.revision_id, overview.plan_id, overview.attempt_id, overview.provenance, manifest]);

/** One workspace/revision only. Case switching never evicts immutable results. */
export class StaticResultPool {
  private values = new Map<string, ResultData>();
  private flights = new Map<string, Promise<ResultData>>();
  private controllers = new Map<string, AbortController>();
  private listeners = new Set<() => void>();
  private readTail: Promise<unknown> = Promise.resolve();
  private fileTail: Promise<unknown> = Promise.resolve();
  private nextRead = 0;
  private nextFile = 0;
  private alive = true;
  private usage = { bytes: 0, rows: 0, decodedBytes: 0 };
  private cases = new Set<string>();
  private version = 0;
  private api: FEAApi; private project: string; private revision: string; private cloud: boolean;
  constructor(api: FEAApi, project: string, revision: string, cloud: boolean) { this.api = api; this.project = project; this.revision = revision; this.cloud = cloud; }
  subscribe = (listener: () => void) => { this.listeners.add(listener); return () => { this.listeners.delete(listener); }; };
  snapshot = () => this.version;
  get(overview: ResultOverview, manifest: ResultManifest) { return this.values.get(resultDataBinding(overview, manifest)) ?? null; }
  get size() { return this.values.size; }
  private emit() { this.version++; for (const listener of this.listeners) listener(); }
  async read<T>(work: () => Promise<T>, signal: AbortSignal): Promise<T> {
    const run = this.readTail.then(async () => {
      signal.throwIfAborted(); if (!this.alive) throw new Error('RESULT_SET_DISPOSED');
      if (this.cloud) await pause(Math.max(0, this.nextRead - Date.now()), signal);
      signal.throwIfAborted(); this.nextRead = Date.now() + (this.cloud ? 3000 : 0);
      return work();
    });
    this.readTail = run.catch(() => {}); return run;
  }
  load(overview: ResultOverview, manifest: ResultManifest): Promise<ResultData> {
    const key = resultDataBinding(overview, manifest), cached = this.values.get(key), pending = this.flights.get(key);
    if (!this.alive || overview.revision_id !== this.revision) return Promise.reject(new Error('RESULT_BINDING_INVALID'));
    if (cached) return Promise.resolve(cached); if (pending) return pending;
    const controller = new AbortController(); this.controllers.set(key, controller);
    const run = this.fileTail.then(async () => {
      const signal = controller.signal; signal.throwIfAborted();
      const ref = manifest.artifacts[0];
      const caseIds = overview.summary.case_ids;
      if (!Array.isArray(caseIds) || new Set([...this.cases, ...caseIds]).size > RESULT_SET_LIMITS.results || manifest.artifacts.length !== 2) throw new Error('RESULT_SET_CAPACITY_EXCEEDED');
      if (!ref || !Number.isSafeInteger(ref.byte_length) || ref.byte_length < 1 || ref.byte_length > RESULT_DATA_BYTES || !Number.isSafeInteger(overview.summary.field_rows) || overview.summary.field_rows < 0 || this.size >= RESULT_SET_LIMITS.results || this.usage.bytes + ref.byte_length > RESULT_SET_LIMITS.bytes || this.usage.rows + overview.summary.field_rows > RESULT_SET_LIMITS.rows) throw new Error('RESULT_SET_CAPACITY_EXCEEDED');
      if (this.cloud) await pause(Math.max(0, this.nextFile - Date.now()), signal);
      const blob = await this.read(() => { this.nextFile = Date.now() + (this.cloud ? 11000 : 0); return this.api.downloadArtifact(this.project, ref, signal, RESULT_DATA_BYTES); }, signal);
      const data = await decodeResultData(await blob.arrayBuffer(), overview, manifest, signal);
      signal.throwIfAborted(); if (!this.alive) throw new Error('RESULT_SET_DISPOSED');
      const decodedBytes = new TextEncoder().encode(JSON.stringify(data.rows)).length;
      if (this.usage.decodedBytes + decodedBytes > RESULT_SET_LIMITS.decodedBytes) throw new Error('RESULT_SET_CAPACITY_EXCEEDED');
      this.values.set(key, data); caseIds.forEach(id => this.cases.add(id)); this.usage.bytes += data.byteLength; this.usage.rows += data.rows.length; this.usage.decodedBytes += decodedBytes; this.emit(); return data;
    });
    this.fileTail = run.catch(() => {}); this.flights.set(key, run);
    const clean = () => { this.flights.delete(key); this.controllers.delete(key); this.emit(); };
    void run.then(clean, clean); return run;
  }
  cancel(overview?: ResultOverview, manifest?: ResultManifest) {
    if (overview && manifest) this.controllers.get(resultDataBinding(overview, manifest))?.abort();
    else for (const controller of this.controllers.values()) controller.abort();
  }
  dispose() { this.alive = false; this.cancel(); this.values.clear(); this.cases.clear(); this.usage = { bytes: 0, rows: 0, decodedBytes: 0 }; this.emit(); }
}
