/*
 * The handles practice.ts passes to the functions it delegates to in practice/: the state, the
 * DOM handles and the parts of the surface those functions call back into.
 */
import type { PracticeRecordCreate2 } from '../application/generated';
import type { AudioArtifact } from '../application/operations';
import type * as L from '../practice-logic';
import type * as SP from '../session-plan-logic';
import type { TakeWriter } from '../application/take-log';
import type { createFeedbackFading } from './feedback-fading';
import type { createLibraryLoader } from './library-loader';
import type { createMicrophone } from './microphone';
import type { createRecapDecision } from './recap-decision';
import type { PracticeSlots } from './registry';
import type { SegmentMachine } from './take-context';
import type { createTakeFigures } from './take-figures';
import type { GaugeDefinition, PracticeState, PracticeUI } from './types';

/** The current take's handles, from Start until its recap resolves. */
export interface TakeRun {
  takeWriter: TakeWriter | null;
  takePractice: Partial<PracticeRecordCreate2>;
  endingFeedback: SP.FeedbackMode | null;
  takeSegmentMachine: SegmentMachine | null;
  /** Records the take's feedback exposure: the sequence's machine, or one over the whole take. */
  takeExposure: SegmentMachine | null;
  takeGeneration: number;
  sequenceControls: HTMLElement | undefined;
  recapAudioArtifact: AudioArtifact | null;
  // Resolves to the release of the Web Lock the current recap holds for its held take.
  recapLock: Promise<(() => Promise<void>) | null> | null;
}

/** The steadied live readouts every packet feeds; reset with each take. */
export interface LiveReadouts {
  pitchDisplay: ReturnType<typeof L.createFeedbackDisplay>;
  pitchCenter: ReturnType<typeof L.createRollingEstimate>;
  dispersionDisplay: ReturnType<typeof L.createRollingEstimate>;
  voicingGate: ReturnType<typeof L.createVoicingGate>;
}

export interface PracticeSurface {
  state: PracticeState;
  /** DOM handles, filled by build. */
  ui: PracticeUI;
  run: TakeRun;
  /** The slots registered modules build into, filled by build. */
  slots: PracticeSlots;
  readouts: LiveReadouts;
  /** The gauges the ring block can carry (catalog: ring.allowed_fields). */
  gaugeDefs: Record<string, GaugeDefinition>;
  figures: ReturnType<typeof createTakeFigures>;
  fading: ReturnType<typeof createFeedbackFading>;
  library: ReturnType<typeof createLibraryLoader>;
  decision: ReturnType<typeof createRecapDecision>;
  /** Take settings' Microphone field, the microphone explainer and the recovery page; filled by build. */
  microphone: ReturnType<typeof createMicrophone>;
  consentSignal(): AbortSignal;
  setStatus(msg: string): void;
}
