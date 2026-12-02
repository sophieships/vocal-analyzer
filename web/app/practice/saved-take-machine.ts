/*
 * One Save's follow from Practice (ADR 0011): the take's analysis to its card, as one state value.
 * Each Save gets its own machine, so the late events and reads of a Save a newer one replaced reach
 * only its own hidden machine. The installed app can hide an analysis still running, which is
 * followed to its end for Recordings.
 */
import { applicationMode } from '../application/mode';
import type { Contracts } from '../application/contracts';
import { createMachine, type Effects } from '../shared/machine';

/** How a finished follow ended without a result: the job failed, its status could not be read, or it is gone. */
type SavedFailure =
  | { outcome: 'failed'; code?: string; detail?: string }
  | { outcome: 'unchecked' | 'gone' };

export type SavedState =
  // `shown`: the progress notice is on the page. `checking`: the queue asks the job's status
  // after a lost stream.
  | {
      kind: 'analyzing';
      shown: boolean;
      phase: string;
      fraction: number;
      checking: boolean;
    }
  // The analysis finished; the progress notice stays while the take's session is read.
  | { kind: 'reading' }
  // `away`: Practice is not the page shown, so the card's player holds no audio.
  | { kind: 'card'; session: Contracts['Session']; away: boolean }
  // The session could not be read: the card says so with Retry. `retrying` while Retry reads it.
  | { kind: 'unread'; retrying: boolean }
  | ({ kind: 'ended' } & SavedFailure)
  | { kind: 'submitting'; code?: string }
  // Nothing on the page and nothing followed: dismissed or Start pressed after the analysis
  // ended, or replaced by a newer Save.
  | { kind: 'hidden' };

export type SavedEvent =
  | { type: 'progress'; phase: string; fraction: number }
  | { type: 'checking' }
  | { type: 'done' }
  | { type: 'ended'; failure: SavedFailure }
  | { type: 'submitted' }
  // `away`: Practice was not the page shown when the read answered.
  | { type: 'read'; session: Contracts['Session']; away: boolean }
  | { type: 'unread' }
  | { type: 'retry' }
  // Practice was left (`away`) or shown again.
  | { type: 'away'; away: boolean }
  // Dismiss, or the press of Start: the notice leaves the page.
  | { type: 'dismiss' }
  // A newer Save replaced this one.
  | { type: 'replaced' };

const SAVED_START: SavedState = {
  kind: 'analyzing',
  shown: true,
  phase: 'queued',
  fraction: 0,
  checking: false,
};
const HIDDEN: SavedState = { kind: 'hidden' };

function step(s: SavedState, e: SavedEvent): SavedState {
  if (e.type === 'replaced') return s.kind === 'hidden' ? s : HIDDEN;
  switch (s.kind) {
    case 'analyzing':
      if (e.type === 'progress')
        return { ...s, phase: e.phase, fraction: e.fraction, checking: false };
      if (e.type === 'checking') return s.checking ? s : { ...s, checking: true };
      if (e.type === 'dismiss') return s.shown ? { ...s, shown: false } : s;
      if (e.type === 'done') return s.shown ? { kind: 'reading' } : HIDDEN;
      if (e.type === 'ended') return s.shown ? { kind: 'ended', ...e.failure } : HIDDEN;
      return s;
    case 'reading':
      if (e.type === 'read') return { kind: 'card', session: e.session, away: e.away };
      if (e.type === 'unread') return { kind: 'unread', retrying: false };
      return e.type === 'dismiss' ? HIDDEN : s;
    case 'unread':
      if (e.type === 'retry') {
        if (applicationMode === 'browser') return { kind: 'reading' };
        return s.retrying ? s : { kind: 'unread', retrying: true };
      }
      if (s.retrying && e.type === 'read')
        return { kind: 'card', session: e.session, away: e.away };
      if (s.retrying && e.type === 'unread') return { kind: 'unread', retrying: false };
      return e.type === 'dismiss' ? HIDDEN : s;
    case 'card':
      if (e.type === 'away') return s.away === e.away ? s : { ...s, away: e.away };
      return e.type === 'dismiss' ? HIDDEN : s;
    case 'ended':
      if (applicationMode === 'browser' && e.type === 'retry') {
        if (s.outcome === 'failed') return { kind: 'submitting', code: s.code };
        if (s.outcome === 'unchecked') return SAVED_START;
      }
      return e.type === 'dismiss' ? HIDDEN : s;
    case 'submitting':
      if (e.type === 'submitted') return SAVED_START;
      if (e.type === 'done') return { kind: 'reading' };
      return e.type === 'ended' ? { kind: 'ended', ...e.failure } : s;
    case 'hidden':
      return s;
  }
}

// `follow` holds the queue subscription for as long as the analysis runs, shown or not; `read`
// holds one read of the take's session; `audio` holds the card's recording while Practice shows.
function scopes(s: SavedState): readonly string[] {
  switch (s.kind) {
    case 'analyzing':
      return ['follow'];
    case 'reading':
      return ['read'];
    case 'unread':
      return s.retrying ? ['read'] : [];
    case 'submitting':
      return ['submit'];
    case 'card':
      return s.session.has_audio && !s.away ? ['audio'] : [];
    case 'ended':
    case 'hidden':
      return [];
    default: {
      const unhandled: never = s;
      void unhandled;
      return [];
    }
  }
}

/** A Save's machine; `enter` starts a scope's effects (saved-analysis.ts). */
export function createSavedTakeMachine(
  enter: (state: SavedState, scope: string, effects: Effects<SavedEvent>) => void
) {
  return createMachine<SavedState, SavedEvent>({ initial: SAVED_START, step, scopes, enter });
}
