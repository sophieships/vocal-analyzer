// jsdom harness for the Practice recap: what Stop opens, the rating or Skip that shows the
// numbers, then Save and Discard.
//
// Usage: node practice_recap_flow.mjs [case ...]
// Boots the real Practice surface in jsdom (practice_flow_fixture.mjs), takes a
// take to its recap, and drives Save or Discard against recording fakes of the
// application operations, so a case can assert what was sent (held-job
// submit/delete, the practice record) and what the user saw. Each case runs in
// its own fresh JSDOM; tests/test_web/test_practice_recap_flow_js.py asserts on
// the JSON this prints. Sibling to practice_flow.mjs (the rest of the take
// lifecycle).

import { IDBFactory } from "fake-indexeddb";

import { exitOnUnhandledRejection } from "./app-shell.mjs";
import {
  GUIDED_EXERCISES,
  SAVED_REPORT,
  closeWindow,
  runCases,
  deferred,
  drain,
  boot,
  confirmButton,
  voiced,
  exerciseScore,
  shown,
  text,
  snapshot,
  lastRecord,
  guidedBodies,
  errorLogs,
} from "./practice_flow_fixture.mjs";

exitOnUnhandledRejection();

const NUMBER = /\d\s*(Hz|%|cm)/;

// Every text in the Practice view that holds a number with a unit.
function numbersInView(ctx) {
  const view = ctx.window.document.getElementById("practice-view");
  const walker = ctx.window.document.createTreeWalker(view, ctx.window.NodeFilter.SHOW_TEXT);
  const found = [];
  while (walker.nextNode()) if (NUMBER.test(walker.currentNode.data)) found.push(walker.currentNode.data);
  return found;
}

// The recap's blocks in the order they sit in the page; a block outside the page is left out.
function readOrder(ctx) {
  const { ui } = ctx;
  return [["listen", ui.recapPlayer.root], ["rate", ui.ratingBlock], ["numbers", ui.numbersBlock]]
    .filter(([, node]) => ui.recapPanel.contains(node))
    .sort(([, a], [, b]) => (a.compareDocumentPosition(b) & 4 ? -1 : 1))
    .map(([name]) => name);
}

// What holds the focus: a rating value ("3 of 5"), the numbers, or another element's text.
function focused(ctx) {
  const active = ctx.window.document.activeElement;
  if (active === ctx.ui.numbersBlock) return "numbers";
  return active.getAttribute("aria-label")?.split(",")[0] ?? text(active);
}

// The Rating as it reads now: its caption, the chosen value, and the note and Skip under it.
function ratingNow(ctx) {
  const { ui } = ctx;
  return {
    caption: text(ui.ratingBlock.querySelector(".va-rating__caption")),
    checked: ui.ratingRadios.map((radio) => radio.checked),
    gate: text(ui.ratingBlock.querySelector(":scope > .va-caption")),
    skipShown: ui.skipRatingBtn.isConnected,
  };
}

// Pitch through the take: its heading, sentence and band edges, or null when it is not drawn.
function lane(ctx) {
  const block = ctx.ui.recapLane.querySelector(".va-recap__lane");
  if (!block) return null;
  return {
    heading: text(block.querySelector("h2")),
    sentence: text(block.querySelector(".va-caption")),
    edges: Array.from(block.querySelectorAll(".va-recap__lane-edge")).map(text),
  };
}

// The recap between Stop and the rating.
function beforeRating(ctx) {
  const { ui } = ctx;
  const rating = ui.ratingBlock.querySelector('[role="radiogroup"]');
  return {
    recap: snapshot(ctx),
    playLabel: ui.recapPlayer.root.querySelector(".va-take-player__play").getAttribute("aria-label"),
    audioCalls: ctx.callsOf("jobAudio"),
    audioSrc: ui.recapPlayer.audio.getAttribute("src"),
    waveformBars: ui.recapPlayer.root.querySelectorAll(".va-waveform__bar").length,
    question: text(ctx.window.document.getElementById(rating.getAttribute("aria-labelledby"))),
    radios: ui.ratingRadios.map((radio) => radio.getAttribute("aria-label")),
    ends: Array.from(ui.ratingBlock.querySelectorAll(".va-rating__ends > *")).map(text),
    rating: ratingNow(ctx),
    skip: text(ui.skipRatingBtn),
    actions: Array.from(ui.summaryActions.querySelectorAll("button")).map((node) => [text(node), node.className]),
    actionsInTransport: ui.transport.root.contains(ui.summaryActions),
    transportRecap: ui.transport.root.hasAttribute("data-recap"),
    numbersInPage: ui.numbersBlock.isConnected,
    numbersInView: numbersInView(ctx),
    readOrder: readOrder(ctx),
  };
}

// The recap once the rating or Skip has shown its numbers.
function afterReveal(ctx) {
  return {
    recap: snapshot(ctx),
    rating: ratingNow(ctx),
    focused: focused(ctx),
    readOrder: readOrder(ctx),
    lane: lane(ctx),
  };
}

// The take `rating_reveals_the_numbers` sings: the onset frame the voicing gate refuses, then 17
// seconds at 200 Hz and 8 at 300 Hz in 2.08 s frames, each at 1190 Hz live resonance.
async function singRatedTake(ctx) {
  const frame = (f0) => voiced(f0, { frame: { duration_s: 2.08 }, resonance: { formant_dispersion_hz: 1190 } });
  ctx.client.cb.onPacket(frame(200));
  for (let i = 0; i < 17; i++) ctx.client.cb.onPacket(frame(200));
  for (let i = 0; i < 8; i++) ctx.client.cb.onPacket(frame(300));
  await drain();
}

const CASES = {
  async stop_and_recap() {
    const ctx = await boot();
    await ctx.startTake();
    await ctx.sing([200, 200, 200, 200, 200]);
    ctx.clock.now += 30_000;
    await ctx.click(ctx.ui.transportBtn);
    const finishing = snapshot(ctx);
    ctx.clock.now += 10_000; // the stop round trip
    ctx.ui.transportBtn.disabled = false; // a second click that reaches stop()
    await ctx.click(ctx.ui.transportBtn);
    ctx.client.cb.onStopped("job-1");
    await drain();
    return { finishing, stops: ctx.client.stops, ...beforeRating(ctx) };
  },

  // A rated take: three earlier comparable takes rated 3, 3 and 4, the newest at a 280 Hz median
  // above the 165–255 Hz band, then a 1:24 take with 52 s of voice, 17 of its 25 scored seconds at
  // 200 Hz inside the band and 8 at 300 Hz above it, all at 1190 Hz live resonance.
  async rating_reveals_the_numbers() {
    const ctx = await boot();
    await ctx.startTake();
    const earlier = (id, median, rating) => ({ id, timestamp: "2026-01-14T10:00:00Z", exercise: null, exercise_id: null,
      duration_seconds: 60, percent_in_target: 50, median_pitch_hz: median, exercise_adherence: null, self_rating: rating,
      context: structuredClone(ctx.state.take) });
    ctx.state.practiceRecords = [earlier("r3", 280, 4), earlier("r2", 150, 3), earlier("r1", 200, 3)];
    await singRatedTake(ctx);
    ctx.clock.now += 84_000;
    await ctx.click(ctx.ui.transportBtn);
    ctx.client.cb.onStopped("job-1");
    await drain();
    const before = beforeRating(ctx);
    await ctx.click(ctx.ui.ratingRadios[3]);
    const after = afterReveal(ctx);
    await ctx.click(ctx.ui.ratingRadios[4]);
    const changed = afterReveal(ctx);
    await ctx.click(ctx.ui.saveBtn);
    return { before, after, changed, record: lastRecord(ctx), submitted: ctx.callsOf("submitHeldJob") };
  },

  async skip_reveals_the_numbers_unrated() {
    const ctx = await boot();
    await ctx.takeToRecap({ jobId: "job-1" });
    await ctx.click(ctx.ui.skipRatingBtn);
    const after = afterReveal(ctx);
    await ctx.click(ctx.ui.saveBtn);
    return { after, record: lastRecord(ctx) };
  },

  // Discard of a take that was never saved asks first: Keep it keeps the recap as it was, and
  // Discard the take deletes the held take.
  async discard_asks_first() {
    const ctx = await boot();
    await ctx.takeToRecap({ jobId: "job-1" });
    await ctx.click(ctx.ui.discardBtn);
    const sheet = ctx.window.document.querySelector(".va-confirm");
    const asked = {
      title: text(sheet.querySelector(".va-sheet__title")),
      body: text(sheet.querySelector(".va-sheet__body")),
      buttons: Array.from(sheet.querySelectorAll("button")).map(text),
      focused: text(ctx.window.document.activeElement),
    };
    await ctx.click(confirmButton(ctx.window, "Keep it"));
    const kept = { ...snapshot(ctx), sheetOpen: ctx.window.document.querySelector(".va-confirm") !== null,
      deletes: ctx.callsOf("deleteSession"), focused: ctx.window.document.activeElement === ctx.ui.discardBtn,
      numbersInPage: ctx.ui.numbersBlock.isConnected };
    await ctx.discard();
    return { asked, kept, after: snapshot(ctx), deletes: ctx.callsOf("deleteSession"), records: ctx.callsOf("createPracticeRecord") };
  },

  async save_linked() {
    const submit = deferred();
    const ctx = await boot({ ops: { submitHeldJob: () => submit.promise } });
    await ctx.takeToRecap({ jobId: "job-1" });
    await ctx.click(ctx.ui.ratingRadios[3]);
    await ctx.click(ctx.ui.saveBtn);
    const inFlight = snapshot(ctx);
    ctx.ui.discardBtn.click();
    await drain();
    const sheetOpenedMidSave = ctx.window.document.querySelector(".va-confirm") !== null;
    submit.resolve({ job_id: "job-1" });
    await drain();
    const saved = snapshot(ctx);
    const link = ctx.ui.savedNote.querySelector("a");
    const watcher = ctx.watchers[0];
    watcher.onEvent({ type: "done" });
    await drain();
    return {
      inFlight, saved, sheetOpenedMidSave,
      link: link ? { text: text(link), href: link.getAttribute("href") } : null,
      submitted: ctx.callsOf("submitHeldJob"),
      deletes: ctx.callsOf("deleteSession"),
      record: lastRecord(ctx),
      watched: ctx.watchers.map((w) => w.jobId),
      noteAfterDone: text(ctx.ui.savedNoteText),
      refreshes: ctx.refreshes,
    };
  },

  // The saved note after a linked Save as the job events arrive, and the
  // status of a Start pressed while that analysis runs, in each build.
  async save_follows_analysis() {
    const progress = (phase) => ({ type: "progress", progress: { phase, fraction: 0, message: phase, filename: null } });
    const results = {};
    for (const environment of ["browser", "http"]) {
      const ctx = await boot({ environment });
      await ctx.takeToRecap({ jobId: "job-1" });
      await ctx.click(ctx.ui.saveBtn);
      const notes = [text(ctx.ui.savedNoteText)];
      const watcher = ctx.watchers[0];
      for (const phase of ["queued", "loading", "analyzing"]) {
        watcher.onEvent(progress(phase));
        await drain();
        notes.push(text(ctx.ui.savedNoteText));
      }
      await ctx.click(ctx.ui.transportBtn);
      const waiting = text(ctx.ui.status);
      ctx.client.cb.onStatus("Requesting microphone...");
      await drain();
      const clientHint = text(ctx.ui.status);
      watcher.onEvent({ type: "done" });
      watcher.onEvent(progress("analyzing")); // a stale read delivered late
      await drain();
      ctx.client.cb.onStarted({});
      await drain();
      const started = text(ctx.ui.status);
      await ctx.click(ctx.ui.transportBtn);
      ctx.client.cb.onStopped("job-2"); // no voice, so it is discarded without a recap
      await drain();
      await ctx.click(ctx.ui.transportBtn);
      results[environment] = {
        notes, noteAfterDone: text(ctx.ui.savedNoteText), waiting, clientHint, started,
        afterDoneStart: text(ctx.ui.status),
      };
      closeWindow(ctx.window);
    }
    const failing = await boot({ environment: "browser" });
    await failing.takeToRecap({ jobId: "job-1" });
    await failing.click(failing.ui.saveBtn);
    failing.watchers[0].onEvent({ type: "error", error: { code: "ENGINE_ERROR", message: "Acoustic worker crashed." } });
    await drain();
    await failing.click(failing.ui.transportBtn);
    results.failed = { note: text(failing.ui.savedNoteText), startStatus: text(failing.ui.status) };
    return results;
  },

  async save_submit_outcomes() {
    const outcomes = {
      not_found: new Error("gone"),
      conflict_analyzing: { status: 409, details: { status: "analyzing" } },
      conflict_error: { status: 409, details: { status: "error" } },
      server_error: { status: 500, details: null },
    };
    const results = {};
    for (const [name, spec] of Object.entries(outcomes)) {
      const ctx = await boot({
        ops: {
          submitHeldJob: id => {
            if (id === "recovered-job") return Promise.resolve({ job_id: id });
            const AE = ctx.M.ApplicationError;
            if (name === "not_found") return Promise.reject(new AE("NOT_FOUND", "gone", 404));
            return Promise.reject(new AE("HTTP", "refused", spec.status, spec.details));
          },
        },
      });
      await ctx.takeToRecap({ jobId: "job-9" });
      await ctx.click(ctx.ui.saveBtn);
      results[name] = {
        after: snapshot(ctx),
        watched: ctx.watchers.map((w) => w.jobId),
        errors: errorLogs(ctx),
      };
      closeWindow(ctx.window);
    }
    return results;
  },

  async save_retry_and_refusal() {
    let attempt = 0;
    const ctx = await boot({
      ops: {
        createPracticeRecord: (body) => {
          attempt += 1;
          if (attempt === 1) return Promise.reject(new ctx.M.ApplicationError("NETWORK_ERROR", "Failed to fetch"));
          if (attempt === 2) {
            return Promise.reject(new ctx.M.ApplicationError("HTTP", "bad", 422));
          }
          return Promise.resolve(ctx.serverRecord(body));
        },
      },
    });
    await ctx.takeToRecap({ jobId: "job-1" });
    await ctx.click(ctx.ui.saveBtn);
    const networkFailure = snapshot(ctx);
    await ctx.click(ctx.ui.saveBtn);
    const refused = snapshot(ctx);
    await ctx.click(ctx.ui.saveBtn);
    const saved = snapshot(ctx);
    const firstTakeIds = ctx.callsOf("createPracticeRecord").map((args) => args[0].record_id);
    await ctx.takeToRecap({ jobId: "job-2" });
    const secondRecap = snapshot(ctx);
    await ctx.click(ctx.ui.saveBtn);
    return {
      networkFailure, refused, saved, firstTakeIds, secondRecap,
      secondTakeId: lastRecord(ctx).record_id,
      errors: errorLogs(ctx),
    };
  },

  async save_after_another_tab_upgraded_the_store() {
    const ctx = await boot({
      ops: {
        createPracticeRecord: () => Promise.reject(new ctx.M.ApplicationError(
          "STORAGE_UPGRADED", "Vocal Analyzer was updated in another tab. Reload this page to continue.",
        )),
      },
    });
    await ctx.takeToRecap({ jobId: "job-1" });
    await ctx.click(ctx.ui.saveBtn);
    return snapshot(ctx);
  },

  // The browser build with the real browser application and store behind
  // Save's submit: the first Save's record write fails before the held take is
  // submitted, so the second Save writes the record and submits the take.
  async save_retry_after_the_record_write_failed() {
    let heldJobId = null;
    let submitHeldJob = null;
    let getJob = null;
    let hasAnalysis = null;
    let writes = 0;
    const ctx = await boot({
      environment: "browser",
      application: async (M, window) => {
        const files = new Map();
        const store = await M.openBrowserStore({
          indexedDB: new IDBFactory(), channel: null, locks: null,
          blobs: {
            async put(id, blob) { files.set(id, blob); }, async get(id) { return files.get(id); },
            async remove(id) { files.delete(id); }, async keys() { return [...files.keys()]; },
          },
        });
        // The store accepts only plain objects of the page's realm, and the
        // harness's structuredClone (Node's) returns objects of Node's realm.
        const nodeClone = window.structuredClone;
        window.structuredClone = (value) => window.JSON.parse(JSON.stringify(value));
        await store.putSetting("app-config", window.JSON.parse('{"goal_profile_chosen": true}'));
        const app = M.createBrowserApplication({
          store,
          identity: { id: "praat", version: "1" },
          runtime: {
            analyze: async () => window.JSON.parse(JSON.stringify(SAVED_REPORT)),
            presentReport: async (report) => report, cancel() {}, dispose() {},
          },
          exercises: async () => GUIDED_EXERCISES,
        });
        // Node's File: saving a take hashes its bytes, and jsdom's File has no arrayBuffer().
        ({ job_id: heldJobId } = await app.finalizeRecording(new File(["take"], "take.wav", { type: "audio/wav" }), {}, "hold"));
        window.structuredClone = nodeClone;
        submitHeldJob = app.submitHeldJob;
        getJob = app.getJob;
        hasAnalysis = app.hasAnalysis;
        return app;
      },
      ops: {
        submitHeldJob: (id) => submitHeldJob(id),
        hasAnalysis: (id) => hasAnalysis(id),
        createPracticeRecord: (body) => {
          writes += 1;
          if (writes === 1) {
            return Promise.reject(new ctx.M.ApplicationError(
              "STORAGE_QUOTA",
              "Storage is full. Export recordings, then delete recordings or downloaded models to free space.",
            ));
          }
          return Promise.resolve(ctx.serverRecord(body));
        },
      },
    });
    // The store's IndexedDB requests settle over more turns than one drain.
    const settled = async () => {
      for (let i = 0; i < 40 && shown(ctx.ui.recapPanel) && ctx.ui.saveBtn.disabled; i += 1) await drain();
    };
    await ctx.takeToRecap({ jobId: heldJobId });
    await ctx.click(ctx.ui.saveBtn);
    await settled();
    const failed = snapshot(ctx);
    await ctx.click(ctx.ui.saveBtn);
    await settled();
    return {
      failed,
      saved: snapshot(ctx),
      heldJobId,
      submitted: ctx.callsOf("submitHeldJob").length,
      watched: ctx.watchers.map((w) => w.jobId),
      deletes: ctx.callsOf("deleteSession"),
      jobStatus: (await getJob(heldJobId)).status,
    };
  },

  async save_records_the_take_as_practiced() {
    const ctx = await boot({ bodies: guidedBodies() });
    await ctx.pick("sovte-warmup");
    await ctx.startTake();
    // The first voiced packet is the onset the voicing gate refuses; the
    // other four score 3 of 4 frames on the contour.
    [true, true, false, true, true].forEach((within, i) => {
      ctx.client.cb.onPacket(voiced(191, { exercise: exerciseScore("sovte-warmup", i, within) }));
    });
    await drain();
    ctx.clock.now += 30_000;
    await ctx.click(ctx.ui.transportBtn);
    ctx.client.cb.onStopped("job-1");
    await drain();
    await ctx.pick("phrase-read"); // changed between Stop and Save
    await ctx.click(ctx.ui.saveBtn);
    return { record: lastRecord(ctx) };
  },

  async discard_deletes_the_held_take() {
    const ctx = await boot();
    await ctx.takeToRecap({ jobId: "job-1" });
    await ctx.discard();
    const after = snapshot(ctx);
    return { after, deletes: ctx.callsOf("deleteSession"), records: ctx.callsOf("createPracticeRecord") };
  },

  // Take recovery in another tab skips a held take whose recap holds its lock.
  async recap_holds_a_lock_on_its_held_take() {
    const ctx = await boot();
    const held = new Set();
    Object.defineProperty(ctx.window.navigator, "locks", { configurable: true, value: {
      async request(name, _options, callback) {
        held.add(name);
        try { return await callback({ name }); } finally { held.delete(name); }
      },
    } });
    await ctx.takeToRecap({ jobId: "job-1" });
    const firstRecap = [...held];
    await ctx.discard();
    await ctx.takeToRecap({ jobId: "job-2" });
    return { firstRecap, secondRecap: [...held] };
  },

  async discard_delete_failure() {
    const ctx = await boot({ ops: { deleteSession: () => Promise.reject(new Error("503")) } });
    await ctx.takeToRecap({ jobId: "job-1" });
    await ctx.discard();
    return { after: snapshot(ctx), errors: errorLogs(ctx) };
  },
};

runCases(CASES);
