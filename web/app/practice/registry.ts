import type { Contracts } from '../application/contracts';
import type { Exercise, Gauge, GaugeDefinition, PracticeState, Recap } from './types';
import type { Preferences } from '../prefs';
import { el } from '../shared/dom-helpers';

export interface PracticeSlots {
  sessionPanel: HTMLElement;
  transportRow: HTMLElement;
  gaugeZone: HTMLElement;
  recapHeadline: HTMLElement;
  recapNumbers: HTMLElement;
  recapAfterNumbers: HTMLElement;
  /** Above the recap's action bar, in the page from Stop: what it shows before the reveal must not depend on the take's outcome. */
  recapDecision: HTMLElement;
  asideFooter: HTMLElement;
  main: HTMLElement;
}

type Take = PracticeState['take'];
/** The take context fields a module may fill. */
export type ModuleTakeFields = Partial<Pick<NonNullable<Take>, 'snapshot_source_record_id'>>;
/** What a module may ask the host to do; the host fills it in `build`. */
export interface PracticeHost {
  syncTransport(): void;
  /** Reloads the exercise list; `keepPlan` keeps today's ladder. Resolves once the newest list is in place. */
  reloadExercises(keepPlan?: boolean): Promise<void>;
  applyFeedbackMode(): void;
  moveSegment(action: 'previous' | 'next'): void;
}
export interface PracticeModule {
  id: string;
  /** Names the feature in the line the surface shows when the module stops, e.g. "Phrase lines". */
  feature: string;
  build?(slots: PracticeSlots, state: PracticeState, host: PracticeHost): void;
  /** Fires on every activation after preferences load successfully. */
  onActivate?(prefs: Preferences, state: PracticeState): void;
  onLayout?(mode: 'phone' | 'desktop', slots: PracticeSlots, state: PracticeState): void;
  /** After the list, the picked exercise and the session plan are in place; `state.sessionMachine` is current. */
  onLibraryLoaded?(library: Contracts['ExerciseLibrary'], state: PracticeState): void;
  onRecordsLoaded?(records: PracticeState['practiceRecords'], state: PracticeState): void;
  /**
   * The setup tag of the microphone Practice listens to between takes, or of the one a starting take
   * opened: null when the browser gives none, undefined while one is opening or none is open. The end of
   * a take is not told here, although its microphone is closed then.
   */
  onMicrophone?(tag: string | null | undefined, state: PracticeState): void;
  /** Fires on a user change and on every library load, with the same exercise when it did not change. */
  onExerciseChange?(def: Exercise | null, state: PracticeState): void;
  onSegmentChange?(state: PracticeState): void;
  onContourSetup?(
    def: Exercise | null,
    range: { min: number; max: number },
    geometry: { width: number; height: number },
    state: PracticeState
  ): void;
  onGaugeBuilt?(gauge: Gauge, def: GaugeDefinition, state: PracticeState): void;
  hidesSequenceControls?(state: PracticeState): boolean;
  transportLocked?(state: PracticeState): boolean;
  /**
   * Read before the take context is made, so its fields are frozen with it. Read again with that context
   * once the take's microphone is open and `onMicrophone` has its tag: only `snapshot_source_record_id` is
   * taken from that, and it is cleared when no module gives it.
   */
  takeContext?(state: PracticeState, frozen?: NonNullable<Take>): ModuleTakeFields;
  onTakeStart?(ctx: Take, state: PracticeState): void;
  onPcm?(samples: Float32Array, sampleRateHz: number, state: PracticeState): void;
  onPacket?(
    score: Contracts['RealtimePacket']['exercise'],
    gated: boolean,
    frameS: number,
    ctx: Take,
    state: PracticeState,
    frame: Contracts['RealtimePacket']['frame'],
    segmentIndex: number | null
  ): void;
  onRenderLive?(state: PracticeState): void;
  onTakeEnd?(ctx: Take, state: PracticeState): void;
  /** `numbers` and `afterNumbers` enter the page only when the rating or Skip reveals the numbers; `decision` enters it at once. */
  recapNodes?(
    summary: Recap,
    ctx: Take
  ): { headline?: Node[]; numbers?: Node[]; afterNumbers?: Node[]; decision?: Node[] };
  /** The rating or Skip put the recap's numbers in the page. */
  onReveal?(state: PracticeState): void;
  savePayload?(ctx: Take, summary: Recap): Partial<Contracts['PracticeRecordCreate']>;
  onSaved?(record: Contracts['PracticeRecord'], state: PracticeState): void;
  onDiscard?(ctx: Take, state: PracticeState): void;
  onReset?(state: PracticeState): void;
  onTransportSync?(state: PracticeState): void;
  /** The goal band the page names may have changed: the targets loaded, an override was saved, or a take froze or released its band. */
  onGoalBand?(state: PracticeState): void;
}

const modules: PracticeModule[] = [];
const stopped = new Set<string>();
/** The save fields each module added to the latest take's payload. */
const saveFields = new Map<string, string[]>();
let built = false;
let stopLines: HTMLElement | null = null;
let reportStop = () => {};

/** Modules register at import time, before `practice.ts` builds the surface and calls `build`. */
export function registerPracticeModule(module: PracticeModule) {
  if (built)
    throw new Error(`Practice module registered after the surface was built: ${module.id}`);
  if (modules.some((registered) => registered.id === module.id)) {
    throw new Error(`Practice module already registered: ${module.id}`);
  }
  modules.push(module);
}

type Hook = Exclude<keyof PracticeModule, 'id' | 'feature'>;
type Args<K extends Hook> = Parameters<NonNullable<PracticeModule[K]>>;
type Result<K extends Hook> = ReturnType<NonNullable<PracticeModule[K]>>;

/** Stops `module` for the rest of the visit: it gets no later hook and adds no save fields, so they save as null. */
function stop(module: PracticeModule, hook: Hook, error: unknown) {
  if (stopped.has(module.id)) return;
  stopped.add(module.id);
  console.error(`Practice module ${module.id} stopped: its ${hook} hook threw.`, error);
  stopLines?.prepend(
    el('p', {
      class: 'va-practice__stop-message',
      attrs: { role: 'alert' },
      text: `${module.feature} stopped working. Your take still saves without it.`,
    })
  );
  // After the caller's synchronous step, so a stop inside `savePayload` reaches a host holding the new payload.
  queueMicrotask(reportStop);
}

/** Calls `module[hook]` with the module as `this`. A hook that throws, or returns a promise that rejects, stops its module. */
function isolated<K extends Hook>(
  module: PracticeModule,
  hook: K,
  args: Args<K>
): Result<K> | undefined {
  if (stopped.has(module.id)) return undefined;
  try {
    const method = module[hook] as ((...args: Args<K>) => Result<K>) | undefined;
    const result = method?.apply(module, args);
    if (typeof (result as PromiseLike<unknown> | undefined)?.then === 'function')
      (result as PromiseLike<unknown>).then(undefined, (error) => stop(module, hook, error));
    return result;
  } catch (error) {
    stop(module, hook, error);
    return undefined;
  }
}

export const registry = {
  registerPracticeModule,
  /** Builds every module into the slots; a stopped module's line goes at the top of `slots.main`. */
  build(slots: PracticeSlots, state: PracticeState, host: PracticeHost) {
    built = true;
    stopLines = slots.main;
    registry.call('build', slots, state, host);
  },
  /** `callback` runs after each module stops. */
  onStop(callback: () => void) {
    reportStop = callback;
  },
  /** Calls `hook` on every running module, in registration order. */
  call<K extends Hook>(hook: K, ...args: Args<K>) {
    for (const module of modules) isolated(module, hook, args);
  },
  /** Calls `hook` on every running module and returns what each returned. */
  collect<K extends Hook>(hook: K, ...args: Args<K>): Array<Result<K> | undefined> {
    return modules.map((module) => isolated(module, hook, args));
  },
  /** Every module's take context fields; of two modules returning the same field the last registered wins. */
  takeContext: (state: PracticeState, frozen?: NonNullable<Take>): ModuleTakeFields =>
    registry
      .collect('takeContext', state, frozen)
      .reduce<ModuleTakeFields>((fields, next) => Object.assign(fields, next), {}),
  transportLocked: (state: PracticeState) =>
    modules.some((module) => isolated(module, 'transportLocked', [state])),
  hidesSequenceControls: (state: PracticeState) =>
    modules.some((module) => isolated(module, 'hidesSequenceControls', [state])),
  /**
   * The host's save fields plus each module's others. Of two modules returning the same field the first
   * registered wins; the collision is logged.
   */
  savePayload(
    ctx: Take,
    summary: Recap,
    hostFields: object
  ): Partial<Contracts['PracticeRecordCreate']> {
    const merged: Record<string, unknown> = { ...hostFields };
    for (const module of modules) {
      const fields = isolated(module, 'savePayload', [ctx, summary]) ?? {};
      const kept: string[] = [];
      for (const [key, value] of Object.entries(fields)) {
        if (key in hostFields) continue;
        if (key in merged)
          console.error(
            `Practice module ${module.id} save field ${key} collides with an earlier module; keeping the first.`
          );
        else {
          merged[key] = value;
          kept.push(key);
        }
      }
      saveFields.set(module.id, kept);
    }
    return merged;
  },
  /** `payload` with the fields of every module that stopped after `savePayload` set to null. */
  nullStopped<P extends object>(payload: P): P {
    const nulls = [...saveFields]
      .filter(([id]) => stopped.has(id))
      .flatMap(([, keys]) => keys.map((key) => [key, null] as const));
    return { ...payload, ...Object.fromEntries<null>(nulls) };
  },
};
