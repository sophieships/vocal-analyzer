# Browser tests of the assembled release

These Playwright tests run the real application, built with `VITE_APPLICATION_MODE=browser`
and assembled by `web/deploy/assemble.mjs`, in Chromium, Firefox and WebKit.

```sh
make web-install
make web-e2e-install                   # once: Playwright browsers for the pinned version
make web-e2e                           # all three engines
make web-e2e E2E_ARGS=--project=chromium
```

`global-setup.mjs` builds the application and the browser help pages (`make docs-browser`,
which needs uv) into a temporary directory (under `RUNNER_TEMP` when it is set, which the
Actions runner empties at the start of each job, otherwise the system temporary folder),
writes a fixture runtime (`release-fixture.mjs`), assembles the release and serves it
with `web/deploy/preview.mjs`, which follows the Cloudflare Pages routing and `_headers`
rules. The tests read `E2E_ORIGIN` (the server) and `E2E_RELEASE_DIR` (the assembled
files). The fixture runtime has the files and checksums that assembly verifies but no
Pyodide, so analysis cannot run; tests that need the acoustic runtime must supply a real
distribution. With its `pyodide` option the fixture runtime also has a stand-in Pyodide
loader that answers only the Python that opening a saved report runs; with `exercises` as
well, it answers the exercise library with the catalog's. Live capture runs the real analyzer,
the application's WebAssembly module, so a spec that checks what a take hears plays a known
tone through `playTone` in `browsers.mjs`: Chromium's fake device without a file plays a 20 ms
400 Hz square-wave beep every 500 ms and Firefox's a 220 Hz tone.
The release also publishes a fixture speaker package: the real ONNX Runtime files and a small
ONNX model with the speaker model's input and output shapes, so the real speaker worker runs
under the release's policy. Its model is not the pinned one, so the application reports the
installed package as incompatible.

`offline-practice.spec.mjs` saves a Practice take, which installs such a runtime, closes the
server, reloads the page and runs a Practice live capture from a fake microphone. Chromium and Firefox get the fake device
through launch options; WebKit is skipped for the reason below.

`take-recovery.spec.mjs` starts a Practice take on the same release, crashes the page's
renderer through the DevTools protocol, and checks that the next page offers the take and
removes it once it is downloaded and removed. It runs only in Chromium, which has that protocol.

`runtime-on-demand.spec.mjs` opens Practice in a new profile and checks that no runtime
file is requested while Practice opens and a live take runs, that the recap's Save and analyze
shows the download with the size from the runtime manifest while only the manifest has been
requested, and that the runtime downloads and the take saves once the user agrees.

`package-quota.spec.mjs` installs a 24 MiB fixture runtime from Settings in a profile whose
storage quota cannot hold it, after importing a saved recording. The install must fail with
"This browser has no room for the download. Free some space, then press Retry." before any package file is requested, leave no
package cache, and keep the recording; started again on the same profile without the limit, the
browser installs the package. Chromium's quota is set through the DevTools protocol
(`Storage.overrideQuotaForOrigin`). The limited Chromium page reports that quota alongside its
actual storage usage because Chromium can mask the override in its storage estimate. Firefox's quota
comes from the `dom.quotaManager.temporaryStorage.fixedLimit` preference, written to the profile's
`user.js` before launch: Playwright applies `firefoxUserPrefs` after Firefox starts, too late for
a limit Firefox fixes at startup. WebKit is skipped for the reason below.

`service-worker-lifecycle.spec.mjs` assembles further releases from the same build
(`E2E_APP_DIR`, `E2E_DOCS_DIR`) and serves them one after another on one port, as a Pages
deployment replaces a site. Saving a Practice take installs the release's fixture runtime
through the application once the test agrees to the download (`stopAndSaveTake`).
Playwright's WebKit cannot run those tests: its ephemeral contexts have no origin private
file system for the application's store, and its persistent contexts drop the page's Cache
Storage writes. The hard reload test runs only
in Chromium, through the DevTools protocol.

Every spec takes `test` and `expect` from `fixtures.mjs`. Its context records that first run was skipped before the page loads, because a new profile has no goal chosen and first run would cover the page a spec opens; a context a spec makes itself adds `skipFirstRun` as an init script, and `first-run.spec.mjs` sets `firstRun: true` to meet first run. Such a profile is on tracking only; `chooseFeminineReference` (`releases.mjs`) chooses Feminine reference in Settings for the specs whose Practice cues need a band.

Each test gets a new browser context, so the service worker installs from scratch. A test
that needs to take the site offline starts its own `startPreview` server and closes it;
the port gives it a separate origin. Playwright's `context.setOffline` does not stop the
service worker's own requests in Chromium.

`layout.spec.mjs`, `shell-layout.spec.mjs` and `phone-layout.spec.mjs` check layout that depends on the compiled
stylesheet, which the jsdom harnesses cannot apply. `redesign-tokens.spec.mjs` checks the computed
value of every redesign token in both themes.
Their tests that need the application to start skip in engines where
`navigator.storage.getDirectory()` fails, as it does in Playwright's WebKit on macOS. The phone
layout tests and the Progress chart test seed saved sessions by importing a backup in Settings whose
report is `tests/fixtures/web/speech_report.json`, the analysis of
`spikes/fixtures/cmu-slt-a0001.wav` without its waveform samples.

The phone fold tests in `layout.spec.mjs` open a reading in the
CSS viewports measured on a 390 x 844 iPhone in the iOS Simulator, as the installed app
and as a Safari tab, at 100% and at 125% page zoom, which divides the viewport by 1.25 (the
constants at the top of the spec). They compare `getBoundingClientRect()` edges of the content
and of the tab bar or the docked player (`phone-fold.mjs`). A case that overruns on the current
layout is marked `test.fail()` with its measured overrun.

The phone layout tests (`phone-layout.spec.mjs`) open Progress, the Recordings library, a reading, Practice idle, running
and at its recap, and Settings at 375 and 390 px in the light and dark themes, and Progress and
Practice again at 125% text size. In each state the page must not scroll sideways, each primary
action must sit inside the viewport with nothing covering it, the sticky bars must stack under
the rail, no text may be cut off by its own box or an ancestor that hides overflow, and Tab
must reach every visible control. A failure lists each problem by text size and element. The
application's legacy stylesheet sets the root font size to 16 px, so the browser's text size
setting does not reach the page; the tests set the root font size to 125% instead. At that size
the compact rail no longer fits a phone and scrolls sideways inside itself, so the rail's
controls are checked at 100% only. Playwright's
Firefox does not apply the emulated color scheme to the release's cross-origin isolated pages,
so the tests choose the theme as the theme toggle stores it.

`text-fit.spec.mjs` opens Progress, the Recordings library, a reading, Practice and Settings
at 390, 1280 and 1920 px in the dark theme, after importing three recordings whose newest has a
90-letter Georgian word in its transcript, which the transcript rows show. On each page no
word may break across lines when it fits on one line of its column, no segmented option may wrap
its label when the whole label fits on one line of its column, the page must not scroll sideways,
and no button's label may reach past its box. The column is the nearest block around the
text that is neither inline, a button nor a flex item, since those take the width their siblings
leave them. Words are split at spaces, hyphens, dashes and slashes.

`studio-phone.spec.mjs` checks the Recordings library and report pages at 375 and 390 px: opening a
report, Back to the library's scroll position and row, and a deep link. It seeds the library by
importing a backup in Settings and opens reports through a release whose fixture runtime has the
stand-in Pyodide loader, which presents a saved report unchanged.

`practice-phone.spec.mjs` checks Practice at 375 px: the live gauge is on the first screen while
idle and while a take runs, one button starts and stops the take, the exercise picker folds away
while it runs and returns on Stop, and blind mode hides the trace. The take hears a 200 Hz tone
from a fake microphone, so WebKit skips it.

`help-link.spec.mjs` follows Settings' Help link from the sidebar's Settings at desktop width and
the tab bar's at phone width. Its release carries the browser help pages that global-setup builds,
so the page that opens has the docs layout.

`accessible-names.spec.mjs` checks controls by the accessible name the browser computes,
which jsdom does not compute.

`microphone-denied.spec.mjs` starts a Practice take in a browser that refuses the microphone
(Chromium's `--use-fake-ui-for-media-stream=deny`, Firefox's `permissions.default.microphone`
preference) and checks that Practice says so, records nothing and leaves Start available.
`microphone-revoked.spec.mjs` ends the capture tracks of a running take with the `ended` event a
browser fires when the site loses the permission, since Playwright cannot revoke a permission
from a running capture, and checks that the take recorded so far is kept with its audio and the
microphone is released.

`network-audit.spec.mjs` uploads a recording, records a Practice take, exports a backup and
reloads, recording each request in the browser and in the preview server (`onRequest` of
`startPreview`). Every request must be a GET to the release's origin without a body or a query
other than the service worker's version, answered with a file of the release or a redirect within
it. The release's Content-Security-Policy refuses other origins before the browser reports a
request, so the server adds a `report-uri` to each policy (`cspReportUri` of `startPreview`) and
the browser posts every refusal by the page, a worker or the service worker to it, which the
audit rejects as a POST. Playwright reports service worker requests only in Chromium; in Firefox
the server's record covers them.

`practice-reminder.spec.mjs` sets the page's time zone to America/New_York, downloads a weekly
practice reminder from Settings and checks the event's time zone, start time and weekly rule.

`pyodide-policy-probe.js` is copied into the release's Pyodide worker directory. It
reports whether the Content-Security-Policy there allows the steps the Pyodide loader
takes. In Firefox, Playwright cannot run `import()` inside `worker.evaluate`, so such
checks run in files served by the release.

`installed-app.mjs` starts the installed app from the checkout (`uv run --extra web vocal-analyzer serve` on a free port with temporary data and config folders) on the bundle that `global-setup.mjs` builds once per run (`npm run build`); a build in each worker would empty the bundle's folder under another worker's server. The server is tied to the test process (`tied-process.mjs`): when that process dies, even by SIGKILL, a watchdog stops the server and removes its temporary folders. `installed-backup-round-trip.spec.mjs` uses it, exports a backup of a saved recording from the browser release, previews and restores it through the installed API, imports the installed app's export into a new browser context, and undoes the restore. It runs in Chromium only; the format does not depend on the engine.

`adaptive-target.mjs` is the golden run of cents scoring and the adaptive pitch target:
the first-use offer, a step proposed and discarded, the step saved with its context and the next
take scored against it, a hold, the step context through a backup's export and import, Keep today's
target with the recap's comparisons, and a Pitch stair whose steps are too close to score. Every
control is reached with Tab and pressed with a key. `adaptive-target-installed.spec.mjs` runs it
against the installed app and `runtime/adaptive-target.spec.mjs` against the browser release, each
on a 390 px phone at 200% text and at desktop width, in Chromium only. The microphone is
`toneMicrophone` in `browsers.mjs`, a sawtooth whose pitch the page's `window.e2eTone` sets
([Hz, seconds] repeating), so the analysis is real and the cents figures are read with a margin.
The installed app restores its own export after Use my recordings has removed the saved anchor;
the browser release imports its export into a new profile, because a browser import keeps the
preferences the device already has. `tests/test_web/practice-target-golden.test.mjs` runs the same
loop with exact frames in jsdom and compares DOM goldens; `make web-golden-update` rewrites them.

`backup-failed-upload.spec.mjs` uploads a recording that fails to analyze, because the fixture
runtime has no Pyodide, exports a backup, deletes the application's IndexedDB database and
recording files, imports the backup, and checks that the recording file and its "Couldn't finish"
row with Try again come back.

`browsers.mjs` holds the launch options: every browser runs muted, and `fakeMicrophone` adds a
fake capture device. Every test runs with reduced motion (`use.contextOptions` in
`playwright.config.mjs`). In CI a failed test runs once more and the report marks it flaky;
locally a failure stands. With motion, the page scrolls smoothly and its sections rise in. A click
that Playwright retries then scrolls its target with that animation, so the target can move between
mouse down and mouse up, and in Firefox under load the click misses it. A persistent context, as in
`package-quota.spec.mjs`, does not take the configuration's options and sets reduced motion itself. `releases.mjs` assembles further releases, serves them one after another
at one origin, and reads the installed shell and runtime packages. `seed.mjs` writes browser
backups of saved recordings, imports them in Settings, and skips a test where the browser cannot
open the application store.

## Product checks with the real acoustic runtime

The tests in `runtime/` analyze recordings with real Pyodide and Parselmouth: upload of a WAV
and an MP3, the report, the saved session after a reload and its playback, a Practice take
from a fake microphone, backup export and import into a new browser profile, two tabs sharing
the store and the runtime, an offline reload and analysis, the update from release N to N+1,
and installing and removing the runtime package in Settings. They have their own configuration
(`runtime/playwright.config.mjs`), which the default run does not collect, and run in Chromium
and Firefox only. Their global setup fails unless it is given one of:

- `E2E_RUNTIME_DIR`, a runtime distribution (the `wasm-build/distribution` directory of a
  "Browser acoustic runtime" artifact). The setup builds the application and assembles it
  with that runtime and fixture help pages.
- `E2E_RELEASE`, an assembled release (the artifact of the "Browser Pages release package"
  workflow). The setup serves it unchanged and recovers the application build, help pages and
  runtime distribution from it, including the source archive from its parts.

```sh
gh run download RUN_ID --name browser-runtime-SHA --dir .gate/runtime-artifact
make web-e2e-runtime E2E_RUNTIME_DIR=.gate/runtime-artifact/wasm-build/distribution
make web-e2e-runtime E2E_RELEASE=path/to/browser-pages-SHA E2E_ARGS=--project=firefox
```

The offline test serves the release under test on a port of its own and closes it. The update
test treats the release under test as N and assembles N+1 from the same build and runtime
files with another runtime identity and `--previous-release` N, so N+1 installs its runtime
and removes the one of N. An analysis takes seconds in Chromium and up to a few minutes in
Firefox, so the tests allow minutes for each step. Chromium's fake microphone plays the CMU
Arctic recording; Firefox's plays a 220 Hz tone.

`tests/test_web/pages-release.test.mjs` uses the same fixtures to test assembly and
`web/deploy/check.mjs` without a browser.
