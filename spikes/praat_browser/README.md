# Praat browser report proof

The browser application's acoustic entry point, `browser_entry.analyze_json`
(`web/browser-runtime/browser_entry.py`), runs in a real browser Web Worker using
our source-built Parselmouth 0.4.7 / Praat 6.1.38 runtime, and natively on a
matched oracle. Python 3.13.2 and NumPy 2.2.5 match the native oracle. Pyodide
0.29.5 loads entirely from local static assets. The worker loads `browser_entry`
from the runtime's `application.zip`, as the application does.

For each fixture, `report.py` builds the request that the application's acoustic
worker (`web/app/worker/acoustic.worker.ts`) sends: the default configuration,
preferences and analysis settings from `web/app/application/catalog.json`, the
fixture's overrides of settings a user can change, and no installed speaker model.
The native oracle calls `load_audio`. The page runs the production
`analyzableFile` and `prepareAudio` functions and the worker calls `decodeAudio`.
The gate compares the decoded sample rate, count and SHA-256 of mono float32 PCM
before comparing reports. The entry point resolves settings with
`resolve_analysis_config` and returns the report or an `INVALID_AUDIO` error.
The acoustic report includes metrics, evidence, summaries, timelines, acoustic
vowel regions, charts, settings and method provenance.

## Fixtures

`fixtures.py` writes the fixture files and `fixtures.json`, the case manifest:

- the public-domain CMU SLT speech recording as 16-bit WAV, committed mono and
  stereo 44.1 kHz MP3 encodings (`spikes/fixtures/README.md`), and 24-bit
  WAVE_FORMAT_EXTENSIBLE WAV, float32 (WAVE_FORMAT_IEEE_FLOAT) WAV, FLAC and AIFF
  written from it;
- generated 80–350 Hz vowels, stereo 44.1 kHz and 48 kHz audio, noise,
  alternating voicing and clipping;
- the speech recording repeated with 0.5 s silent gaps to 60 s (`speech-60s.wav`) and
  to the browser's analysis cap (`speech-cap.wav`; `ANALYSIS_MAX_SECONDS` in
  `web/app/application/audio-length.ts`, 300 s). The cap fixture sets the suite's
  duration: on the CI runner, with the cap at 300 s, Chromium analyzed it in 322 s and
  the whole suite in 434 s, WebKit in 325 s and 446 s (workflow run 43851077330, one
  run, runner load average 7–11); `run.cjs` waits up to 30 minutes for one engine.
  Playwright's Firefox analyzed the 60 s fixture in 424 s in that run, about seven
  times its length, and is out of the release gate until that speed is fixed;
- a 0.25 s recording and silence, which the entry point must reject with
  `INVALID_AUDIO`;
- speech with fixed pitch range, the formant ceiling search off, a 5000 Hz formant
  ceiling without preprocessing, whole-recording and per-vowel formant modes, and a
  48 kHz vowel with a narrower pitch range.

`suite.py` requires finite pitch, HNR, CPPS, jitter and shimmer and nonempty
pitch, formant and intensity tracks for every completed case, and a repeated
analysis of the speech recording must reproduce its timeline in the same
interpreter. Six binding probes (`web/browser-runtime/operations.py`) cover array
ownership, stereo/resampling, direct and command dispatch,
CPPS/spectrum/perturbation, WAV/AIFF/FLAC roundtrips, and exception recovery.

## Track tolerances

`compare.py` compares every frame of the four timeline tracks. A track fails when its
frame counts differ, when a value is missing (`null`) in one run and present in the
other, or when a frame exceeds `TRACK_TOLERANCES`:

| Track | Columns | Timestamp | Each value |
|---|---|---|---|
| `pitch_contour` | time, F0 Hz | within 1e-9 s | within 1e-9 relative |
| `formant_tracks` | time, F1, F2, F3 Hz | within 1e-9 s | within 1e-9 relative |
| `intensity_contour` | time, dB | within 1e-9 s | within 1e-9 relative |
| `waveform_samples` | peak amplitude | none | within 1e-9 relative |

A relative tolerance allows a difference of 1e-9 times the larger of the two values.
Voicing is the pattern of `null` F0 frames and `null` formant frames, so it must match
exactly. The basis is the Chromium artifact of workflow run 38124711724 (commit
`f76628fe`, x86_64 native oracle): on all 20 completed fixtures every track's largest
timestamp and value difference was 0. 1e-9 admits last-bit floating-point differences
and nothing larger. The arm64
discrepancy described below is not part of this basis: the gate fails any
run whose native oracle is not the declared x86_64 reference, whatever its track
differences.

## Recorded evidence

[provenance.json](provenance.json) and [evidence.json](evidence.json) record
the September 22, 2026 run of the first version of this harness, which called
Parselmouth directly rather than the entry point, on five fixtures with Chrome
153 on macOS ARM64. Current evidence comes from the artifact of the **Browser acoustic runtime**
workflow (`.github/workflows/browser-runtime.yml`).

The native oracle for that run was arm64 macOS. A numerical
investigation reproduced native arm64 FMA versus WASM
separate multiply/add frame times. Native x86_64 matches the WASM build exactly
on the parity fixtures. Last-bit time differences move selected
analysis windows by one sample. All substantive raw formant differences and
power-cepstrogram column differences match the predicted window shifts. The
investigation used an earlier owned build with the same engine versions. Broader scientific validation belongs to the native/browser parity and supported-device release gate.

The recorded wheel is 7,121,823 bytes; the Python bundle is 176,939 bytes. Every
runtime asset fits the Pages per-file limit. Corresponding source is 67,335,057
bytes and needs separate delivery. The worker's observed WASM linear-memory
capacity grew from 198,508,544 bytes after initialization to 238,223,360 bytes
following the suite. Resident and peak process memory were unavailable. These
observations do not establish mobile resource limits.

Requests were local static GETs; no analysis data was uploaded. Runtime loading and
the fixture suite completed successfully without an analysis server.

## Reproduce

Build the pinned distribution using [the runtime recipe](../../web/browser-runtime/README.md).
Create a matched native oracle, then run from the repository root:

```sh
uv venv --python 3.13.2 /tmp/vocal-native-oracle
uv pip install --python /tmp/vocal-native-oracle/bin/python numpy==2.2.5 praat-parselmouth==0.4.7 platformdirs==4.11.12 ./rust/crates/vocal-core-py
export VOCAL_ANALYZER_DATA_DIR=/tmp/vocal-praat-proof/data
export VOCAL_ANALYZER_CONFIG_DIR=/tmp/vocal-praat-proof/config
export PYTHONPATH=src:.:web/browser-runtime
/tmp/vocal-native-oracle/bin/python spikes/praat_browser/prepare.py /tmp/vocal-praat-proof/site --runtime-dir /tmp/vocal-wasm-build/distribution
/tmp/vocal-native-oracle/bin/python spikes/praat_browser/suite.py /tmp/vocal-praat-proof/site > /tmp/vocal-praat-proof/native.json
/tmp/vocal-native-oracle/bin/python spikes/praat_browser/matrix.py /tmp/vocal-praat-proof/site /tmp/vocal-praat-proof/native.json /tmp/vocal-praat-proof/matrix --browser chromium --browser firefox --browser webkit
```

`web/browser-runtime` on `PYTHONPATH` gives the native oracle the same
`browser_entry` module that `application.zip` carries. `matrix.py` runs
`run.cjs` and `compare.py` for each engine. The runner needs the esbuild and Playwright
packages (set `NODE_PATH` if installed outside the checkout) and its browsers. It
starts a loopback static server, saves result JSON, request inventory and
screenshots, and closes both processes. Generated runtime binaries, reports and
logs stay outside Git. CI runs the same source build and fixture gate and
preserves its artifacts.

## Release boundaries

The source recipe records hashes, exact toolchain, patches, compiler flags and
corresponding source/license materials. Two clean builds succeeded. Their wheel
differences revealed macOS logical/resolved path aliases escaping compiler path
normalization; the recipe now maps both aliases. Byte identity must be checked on
corrected builds before claiming reproducible binary outputs.

Physical-device coverage, interruption,
cancellation, storage, offline installation and optional inference extend this
proof as their owning product issues land. The comparator rejects mismatched
versions, aggregate regressions, structural/missingness differences, frame timestamps
and track values outside the track tolerances, and changed displayed metrics,
evidence, warnings, summaries, settings or method versions (read from the report's
`provenance` block when it has one), or a provenance block that differs apart from
its `runtime`. It
also rejects a native oracle that does not run on the reference architecture declared
in `web/browser-runtime/runtime.lock.json`, so a comparison run on an arm64 Mac
records its deltas but fails, and it rejects a runtime whose `application.zip` was
not built from the commit the harness ran on, or a checkout with uncommitted changes
to tracked files. Its output's `gate` object records the result, the failures, the
commit, the runtime (`runtime_id`, the SHA-256 of the runtime's `manifest.json` that
names it in a Pages release, and the `application.zip` hash), the oracle's
architecture and versions, and the browser's name, version and host architecture.
`matrix.json` records each engine's gate and whether all passed. Each fixture's
`tracks` entry records the largest timestamp and value differences and the number of
frames outside tolerance.
