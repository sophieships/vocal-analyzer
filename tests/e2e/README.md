# End-to-end browser tests

Playwright tests (`tests/e2e/`) exercise the assembled browser release (`VITE_APPLICATION_MODE=browser` + `web/deploy/assemble.mjs`) across Chromium, Firefox, and WebKit, plus selected round-trip tests against the installed FastAPI server.

```sh
make web-install
make web-e2e-install                   # once: Playwright browsers for the pinned version
make web-e2e                           # Chromium, Firefox, and WebKit
make web-e2e E2E_ARGS=--project=chromium
VOCAL_ANALYZER_RUN_LONG_SAVE=1 make web-e2e E2E_ARGS='offline-import.spec.mjs --project=chromium'
VOCAL_ANALYZER_RUN_UPGRADE=1 make web-e2e E2E_ARGS='offline-upgrade.spec.mjs --project=chromium'
```

## Pages package rehearsal

Before uploading the package, the Pages workflow checks a populated v6 upgrade in
Chromium and WebKit and an immediate Practice Save in Chromium at 6× CPU slowdown.
The old client uses a fixture analyzer. The upgrade and Save must produce reports
from the assembled release. Use the directory from the build under review.
In a shallow checkout, fetch the v6 source before running the upgrade.
Run the longer checks separately with FFmpeg on the path.

```sh
v6="$(cat tests/e2e/v6-revision.txt)"
git cat-file -e "$v6^{commit}" || git fetch --no-tags --depth=1 origin "$v6"
E2E_RELEASE=path/to/browser-pages-SHA
make web-e2e-rehearsal E2E_RELEASE="$E2E_RELEASE"
VOCAL_ANALYZER_RUN_LONG_SAVE=1 make web-e2e E2E_RELEASE="$E2E_RELEASE" E2E_ARGS='offline-import.spec.mjs --project=chromium --workers=1'
VOCAL_ANALYZER_RUN_THROTTLE=1 make web-e2e E2E_RELEASE="$E2E_RELEASE" E2E_ARGS='practice-throttled.spec.mjs --project=chromium --workers=1'
```

The [Practice Save measurements](PRACTICE_SAVE.md) cover prepared and
immediate saves, recovery, delayed preview, a locked vowel baseline, the
two-minute guided warmup and the five-minute limit. The offline retry
test closes the page after the first analysis checkpoint and reopens the
app without a server.

The offline import test caches the app in two fresh profiles on separate local ports, then stops both servers.
It imports a public CMU ARCTIC MP3, exports a backup, and restores it in the second profile.
After reload it checks the pitch, audio bytes and playback. The long run also needs FFmpeg to
encode a 30-minute stereo FLAC at 16 kHz. Its decoded mono WAV fits the backup size limit.

The upgrade test needs the Git revision in `v6-revision.txt` locally. It builds that revision’s browser
app in the temporary test directory with the installed Node dependencies. The old app
saves a public WAV with its fixture analyzer’s report in IndexedDB version 6. After the
service worker update, a fresh tab opens with the server stopped. The test checks the
saved report, audio digest, playback and removal of the old analyzer cache. It then
analyzes an MP3 offline and checks that Compare explains the change in pitch range methods.

## Harness architecture

- **Setup (`global-setup.mjs`):** Serves `E2E_RELEASE` unchanged for package checks. Without it, builds the app and browser help pages (`make docs-browser`) into a temp directory (`RUNNER_TEMP` in CI), creates a fixture runtime (`release-fixture.mjs`), assembles the release, and serves it via `web/deploy/preview.mjs` with Cloudflare Pages routing and `_headers`. Exports `E2E_ORIGIN` and `E2E_RELEASE_DIR`.
- **Fixture runtime:** Includes manifest checksums without full Pyodide (optionally serving a stand-in loader for batch analysis), plus a real ONNX Runtime Web speaker worker with a tiny non-pinned test model. Saved readings and live capture run the real `vocal-core` WebAssembly module (`playTone` / `toneMicrophone` in `browsers.mjs` feed known tones).
- **Per-test isolation (`fixtures.mjs`, `browsers.mjs`):** Every spec gets a fresh context with reduced motion enabled (`playwright.config.mjs`) and muted audio. By default `skipFirstRun` dismisses first-run onboarding (`first-run.spec.mjs` sets `firstRun: true`); `chooseFeminineReference` (`releases.mjs`) configures a band when Practice cues require one. Offline tests start and stop their own `startPreview` server (Playwright's `context.setOffline` does not intercept Chromium service-worker fetches).
- **Installed-app helper (`installed-app.mjs`, `tied-process.mjs`):** Starts `vocal-analyzer serve` on a free port with isolated temp data/config dirs against the single pre-built bundle, with a process watchdog that tears down the server and temp folders even after `SIGKILL`.
- **Browser engine quirks:**
  - **WebKit:** Ephemeral contexts can lack OPFS (`navigator.storage.getDirectory()`). The offline import test uses temporary persistent profiles and checks for OPFS at runtime. Distinct ports isolate files even if WebKit shares storage between profiles. Tests that require a fake microphone skip on WebKit.
  - **Chromium-only:** Tests requiring Chrome DevTools Protocol (`Storage.overrideQuotaForOrigin`, renderer crash in `take-recovery.spec.mjs`, hard reload in `service-worker-lifecycle.spec.mjs`) and format-independent installed-app round-trip tests run on Chromium only.
  - **Firefox:** Quota overrides write `user.js` before launch (`dom.quotaManager.temporaryStorage.fixedLimit`), emulated color scheme does not cross COOP/COEP headers (tests toggle stored theme directly), and worker CSP probes run from release-served scripts (`pyodide-policy-probe.js`).
  - **CI retries:** CI retries failed tests once and flags passes as flaky; local runs do not retry.

## Test coverage areas (`tests/e2e/*.spec.mjs`)

Specs in `tests/e2e/` cover six functional areas (inspect the directory for the complete list):

- **Runtime install, service worker, and offline:** `runtime-on-demand`, `offline-practice`, `service-worker`, `service-worker-lifecycle`, `package-quota`, `speaker-package`, `take-recovery`, `network-audit` (verifies zero external requests and zero CSP violations via `report-uri`).
- **Practice and adaptive targets:** `practice-*` specs, `microphone-denied`, `microphone-revoked`, and `adaptive-target-installed` (shared golden driver `adaptive-target.mjs` exercising cents scoring, stepping, retreats, backup round-trip, and narrow-span stairs; `tests/test_web/practice-target-golden.test.mjs` runs the deterministic jsdom equivalent, updated via `make web-golden-update`).
- **Recordings, readings, Compare, and transcripts:** `studio-phone`, `transcript-edit-*`, `reading-*`, and `compare-*` specs.
- **Backups, storage, and Settings:** `installed-backup-round-trip`, `backup-failed-upload`, `backup-restore-undo`, `storage-migration`, `settings-*`, `first-run`, `practice-reminder`, and `help-link`.
- **Layout, text fit, and themes:** `layout` (including iPhone 390×844 fold checks at 100%/125% zoom via `phone-fold.mjs`), `shell-layout`, `phone-layout` (375/390 px, light/dark, 125% root font size), `text-fit` (390/1280/1920 px with a 90-letter word verifying zero clipping or unwanted horizontal scroll), and `redesign-tokens`.
- **Accessibility:** `accessibility` (axe WCAG 2.2 AA scans including target size across all pages and open sheets) and `accessible-names`.

## Real acoustic runtime suite (`tests/e2e/runtime/`)

`make web-e2e-runtime` runs `runtime/playwright.config.mjs` (Chromium and Firefox) with real Pyodide and Parselmouth: WAV/MP3 upload and analysis, saved-session reload and playback, Practice takes, adaptive targets, backup export/import, multi-tab sharing, offline analysis, release `N -> N+1` upgrades, and Settings runtime install/removal. Supply either:

- `E2E_RUNTIME_DIR`: path to a built runtime distribution (`wasm-build/distribution` from a `browser-runtime` artifact).
- `E2E_RELEASE`: path to an assembled Pages release directory (`browser-pages` artifact).

```sh
gh run download RUN_ID --name browser-runtime-SHA --dir .gate/runtime-artifact
make web-e2e-runtime E2E_RUNTIME_DIR=.gate/runtime-artifact/wasm-build/distribution
make web-e2e-runtime E2E_RELEASE=path/to/browser-pages-SHA E2E_ARGS=--project=firefox
```

Non-browser release assembly and verification tests live in `tests/test_web/pages-release.test.mjs`.
