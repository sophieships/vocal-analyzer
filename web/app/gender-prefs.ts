import { application } from './application/bootstrap';
import type { ApplicationOperations } from './application/operations';
import { patchSurfaceDisplays, prefs, type PrefsStore } from './prefs';

export type GenderMode = 'inherit' | 'on' | 'off';

/** The caption under every Gender coding switch for the default: Settings' Display and first run's step 2. */
export const GENDER_CODING_CAPTION = 'Draws the typical ranges for voices heard as masculine, androgynous and feminine faintly under your bands, to compare against, never as a verdict.';

export function resolve(overrideMode: string | null | undefined, globalOn: boolean | null | undefined) {
  if (overrideMode === 'on') return true;
  if (overrideMode === 'off') return false;
  if (globalOn == null) return null;
  return globalOn !== false;
}

export function createResolver(options: {
  operations?: Pick<ApplicationOperations, 'getConfig' | 'updateConfig'>;
  prefs?: PrefsStore;
} = {}) {
  const operations = options.operations || {
    getConfig: () => application.getConfig(),
    updateConfig: (update: Parameters<ApplicationOperations['updateConfig']>[0]) => application.updateConfig(update),
  };
  const store = options.prefs || prefs;
  let globalOn: boolean | null = null;
  const listeners: Array<() => void> = [];
  let configPromise: Promise<boolean | null> | null = null;

  function notify() {
    for (const listener of listeners) {
      try { listener(); }
      catch (error) { console.error('gender-prefs subscriber threw; continuing', error); }
    }
  }
  function subscribe(listener: () => void) {
    listeners.push(listener);
    const unsubscribe = store.subscribe(listener);
    return () => {
      const index = listeners.indexOf(listener);
      if (index !== -1) listeners.splice(index, 1);
      unsubscribe();
    };
  }
  function loadGlobal(): Promise<boolean | null> {
    if (configPromise) return configPromise;
    configPromise = operations.getConfig().then((config) => {
      globalOn = config.show_classification !== false;
      notify();
      return globalOn;
    }).catch(() => {
      configPromise = null;
      return null;
    });
    return configPromise;
  }
  /** Reads the global default again, for when the config changed outside this page (an import). */
  function reloadGlobal(): Promise<boolean | null> {
    configPromise = null;
    return loadGlobal();
  }
  function ready() {
    return Promise.all([loadGlobal(), store.load().catch(() => null)]).then(() => null);
  }
  function overrideMode(surface: string): GenderMode {
    const mode = store.get()?.surface_display?.[surface]?.gender_coding;
    return mode === 'on' || mode === 'off' ? mode : 'inherit';
  }
  function setSurface(surface: string, mode: GenderMode) {
    return patchSurfaceDisplays(store, { [surface]: { gender_coding: mode } });
  }
  /** Sets the default. A page set on its own keeps its setting until it follows the default again. */
  async function setGlobal(on: boolean) {
    await operations.updateConfig({ show_classification: on });
    globalOn = on;
    notify();
  }
  return {
    resolve, ready, reloadGlobal, subscribe, overrideMode, setSurface, setGlobal,
    effective: (surface: string) => resolve(overrideMode(surface), globalOn),
    globalDefault: () => globalOn,
  };
}

export const genderPrefs = createResolver();
