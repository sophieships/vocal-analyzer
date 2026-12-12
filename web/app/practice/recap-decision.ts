/*
 * The recap's one decision about a finished take, after the ear-first gate (recap-rating.ts):
 * Save or Discard. Save asks for the analyzer where it is not downloaded, creates the practice
 * record from the take log, then submits the held analysis; Discard, after the Confirm sheet,
 * deletes both.
 */
import { application } from '../application/bootstrap';
import { ApplicationError } from '../application/contracts';
import type { PracticeRecordCreate2 } from '../application/generated';
import { authErrorMessage } from '../shared/auth-fetch';
import { setButtonKind } from '../components/button';
import { confirmSheet } from '../components/confirm-sheet';
import { setControlLocked } from '../shared/control-lock';
import { analyzerCheckError } from '../runtime-consent';
import { errorMessage } from '../shared/dom-helpers';
import { exerciseName } from '../recordings-format';
import type { TakeWriter } from '../application/take-log';
import { practiceTakeLog } from '../practice-take-log';
import { createTakeRecovery, TAKE_RECORD_DELETED } from '../application/take-recovery';
import { createRecapRating } from './recap-rating';
import { registry } from './registry';
import { heldJobId, takeState } from './take-machine';
import { contextFields } from '../application/take-records';
import type { PracticeState, PracticeUI } from './types';

export interface RecapDecisionHost {
  state: PracticeState;
  ui: PracticeUI;
  /** The take log the current take writes, or null once the decision released it. */
  writer(this: void): TakeWriter | null;
  releaseWriter(): void;
  /** The record fields the take log carries for the recap's take. */
  practice(): Partial<PracticeRecordCreate2>;
  setStatus(this: void, msg: string): void;
  clearSessionPanel(): void;
  showGauges(): void;
  /** Shows the take's figures beside the recap, which Stop emptied. */
  showTakeNumbers(): void;
  resolveStage(outcome: 'saved' | 'discarded', switchToFree: boolean): void;
  /** Runs the exercise reload the recap held (library-loader.ts), such as a goal change's new plan. */
  reloadDeferred(): void;
  loadPracticeRecords(): void;
  /** Follows the saved take's analysis; `name` is the take's name in Recordings. */
  watchSavedAnalysis(jobId: string, name: string): void;
  consentSignal(): AbortSignal;
  /**
   * Resolves true once the analyzer is there for the take's analysis: at once when it is
   * installed, else after the download question and the download. False for Not now.
   */
  analyzerAgreed(this: void, signal: AbortSignal): Promise<boolean>;
}

export function createRecapDecision(host: RecapDecisionHost) {
  const { state, ui, setStatus } = host;
  // The take's record fields with every stopped module's fields null.
  const practice = () => registry.nullStopped(host.practice());
  let deciding = false;
  // Save cannot succeed again: a Save answered 409 and the record list holds the take, or the
  // user deleted the take's record.
  let saveClosed = false;

  const rating = createRecapRating({
    state,
    ui,
    writer: host.writer,
    practice,
    revealed: () => {
      ui.closeComparison?.();
      setButtonKind(ui.saveBtn, 'primary');
      host.showTakeNumbers();
      registry.call('onReveal', state);
    },
  });

  // Show a failure in a copy of the alert that replaces it. A screen reader announces an alert
  // when it is added; one hidden and shown again with the same text, within one frame, is not
  // announced again.
  function showAlert<T extends HTMLElement>(alert: T, text: string): T {
    const shown = alert.cloneNode(false) as T;
    shown.textContent = text;
    shown.style.display = '';
    alert.replaceWith(shown);
    return shown;
  }

  // A fresh recap: no rating, Save Secondary, and `render` to build the numbers on reveal.
  function resetRatingGate(render: () => void) {
    saveClosed = false;
    lockRecapDecision(false);
    setButtonKind(ui.saveBtn, 'secondary');
    rating.reset(render);
  }

  function lockRecapDecision(locked: boolean) {
    deciding = locked;
    setControlLocked(ui.discardBtn, locked);
    setControlLocked(ui.saveBtn, locked || saveClosed);
  }

  // A 409 means the store holds a different body under this take's record id. When the record
  // list has that id, the take is saved and only its recap is left to clear.
  async function storedElsewhere(err: unknown, recordId: string) {
    if (!(err instanceof ApplicationError && err.status === 409)) return false;
    try {
      return (await application.listPracticeRecords()).items.some(
        (record) => record.id === recordId
      );
    } catch (error) {
      console.warn('Practice records could not be listed after a 409', error);
      return false;
    }
  }

  function closeRecap(outcome: 'saved' | 'discarded') {
    const take = takeState(state);
    state.lastSummary = null;
    state.liveTake?.machine.dispatch({ type: 'decided', outcome });
    if (outcome === 'discarded') host.showTakeNumbers();
    host.clearSessionPanel();
    host.showGauges();
    host.resolveStage(outcome, take.kind === 'recap' && take.switchToFreePractice === true);
    host.reloadDeferred();
  }

  // Discard keeps the active rung: the user discards a take to do it again. A take that was never
  // saved has no undo, so Discard asks first through the Confirm sheet, unless `confirm` is false
  // (a take with no voice keeps nothing worth asking about). A failure to discard reports under the
  // recap's buttons, in the alert Save failures use, and gives focus back to the button pressed.
  // The teardown after it is the page's own work: a throw there is a page bug, left uncaught.
  async function discardSummary(
    pressed: HTMLButtonElement = ui.discardBtn,
    confirm = true
  ): Promise<'discarded' | 'kept' | 'failed'> {
    if (deciding || !state.lastSummary) return 'failed';
    // A failure from an earlier try goes first, so a repeated one is announced again.
    ui.saveError.style.display = 'none';
    if (confirm) {
      // While the sheet is open, and in the turn between its answer and the lock, no other
      // decision starts.
      deciding = true;
      // Keep it gives focus back to the recap's Discard even where a click does not focus a button;
      // from an interruption notice, to whatever held focus.
      const opener =
        ui.recapPanel.style.display === 'none'
          ? (document.activeElement as HTMLElement | null)
          : pressed;
      const discard = await confirmSheet(
        {
          title: 'Discard this take?',
          body: 'It was never saved, so its recording and numbers are deleted for good.',
          confirmLabel: 'Discard the take',
        },
        opener
      );
      deciding = false;
      if (!discard) return 'kept';
    }
    const jobId = heldJobId(state);
    lockRecapDecision(true);
    const failure = await (async () => {
      const writer = host.writer();
      if (!writer) return;
      const recovery = createTakeRecovery(
        await practiceTakeLog(),
        (...args) => application.finalizeRecording(...args),
        application
      );
      await recovery.discardOwned(writer, jobId);
      host.releaseWriter();
    })().then(
      () => null,
      (error: unknown) => "Couldn't discard: " + errorMessage(error)
    );
    lockRecapDecision(false);
    if (failure !== null) {
      // Focus first, as Save does, then the alert.
      pressed.focus();
      ui.saveError = showAlert(ui.saveError, failure);
      return 'failed';
    }
    registry.call('onDiscard', state.take, state);
    setStatus('Stopped.');
    closeRecap('discarded');
    return 'discarded';
  }

  // Save analyzes the take, so on a device without the analyzer it asks first (SYSTEM-STATES.md
  // §4). The question takes Save as its opener before the lock. Not now, or a download
  // given up, leaves the recap as it was, with Save focused.
  function saveSummary() {
    if (deciding || !state.lastSummary) return;
    const s = state.lastSummary;
    ui.saveError.style.display = 'none';
    const signal = host.consentSignal();
    const agreed = host.analyzerAgreed(signal);
    lockRecapDecision(true);
    void agreed.then(
      function (yes) {
        if (yes) {
          persist(s);
          return;
        }
        lockRecapDecision(false);
        if (!signal.aborted) ui.saveBtn.focus();
      },
      function (error: unknown) {
        lockRecapDecision(false);
        if (signal.aborted) return;
        ui.saveBtn.focus();
        ui.saveError = showAlert(ui.saveError, analyzerCheckError(error));
      }
    );
  }

  function persist(s: NonNullable<PracticeState['lastSummary']>) {
    // A failed rating write reports beside the rating, as it does from Show results; any other
    // failure reports under Save. Either gives focus back to Save once Save is enabled again, or
    // to Discard when the failure leaves Save disabled.
    let ratingFailed = false,
      failure: string | null = null;
    (async () => {
      await rating.ensureShown().catch((error) => {
        ratingFailed = true;
        throw error;
      });
      const log = await practiceTakeLog();
      const writer = host.writer()!;
      const jobId = heldJobId(state);
      await writer.update({
        context: state.take!,
        practice: { ...practice(), self_rating: state.selfRating },
        ...(jobId ? { jobId } : {}),
      });
      // A module that stops during the save's later awaits loses its fields from the record it sends;
      // the fields the host lays over the take log's row stay the host's.
      const recovery = createTakeRecovery(
        log,
        (...args) => application.finalizeRecording(...args),
        {
          ...application,
          createPracticeRecord: (body) =>
            application.createPracticeRecord({
              ...registry.nullStopped(body),
              self_rating: state.selfRating,
              ...contextFields(state.take!),
            } as typeof body),
        }
      );
      return recovery.saveOwned(writer);
    })()
      .then(function ({ job_id, practice: saved }) {
        host.releaseWriter();
        if (!saved) throw new Error('The practice record was not saved.');
        registry.call('onSaved', saved, state);
        setStatus('Saved to your practice log.');
        host.watchSavedAnalysis(job_id, exerciseName(saved.exercise));
        closeRecap('saved');
        host.loadPracticeRecords(); // keep the recap delta fresh for the next take
      })
      .catch(async function (err: unknown) {
        console.error('Practice save failed', err);
        if (ratingFailed) {
          failure = errorMessage(err);
          return;
        }
        // The save deleted the analysis it made, which no record links; Discard clears the take.
        if (err instanceof ApplicationError && err.code === 'practice_record_deleted') {
          saveClosed = true;
          failure = TAKE_RECORD_DELETED;
          return;
        }
        if (await storedElsewhere(err, s.recordId)) {
          saveClosed = true;
          failure = 'This take is already in your practice log.';
          return;
        }
        // An auth refusal (401/403) is fixable — point at the key field instead
        // of blaming the session content. Other 4xx will fail identically
        // forever — don't tell the user to retry a request the server refused.
        // An error that never reached a server (the browser build's own store)
        // carries its own advice, such as reloading or freeing space.
        const status = err instanceof ApplicationError ? err.status : undefined;
        const serverFailure =
          status != null || (err instanceof ApplicationError && err.code === 'NETWORK_ERROR');
        failure =
          authErrorMessage(status) ||
          (status != null && status >= 400 && status < 500
            ? 'The server refused this take (HTTP ' + status + "), so it can't be saved."
            : serverFailure
              ? "Couldn't save. Check the server and try again."
              : "Couldn't save: " + errorMessage(err));
      })
      .finally(() => {
        lockRecapDecision(false);
        if (failure === null) return;
        // Focus first: a focus change cuts off speech already under way. A failed rating write
        // reports beside the rating.
        // When Save stays disabled, Discard is the one action left.
        (saveClosed ? ui.discardBtn : ui.saveBtn).focus();
        if (!ratingFailed) ui.saveError = showAlert(ui.saveError, failure);
      });
  }

  // A module that stops while the recap is up loses its fields from the take log row too, which
  // recovery would save after a reload. A rating being written lands first, so the row keeps it.
  registry.onStop(() => {
    const pending = rating.pending() ?? Promise.resolve();
    void pending
      .catch(() => {})
      .then(() => {
        const writer = host.writer();
        // A missing row was saved or discarded: there is nothing left to rewrite.
        if (writer && state.lastSummary)
          return writer.update({ practice: { ...practice(), self_rating: state.selfRating } });
      })
      .catch((error) => {
        if (!(error instanceof ApplicationError && error.code === 'NOT_FOUND'))
          setStatus(errorMessage(error));
      });
  });

  return { resetRatingGate, revealed: rating.shown, save: saveSummary, discard: discardSummary };
}
