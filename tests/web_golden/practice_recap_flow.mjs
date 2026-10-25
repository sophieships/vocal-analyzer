// jsdom harness for the Practice recap: what Stop opens, then Save and Discard.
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
    const { ui } = ctx;
    const readOrder = [ui.recapPlayer, ui.ratingBlock, ui.numbersBlock, ui.summaryActions]
      .map((node) => ({ node, name: node === ui.recapPlayer ? "listen" : node === ui.ratingBlock
        ? "rate" : node === ui.numbersBlock ? "numbers" : "actions" }))
      .sort((a, b) => (a.node.compareDocumentPosition(b.node) & 4 ? -1 : 1))
      .map((entry) => entry.name);
    return {
      finishing, recap: snapshot(ctx), stops: ctx.client.stops,
      audioCalls: ctx.callsOf("jobAudio"),
      audioSrc: ui.recapAudio.getAttribute("src"),
      numbersBlurred: ui.numbersBlock.classList.contains("blurred"),
      readOrder,
      ratingScale: Array.from(ui.ratingDots[0].parentElement.parentElement.children).map(text),
    };
  },

  async save_linked() {
    const submit = deferred();
    const ctx = await boot({ ops: { submitHeldJob: () => submit.promise } });
    await ctx.takeToRecap({ jobId: "job-1" });
    await ctx.click(ctx.ui.ratingDots[3]);
    const blurredAfterPick = ctx.ui.numbersBlock.classList.contains("blurred");
    await ctx.click(ctx.ui.showResultsBtn);
    const rated = { blurredAfterPick, numbersBlurred: ctx.ui.numbersBlock.classList.contains("blurred") };
    await ctx.click(ctx.ui.saveBtn);
    const inFlight = snapshot(ctx);
    await ctx.click(ctx.ui.discardBtn);
    submit.resolve({ job_id: "job-1" });
    await drain();
    const saved = snapshot(ctx);
    const link = ctx.ui.savedNote.querySelector("a");
    const watcher = ctx.watchers[0];
    watcher.onEvent({ type: "done" });
    await drain();
    return {
      rated, inFlight, saved,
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
      ctx.client.cb.onStopped("job-2");
      await drain();
      await ctx.click(ctx.ui.discardBtn);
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
      const record = lastRecord(ctx);
      results[name] = {
        recordSessionId: record ? record.session_id : "no record",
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
          return Promise.resolve({ ...body, id: body.record_id });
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
          return Promise.resolve({ ...body, id: body.record_id });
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
      recordSessionIds: ctx.callsOf("createPracticeRecord").map((args) => args[0].session_id),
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
    await ctx.click(ctx.ui.discardBtn);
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
    await ctx.click(ctx.ui.discardBtn);
    await ctx.takeToRecap({ jobId: "job-2" });
    return { firstRecap, secondRecap: [...held] };
  },

  async discard_delete_failure() {
    const ctx = await boot({ ops: { deleteSession: () => Promise.reject(new Error("503")) } });
    await ctx.takeToRecap({ jobId: "job-1" });
    await ctx.click(ctx.ui.discardBtn);
    return { after: snapshot(ctx), errors: errorLogs(ctx) };
  },
};

runCases(CASES);
