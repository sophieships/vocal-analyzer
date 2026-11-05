---
name: run-vocal-analyzer
description: Launch and drive Vocal Analyzer to see a change working in the real app, with screenshots as evidence. Use when asked to run, start or screenshot the app, or to confirm a change works beyond its tests. Covers the web UI on a private port, Sophie's service on 127.0.0.1:8642, and the CLI on a recording.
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

Sophie's own instance is the launchd service `com.vocal-analyzer.serve` on 127.0.0.1:8642, log at `~/Library/Logs/vocal-analyzer/serve.log`, restarted from the main checkout with `make service-install` and checked with `make service-verify` (secret in `~/.config/vocal-analyzer/service.env`). Read it, never upload to it: it holds real sessions.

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

Save `page.screenshot({ path: `${EVIDENCE}/<surface>-<state>.png` })` for each path, plus `notes.md` beside them with the port, commit (`git rev-parse --short HEAD`), the data directory and what each screenshot shows. Then stop the server you started, delete the two temp directories and run `find "$REAL" -newer "$MARKER"`. Done means: every path in the table has a screenshot showing its Observe column, the server is down, and that `find` prints nothing.
