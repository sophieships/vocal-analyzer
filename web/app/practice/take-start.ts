/*
 * The start of a take: the frozen take context and its bands, the realtime client's callbacks for
 * one startup, and the take writer the startup opens before capture begins.
 */
import type { Contracts } from '../application/contracts';
import { practiceTakeLog, SITE_STORAGE_BLOCKED, takeLogInMemory } from '../practice-take-log';
import { prefs as P } from '../prefs';
import { selectedExercise } from './reading-passage';
import { MicrophoneError } from '../microphone-access';
import { realtimeClient, type RealtimeCallbacks } from '../realtime-client';
import { exerciseName } from '../recordings-format';
import * as SP from '../session-plan-logic';
import { errorMessage, recordingDownloadButton } from '../shared/dom-helpers';
import type { TakeWriter } from '../application/take-log';
import type { Effects } from '../shared/machine';
import { app } from '../studio/app';
import { contrastTake } from './contrast';
import { savedFeedbackMode } from './feedback-fading';
import { renderGoalBand } from './goal-bands';
import { handlePacket } from './live-feed';
import { updateBands } from './live-gauges';
import { closeInterruption } from './interruptions';
import { registry } from './registry';
import { dismissSavedNotice, savedAnalysisPending } from './saved-analysis';
import { effectiveStageKind, setupExerciseContour } from './session-ladder';
import type { PracticeSurface } from './surface';
import { copyExposure, createTakeContext, segmentMachine } from './take-context';
import { finishSession, giveHeldJob } from './take-finish';
import {
  createTakeMachine,
  recapPending,
  TAKE_CANCELLED,
  takeBusy,
  type LiveTake,
  type TakeEvent,
  type TakeInterruption,
  type TakeState,
} from './take-machine';
import {
  clearSessionPanel,
  deleteHeldJob,
  segmentAction,
  resetTransport,
  showGauges,
  syncTransport,
} from './transport';

const PRACTICE_METRICS: NonNullable<Contracts['RealtimeConfig']['enabled_metrics']> = [
  'levels',
  'pitch',
  'sibilants',
  'resonance',
  'resonance_scale',
];

// One take: its machine and client, the take writer its startup opens, and its recap once shown.
interface Take extends LiveTake {
  writer?: TakeWriter;
  shown?: Promise<void>;
}
type Ended = Extract<TakeState, { kind: 'closed' }>;
const CANCEL: TakeEvent = { type: 'failed', message: TAKE_CANCELLED };

export async function freezeTake(surface: PracticeSurface) {
  const { state, ui, run } = surface;
  const generation = ++run.takeGeneration;
  const exercise = structuredClone(selectedExercise(state, P.get()?.reading_passage));
  state.takeDefinition = exercise;
  state.contrast = contrastTake(exercise);
  state.takeResonanceTarget = structuredClone(state.resonanceTarget);
  state.takeTargetLoadFailed = state.targetLoadFailed;
  const selected = segmentMachine(
    exercise,
    {
      savedMode: SP.resolveFeedbackMode(savedFeedbackMode(P.get()), effectiveStageKind(state)),
      cursors: state.contrast ? new Map() : state.segmentCursors,
    },
    state.sequenceId
  );
  run.takeSegmentMachine = selected.machine;
  run.takeExposure = selected.exposure;
  selected.exposure.startTake();
  if (run.sequenceControls)
    run.sequenceControls.hidden =
      !!state.contrast || !selected.machine || registry.hidesSequenceControls(state);
  const context = await createTakeContext(
    exercise,
    structuredClone(state.libraryProfile),
    structuredClone({
      ...state.targets,
      targets: { ...state.targets.targets, pitch: state.target, resonance: state.resonanceTarget },
    }),
    state.goalProfile ?? null,
    savedFeedbackMode(P.get()),
    selected.machine,
    selected.sequence?.id ?? null,
    registry.takeContext(state)
  );
  if (generation !== run.takeGeneration) return;
  copyExposure(context, selected.exposure);
  state.take = context;
  surface.fading.applyFeedbackMode();
  updateBands(state);
  renderGoalBand(state, ui);
}

// The first use explains microphone access before the browser asks. Start removes the saved
// take's notice off the page for good, so no result of its analysis shows during that question or
// the take. A newer press replaces one still waiting on the microphone, so a take run and saved
// meanwhile is not followed by a second take nobody asked for, with the newer Save's notice still up.
let pressed = new AbortController();
export function start(surface: PracticeSurface) {
  const { state } = surface;
  if (
    takeBusy(state) ||
    recapPending(state) ||
    savedAnalysisPending() ||
    !realtimeClient ||
    registry.transportLocked(state)
  )
    return;
  cancelPendingStart();
  const { signal } = pressed;
  dismissSavedNotice();
  const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  surface.microphone
    .ready(opener, signal)
    .then(function (allowed) {
      if (allowed && !signal.aborted) startTake(surface);
    })
    .catch(function (err) {
      surface.setStatus(errorMessage(err));
    });
}

/** A Start still waiting for the browser's permission starts no take: the person left Practice or pressed again. */
export function cancelPendingStart() {
  pressed.abort();
  pressed = new AbortController();
}

// The busy check also covers the startup window (microphone prompt and handshake), so a second
// click cannot start a second client feeding the same tallies. Each take has its own machine, so a
// superseded take's late callbacks reach only its own closed machine.
function startTake(surface: PracticeSurface) {
  const { state } = surface;
  if (takeBusy(state) || !realtimeClient || registry.transportLocked(state)) return;
  const take = createTake(surface, { kind: 'idle' });
  state.liveTake = take;
  take.machine.dispatch({ type: 'start' });
}

function createTake(surface: PracticeSurface, initial: TakeState): Take {
  const take = {} as Take;
  take.client = realtimeClient.create(takeCallbacks(surface, take));
  take.machine = createTakeMachine(initial, (s, effects) => enter(surface, take, s, effects));
  let previous = initial.kind;
  take.machine.subscribe((s) => {
    const was = previous;
    previous = s.kind;
    // Leaving during startup stops the client; its terminal ends the startup as cancelled.
    if (s.kind === 'starting' && s.leaving) take.client.stop();
    // A save that finished after the recap opened gives the recap its held job.
    if (was === 'recap' && s.kind === 'recap' && s.heldJobId) {
      const jobId = s.heldJobId;
      void take.shown?.then(() => giveHeldJob(surface, jobId));
    }
  });
  return take;
}

/** Puts a take Stopped at `stoppedAtMs` into its recap, as its save would; resolves once it shows. */
export function seedRecap(
  surface: PracticeSurface,
  end: { stoppedAtMs?: number | null; heldJobId?: string | null; interruption?: TakeInterruption }
) {
  const take = createTake(surface, { kind: 'stopping', stoppedAtMs: end.stoppedAtMs ?? null });
  surface.state.liveTake = take;
  take.machine.dispatch({
    type: 'stopped',
    jobId: end.heldJobId ?? null,
    interruption: end.interruption,
  });
  return take.shown!;
}

/** Marks a take running without its startup, for packets a test feeds to handlePacket. */
export function seedRunning(surface: PracticeSurface) {
  surface.state.liveTake = {
    client: realtimeClient.create({}),
    machine: createTakeMachine({ kind: 'running', heard: true }, () => {}),
  };
}

function enter(
  surface: PracticeSurface,
  take: Take,
  s: TakeState,
  { signal, dispatch }: Effects<TakeEvent>
) {
  const { state, ui } = surface;
  switch (s.kind) {
    case 'idle':
      return;
    case 'starting':
      void arm(surface, take, { signal, dispatch });
      return;
    case 'running':
      state.startMs = Date.now();
      if (state.contrast && surface.run.takeSegmentMachine) {
        ui.guardrail.textContent = 'Pitch outside your band';
        const machine = surface.run.takeSegmentMachine;
        ui.contrast.show(machine.current(), true);
        ui.contrast.next.addEventListener(
          'click',
          () => {
            segmentAction(surface, 'next');
            if (state.live) state.live.driftS = 0;
            ui.guardrail.hidden = true;
            ui.guardrail.textContent = 'Match the note from A';
            ui.contrast.show(machine.current(), false);
          },
          { signal, once: true }
        );
      }
      syncTransport(surface);
      ui.exerciseSelect.disabled = true;
      void surface.microphone.refresh();
      // The gauges wait for a voice: the empty plot with its edges, no number yet.
      state.gauges.forEach((g) => g.renderIdle(true));
      return;
    case 'stopping':
      // Stop finalizes the WAV into a held job (finalize: hold declared at start): Save submits its
      // analysis, Discard deletes it. The limit ending this state releases the client.
      surface.figures.hold();
      syncTransport(surface);
      take.client.stop();
      signal.addEventListener('abort', () => take.client.close());
      return;
    case 'recap':
      // After Stop, the audio of a take whose save failed is offered beside the status message.
      take.shown = finishSession(surface, s).then(() => {
        if (s.recording && !s.interruption)
          ui.status.append(' ', recordingDownloadButton(s.recording, 'btn-ghost'));
      });
      return;
    case 'closed':
      if (s.message !== null) endStartup(surface, take, s);
      return;
    default: {
      const unhandled: never = s;
      void unhandled;
      return;
    }
  }
}

// A startup that ended before the take ran: nothing was practiced, so there is no recap. A job the
// server minted for it is deleted, and so is the take log it opened.
function endStartup(surface: PracticeSurface, take: Take, s: Ended) {
  const { run, ui } = surface;
  if (s.heldJobId) deleteHeldJob(s.heldJobId);
  if (take.writer) {
    const abandoned = take.writer;
    void abandoned
      .remove()
      .catch(async (error) => {
        await abandoned.close();
        throw error;
      })
      .catch((error) => surface.setStatus(errorMessage(error)));
    if (run.takeWriter === take.writer) run.takeWriter = null;
  }
  resetTransport(surface, s.message!);
  if (s.recording) ui.status.append(' ', recordingDownloadButton(s.recording, 'btn-ghost'));
}

// The client reports; the take's machine decides. A take that dropped mid-way keeps what it
// recorded: the recap is computed from the packets already streamed.
function takeCallbacks(surface: PracticeSurface, take: Take): RealtimeCallbacks {
  const dispatch = (event: TakeEvent) => take.machine.dispatch(event);
  return {
    onPacket: (packet) => {
      dispatch({ type: 'packet' });
      handlePacket(surface, packet);
    },
    onPcm: (samples, sampleRateHz) => {
      registry.call('onPcm', samples, sampleRateHz, surface.state);
    },
    onStarted: () => dispatch({ type: 'started', heard: take.client.captureClock.now() > 0 }),
    onInterrupted: (interruption) => dispatch({ type: 'interrupted', interruption }),
    onStopped: (jobId, interruption) =>
      dispatch({ type: 'stopped', jobId: jobId || null, interruption }),
    onDiscarded: () => dispatch({ type: 'stopped', jobId: null }),
    onError: (message, recording) =>
      dispatch({ type: 'failed', message: message || 'Connection lost.', recording }),
    // The client's status hints describe the Studio preview panel; once the take runs Practice
    // owns its label, so only startup hints pass through.
    onStatus: function (msg) {
      if (take.machine.get().kind === 'starting') surface.setStatus(msg);
    },
  };
}

// The startup: the frozen take, its take log, then the client. Leaving during it ends the startup
// at the next step.
async function arm(surface: PracticeSurface, take: Take, { signal, dispatch }: Effects<TakeEvent>) {
  const { state, ui, run } = surface;
  const leaving = () => {
    const s = take.machine.get();
    return s.kind === 'starting' && s.leaving;
  };
  closeInterruption();
  syncTransport(surface);
  // On a phone Start sits at the end of the page; the take runs with the gauge on the first
  // screen, so the page goes back to the top.
  if (window.matchMedia?.('(max-width: 639px)').matches) window.scrollTo({ top: 0 });
  // Lock the exercise pick with the button: a pick landing inside the startup would relabel a
  // take the server armed for the old exercise.
  ui.exerciseSelect.disabled = true;
  clearSessionPanel(surface);
  // Freeze the scoring bands and their provenance for the whole take (after clearSessionPanel,
  // which thaws; see takeBands): a targets refresh resolving mid-take must not switch the band
  // under samples already scored against another.
  const freezing = freezeTake(surface);
  try {
    await freezing;
    if (leaving()) {
      dispatch(CANCEL);
      return;
    }
    const log = await practiceTakeLog();
    if (takeLogInMemory()) {
      ui.storageNotice.textContent = SITE_STORAGE_BLOCKED;
      ui.storageNotice.hidden = false;
    }
    const context = state.take!;
    const passage_id = context.supplied.passage_id;
    const passage =
      passage_id &&
      state.takeDefinition?.sequences
        ?.find((row) => row.id === context.supplied.sequence_id)
        ?.segments.map((row) => row.text)
        .join(' ');
    const reading = passage ? { passage_id, passage_text: passage } : {};
    const writer = await log.open(
      context,
      {
        sampleRate: 48000,
        maxSamples: Number.MAX_SAFE_INTEGER,
        settings: { exercise: state.takeDefinition, ...reading },
        label: exerciseName(state.takeDefinition?.title),
      },
      (error) => take.client.interrupt(error)
    );
    take.writer = writer;
    if (leaving()) {
      dispatch(CANCEL);
      return;
    }
    run.takeWriter = writer;
    setupExerciseContour(state, ui);
    registry.call('onTakeStart', state.take, state);
    showGauges(surface);
    const config = await app.getRealtimeConfig();
    if (!config) return;
    if (leaving()) {
      dispatch(CANCEL);
      return;
    }
    // The server wants the full exercise definition object (RealtimeConfig rejects a bare id
    // string), so resolve the selected id through the library map.
    const exercise = state.take
      ? state.takeDefinition
      : (state.exercisesById[state.exercise] ?? null);
    if (exercise) config.exercise = exercise;
    Object.assign(config, reading);
    // The recap uses the same gated pitch samples as the summary.
    config.enabled_metrics = PRACTICE_METRICS;
    // Hold the finalized WAV for the Save decision instead of auto-running analysis; the label
    // pre-names the eventual session after the exercise.
    const finalize = { mode: 'hold' as const, label: exerciseName(exercise?.title) };
    surface.setStatus('Requesting microphone…');
    await take.client.start({
      config: config,
      finalize: finalize,
      take: writer,
      deviceId: surface.microphone.deviceId(),
      // The browser may open another input than the one the take context was frozen with.
      onSetup: async (tag) => {
        registry.call('onMicrophone', tag, state);
        context.snapshot_source_record_id =
          registry.takeContext(state, context).snapshot_source_record_id ?? null;
        await writer.update({ context });
      },
    });
  } catch (err) {
    if (signal.aborted) return;
    if (leaving()) {
      dispatch(CANCEL);
      return;
    }
    if (err instanceof MicrophoneError) {
      surface.microphone.refused();
      dispatch({ type: 'failed', message: 'Ready' });
      surface.microphone.showProblem(err.problem);
      return;
    }
    const staleDefinition = state.takeDefinition?.schema_version as string;
    if (staleDefinition === 'exercise-definition-v1')
      void surface.library.loadExercises(true, true);
    dispatch({
      type: 'failed',
      message: (err as Error | undefined)?.message || 'Could not start the microphone.',
    });
  }
}
