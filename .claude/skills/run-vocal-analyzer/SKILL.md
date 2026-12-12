---
name: run-vocal-analyzer
description: Launch and drive Vocal Analyzer to verify a change in the real app with screenshots as evidence. Covers the web UI on a private port, a personal instance, and the CLI on a recording.
---

# Run Vocal Analyzer

The web UI, CLI, and benchmark harness share one Python engine and data directory. Keep every test run isolated, muted, and outside the repository checkout.

## 1. Isolate

```sh
export VOCAL_ANALYZER_DATA_DIR=$(mktemp -d) VOCAL_ANALYZER_CONFIG_DIR=$(mktemp -d)
EVIDENCE=$(mktemp -d)   # any directory outside the checkout
REAL=$(uv run python -c 'from vocal_analyzer.storage.paths import platform_data_root; print(platform_data_root())')
MARKER=$(mktemp); touch "$MARKER"
```

Without both environment variables, servers and scripts write into real sessions at `$REAL`; `MARKER` anchors the start timestamp checked during teardown (Section 5) to confirm `$REAL` stayed untouched. Ensure `make sync` ran in this checkout: `uv run python -c 'import websockets'` verifies WebSocket support (without it, the server boots and `doctor` reports web available, but live capture returns 404).

## 2. Serve

```sh
make web-build
uv run vocal-analyzer serve --port $PORT --no-open    # run in background; pick a free port, not 8642
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:$PORT/   # expect 200
```

A personal instance (`docs/deploy/personal-server.md`) holds real sessions; read from it only and never upload to it (the one write is the backup restore in Section 6). Move a personal instance to a new commit only through `make service-deploy`.

## 3. CLI

```sh
uv run vocal-analyzer analyze spikes/fixtures/cmu-slt-a0001.wav --format json --no-save-audio
uv run vocal-analyzer history
```

`cmu-slt-a0001.wav` is a 3.35 s female speech sample (median F0 170–210 Hz); its `.mp3` siblings test decoding. For corpus files, run `uv run python -m benchmarks.download --suite public-seed --subset smoke` (writes under `benchmarks/.cache/corpus/`). Recordings saved by the CLI into the same `VOCAL_ANALYZER_DATA_DIR` appear in the served Recordings library (`#recordings`).

## 4. Drive the UI

Use the repo's Playwright (`node_modules/.bin/playwright`, installed by `make web-install` and `make web-e2e-install`). Launch Chromium with `--mute-audio`; for a fake microphone, add `--use-fake-device-for-media-stream --use-fake-ui-for-media-stream --use-file-for-fake-audio-capture=<abs path>.wav` (`tests/e2e/browsers.mjs` lists the exact flags).

Current hash routes: `#practice` (default; `#home` redirects here), `#recordings` (`#analyze` and `#studio` redirect here), `#recordings/<id>`, `#recordings/<a>/vs/<b>`, `#progress`, `#settings`, and `#benchmarks`.

| Flow | Steps | Expected observation |
| --- | --- | --- |
| Practice live pitch | Open `#practice` (on first visit, complete or skip onboarding, e.g., pick `Feminine reference`), press `Start` | Transport status reads `Listening` then `Recording`; the live gauge in `#practice-view` displays `<n> Hz` |
| Practice take | Choose an exercise, press `Start`, speak/feed audio for a few seconds, press `Stop`, then `Save and analyze` | `[data-block="summary"]` (`Take recap`) shows take metrics, followed by the notice `The full reading is ready` |
| Recordings upload and reading | Open `#recordings`, attach a WAV to `page.locator('#file-input').setInputFiles(wav)` | Analysis finishes; `#studio-top` shows headline metrics, the timeline renders below it, and the Recordings list includes the new entry |
| Settings profile | Open `#settings`, select a different goal profile radio option (auto-saves), reload | Selected profile persists across reload and updates effective bands across Practice, Recordings, and Progress |

The fake microphone loops the input WAV continuously. `tests/e2e/` targets the browser release (Pyodide), so borrow selectors from it rather than its analyzer-download flows.

To capture every page and state at 390, 1280, and 1920 px in dark and light themes, run `make ui-gallery DATA=<data dir> OUT=<dir> [MIC=<wav>]` (creates its own isolated copy of `DATA` and writes PNGs plus `index.html`). Add new states in `STATES` (`scripts/ui-gallery-states.mjs`).

## 5. Evidence and teardown

Save `page.screenshot({ path: `${EVIDENCE}/<surface>-<state>.png` })` for each flow alongside `notes.md` recording the port, commit (`git rev-parse --short HEAD`), data directory, and observations. Stop the server (run Section 6 first if working on a copy of a personal instance's data), remove both temporary directories, and verify `find "$REAL" -newer "$MARKER"` prints nothing.

## 6. Preserve takes recorded on a test copy

If a test app ran against a copy of a personal instance's data and recorded new takes, run every command targeting the personal instance on the instance's host before stopping the test app:

1. Compare `GET /api/v1/sessions` (following `next_cursor`) and `GET /api/v1/practice-records` IDs between the test copy and the personal instance; if the copy adds nothing new, stop here.
2. Export a backup of the personal instance (`GET /api/v1/backup`) into `~/.local/share/vocal-analyzer-backups/<date>-<topic>/`.
3. Export a backup of the test app (`GET http://127.0.0.1:$PORT/api/v1/backup`) and copy it into the same folder on the instance's host.
4. Dry-run the restore into the personal instance (`dry_run` must be a query parameter; pass same-origin `Origin` and `X-Vocal-Auth` when `VOCAL_WEB_SECRET` is set):
   ```sh
   curl -X POST -H "Origin: $INSTANCE" -H "X-Vocal-Auth: $VOCAL_WEB_SECRET" \
     -F file=@test.vab "$INSTANCE/api/v1/backup/restore?dry_run=true"
   ```
   Confirm the response includes `"dry_run": true`.
5. Run the real restore (omit `?dry_run=true`) only if the dry run's `replaced` list is empty; otherwise ask the owner, because restoring replaces settings and preferences.
6. Note that a re-analysis in the copy imports as a second recording of the same audio.
7. Report the `added` counts and each imported recording's label and timestamp.
