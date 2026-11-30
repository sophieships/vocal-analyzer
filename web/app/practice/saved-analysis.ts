/*
 * The saved take's analysis, followed from the Practice screen: after a linked Save a notice
 * tracks the analysis to its terminal state, which is the saved take's card once the result is
 * read (saved-card.ts), and a take started while it runs says it waits for the worker. Each Save
 * has its own machine (saved-take-machine.ts); this file runs its effects and draws its notice.
 */
import { application } from '../application/bootstrap';
import { notice, setNoticeProgress } from '../components/notice';
import { focusBeforeNoticeRemoval, placeSheetNotice } from '../components/sheet';
import { el } from '../shared/dom-helpers';
import type { Effects } from '../shared/machine';
import { jobStepText } from '../studio/studio-notices';
import { studioLibrary } from '../studio/studio-library';
import { uploadQueue } from '../upload-queue';
import { savedResonance, savedResonanceFailed } from './saved-card';
import { savedCardPlayer } from './saved-card-player';
import { createSavedTakeMachine, type SavedEvent, type SavedState } from './saved-take-machine';
import type { PracticeUI } from './types';

export interface SavedFollowHost {
  ui: PracticeUI;
  /** The resonance unit Settings shows. */
  unit(): string;
  /** True while Practice is not the page shown. */
  away(): boolean;
}

type CardPlayer = ReturnType<typeof savedCardPlayer>;

interface SavedFollow {
  machine: ReturnType<typeof createSavedTakeMachine>;
  /** True when focus is in the Save's notice. */
  focused(): boolean;
  /** Draws the card's value again in the unit Settings now shows. */
  redraw(): void;
}

// The Save followed now: only one take's analysis is followed at a time, since this surface
// shows a single saved-take notice. A newer Save replaces it.
let followed: SavedFollow | null = null;

// A take started while a saved take is being analyzed waits for the worker;
// say so in the startup status instead of leaving "Requesting microphone…"
// on screen for the length of the analysis.
export function startupStatus(msg: string) {
  const state = followed?.machine.get();
  return state?.kind === 'analyzing' && state.waits
    ? msg + ' The take will start when the running analysis finishes.'
    : msg;
}

/** Takes the saved take's notice off the page (Start, Dismiss); an analysis still running is still followed. */
export function dismissSavedNotice() {
  followed?.machine.dispatch({ type: 'dismiss' });
}

/** Settings changed the resonance unit: the saved take's card on the page follows it. */
export function applySavedResonanceUnit() {
  followed?.redraw();
}

/** Practice was left (`away`) or shown again: the card's player lets its audio go, or gets it again. */
export function savedTakeAway(away: boolean) {
  followed?.machine.dispatch({ type: 'away', away });
}

async function refreshSavedAnalysisLists() {
  // The take is now a done session: tell the library, which lists it. A failure is logged and
  // must not bubble into the queue's event handler and keep the follow from its end.
  try {
    await studioLibrary?.refresh();
  } catch (err) {
    console.warn('Practice saved-analysis Recordings refresh failed', err);
  }
}

// Recordings lists the take from Save, and #recordings/<id> opens its panel until the reading is ready.
function openRecordings(jobId: string) {
  return {
    label: 'Open in Recordings',
    onPress: () => {
      window.location.hash = 'recordings/' + jobId;
    },
  };
}

// A scope's effects. `follow`: the page's upload queue follows the job on the one event stream
// for it, so Recordings lists the take while it runs, and the machine reads the queue's events.
// `read`: one read of the take's session. `audio`: the card's player plays the recording until
// the scope ends.
function effects(host: SavedFollowHost, jobId: string, name: string, player: CardPlayer) {
  return function enter(
    _state: SavedState,
    scope: string,
    { signal, dispatch }: Effects<SavedEvent>
  ) {
    if (scope === 'read') {
      application.getSession(jobId).then(
        (session) => dispatch({ type: 'read', session, away: host.away() }),
        (error: unknown) => {
          console.warn("Practice could not read the saved take's result", error);
          dispatch({ type: 'unread' });
        }
      );
      return;
    }
    if (scope === 'audio') {
      void playAudio(jobId, player, signal);
      return;
    }
    // In the browser build one acoustic worker serves both analysis and live capture, and a live
    // take is granted the worker only when the running analysis finishes; the native server runs
    // the two independently.
    application.getCapabilities().then(
      (caps) => dispatch({ type: 'waits', waits: caps.environment === 'browser' }),
      (error: unknown) => {
        console.warn('Practice could not read the application capabilities', error);
      }
    );
    const stop = uploadQueue.subscribe((event) => {
      if (event.type === 'changed' || event.id !== jobId) return;
      const entry = uploadQueue.jobs.get(jobId);
      if (event.type === 'progress') {
        // After a lost stream the queue asks the job's status before the row says anything.
        if (entry?.checking) dispatch({ type: 'checking' });
        else if (entry)
          dispatch({
            type: 'progress',
            phase: entry.phase ?? 'analyzing',
            fraction: entry.fraction ?? 0,
          });
        return;
      }
      if (event.type === 'done') {
        void refreshSavedAnalysisLists();
        dispatch({ type: 'done' });
      } else if (event.type === 'failed') {
        if (entry?.code === 'CONNECTION_LOST') dispatch({ type: 'ended', outcome: 'unchecked' });
        else if (entry?.code === 'JOB_GONE') dispatch({ type: 'ended', outcome: 'gone' });
        else {
          // Keep the server's diagnostic rather than dropping it behind the generic notice.
          console.warn('Practice saved-analysis failed', entry?.code, entry?.message);
          dispatch({ type: 'ended', outcome: 'failed' });
        }
      }
    });
    signal.addEventListener('abort', stop, { once: true });
    try {
      uploadQueue.adopt(jobId, name);
    } catch (error) {
      console.warn('Practice saved-analysis watcher could not attach', error);
      dispatch({ type: 'ended', outcome: 'unchecked' });
    }
  };
}

async function playAudio(jobId: string, player: CardPlayer, signal: AbortSignal) {
  try {
    const artifact = await application.sessionAudio(jobId, signal);
    if (signal.aborted) {
      artifact.release();
      return;
    }
    await player.attach(artifact, signal);
  } catch (error) {
    if (!signal.aborted) console.warn("Practice could not load the saved take's audio", error);
  }
}

// The Save's notice at the top of Practice's content column: one notice for this subject, updated
// in place while the analysis runs and replaced by its outcome. It never takes focus; a
// replacement keeps focus on its action. `focus`: the replaced Save's notice had focus.
function savedNotice(
  host: SavedFollowHost,
  jobId: string,
  machine: SavedFollow['machine'],
  player: CardPlayer,
  focus: boolean
) {
  const { ui } = host;
  const dismiss = {
    label: 'Dismiss',
    kind: 'quiet' as const,
    onPress: () => machine.dispatch({ type: 'dismiss' }),
  };
  let node: HTMLElement | null = null;
  // The card's body, filled in place by Retry and by a change of unit.
  let body: HTMLElement | null = null;

  function put(next: HTMLElement | null) {
    const hadFocus = focus || (!!node && node.contains(document.activeElement));
    focus = false;
    if (!next && node) focusBeforeNoticeRemoval(node);
    node?.remove();
    node = next;
    body = null;
    if (!next) return;
    ui.noticeSlot.prepend(next);
    placeSheetNotice(next);
    if (hadFocus) next.querySelector<HTMLElement>('.va-notice__actions button')?.focus();
  }
  function progress(fraction: number, caption: string) {
    if (node?.classList.contains('va-notice--progress')) {
      setNoticeProgress(node, fraction, caption);
      return;
    }
    put(
      notice({
        kind: 'progress',
        title: 'Analyzing your take',
        caption,
        fraction,
        actions: [openRecordings(jobId), dismiss],
      })
    );
  }
  function content(state: Extract<SavedState, { kind: 'card' | 'unread' }>) {
    return state.kind === 'card'
      ? savedResonance(state.session, host.unit())
      : savedResonanceFailed(() => machine.dispatch({ type: 'retry' }));
  }
  // The card replaces the progress notice whole, so it is announced once with its value; Retry
  // fills its body in place. The player follows the value once the take's session is read.
  function card(state: Extract<SavedState, { kind: 'card' | 'unread' }>) {
    if (!body) {
      const slot = el('div', { class: 'va-saved-card__resonance', children: [content(state)] });
      const children = state.kind === 'card' ? [slot, player.root] : [slot];
      put(
        notice({
          kind: 'finished',
          title: 'The full reading is ready',
          body: el('div', { class: 'va-saved-card', children }),
          actions: [openRecordings(jobId), dismiss],
        })
      );
      body = slot;
      return;
    }
    if (state.kind === 'unread' && state.retrying) {
      body.querySelectorAll('button').forEach((b) => {
        b.disabled = true;
      });
      return;
    }
    // A card already drawn changes only when Practice is left or shown again; its player follows.
    if (state.kind === 'card' && player.root.isConnected) return;
    const hadFocus = body.contains(document.activeElement);
    const next = content(state);
    body.replaceChildren(next);
    if (state.kind === 'card') body.after(player.root);
    if (hadFocus)
      (
        next.querySelector('button') ??
        node!.querySelector<HTMLElement>('.va-notice__actions button')
      )?.focus();
  }

  function render(state: SavedState) {
    switch (state.kind) {
      case 'analyzing':
        if (!state.shown) put(null);
        else
          progress(
            state.fraction,
            state.checking ? 'Checking how the analysis is going…' : jobStepText(state.phase)
          );
        return;
      // The progress notice stays until the take's result is read.
      case 'reading':
        return;
      case 'card':
      case 'unread':
        card(state);
        return;
      case 'ended':
        if (state.outcome === 'failed')
          put(
            notice({
              kind: 'error',
              title: 'The full analysis failed',
              caption: 'Your practice summary is saved.',
              actions: [openRecordings(jobId), dismiss],
            })
          );
        else if (state.outcome === 'unchecked')
          put(
            notice({
              kind: 'warning',
              title: "Couldn't check the full analysis",
              caption:
                'Your practice summary is saved. Reload to check the analysis in Recordings.',
              actions: [openRecordings(jobId), dismiss],
            })
          );
        else
          put(
            notice({
              kind: 'warning',
              title: 'The full analysis is no longer available',
              caption: 'Your practice summary is saved.',
              actions: [dismiss],
            })
          );
        return;
      case 'hidden':
        put(null);
    }
  }
  function redraw() {
    const state = machine.get();
    if (state.kind === 'card' && body)
      body.replaceChildren(savedResonance(state.session, host.unit()));
  }
  return { render, redraw, focused: () => !!node && node.contains(document.activeElement) };
}

// After a linked Save, follow the analysis to its terminal state, so a failed
// analysis is never presented as eternally "running". The upload queue's
// watcher (capped reconnects) follows it, the same as an upload. `name` is the take's name in
// Recordings.
export function watchSavedAnalysis(host: SavedFollowHost, jobId: string, name: string) {
  // The prior Save stops reading its events and drops a read in flight; the queue still follows
  // its job for Recordings.
  const hadFocus = followed?.focused() ?? false;
  followed?.machine.dispatch({ type: 'replaced' });
  const player = savedCardPlayer();
  const machine = createSavedTakeMachine(effects(host, jobId, name, player));
  const view = savedNotice(host, jobId, machine, player, hadFocus);
  machine.subscribe(view.render);
  // The follow may have ended while the machine started (the queue could not adopt the job).
  view.render(machine.get());
  followed = { machine, focused: view.focused, redraw: view.redraw };
}
