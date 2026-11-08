---
name: run-vocal-analyzer
description: Launch and drive Vocal Analyzer to see a change working in the real app, with screenshots as evidence. Use when asked to run, start or screenshot the app, or to confirm a change works beyond its tests. Covers the web UI on a private port, Sophie's service on the runner host, and the CLI on a recording.
---

# Run Vocal Analyzer

The web UI, the CLI and the benchmark harness share one Python engine and one data directory. Every run below is isolated, muted and leaves its evidence under `<agent notes>`.

## 1. Isolate

```sh
export VOCAL_ANALYZER_DATA_DIR=$(mktemp -d) VOCAL_ANALYZER_CONFIG_DIR=$(mktemp -d)
EVIDENCE=<agent notes> +%F)-<topic>/evidence; mkdir -p "$EVIDENCE"
REAL=$(uv run python -c 'from vocal_analyzer.storage.paths import platform_data_root; print(platform_data_root())')
MARKER=$(mktemp); touch "$MARKER"
```

Without the two variables any server, script or agent writes into Sophie's real sessions at `$REAL`; the marker lets the teardown prove nothing there changed. `make sync` must have run in the checkout you serve from: `uv run python -c 'import websockets'` is the check, because without that package the server starts, `doctor` still calls the web UI available, and live capture answers 404.

## 2. Serve

```sh
make web-build
uv run vocal-analyzer serve --port $PORT --no-open    # run_in_background; pick a free port, not 8642
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:$PORT/   # 200 when up
```

Sophie's own instance is the systemd user service `vocal-analyzer.service` on the Linux host `the runner host`, reached at `https://<tailnet host>:8642` or as `http://127.0.0.1:8642` over `ssh the runner host`. It runs a pinned commit from the slot checkout in `docs/deploy/personal-server.md` (log: `journalctl --user -u vocal-analyzer.service`; its `VOCAL_WEB_SECRET` in `~/.config/vocal-analyzer/service.env` on that host is empty, so the write guard is off) and moves to a new commit only through `make service-deploy`. The Mac's launchd service `com.vocal-analyzer.serve` is disabled. Read Sophie's instance, never upload to it: it holds real sessions. The one write to it is the restore in section 6.

## 3. CLI

```sh
uv run vocal-analyzer analyze spikes/fixtures/cmu-slt-a0001.wav --format json --no-save-audio
uv run vocal-analyzer history
```

The fixture is a 3.35 s female speech sample with a median pitch between 170 and 210 Hz; its two `.mp3` siblings test decoding. For a corpus, `uv run python -m benchmarks.download --suite public-seed --subset smoke` materialises files under `benchmarks/.cache/corpus/`. A session saved by the CLI into the same data directory appears on the served Home.

## 4. Drive the UI

Use the repo's Playwright (`node_modules/.bin/playwright`, installed by `make web-install` and `make web-e2e-install`) from a Node script. Launch Chromium with `--mute-audio`; for a microphone add `--use-fake-device-for-media-stream --use-fake-ui-for-media-stream --use-file-for-fake-audio-capture=<abs path>.wav` so live capture hears the fixture (`tests/e2e/browsers.mjs` has the exact options). Routes are hashes: `#home`, `#practice`, `#analyze` (Studio), `#settings`, `#benchmarks`.

| Path | Do | Observe |
|---|---|---|
| Practice live pitch | `#practice` (first visit: the `Feminine reference` button), `Start` | the LIVE PITCH gauge in `#practice-view` reads `<n> Hz` and `Listening…` |
| Practice take | the `Exercise` combobox (defaults to Free practice), `Start`, a few seconds, `Stop`, `Save and analyze` | `[data-block="summary"]` shows `Take recap` with % in band and median pitch, then the notice `The full reading is ready` |
| Studio upload and timeline | `#analyze`, `page.locator('#file-input').setInputFiles(wav)` | `#studio-top` reads `Median pitch <n> Hz` within 240 s; the timeline draws under it; the `Recording library` complementary region gains a row |
| Settings profile | `#settings`, change the `Base profile` combobox, `Save changes`, reload | the choice persists and Home's target band moves with it (feminine 165–255 Hz, masculine 90–155 Hz) |

Home has no live gauge; its hero links to Practice. Use `getByRole` with these names and `exact: true`. The fake microphone loops the file, so capture never runs dry. `tests/e2e/` drives the browser release (Pyodide in the page), so its helpers add runtime-download steps the served app has no need of; borrow selectors from them, not flows.

For every page and its main states at 390, 1280 and 1920 px, dark and light, run `make ui-gallery DATA=<data dir> OUT=<dir> [MIC=<wav>]`: it does steps 1, 2 and 5 itself on a temporary copy of `DATA` and writes the PNGs and an `index.html` contact sheet to `OUT`. Add a state as one entry in `STATES` in `scripts/ui-gallery-states.mjs`.

## 5. Evidence and teardown

Save `page.screenshot({ path: `${EVIDENCE}/<surface>-<state>.png` })` for each path, plus `notes.md` beside them with the port, commit (`git rev-parse --short HEAD`), the data directory and what each screenshot shows. Then stop the server you started (on a copy of Sophie's data, do section 6 first), delete the two temp directories and run `find "$REAL" -newer "$MARKER"`. Done means: every path in the table has a screenshot showing its Observe column, the server is down, and that `find` prints nothing.

## 6. Keep takes recorded on a test app

A test app on a copy of Sophie's data holds the takes Sophie records there and nowhere else. Before stopping it:

1. List the recordings on both apps with `GET /api/v1/sessions` (follow `next_cursor` to the end) and the practice records with `GET /api/v1/practice-records`. Compare their `id`s with Sophie's app (`ssh the runner host curl -s http://127.0.0.1:8642/...`). If the copy has none that hers lacks, stop it.
2. Export a backup of Sophie's app first, on the server, into a new folder `~/.local/share/vocal-analyzer-backups/<date>-<topic>/` (`ssh the runner host`, `mkdir -p`, then `curl -o <that folder>/before.vab http://127.0.0.1:8642/api/v1/backup`).
3. Export the test app's backup the same way: `GET http://127.0.0.1:$PORT/api/v1/backup`, then `scp` it into that folder on `the runner host`.
4. Dry-run its restore into Sophie's app, on the server over `ssh the runner host`. `dry_run` is a query parameter; sent as a form field it is ignored and the restore runs for real, as happened on 4 Nov 2026. A write needs a same-origin `Origin` header, plus `X-Vocal-Auth` with `VOCAL_WEB_SECRET` if `~/.config/vocal-analyzer/service.env` on that host sets a non-empty one:
   ```sh
   curl -X POST -H 'Origin: http://127.0.0.1:8642' -H "X-Vocal-Auth: $VOCAL_WEB_SECRET" \
     -F file=@test.vab 'http://127.0.0.1:8642/api/v1/backup/restore?dry_run=true'
   ```
   The answer reads `"dry_run": true`; `false` means it restored.
5. Restore for real (the same call without `?dry_run=true`) only if the dry run's `replaced` list is empty. Otherwise ask Sophie, because a restore replaces her preferences and scalar settings with the backup's.
6. A re-analysis done in the copy comes across as a second recording of the same audio.
7. Report what came across: the `added` counts, and each new recording's label and time.
