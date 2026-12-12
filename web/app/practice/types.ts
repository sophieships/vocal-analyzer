import type { contrastPrompt, contrastTake } from './contrast';
import type { Contracts } from '../application/contracts';
import type * as L from '../practice-logic';
import type * as SP from '../session-plan-logic';
import type { TakeContext } from './take-context';
import type { LiveTake } from './take-machine';
import type { LiveGauge, LiveScale } from '../components/live-gauge';
import type { BandReading } from '../components/status-pill';
import type { transport } from '../components/transport';
import type { takePlayer } from '../components/take-player';
import type { choiceChip, runningHeader } from './practice-controls';
import type { sessionHeader } from './session-header';
import type { bandLine } from './band-line';

export type Exercise = Contracts['ExerciseLibrary']['items'][number];
export type Recap = {
  duration: number;
  summary: ReturnType<typeof L.summarize>;
  exerciseTitle: string | null;
  exerciseId: string | null;
  exerciseAdherence: number | null;
  exerciseReason: string | null;
  recordId: string;
  targetLow: number | null;
  targetHigh: number | null;
  feedbackMode: string;
  stageKind: string | null;
  planId: string | null;
};
export type GaugeDefinition = {
  key: string;
  title: string;
  unit: string;
  round?: number;
  min: number;
  max: number;
  band?(): L.Band | null;
  display():
    | ReturnType<typeof L.createFeedbackDisplay>
    | ReturnType<typeof L.createRollingEstimate>;
  /** A value read against the gauge's band, by the shared band-status rule. */
  reading(value: number | null): BandReading;
  /** The band, near boundary, contour and fallback that set the gauge's domain. */
  scale(): LiveScale;
  /** The trace samples, oldest first, one per packet; null is a gap. */
  trace(): ReadonlyArray<number | null>;
  /** A moving contour's ribbon on the gauge's domain, with "now" at `nowX`; null without one. */
  ribbon?(
    domain: { min: number; max: number },
    nowX: number
  ): { area: string; center: string; inside: boolean } | null;
};
export type GaugeOptions = {
  phase: string;
  marker?: number | null;
  numeral?: number | null;
  state?: L.FeedbackState | null;
  label?: string | null;
  band?: { lo: number; hi: number } | null;
  ghost?: number | null;
};
export interface Gauge {
  def: GaugeDefinition;
  view: LiveGauge;
  hz: HTMLElement;
  pill: HTMLElement;
  live: HTMLParagraphElement;
  root: HTMLDivElement;
  format: { numeral(value: number | null | undefined): string; unit(): string };
  /** The pitch gauge's band line; null on resonance. */
  bandLine: ReturnType<typeof bandLine> | null;
  _lastReadout: string;
  _lastReadoutMs: number;
  updateBand(): void;
  render(options: GaugeOptions): void;
  /** No number to show: at rest, or armed once a take has started and waits for a voice. */
  renderIdle(armed: boolean): void;
}
export interface PracticeState {
  ready: boolean;
  /** The newest take: its machine and realtime client (take-machine.ts); null before the first. */
  liveTake: LiveTake | null;
  target: L.Band | null;
  resonanceTarget: L.Band | null;
  targetLoadFailed: boolean;
  targetLoaded: boolean;
  take: TakeContext | null;
  takeDefinition: Exercise | null;
  contrast?: ReturnType<typeof contrastTake>;
  takeResonanceTarget: L.Band | null;
  takeTargetLoadFailed: boolean;
  sequenceId?: string;
  segmentCursors: Map<string, number>;
  libraryProfile: Contracts['ExerciseLibrary']['profile'] | null;
  targets: Contracts['Targets'];
  resonanceUnit: string;
  exercise: string;
  exercisesById: Record<string, Exercise>;
  exercisesLoaded: boolean;
  exercisesLoading: boolean;
  exercisesStale: boolean;
  exercisesKeepPlan: boolean;
  rollingPitch?: Contracts['RealtimePacket']['rolling'];
  sibilants?: Contracts['RealtimePacket']['sibilants'];
  pitchSamples: number[];
  dispersionSamples: number[];
  trace: Array<number | null>;
  resonanceTrace: Array<number | null>;
  /** The whole take's scored pitch, one slot per packet with null for a gap, for the recap's lane. */
  takeTrace: Array<number | null>;
  live: {
    pitchView: L.FeedbackView;
    driftS: number;
    centerView: L.RollingView;
    dispView: L.RollingView;
    resonanceScale: Contracts['RealtimePacket']['resonance_scale'] | null;
    level: number;
  } | null;
  startMs: number;
  /** When the first voiced frame of the take arrived; 0 before it. The transport clock counts from it. */
  voiceStartMs: number;
  /** The take's input level (0–1) per frame, for the recap's Waveform. */
  levels: number[];
  voicedS: number;
  pitchScoredS: number;
  inTargetS: number;
  audioS: number;
  clippedS: number;
  gaugeFields: string[];
  gauges: Gauge[];
  plan: SP.Plan | null;
  sessionMachine: ReturnType<typeof SP.createSessionMachine> | null;
  feedbackMode: string;
  contour: {
    active: boolean;
    id: string | null;
    duration: number;
    min: number;
    max: number;
    within: number;
    scored: number;
    points: Array<L.Point | null>;
    lastDot: L.Point | null;
    reason: string | null;
    band?: boolean;
    /** The latest score's exercise time, and whether that frame was on the path. */
    nowS?: number;
    onPath?: boolean;
  };
  selfRating: number | null;
  practiceRecords: Contracts['PracticeRecordList']['items'];
  practiceRecordsFailed: boolean;
  goalProfile?: string;
  lastSummary?: Recap | null;
}
/** The Take settings sheet's sections, built once by take-settings.ts and moved into the sheet. */
export interface TakeSettingsSections {
  feedback: HTMLElement;
  show: HTMLElement;
  microphone: HTMLElement;
  mark: HTMLElement;
}

export interface PracticeUI {
  transportBtn: HTMLButtonElement;
  /** The transport's caption, where the take's messages show (practice.ts setStatus). */
  status: HTMLParagraphElement;
  /** The transport: the state or the time, the start and stop circle, the level and Settings. */
  transport: ReturnType<typeof transport>;
  /** The Running header's content: the exercise and the feedback chip. */
  runningHeader: ReturnType<typeof runningHeader>;
  feedbackChip: ReturnType<typeof choiceChip>;
  /** Take settings' sections, built once and adopted by the sheet on each open. */
  takeSettings: TakeSettingsSections;
  /** Take settings' Show choice: Pitch, Resonance or Both. */
  gaugeChoice: HTMLElement;
  /** The line under the Feedback choice for the chosen mode, and the locked chip a stage forcing Blind shows in its place. */
  feedbackNote: HTMLParagraphElement;
  feedbackLock: HTMLElement;
  /** The top of the content column, where the take's interruption notices go. */
  noticeSlot: HTMLDivElement;
  savedAnalysisSlot: HTMLDivElement;
  exercisePicker: HTMLDivElement;
  /** The sequence controls under the gauge. */
  takeRow: HTMLDivElement;
  /** Glance's caption above the dimmed gauge. */
  /** Glance's "Hold to peek" button. */
  peekButton: HTMLButtonElement;
  listenForLabel: HTMLParagraphElement;
  listenFor: HTMLParagraphElement;
  /** Says that Practice keeps its takes in memory because the browser blocks site storage. */
  storageNotice: HTMLParagraphElement;
  exerciseSelect: HTMLSelectElement;
  exerciseTitle: HTMLHeadingElement;
  /** The live resonance estimate's evidence tier chip beside the title, shown for a resonance exercise. */
  exerciseTag: HTMLElement;
  exerciseCopy: HTMLParagraphElement;
  gaugesRow: HTMLDivElement;
  guardrail: HTMLParagraphElement;
  contrast: ReturnType<typeof contrastPrompt>;
  feedbackControl: HTMLElement;
  contourLabel: HTMLSpanElement;
  contourPct: HTMLSpanElement;
  contourTarget: SVGPathElement;
  contourTrace: SVGPathElement;
  contourDot: SVGCircleElement;
  contourStrip: HTMLDivElement;
  gaugeZone: HTMLDivElement;
  blindCard: HTMLDivElement;
  cueText: HTMLParagraphElement;
  cueCard: HTMLDivElement;
  gaugePanel: HTMLDivElement;
  /** Free practice's entry to today's session. */
  sessionEntryBtn: HTMLButtonElement;
  exerciseStatus: HTMLParagraphElement;
  exerciseRetryBtn: HTMLButtonElement;
  /** The guided session's block above the picker: the session header and the locked chip. */
  sessionBlock: HTMLDivElement;
  sessionHeader: ReturnType<typeof sessionHeader>;
  /** The session header the Running header carries on a phone while a guided take runs. */
  runningSessionHeader: ReturnType<typeof sessionHeader>;
  /** "Blind for this stage", on a guided stage that forces Blind. */
  stageLock: HTMLElement;
  /** The active stage's kind and length under the picker's title: "Drill, 2 min". */
  stageCaption: HTMLParagraphElement;
  sessionContext: HTMLParagraphElement;
  /** The blocks under the stage: the session context and the exercise modules' blocks. */
  extras: HTMLDivElement;
  /** The recap's first line on a phone: "Pitch glide take, 1:24". */
  summaryHeadline: HTMLParagraphElement;
  closeComparison?: () => void;
  recapPlayer: ReturnType<typeof takePlayer>;
  ratingBlock: HTMLDivElement;
  recapScales: HTMLDivElement;
  summaryStats: HTMLDivElement;
  recapDelta: HTMLDivElement;
  takeQualityNote: HTMLParagraphElement;
  numbersBlock: HTMLDivElement;
  saveBtn: HTMLButtonElement;
  discardBtn: HTMLButtonElement;
  summaryActions: HTMLElement;
  saveHint: HTMLParagraphElement;
  saveError: HTMLParagraphElement;
  loader: HTMLDivElement;
  recapPanel: HTMLElement;
  recapHeadline: HTMLDivElement;
  recapNumbers: HTMLDivElement;
  recapAfterNumbers: HTMLDivElement;
  /** Pitch through the take, at the end of the numbers. */
  recapLane: HTMLDivElement;
  recapDecision: HTMLDivElement;
  main: HTMLElement;
  feedbackButtons: Record<string, HTMLButtonElement>;
  ratingRadios: HTMLInputElement[];
  /** "Skip to the numbers". */
  skipRatingBtn: HTMLButtonElement;
}
