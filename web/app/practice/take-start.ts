/*
 * The start of a take: Start's download question, the frozen take context and its bands, the
 * realtime client's callbacks for one startup, and the take writer the startup opens before
 * capture begins.
 */
import type { Contracts } from '../application/contracts';
import { practiceTakeLog, SITE_STORAGE_BLOCKED, takeLogInMemory } from '../practice-take-log';
import { prefs as P } from '../prefs';
import { MicrophoneError } from '../microphone-access';
import { realtimeClient, type RealtimeCallbacks, type RealtimeController } from '../realtime-client';
import { exerciseName } from '../recordings-format';
import { runtimeUsableWithoutAsking } from '../runtime-consent';
import * as SP from '../session-plan-logic';
import { errorMessage, recordingDownloadButton } from '../shared/dom-helpers';
import type { TakeWriter } from '../application/take-log';
import { app } from '../studio/app';
import { savedFeedbackMode } from './feedback-fading';
import { renderGoalBand } from './goal-bands';
import { handlePacket } from './live-feed';
import { updateBands } from './live-gauges';
import { closeInterruption } from './interruptions';
import { registry } from './registry';
import { dismissSavedNotice, startupStatus } from './saved-analysis';
import { effectiveStageKind, setupExerciseContour } from './session-ladder';
import type { PracticeSurface } from './surface';
import { copyExposure, createTakeContext, segmentMachine } from './take-context';
import { finishSession } from './take-finish';
import { clearSessionPanel, confirmPracticeDownload, deleteHeldJob, resetTransport, showGauges, syncTransport } from './transport';

var PRACTICE_METRICS: NonNullable<Contracts["RealtimeConfig"]["enabled_metrics"]> = ["levels", "pitch", "resonance"];

// One startup's realtime client and the take writer it opens, shared by its callbacks and its
// startup chain.
interface Startup {
  client: RealtimeController;
  writer?: TakeWriter;
}

export async function freezeTake(surface: PracticeSurface) {
  const { state, ui, run } = surface;
  const generation = ++run.takeGeneration;
  const exercise = structuredClone(state.exercisesById[state.exercise] ?? null);
  state.takeDefinition = exercise;
  state.takeResonanceTarget = structuredClone(state.resonanceTarget);
  state.takeTargetLoadFailed = state.targetLoadFailed;
  const selected = segmentMachine(exercise, { savedMode: SP.resolveFeedbackMode(savedFeedbackMode(P.get()), effectiveStageKind(state)), cursors: state.segmentCursors }, state.sequenceId);
  run.takeSegmentMachine = selected.machine;
  run.takeExposure = selected.exposure;
  selected.exposure.startTake();
  if (run.sequenceControls) run.sequenceControls.hidden = !selected.machine;
  const context = await createTakeContext(exercise, structuredClone(state.libraryProfile), structuredClone({ ...state.targets, targets: { ...state.targets.targets, pitch: state.target, resonance: state.resonanceTarget } }),
    state.goalProfile ?? null, savedFeedbackMode(P.get()), selected.machine, selected.sequence?.id ?? null, registry.takeContext(state));
  if (generation !== run.takeGeneration) return;
  copyExposure(context, selected.exposure);
  state.take = context;
  surface.fading.applyFeedbackMode();
  updateBands(state);
  renderGoalBand(state, ui);
}

// The first take on a device downloads the analysis runtime, so Start asks first.
// After the download Practice is Ready again and the microphone waits for the next
// Start (SYSTEM-STATES.md §4); the download also builds an exercise list that needs
// the runtime, which stays empty until then. Then the microphone: the first use
// explains it before the browser asks.
export function start(surface: PracticeSurface) {
  const { state, ui } = surface;
  if (state.running || state.starting || !realtimeClient || registry.transportLocked(state)) return;
  const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  runtimeUsableWithoutAsking().then(function (usable) {
    if (!usable) {
      return confirmPracticeDownload(ui).then(function (agreed) { if (agreed) surface.library.loadExercises(); });
    }
    return surface.microphone.ready(opener).then(function (allowed) {
      if (allowed) startTake(surface);
    }, function (err) {
      surface.setStatus(errorMessage(err));
    }).finally(function () {
      surface.library.loadExercises();
    });
  }, function (err) {
    surface.setStatus("The analysis runtime could not be checked: " + errorMessage(err));
  });
}

function startTake(surface: PracticeSurface) {
  const { state, ui } = surface;
  // Guard on `starting` too, not just `running`: running only flips true on
  // the server's started ack, so during the multi-second startup window
  // (mic permission prompt + WS handshake) a second click used to sail past
  // the guard and create a SECOND RealtimeClient — two mic streams feeding
  // the same reducers (double-counted tallies) with the first client leaked.
  // The flag also keeps showGauges() below from re-enabling the Start
  // button mid-startup; every terminal path (onStarted, or a failure
  // reaching resetTransport) settles both the flag and the button.
  if (state.running || state.starting || !realtimeClient || registry.transportLocked(state)) return;
  state.starting = true;
  closeInterruption();
  // A cancel token can only belong to the startup it cancelled; a fresh
  // take must never inherit one (onStarted would refuse to arm it).
  state.cancelStartup = false;
  syncTransport(surface);
  // On a phone Start sits at the end of the page; the take runs with the gauge on the first
  // screen (#678), so the page goes back to the top.
  if (window.matchMedia?.("(max-width: 639px)").matches) window.scrollTo({ top: 0 });
  // Lock the exercise pick with the button: the startup window (mic
  // permission + WS handshake) is seconds long, and a pick landing inside
  // it would relabel a take the server armed for the old exercise.
  ui.exerciseSelect.disabled = true;
  clearSessionPanel(surface);
  // Freeze the scoring bands AND their provenance for the whole take
  // (AFTER clearSessionPanel, which thaws; see takeBands): a targets
  // refresh resolving mid-take — activate() fires one on every revisit —
  // must not switch the band under samples already scored against
  // another, and the recap must narrate the take's own load story.
  const freezing = freezeTake(surface);
  dismissSavedNotice();
  // Every callback below is identity-guarded: it acts only while THIS
  // client is still state.client. A superseded client's terminals can land
  // arbitrarily late — the canonical case is a startup abandoned during
  // the mic-permission prompt, whose getUserMedia rejection fires whenever
  // the prompt finally resolves, possibly after a NEWER take has started.
  // Unguarded, that stale rejection reset the newer take's transport out
  // from under it: a hot mic with running=true but state.client null — no
  // Stop, no leave-stop, only a reload. Identity makes staleness
  // structural instead of a timing accident.
  const startup = {} as Startup;
  startup.client = realtimeClient.create(takeCallbacks(surface, startup));
  state.client = startup.client;
  armTake(surface, startup, freezing);
}

function cancelStart(surface: PracticeSurface, startup: Startup, message = "Practice take cancelled.") {
  const { state, run } = surface;
  if (startup.writer) {
    const abandoned = startup.writer;
    void abandoned.remove().catch(async error => {
      await abandoned.close();
      throw error;
    }).catch(error => surface.setStatus(errorMessage(error)));
    if (run.takeWriter === startup.writer) run.takeWriter = null;
  }
  if (state.client === startup.client) resetTransport(surface, message);
}

function takeCallbacks(surface: PracticeSurface, startup: Startup): RealtimeCallbacks {
  const { state, ui } = surface;
  return {
    onPacket: packet => handlePacket(surface, packet),
    // Refuse to arm a startup the surface already cancelled (the leave
    // path below sets cancelStartup before its stop(), and the client
    // also suppresses onStarted once a stop was requested — this guard
    // covers both, so `starting` survives for the terminals to read).
    onStarted: function () {
      if (state.client !== startup.client || state.cancelStartup) return;
      state.running = true; state.starting = false; state.finishing = false; state.startMs = Date.now(); syncTransport(surface); ui.exerciseSelect.disabled = true; void surface.microphone.refresh();
      // The gauges wait for a voice: the empty plot with its edges, no number yet.
      state.gauges.forEach(g => g.renderIdle(true));
    },
    // Stop finalizes the WAV into a held job (finalize: hold declared at
    // start) — Save submits its analysis, Discard deletes it. The recap
    // appears on either terminal so a legacy discard can't strand the UI.
    // EXCEPT for a cancelled startup (`starting` still set: the server
    // never acked a real start; or cancelStartup: the leave path asked for
    // cancellation before any ack could race the stop) — nothing was
    // practiced, and a recap would demand a Save/Discard decision about
    // nothing while locking Start behind it. Drop whatever job the server
    // minted and reset instead.
    // `interruption` is set when capture ended early (live preview failure,
    // tab hidden, microphone lost) and the audio recorded so far was saved as
    // the held take.
    onStopped: function (jobId, interruption) {
      if (state.client !== startup.client) return;
      if (state.starting || state.cancelStartup) {
        if (jobId) deleteHeldJob(jobId);
        cancelStart(surface, startup);
        return;
      }
      state.heldJobId = jobId || null;
      void finishSession(surface, interruption);
    },
    onDiscarded: function () {
      if (state.client !== startup.client) return;
      if (state.starting || state.cancelStartup) { cancelStart(surface, startup); return; }
      finishSession(surface);
    },
    // A drop mid-take must not cost the session: the recap is computed
    // client-side from packets already streamed, so finish into the recap
    // (Save still offered) instead of throwing the take away. A cancelled
    // startup that terminates via an error frame (a zero-audio stop makes
    // the server refuse finalization as too short) is still a cancel — the
    // user asked to leave, not a recording that failed.
    // A take whose audio could not be saved arrives as `recording` and is
    // offered for download: in the interruption notice when the take ended
    // unasked, next to the status message otherwise.
    onError: async function (msg, recording) {
      if (state.client !== startup.client) return;
      if (state.cancelStartup) { cancelStart(surface, startup); return; }
      // After Stop the failure is the save's, as when the take was under one second: the recap
      // shows with the message, and with the take's audio to download when it is attached.
      if (state.running && state.stoppedAtMs) {
        await finishSession(surface, undefined, msg || "Connection lost.");
      } else if (state.running && (state.pitchSamples.length || startup.client.captureClock.now() > 0)) {
        await finishSession(surface, { message: msg || "Connection lost.", cause: "failure", recording });
        return;
      } else {
        cancelStart(surface, startup, msg || "Microphone error.");
      }
      if (recording) ui.status.append(" ", recordingDownloadButton(recording, "btn-ghost rounded-lg px-3 h-8 text-xs"));
    },
    // The client's status hints ("Live preview running.", "Discarding live
    // preview…") describe the Studio preview panel, not a practice take —
    // once the surface is running or finishing it owns its label
    // ("Listening…", "Finishing…"), so only pre-start hints pass through.
    onStatus: function (msg) {
      if (state.client !== startup.client) return;
      if (!state.running && !state.finishing) surface.setStatus(startupStatus(msg));
    },
  };
}

function armTake(surface: PracticeSurface, startup: Startup, freezing: Promise<void>) {
  const { state, ui, run } = surface;
  freezing.then(async function () {
    if (state.client !== startup.client || state.cancelStartup) { cancelStart(surface, startup); return; }
    const log = await practiceTakeLog();
    if (takeLogInMemory()) { ui.storageNotice.textContent = SITE_STORAGE_BLOCKED; ui.storageNotice.hidden = false; }
    startup.writer = await log.open(state.take!, { sampleRate: 48000, maxSamples: Number.MAX_SAFE_INTEGER,
      settings: { exercise: state.takeDefinition }, label: exerciseName(state.takeDefinition?.title) }, error => startup.client.interrupt(error));
    if (state.client !== startup.client || state.cancelStartup) { cancelStart(surface, startup); return; }
    run.takeWriter = startup.writer;
    setupExerciseContour(state, ui);
    registry.call('onTakeStart', state.take, state);
    showGauges(surface);
    return app.getRealtimeConfig();
  }).then(function (config) {
    if (state.client !== startup.client || !config) return;
    if (state.cancelStartup) { cancelStart(surface, startup); return; }
    // The server wants the full exercise definition object (RealtimeConfig
    // rejects a bare id string), so resolve the selected id through the
    // library map.
    var exercise = state.take ? state.takeDefinition : state.exercisesById[state.exercise] ?? null;
    if (exercise) config.exercise = exercise;
    // Practice reads frame pitch, levels, resonance and the exercise score from
    // each packet (handlePacket); the rolling, sibilant and quality estimates
    // in the shared realtime config are not computed for a take.
    config.enabled_metrics = PRACTICE_METRICS;
    // Hold the finalized WAV for the Save decision instead of auto-running
    // analysis; the label pre-names the eventual session after the exercise.
    var finalize = { mode: "hold" as const, label: exerciseName(exercise?.title) };
    surface.setStatus(startupStatus("Requesting microphone…"));
    return startup.client.start({ config: config, finalize: finalize, take: run.takeWriter!, deviceId: surface.microphone.deviceId() });
  }).catch(function (err) {
    // Same identity guard as the callbacks: a superseded startup's late
    // rejection (see the closure comment above) is not ours to act on.
    if (state.client !== startup.client) return;
    if (state.cancelStartup) { cancelStart(surface, startup); return; }
    if (err instanceof MicrophoneError) {
      cancelStart(surface, startup, "Ready");
      surface.microphone.showProblem(err.problem);
      return;
    }
    const staleDefinition = state.takeDefinition?.schema_version as string;
    if (staleDefinition === 'exercise-definition-v1') void surface.library.loadExercises(true, true);
    cancelStart(surface, startup, (err && err.message) || "Could not start the microphone.");
  });
}
