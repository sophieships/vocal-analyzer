import { application } from './application/bootstrap';
import { ApplicationError, type Contracts } from './application/contracts';
import type { SurfaceDisplayDTO } from './application/generated';

export type Preferences = Contracts['Preferences'];
export type PreferencesPatch = Contracts['PreferencesPatch'];
type PreferencesOperations = Pick<
  typeof application,
  'getPreferences' | 'patchPreferences' | 'watchRecordingReferences'
>;
export interface PrefsStore {
  get(): Preferences | null;
  load(): Promise<Preferences>;
  reload(): Promise<Preferences>;
  subscribe(listener: (state: Preferences | null) => void): () => void;
  patch(update: PreferencesPatch, optimisticNext?: Preferences | null): Promise<Preferences>;
}

export function createStore(
  options: { operations?: PreferencesOperations; onError?: (error: unknown) => void } = {}
): PrefsStore {
  const operations = options.operations || {
    getPreferences: () => application.getPreferences(),
    watchRecordingReferences: application.watchRecordingReferences,
    patchPreferences: (patch: PreferencesPatch) => application.patchPreferences(patch),
  };
  let state: Preferences | null = null;
  const listeners: Array<(state: Preferences | null) => void> = [];
  let loadPromise: Promise<Preferences> | null = null;
  // `writes` counts successful patches. A read issued before a patch succeeded holds older
  // preferences than the patch response, so it is not applied. While a patch is pending, a read
  // does not replace the optimistic state; it becomes the state that a failed patch restores.
  let writes = 0;
  const pending = new Set<{ previous: Preferences | null }>();
  let writeQueue: Promise<unknown> = Promise.resolve();

  function notify() {
    for (const listener of listeners) {
      try {
        listener(state);
      } catch (error) {
        console.error('prefs subscriber threw; continuing', error);
      }
    }
  }

  function subscribe(listener: (state: Preferences | null) => void) {
    listeners.push(listener);
    if (state !== null) listener(state);
    return () => {
      const index = listeners.indexOf(listener);
      if (index !== -1) listeners.splice(index, 1);
    };
  }

  function fetchPreferences(): Promise<Preferences> {
    const writesAtRequest = writes;
    const request = operations
      .getPreferences()
      .then((data) => {
        if (writes !== writesAtRequest) return state ?? data;
        for (const write of pending) write.previous = data;
        if (pending.size && state !== null) return state;
        state = data;
        notify();
        return data;
      })
      .catch((error: unknown) => {
        if (loadPromise === request) loadPromise = null;
        throw error;
      });
    loadPromise = request;
    return request;
  }

  function load(): Promise<Preferences> {
    return loadPromise || fetchPreferences();
  }

  /** Reads preferences again, for when they changed outside this store (another tab, an import). */
  function reload(): Promise<Preferences> {
    return fetchPreferences();
  }

  async function patch(body: PreferencesPatch, optimisticNext?: Preferences | null) {
    const write = { previous: state };
    pending.add(write);
    if (optimisticNext != null) {
      state = optimisticNext;
      notify();
    }
    // Both adapters send the revision their last write returned, so a patch sent before the
    // previous one is answered is refused as a conflict. Patches go out one at a time.
    const request = writeQueue.then(() => operations.patchPreferences(body));
    writeQueue = request.catch(() => undefined);
    try {
      const server = await request;
      writes += 1;
      pending.delete(write);
      // A later patch still waiting keeps its optimistic state on screen and restores this answer if it fails.
      for (const later of pending) later.previous = server;
      if (!pending.size) {
        state = server;
        notify();
      }
      return server;
    } catch (error) {
      pending.delete(write);
      for (const later of pending) later.previous = write.previous;
      if (!pending.size) {
        state = write.previous;
        notify();
      }
      options.onError?.(error);
      // The write was refused because the stored preferences changed after this page read them.
      if (error instanceof ApplicationError && error.code === 'PREFERENCES_CONFLICT') {
        reload().catch((reloadError: unknown) => {
          console.warn('prefs: preferences could not be read after a write conflict', reloadError);
        });
      }
      throw error;
    }
  }

  // A deletion or completed rerun changes the edit revision outside this cache.
  // Refresh between writes so the next edit uses the revision its form displays.
  operations.watchRecordingReferences?.(() => {
    if (!loadPromise && !state) return;
    writeQueue = writeQueue.then(reload).catch((error: unknown) => {
      console.warn('The recording references could not be refreshed.', error);
    });
  });
  return { load, reload, get: () => state, subscribe, patch };
}

export const prefs = createStore();

/**
 * Writes per-surface display fields, given as {surface: fields} (surface_display.<surface>).
 * The optimistic state merges each surface's fields into its stored entry; the PATCH names
 * only these fields, and the server merges per field, so other stored fields are kept.
 */
export function patchSurfaceDisplays(
  store: PrefsStore,
  surfaces: Record<string, SurfaceDisplayDTO>
): Promise<Preferences> {
  const current = store.get();
  const optimistic = current ? structuredClone(current) : undefined;
  if (optimistic) {
    const display = (optimistic.surface_display ||= {});
    for (const [surface, fields] of Object.entries(surfaces)) {
      display[surface] = { ...display[surface], ...fields };
    }
  }
  return store.patch({ surface_display: surfaces }, optimistic);
}

/** The user's resonance display unit; dispersion Hz until preferences load. */
export function resonanceUnit(state: Preferences | null = prefs.get()) {
  return (state && state.display && state.display.resonance_unit) || 'dispersion_hz';
}
