// jsdom harness for the Studio status region (#658). It parses the real index.html, loads
// web/app/studio/status-region.ts through tsx against the region's markup, and drives it the
// way app.ts does:
//   1. runtime download: "x of N MB" while the runtime downloads, then the job's progress
//      again when the download finishes;
//   2. job phases: each phase reads as a sentence, and an unknown engine phase never
//      reaches the screen;
//   3. failures: each error code reads as a sentence; Retry appears only for a retryable
//      code and reports the job id; an error stays until it is dismissed or replaced, and a
//      runtime download does not replace it;
//   4. Cancel: shown while a job is cancellable, and it keeps the region on screen.
//
// Usage: node studio_status.mjs   (no args; prints "OK" on success)

import { createRequire } from "node:module";
import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import assert from "node:assert";

import { JSDOM } from "jsdom";

const require = createRequire(import.meta.url);
const HERE = dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = resolve(HERE, "..", "..");

const dom = new JSDOM(readFileSync(resolve(REPO_ROOT, "src/vocal_analyzer/web/static/index.html"), "utf8"));
const doc = dom.window.document;
const { createStudioStatus } = require(resolve(REPO_ROOT, "web/app/studio/status-region.ts"));

const byId = (id) => doc.getElementById(id);
const region = byId("studio-status");
const text = () => byId("status-text").textContent;
const retry = byId("status-retry-btn");
const cancel = byId("cancel-analysis-btn");
const dismiss = byId("status-dismiss-btn");
const isError = () => region.classList.contains("is-error");

const retried = [];
let cancels = 0;
const status = createStudioStatus(
  { region, text: byId("status-text"), retry, cancel, dismiss },
  { retry: (jobId) => retried.push(jobId), cancel: () => { cancels += 1; } },
);

let download;
status.followRuntimeDownload({ watchRuntimeDownload(listener) { download = listener; return () => {}; } });

function main() {
  // The region announces its text politely and starts hidden, with nothing to show.
  assert.strictEqual(byId("status-text").getAttribute("aria-live"), "polite");
  assert.ok(region.hidden, "an empty region is hidden");

  // 4. Cancel shows while the job runs and keeps the region on screen without text.
  status.setCancellable(true);
  assert.ok(!region.hidden && !cancel.hidden, "Cancel is shown while the job runs");
  cancel.click();
  assert.strictEqual(cancels, 1, "Cancel reaches app.ts");

  // 2. Job phases.
  const phases = {
    queued: "Waiting for the analyzer to start…",
    loading: "Starting the analysis engine…",
    transcribing: "Transcribing the recording…",
    analyzing: "Analyzing the recording…",
    extract_formants: "Analyzing the recording…",
  };
  for (const [phase, sentence] of Object.entries(phases)) {
    status.jobProgress({ phase, fraction: 0.5, message: "Extracting pitch, formants, HNR...", filename: "take.wav" });
    assert.strictEqual(text(), sentence, `phase ${phase}`);
    assert.ok(!isError() && retry.hidden && dismiss.hidden, `progress (${phase}) offers no Retry or Dismiss`);
  }

  // 1. Runtime download, then the job's progress again.
  status.jobProgress({ phase: "queued", fraction: 0, message: "queued", filename: null });
  download({ state: "downloading", id: "runtime", receivedBytes: 5_000_000, totalBytes: 25_000_000 });
  assert.strictEqual(text(), "Downloading the analysis runtime (needed once): 5.0 MB of 25 MB");
  download({ state: "installed", id: "runtime", receivedBytes: 25_000_000, totalBytes: 25_000_000 });
  assert.strictEqual(text(), "Waiting for the analyzer to start…", "the job's progress returns after the download");
  status.jobProgress({ phase: "loading", fraction: 0, message: "Starting acoustic runtime", filename: null });
  assert.strictEqual(text(), "Starting the analysis engine…");

  // 3. Failures. Retry only for codes where retrying the same recording can succeed.
  const failures = [
    ["CANCELLED", /^Analysis cancelled\. The recording is saved/, true],
    ["INTERRUPTED", /^The analysis was interrupted\. The recording is saved/, true],
    ["ENGINE_ERROR", /^The analysis failed\. The recording is saved/, true],
    ["job_not_complete", /^The analysis failed\. The recording is saved/, true],
    ["PACKAGE_FAILURE", /^The analysis engine could not be downloaded or started/, true],
    ["INVALID_AUDIO", /^This recording cannot be analyzed\./, false],
    ["RESOURCE_EXHAUSTED", /needs more memory than the browser allows/, false],
    ["UNSUPPORTED_BROWSER", /^This browser cannot run the analysis engine/, false],
    ["STORAGE_QUOTA", /^Storage is full/, false],
    ["CONNECTION_LOST", /^Lost connection to the analyzer/, false],
  ];
  status.setCancellable(false);
  for (const [code, sentence, retryable] of failures) {
    const shown = status.jobFailed("job-1", { code, message: "Traceback (most recent call last): boom" });
    assert.match(text(), sentence, code);
    assert.strictEqual(shown, text(), `${code}: jobFailed returns the sentence it shows`);
    assert.ok(!text().includes(code) && !text().includes("Traceback"), `${code}: no code or raw message on screen`);
    assert.ok(isError() && !region.hidden && !dismiss.hidden, `${code}: shown as a dismissable error`);
    assert.strictEqual(!retry.hidden, retryable, `${code}: Retry ${retryable ? "shown" : "hidden"}`);
  }
  status.jobFailed("job-1", undefined);
  assert.match(text(), /^The analysis failed\./, "a failure without a code is still a sentence");

  // A download that outlives the job never replaces its error, not even when it finishes.
  status.jobFailed("job-6", { code: "CANCELLED" });
  download({ state: "downloading", id: "runtime", receivedBytes: 1_000_000, totalBytes: 25_000_000 });
  download({ state: "installed", id: "runtime", receivedBytes: 25_000_000, totalBytes: 25_000_000 });
  assert.match(text(), /^Analysis cancelled\./, "the error stays through the download");
  assert.ok(isError() && !retry.hidden && !region.hidden, "Retry stays through the download");

  // Retry reports the failed job; the error stays until dismissed.
  status.jobFailed("job-7", { code: "CANCELLED" });
  retry.click();
  assert.deepStrictEqual(retried, ["job-7"], "Retry reports the failed job id");
  dismiss.click();
  assert.strictEqual(text(), "", "Dismiss clears the error");
  assert.ok(region.hidden && retry.hidden && dismiss.hidden && !isError(), "Dismiss hides the region");

  // A later message replaces an error, and with it Retry and Dismiss.
  status.jobFailed("job-8", { code: "ENGINE_ERROR" });
  status.show("Analysis finished.");
  assert.strictEqual(text(), "Analysis finished.");
  assert.ok(!isError() && retry.hidden && dismiss.hidden, "a success message replaces the error");

  // An app.ts error without a job (a failed load) has Dismiss but no Retry.
  status.show("Failed to load result: offline", { error: true });
  assert.ok(isError() && retry.hidden && !dismiss.hidden);

  process.stdout.write("OK\n");
}

try {
  main();
} catch (err) {
  process.stderr.write(`harness failed: ${err.stack || err.message}\n`);
  process.exit(1);
}
