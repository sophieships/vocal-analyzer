import type { Contracts } from '../application/contracts';
import type { Exercise, Gauge, GaugeDefinition, PracticeState, Recap } from './types';
import type { Preferences } from '../prefs';

export interface PracticeSlots {
  sessionPanel: HTMLElement;
  transportRow: HTMLElement;
  gaugeZone: HTMLElement;
  recapHeadline: HTMLElement;
  recapNumbers: HTMLElement;
  recapAfterNumbers: HTMLElement;
  asideFooter: HTMLElement;
  main: HTMLElement;
}

type Take = PracticeState['take'];
/** What a module may ask the host to do; the host fills it in `build`. */
export interface PracticeHost {
  syncTransport(): void;
  /** Reloads the exercise list; `keepPlan` keeps today's ladder. Resolves once the newest list is in place. */
  reloadExercises(keepPlan?: boolean): Promise<void>;
  applyFeedbackMode(): void;
}
export interface PracticeModule {
  id: string;
  build?(slots: PracticeSlots, state: PracticeState, host: PracticeHost): void;
  /** Fires on every activation after preferences load successfully. */
  onActivate?(prefs: Preferences, state: PracticeState): void;
  onLayout?(mode: 'phone' | 'desktop', slots: PracticeSlots, state: PracticeState): void;
  /** After the list, the picked exercise and the session plan are in place; `state.sessionMachine` is current. */
  onLibraryLoaded?(library: Contracts['ExerciseLibrary'], state: PracticeState): void;
  onRecordsLoaded?(records: PracticeState['practiceRecords'], state: PracticeState): void;
  /** Fires on a user change and on every library load, with the same exercise when it did not change. */
  onExerciseChange?(def: Exercise | null, state: PracticeState): void;
  onContourSetup?(def: Exercise | null, range: { min: number; max: number }, geometry: { width: number; height: number }, state: PracticeState): void;
  onGaugeBuilt?(gauge: Gauge, def: GaugeDefinition, state: PracticeState): void;
  transportLocked?(state: PracticeState): boolean;
  onTakeStart?(ctx: Take, state: PracticeState): void;
  onPacket?(score: Contracts['RealtimePacket']['exercise'], gated: boolean, frameS: number, ctx: Take, state: PracticeState, frame: Contracts['RealtimePacket']['frame'], segmentIndex: number | null): void;
  onRenderLive?(state: PracticeState): void;
  onTakeEnd?(ctx: Take, state: PracticeState): void;
  recapNodes?(summary: Recap, ctx: Take): { headline?: Node[]; numbers?: Node[]; afterNumbers?: Node[] };
  savePayload?(ctx: Take, summary: Recap): Partial<Contracts['PracticeRecordCreate']>;
  onSaved?(record: Contracts['PracticeRecord'], state: PracticeState): void;
  onDiscard?(ctx: Take, state: PracticeState): void;
  onReset?(state: PracticeState): void;
  onTransportSync?(state: PracticeState): void;
}

const modules: PracticeModule[] = [];
let built = false;

/** Modules register at import time, before `practice.ts` builds the surface and calls `build`. */
export function registerPracticeModule(module: PracticeModule) {
  if (built) throw new Error(`Practice module registered after the surface was built: ${module.id}`);
  if (modules.some(registered => registered.id === module.id)) {
    throw new Error(`Practice module already registered: ${module.id}`);
  }
  modules.push(module);
}

/** A module that throws loses its contribution to that hook; the surface carries on. */
function isolated<T>(module: PracticeModule, run: () => T): T | undefined {
  try {
    return run();
  } catch (error) {
    console.error(`Practice module ${module.id} failed; continuing without it.`, error);
    return undefined;
  }
}

export const registry = {
  registerPracticeModule,
  built() { built = true; },
  forEach(visit: (module: PracticeModule) => void) {
    for (const module of modules) isolated(module, () => visit(module));
  },
  transportLocked: (state: PracticeState) => modules.some(module => isolated(module, () => module.transportLocked?.(state))),
  /** Of two modules returning the same field the first registered wins; the collision is logged. */
  savePayload(ctx: Take, summary: Recap): Partial<Contracts['PracticeRecordCreate']> {
    const merged: Record<string, unknown> = {};
    for (const module of modules) {
      const fields = isolated(module, () => module.savePayload?.(ctx, summary)) ?? {};
      for (const [key, value] of Object.entries(fields)) {
        if (key in merged) console.error(`Practice module ${module.id} save field ${key} collides with an earlier module; keeping the first.`);
        else merged[key] = value;
      }
    }
    return merged as Partial<Contracts['PracticeRecordCreate']>;
  },
};
