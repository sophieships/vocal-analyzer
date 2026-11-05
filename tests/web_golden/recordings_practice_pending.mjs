// jsdom harness for a Practice take in Recordings while its analysis runs (LIBRARY.md): the take
// saved in Practice is a row with its phase and bar at once, and its panel shows the progress
// and the take's Practice numbers until the reading replaces it. Usage:
// node recordings_practice_pending.mjs [case...]; writes {case: observations} as JSON
// (tests/test_web/test_recordings_practice_pending_js.py).

import { exitOnUnhandledRejection } from "./app-shell.mjs";
import { SAVED_REPORT, boot, drain, lastRecord, runCases, text } from "./practice_flow_fixture.mjs";
import { summary } from "./studio_app_fixture.mjs";

exitOnUnhandledRejection();

const progress = (phase, fraction) => ({ type: "progress", progress: { phase, fraction, message: phase === "transcribing" ? "Transcribing with Whisper..." : phase, filename: null } });

function row(doc, id) {
  const node = doc.querySelector(`#studio-library [data-job-id="${id}"]`);
  return node && {
    state: node.getAttribute("data-row-state"),
    name: text(node.querySelector(".va-row__name")),
    caption: text(node.querySelector(".va-row__caption")),
    bar: text(node.querySelector(".va-row__pct")),
    opens: node.querySelector(".va-row__main").tagName === "BUTTON",
  };
}

function panel(doc) {
  const node = doc.querySelector(".va-pending");
  if (!node) return null;
  const bar = node.querySelector(".va-notice__bar");
  return {
    title: text(node.querySelector(".va-notice__title")),
    caption: text(node.querySelector(".va-notice__caption")),
    bar: bar ? Number(bar.getAttribute("aria-valuenow")) : null,
    cells: [...node.querySelectorAll(".va-stat")].map((cell) => [".va-stat__label", ".va-stat__value"].map((part) => text(cell.querySelector(part)))),
    note: text(node.querySelector(".va-pending > .va-caption")),
  };
}

const CASES = {
  async saved_take_in_recordings() {
    const ctx = await boot();
    const doc = ctx.window.document;
    await ctx.takeToRecap({ jobId: "job-7" });
    await ctx.click(ctx.ui.saveBtn);
    // Practice measured the take live; its record keeps the pitch and time in band.
    const record = { ...ctx.serverRecord(lastRecord(ctx)), median_pitch_hz: 198.4, percent_in_target: 43.6 };
    ctx.M.application.listPracticeRecords = () => Promise.resolve({ items: [record], deleted_ids: [] });
    const sessions = [];
    ctx.M.application.getSession = (id) => { sessions.push(id); return Promise.resolve({ ...summary(id, "2026-01-15T12:00:00Z"), result: SAVED_REPORT }); };
    await ctx.navigate("recordings");
    const watchers = ctx.watchers.filter((w) => w.jobId === "job-7");
    const queued = row(doc, "job-7");
    watchers[0].onEvent(progress("transcribing", 0.35));
    await drain();
    const transcribing = row(doc, "job-7");
    const opened = new Promise((res) => ctx.window.addEventListener("hashchange", res, { once: true }));
    doc.querySelector('#studio-library [data-job-id="job-7"] .va-row__main').click();
    await opened;
    await drain();
    const hash = ctx.window.location.hash;
    const pending = panel(doc);
    watchers[0].onEvent(progress("analyzing", 0.7));
    await drain();
    const analyzing = panel(doc);
    // The analysis finishes: the server lists the recording, and its reading opens.
    ctx.bodies.sessions.items = [{ ...summary("job-7", "2026-01-15T12:00:00Z"), label: "Free practice" }];
    watchers[0].onEvent({ type: "done", jobId: "job-7" });
    await drain();
    return {
      streams: watchers.length, queued, transcribing, hash, pending, analyzing,
      afterDone: {
        panel: panel(doc), sessions, rowAsJob: row(doc, "job-7"),
        readingShown: !doc.getElementById("main-content").classList.contains("hidden"),
        recordingRow: text(doc.querySelector('#studio-library [data-session-id="job-7"] .va-row__name')),
      },
    };
  },

  async failed_take_panel() {
    const ctx = await boot();
    const doc = ctx.window.document;
    await ctx.takeToRecap({ jobId: "job-8" });
    await ctx.click(ctx.ui.saveBtn);
    ctx.M.application.listPracticeRecords = () => Promise.resolve({ items: [], deleted_ids: [] });
    await ctx.navigate("recordings/job-8");
    const before = panel(doc);
    ctx.watchers[0].onEvent({ type: "error", error: { code: "ENGINE_ERROR", message: "Acoustic worker crashed." } });
    await drain();
    const failed = doc.querySelector(".va-pending .va-notice--error");
    return { before, failed: failed && [text(failed.querySelector(".va-notice__title")), text(failed.querySelector(".va-notice__caption"))] };
  },
};

runCases(CASES);
