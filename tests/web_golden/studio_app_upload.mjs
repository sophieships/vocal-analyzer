// jsdom cases for uploading several files at once in Studio, driven through
// the booted shell (studio_app_harness.mjs) against a controllable fetch.
//
// Usage: node studio_app_upload.mjs <case>   (prints "OK" on success)

import assert from "node:assert";

import { exitOnUnhandledRejection } from "./app-shell.mjs";
import { jsonResponse } from "./boot-fetch.mjs";
import { RESULT } from "./studio_app_fixture.mjs";
import { FakeServer, TWO, boot, drain, erroredRow, runCase } from "./studio_app_harness.mjs";

exitOnUnhandledRejection();

function dropFiles(window, names) {
  const files = names.map((name) => new window.File(["RIFF"], name, { type: "audio/wav" }));
  const event = new window.Event("drop", { bubbles: true, cancelable: true });
  Object.defineProperty(event, "dataTransfer", { value: { files } });
  window.document.dispatchEvent(event);
}

function jobRowNames(doc) {
  return [...doc.querySelectorAll("#studio-library .lib-row-job")].map((row) => row.querySelector(".font-600").textContent);
}

function libraryNotice(doc) {
  return doc.querySelector("#studio-library [data-list-notice]");
}

// Several files dropped on Studio, or chosen in its picker, start one analysis
// each: every file is a row in the library and no report opens. When the last
// one finishes, the library sums the batch up and Try again runs the failed
// file again. One dropped file still opens its report.
async function uploadSeveralFiles() {
  const server = new FakeServer(TWO);
  server.handlers.push(async (method, path, init) => {
    if (method === "POST" && path === "/api/v1/jobs") {
      return jsonResponse({ job_id: init.body.get("file").name.replace(".wav", "") });
    }
    if (method === "POST" && path === "/api/v1/jobs/b/analyze") return jsonResponse({ job_id: "b" });
    if (method === "GET" && path === "/api/v1/jobs/solo") {
      return jsonResponse({ id: "solo", status: "done", filename: "solo.wav", result: RESULT });
    }
    return undefined;
  });
  const { window, doc, sources } = await boot(server);
  assert.ok(doc.getElementById("file-input").multiple, "the picker accepts several files");

  dropFiles(window, ["a.wav", "b.wav", "c.wav"]);
  await drain();
  assert.strictEqual(server.count("POST", "/api/v1/jobs"), 3);
  assert.deepStrictEqual(jobRowNames(doc), ["a.wav", "b.wav", "c.wav"]);
  assert.deepStrictEqual(sources.map((s) => s.url),
    ["/api/v1/jobs/a/events", "/api/v1/jobs/b/events", "/api/v1/jobs/c/events"]);
  assert.strictEqual(window.location.hash, "#analyze", "no report opens for a batch");

  sources[0].emit("done", JSON.stringify({ job_id: "a" }));
  sources[1].emit("error", JSON.stringify({ code: "job_not_complete", message: "Analysis failed" }));
  await drain();
  assert.ok(!libraryNotice(doc).classList.contains("is-shown"), "no summary while a file is still analyzing");
  sources[2].emit("done", JSON.stringify({ job_id: "c" }));
  await drain();
  assert.strictEqual(server.count("GET", "/api/v1/jobs/a") + server.count("GET", "/api/v1/jobs/c"), 0,
    "a batch's finished files do not open");
  assert.deepStrictEqual(jobRowNames(doc), []);
  assert.ok(erroredRow(doc, "b"), "the failed file is a row");
  const notice = libraryNotice(doc);
  assert.strictEqual(notice.querySelector(".list-notice-text").textContent, "2 of 3 analyzed. 1 couldn't finish.");
  const actions = [...notice.querySelectorAll(".list-notice-action")].map((b) => b.textContent);
  assert.deepStrictEqual(actions, ["Show", "Try again"]);

  notice.querySelector(".list-notice-action").click();
  assert.strictEqual(doc.activeElement, erroredRow(doc, "b").querySelector(".lib-row-retry"), "Show focuses the row's Try again");

  [...notice.querySelectorAll(".list-notice-action")].find((b) => b.textContent === "Try again").click();
  await drain();
  assert.strictEqual(server.count("POST", "/api/v1/jobs/b/analyze"), 1, "Try again runs the failed file again");
  assert.ok(!libraryNotice(doc).classList.contains("is-shown"), "Try again dismisses the summary");
  assert.deepStrictEqual(jobRowNames(doc), ["b.wav"]);
  assert.strictEqual(sources.at(-1).url, "/api/v1/jobs/b/events");

  const input = doc.getElementById("file-input");
  const picked = ["d.wav", "e.wav"].map((name) => new window.File(["RIFF"], name, { type: "audio/wav" }));
  Object.defineProperty(input, "files", { value: picked, configurable: true });
  input.dispatchEvent(new window.Event("change", { bubbles: true }));
  await drain();
  assert.deepStrictEqual(jobRowNames(doc), ["b.wav", "d.wav", "e.wav"], "picked files are rows too");

  dropFiles(window, ["solo.wav"]);
  await drain();
  assert.deepStrictEqual(jobRowNames(doc), ["b.wav", "d.wav", "e.wav"], "one file is not a library row");
  assert.strictEqual(sources.at(-1).url, "/api/v1/jobs/solo/events");
  sources.at(-1).emit("done", JSON.stringify({ job_id: "solo" }));
  await drain();
  assert.strictEqual(server.count("GET", "/api/v1/jobs/solo"), 1, "one file opens its report");
  assert.strictEqual(doc.getElementById("transport-title").textContent, "solo.wav");
}

const CASES = {
  "upload-several-files": uploadSeveralFiles,
};

runCase(CASES, process.argv[2]);
