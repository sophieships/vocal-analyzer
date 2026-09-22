import { application } from './application/bootstrap';
import type { Contracts } from './application/contracts';
import type { ApplicationOperations } from './application/operations';

export type Preferences = Contracts['Preferences'];
export type PreferencesPatch = Contracts['PreferencesPatch'];
type PreferencesOperations = Pick<ApplicationOperations, 'getPreferences' | 'patchPreferences'>;
export interface PrefsStore {
  get(): Preferences | null;
  load(): Promise<Preferences>;
  subscribe(listener: (state: Preferences | null) => void): () => void;
  patch(update: PreferencesPatch, optimisticNext?: Preferences | null): Promise<Preferences>;
}

export function createStore(options: {
  operations?: PreferencesOperations;
  onError?: (error: unknown) => void;
} = {}): PrefsStore {
  const operations = options.operations || {
    getPreferences: () => application.getPreferences(),
    patchPreferences: (patch: PreferencesPatch) => application.patchPreferences(patch),
  };
  let state: Preferences | null = null;
  const listeners: Array<(state: Preferences | null) => void> = [];
  let loadPromise: Promise<Preferences> | null = null;

  function notify() {
    for (const listener of listeners) {
      try { listener(state); }
      catch (error) { console.error('vaPrefs subscriber threw; continuing', error); }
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

  function load(): Promise<Preferences> {
    if (loadPromise) return loadPromise;
    loadPromise = operations.getPreferences().then((data) => {
      state = data;
      notify();
      return data;
    }).catch((error: unknown) => {
      loadPromise = null;
      throw error;
    });
    return loadPromise;
  }

  async function patch(body: PreferencesPatch, optimisticNext?: Preferences | null) {
    const previous = state;
    if (optimisticNext != null) {
      state = optimisticNext;
      notify();
    }
    try {
      const server = await operations.patchPreferences(body);
      state = server;
      notify();
      return server;
    } catch (error) {
      state = previous;
      notify();
      options.onError?.(error);
      throw error;
    }
  }

  return { load, get: () => state, subscribe, patch };
}

export const prefs = createStore();
