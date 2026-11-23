import type { ProjectProvider, UIProject } from './projects';

export const PROJECT_LIST_TTL_MS = 60_000;
export interface ProjectListSnapshot {
  projects: readonly UIProject[] | null;
  refreshing: boolean;
  error: string | null;
}
const EMPTY: ProjectListSnapshot = { projects: null, refreshing: false, error: null };
interface Entry {
  provider: ProjectProvider;
  user: string;
  snapshot: ProjectListSnapshot;
  fetchedAt: number | null;
  pending: { controller: AbortController; promise: Promise<void> } | null;
}

/** One active identity, in-memory only. Navigation must not abort a useful list download. */
export class ProjectListCache {
  private identity: string | null = null;
  private entry: Entry | null = null;
  private epoch = 0;
  private listeners = new Set<() => void>();
  private now: () => number;

  constructor(now: () => number = Date.now) { this.now = now; }
  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => { this.listeners.delete(listener); };
  };
  private emit() { for (const listener of this.listeners) listener(); }
  clear() {
    const previous = this.entry;
    this.epoch++;
    this.entry = null;
    previous?.pending?.controller.abort();
    this.emit();
  }
  setIdentity(user: string | null) {
    if (this.identity === user) return;
    this.identity = user;
    this.clear();
  }
  private matches(provider: ProjectProvider, user: string): boolean {
    return this.identity === user && this.entry?.provider === provider && this.entry.user === user;
  }
  getSnapshot(provider: ProjectProvider, user: string): ProjectListSnapshot {
    return this.matches(provider, user) ? this.entry!.snapshot : EMPTY;
  }
  load(provider: ProjectProvider, user: string, force = false): Promise<void> {
    if (this.identity !== user) return Promise.resolve();
    if (!this.matches(provider, user)) {
      this.clear();
      this.entry = { provider, user, snapshot: EMPTY, fetchedAt: null, pending: null };
    }
    const entry = this.entry!;
    if (entry.pending) return entry.pending.promise;
    // An error needs an explicit retry; mounting/focus must not create a request loop.
    if (!force && (entry.snapshot.error || (entry.fetchedAt !== null && this.now() - entry.fetchedAt < PROJECT_LIST_TTL_MS))) return Promise.resolve();
    const controller = new AbortController();
    const current = () => this.entry === entry && entry.pending?.controller === controller && !controller.signal.aborted;
    const promise = Promise.resolve().then(() => {
      controller.signal.throwIfAborted();
      return provider.list(user, controller.signal);
    }).then(projects => {
      if (!current()) return;
      entry.fetchedAt = this.now();
      entry.snapshot = { projects: projects.map(project => ({ ...project })), refreshing: false, error: null };
    }).catch((error: unknown) => {
      if (!current()) return;
      const denied = error instanceof Error && 'status' in error && [401, 403].includes(Number(error.status));
      if (denied) entry.fetchedAt = null;
      entry.snapshot = {
        projects: denied ? null : entry.snapshot.projects,
        refreshing: false,
        error: error instanceof Error ? error.message : 'Failed to load projects',
      };
    }).finally(() => {
      if (!current()) return;
      entry.pending = null;
      this.emit();
    });
    entry.pending = { controller, promise };
    entry.snapshot = { ...entry.snapshot, refreshing: true, error: null };
    this.emit();
    return promise;
  }
  async mutate<T>(provider: ProjectProvider, user: string, operation: () => Promise<T>, change: (projects: readonly UIProject[], result: T) => UIProject[]): Promise<T> {
    if (this.identity !== user) throw new Error('Project session changed');
    const epoch = this.epoch;
    const result = await operation();
    if (epoch === this.epoch) this.update(provider, user, projects => change(projects, result));
    return result;
  }
  /** A pre-mutation read cannot overwrite a confirmed mutation. */
  private update(provider: ProjectProvider, user: string, change: (projects: readonly UIProject[]) => UIProject[]) {
    if (!this.matches(provider, user)) return;
    const entry = this.entry!;
    entry.pending?.controller.abort();
    entry.pending = null;
    entry.snapshot = { projects: entry.snapshot.projects === null ? null : change(entry.snapshot.projects), refreshing: false, error: null };
    this.emit();
    // A mutation before the first list finishes must not turn a partial list into a complete one.
    if (entry.snapshot.projects === null) void this.load(provider, user, true);
  }
}
