import type { Contracts } from '../application/contracts';
import type { Exercise, Gauge, GaugeDefinition, PracticeState, Recap } from '../practice';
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
export interface PracticeModule {
  id: string;
  build?(slots: PracticeSlots, state: PracticeState): void;
  /** Fires on every activation after preferences load successfully. */
  onActivate?(prefs: Preferences, state: PracticeState): void;
  onLayout?(mode: 'phone' | 'desktop', slots: PracticeSlots, state: PracticeState): void;
  onLibraryLoaded?(library: Contracts['ExerciseLibrary'], state: PracticeState): void;
  onRecordsLoaded?(records: PracticeState['practiceRecords'], state: PracticeState): void;
  onExerciseChange?(def: Exercise | null, state: PracticeState): void;
  onContourSetup?(def: Exercise | null, range: { min: number; max: number }, geometry: { width: number; height: number }, state: PracticeState): void;
  onGaugeBuilt?(gauge: Gauge, def: GaugeDefinition, state: PracticeState): void;
  transportLocked?(state: PracticeState): boolean;
  onTakeStart?(ctx: Take, state: PracticeState): void;
  onPacket?(score: Contracts['RealtimePacket']['exercise'], gated: boolean, frameS: number, ctx: Take, state: PracticeState): void;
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

export function registerPracticeModule(module: PracticeModule) {
  if (modules.some(registered => registered.id === module.id)) {
    throw new Error(`Practice module already registered: ${module.id}`);
  }
  modules.push(module);
}

export const registry = {
  registerPracticeModule,
  forEach: (visit: (module: PracticeModule) => void) => modules.forEach(visit),
  transportLocked: (state: PracticeState) => modules.some(module => module.transportLocked?.(state)),
  savePayload(ctx: Take, summary: Recap): Partial<Contracts['PracticeRecordCreate']> {
    return Object.assign({}, ...modules.map(module => module.savePayload?.(ctx, summary)));
  },
};
