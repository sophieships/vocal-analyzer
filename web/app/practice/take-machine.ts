/*
 * One live take's lifecycle (ADR 0011): Start to the recap's decision, as one state value. Each take
 * gets its own machine, so a superseded take's late events reach only its own closed machine. Only
 * `stopping` produces a recap; a terminal event in `recap` or `closed` changes nothing, except that a
 * save finishing after the recap opened gives the recap its held job.
 */
import type { Interruption, RealtimeController } from '../realtime-client';
import { createMachine, type Effects } from '../shared/machine';

/** An interruption, with the take's audio when it could not be saved and is offered for download. */
export interface TakeInterruption extends Interruption {
  recording?: File;
}

export type TakeState =
  | { kind: 'idle' }
  // `leaving`: the person left #practice or the tab was hidden; the startup ends as cancelled.
  | { kind: 'starting'; leaving: boolean }
  // `heard`: audio arrived, so a failure keeps the take instead of cancelling it.
  | { kind: 'running'; heard: boolean }
  // `stoppedAtMs` is the Stop click; null when the take ended without Stop.
  | {
      kind: 'stopping';
      stoppedAtMs: number | null;
      interruption?: Interruption;
      switchToFreePractice?: true;
    }
  // `message` replaces the recap's "Not saved yet."; `recording` is the unsaved audio after Stop.
  | {
      kind: 'recap';
      stoppedAtMs: number | null;
      heldJobId: string | null;
      interruption?: TakeInterruption;
      switchToFreePractice?: true;
      message: string;
      recording?: File;
    }
  // `message` is null after the recap's decision; otherwise the startup ended with it. `heldJobId`
  // is a job a cancelled startup was saved into, which nobody decides about.
  | { kind: 'closed'; message: string | null; recording?: File; heldJobId?: string };

export type TakeEvent =
  // `heard`: the client had captured audio when it reported the start.
  | { type: 'start' }
  | { type: 'started'; heard: boolean }
  | { type: 'packet' }
  | { type: 'stop'; atMs: number; switchToFreePractice?: true }
  | { type: 'leave'; atMs: number }
  | { type: 'hidden' }
  | { type: 'interrupted'; interruption: Interruption }
  | { type: 'stopped'; jobId: string | null; interruption?: Interruption }
  | { type: 'failed'; message: string; recording?: File }
  | { type: 'timeout' }
  | { type: 'decided'; outcome: 'saved' | 'discarded' };

export const TAKE_CANCELLED = 'Practice take canceled.';
const FINALIZE_TIMED_OUT =
  'Final analysis did not finish. Check Recordings before recording again.';
/** How long a stopped take waits for its save before the recap opens without it. */
const FINALIZE_LIMIT_MS = 120000;

function recap(
  s: Extract<TakeState, { kind: 'stopping' }>,
  rest: {
    heldJobId?: string | null;
    message?: string;
    recording?: File;
    interruption?: TakeInterruption;
  }
): TakeState {
  return {
    kind: 'recap',
    stoppedAtMs: s.stoppedAtMs,
    heldJobId: null,
    message: '',
    interruption: s.interruption,
    ...(s.switchToFreePractice ? { switchToFreePractice: true } : {}),
    ...rest,
  };
}

function step(s: TakeState, e: TakeEvent): TakeState {
  switch (s.kind) {
    case 'idle':
      return e.type === 'start' ? { kind: 'starting', leaving: false } : s;
    case 'starting':
      if (e.type === 'started') return s.leaving ? s : { kind: 'running', heard: e.heard };
      if (e.type === 'leave' || e.type === 'hidden')
        return s.leaving ? s : { kind: 'starting', leaving: true };
      if (e.type === 'stopped')
        return {
          kind: 'closed',
          message: TAKE_CANCELLED,
          ...(e.jobId ? { heldJobId: e.jobId } : {}),
        };
      if (e.type === 'failed')
        return s.leaving
          ? { kind: 'closed', message: TAKE_CANCELLED }
          : { kind: 'closed', message: e.message, recording: e.recording };
      return s;
    case 'running':
      if (e.type === 'packet') return s.heard ? s : { kind: 'running', heard: true };
      if (e.type === 'stop')
        return {
          kind: 'stopping',
          stoppedAtMs: e.atMs,
          ...(e.switchToFreePractice ? { switchToFreePractice: true } : {}),
        };
      if (e.type === 'leave') return { kind: 'stopping', stoppedAtMs: e.atMs };
      if (e.type === 'interrupted')
        return { kind: 'stopping', stoppedAtMs: null, interruption: e.interruption };
      if (e.type === 'failed' && !s.heard)
        return { kind: 'closed', message: e.message, recording: e.recording };
      if (e.type === 'stopped' || e.type === 'failed')
        return step({ kind: 'stopping', stoppedAtMs: null }, e);
      return s;
    case 'stopping':
      if (e.type === 'interrupted') return { ...s, interruption: e.interruption };
      if (e.type === 'stopped')
        return recap(s, {
          heldJobId: e.jobId,
          ...(e.interruption ? { interruption: e.interruption } : {}),
        });
      if (e.type === 'timeout') return recap(s, { message: FINALIZE_TIMED_OUT });
      if (e.type !== 'failed') return s;
      // After Stop a failure is the save's, said in the status line; otherwise it ended the take.
      return s.stoppedAtMs !== null
        ? recap(s, { message: e.message, recording: e.recording })
        : recap(s, {
            interruption: { message: e.message, cause: 'failure', recording: e.recording },
          });
    case 'recap':
      if (e.type === 'stopped' && e.jobId && !s.heldJobId)
        return { ...s, heldJobId: e.jobId, message: '', recording: undefined };
      if (e.type === 'decided') return { kind: 'closed', message: null };
      return s;
    case 'closed':
      return s;
  }
}

/** A take's machine with its own effects: the startup's hidden-tab check and the save's limit. */
export function createTakeMachine(
  initial: TakeState,
  enter: (state: TakeState, effects: Effects<TakeEvent>) => void
) {
  return createMachine<TakeState, TakeEvent>({
    initial,
    step,
    // One scope per state: a state with new data keeps its effects, so the save's limit runs on.
    scopes: (state) => [state.kind],
    enter(state, _scope, effects) {
      switch (state.kind) {
        case 'starting':
          if (document.visibilityState === 'hidden') effects.dispatch({ type: 'hidden' });
          break;
        case 'stopping': {
          const timer = setTimeout(() => effects.dispatch({ type: 'timeout' }), FINALIZE_LIMIT_MS);
          effects.signal.addEventListener('abort', () => clearTimeout(timer));
          break;
        }
        case 'idle':
        case 'running':
        case 'recap':
        case 'closed':
          break;
        default: {
          const unhandled: never = state;
          void unhandled;
        }
      }
      enter(state, effects);
    },
  });
}

/** One take: its machine and the realtime client that captures it. */
export interface LiveTake {
  machine: ReturnType<typeof createTakeMachine>;
  client: RealtimeController;
}

type Holder = { liveTake: LiveTake | null };
export const takeState = (state: Holder): TakeState =>
  state.liveTake?.machine.get() ?? { kind: 'idle' };
export const takeKind = (state: Holder) => takeState(state).kind;
/** From the Start click to the end of the save: the take holds the transport. */
export const takeBusy = (state: Holder) =>
  ['starting', 'running', 'stopping'].includes(takeKind(state));
/** Capture runs or the stopped take is being saved: the transport reads Stop. */
export const takeLive = (state: Holder) => ['running', 'stopping'].includes(takeKind(state));
export const recapPending = (state: Holder) => takeKind(state) === 'recap';
/** The open recap's held job, once the save has given one. */
export function heldJobId(state: Holder) {
  const s = takeState(state);
  return s.kind === 'recap' ? s.heldJobId : null;
}
/** The Stop click of a take that is ending, or null. */
export function stoppedAtMs(state: Holder) {
  const s = takeState(state);
  return s.kind === 'stopping' || s.kind === 'recap' ? s.stoppedAtMs : null;
}
