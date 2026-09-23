# Browser release validation

The acoustic harness (`spikes/praat_browser`) runs the browser application's
production entry point, `browser_entry.analyze_json`, in a Web Worker with the
owned runtime, and runs the same entry point natively as the oracle. Each request
matches the one the application's acoustic worker sends: the default
configuration, preferences and analysis settings from
`web/app/application/catalog.json`, the fixture's overrides of user-settable
settings, and no installed speaker model. The entry point decodes each file with
`load_audio` and resolves its settings with `resolve_analysis_config`.

The fixture manifest covers committed speech as 16-bit WAV, mono MP3, stereo
44.1 kHz MP3, 24-bit WAVE_FORMAT_EXTENSIBLE WAV, float32 WAV and AIFF; 80–350 Hz
synthetic vowels; mono/stereo 44.1/48 kHz audio; noise; alternating voicing;
clipping; short and silent recordings that must be rejected with `INVALID_AUDIO`;
repeated analysis; and the adaptive pitch, formant ceiling, formant mode and pitch
range settings. Deterministic audio generation reuses
`tests.helpers.streaming_audio`; the MP3 files are committed encodings of the
public-domain CMU SLT recording (`spikes/fixtures/README.md`).

## Reproduce the acoustic matrix

Set `RUNTIME` to an owned runtime distribution, `OUT` to a new output directory,
and `NATIVE_ENV` to a Python environment matching the runtime manifest's Python,
NumPy, Parselmouth, and Praat versions. The comparator rejects version mismatch.
For the checked release tuple, create it with `uv venv --python 3.13.2` and install
numpy 2.2.5, praat-parselmouth 0.4.7 and the platformdirs version pinned in
`web/browser-runtime/runtime.lock.json`. Playwright and its Chromium, Firefox and
WebKit browsers must also be installed (`make web-install`, then
`npx playwright install chromium firefox webkit`); `NODE_PATH` may point to an
existing Playwright installation. Chromium also accepts an explicit Chrome
executable as `--browser chromium=/path/to/chrome`.

```sh
export VOCAL_ANALYZER_DATA_DIR="$OUT/data"
export VOCAL_ANALYZER_CONFIG_DIR="$OUT/config"
export PYTHONPATH=src:.:web/browser-runtime
export NODE_PATH="$PWD/node_modules"
"$NATIVE_ENV/bin/python" spikes/praat_browser/prepare.py "$OUT/site" --runtime-dir "$RUNTIME"
"$NATIVE_ENV/bin/python" spikes/praat_browser/suite.py "$OUT/site" > "$OUT/native.json"
PRAAT_PROBE_TIMEOUT_MS=900000 "$NATIVE_ENV/bin/python" spikes/praat_browser/matrix.py \
  "$OUT/site" "$OUT/native.json" "$OUT/matrix" \
  --browser chromium --browser firefox --browser webkit
```

`prepare.py` records in the site's `harness.json` the checkout's commit, whether
tracked files have uncommitted changes, and the runtime's `runtime_id`, the
SHA-256 of its `manifest.json` (the hash that names the runtime in a Pages
release) and its `application.zip` hash and source revision. The gate fails when
`application.zip` was not built from the checkout's commit or tracked files have
uncommitted changes, so a runtime downloaded from a CI run of another commit
fails it for that reason as well.

The matrix writes browser reports, network requests, screenshots, execution logs,
one `comparison.json` per engine, and `matrix.json`. A timeout preserves observed
stages in `progress.json`. It exits unsuccessfully when a browser cannot complete,
an expected rejection changes, versions differ, an existing aggregate metric
tolerance is exceeded, aggregate or timeline missingness differs, frame counts
differ, or displayed metrics, evidence, warnings, summary, settings, or method
versions differ. Track-value deltas remain diagnostic; this work introduces no new
numerical acceptance thresholds. Timestamp and measurement deltas have separate
fields to avoid mixing seconds and Hz.

The native oracle must run on the reference architecture declared as
`parity.reference_architecture` in `web/browser-runtime/runtime.lock.json`
(x86_64). Native x86_64 matches the WASM build exactly, while the arm64 macOS
Parselmouth wheel uses fused multiply-add and differs
([#616](https://github.com/sophieships/vocal-analyzer/issues/616)). Each
`comparison.json` has a `gate` object with the result and its failures, the
commit, the runtime (`runtime_id`, manifest SHA-256 and `application.zip`
SHA-256), the oracle's architecture, system and Python, NumPy, Parselmouth and
Praat versions (`native_oracle`), the browser's engine, version, platform and host
architecture (`browser`), and the versions inside the browser's interpreter.
`matrix.json` repeats the commit and runtime identity, the native oracle, each
engine's gate, and `passed`, which is true only when every engine passed. On
another architecture, such as an arm64 Mac, the comparisons are still written but
the gate fails.

The **Browser acoustic runtime** workflow is the release gate. It runs whenever the
runtime recipe, the parity harness, the analysis modules bundled into
`application.zip`, or the aggregate tolerances change, against a native oracle on
the x86_64 CI runner, and fails when any engine fails. Pull-request runs use
Chromium only, to save runner time. Manual (`workflow_dispatch`) runs, the only
runs the Pages release accepts, run Chromium, Firefox and WebKit. The Pages
release workflow requires `matrix.json` to list all three engines and each
engine's `comparison.json` to report a passed gate for the release commit, the
packaged runtime manifest and the declared reference architecture.

Positive fixtures require populated finite pitch, HNR, CPPS, jitter, and shimmer,
plus nonempty pitch, formant, and intensity tracks. Repeated speech must reproduce
its complete timeline within one interpreter. The six binding-operation checks
also run against the same owned runtime.

## Observed gate and numerical boundary

On September 22, 2026 the 22-result suite ran through the entry point in all three
desktop engines on macOS arm64, with a runtime compiled by CI and an
`application.zip` rebuilt from the harness commit. Each engine produced 20 full
reports, rejected the two expected invalid inputs with the native error, and
passed all six binding-operation checks.

| Engine | Observed version | Execution exit | Parity gate exit | Worker time |
| --- | --- | --- | --- | --- |
| Playwright Chromium | 145.0.7632.6 | 0 | 1 | 31 s |
| Playwright Firefox | 146.0.1 | 0 | 1 | 261 s |
| Playwright WebKit | 26.0 | 0 | 1 | 30 s |

The whole three-engine matrix took 330 s. In every engine the gate failed only
because the native oracle was arm64 and because 10 speech and noisy-vowel results
display a value one unit apart (speech CPPS 7.49 dB native, 7.5 dB browser;
noisy-vowel F4 4100.6 Hz native, 4100.7 Hz browser). These are the arm64 FMA
differences described below. Versions, aggregate tolerances, aggregate and track
missingness, frame counts, rejections, evidence, warnings, summaries, settings and
method versions matched in all three engines, including both MP3 files, the
24-bit, float32 and AIFF files. The browser reports were identical across the
three engines apart from elapsed time. Recorded WASM linear-memory capacity
reached 238223360 bytes in each engine; this value describes the linear-memory
buffer rather than process RSS.

An earlier run of the harness, which called Parselmouth directly on 17 fixtures
with a runtime built before the `-ffp-contract=off` flag change, also failed a
missingness check against the arm64 reference. With `adaptive_pitch=false`,
zero-based formant frame 396 is serialized at 2.5025 s. The native reference for
that run was arm64 macOS. There, Praat evaluates the
frame's raw timestamp as 2.5025; the browser WASM build evaluates it as
2.5024999999999995. The nearest voiced pitch timestamp is exactly 2.4825 on both.
The two distances are 0.020000000000000018 and 0.019999999999999574 seconds. They
straddle `is_near_voiced_time`'s inclusive 0.02-second boundary, producing three
null formants on arm64 and three measurements in WASM. The diagnostic
`spikes/praat_browser/numerics/voicing.py` and adjacent summary preserve the exact
floating-point values.

The difference comes from the native arm64 build, not from WASM. The arm64 macOS
Parselmouth 0.4.7 wheel uses fused multiply-add (FMA). Native x86_64 with the same
Parselmouth, Praat and NumPy versions produces output identical to the browser WASM
build on all 17 parity fixtures: no aggregate or track deltas and no missingness
mismatches ([#595](https://github.com/sophieships/vocal-analyzer/issues/595)). The
mismatch above is therefore a difference between native arm64 macOS and the other
measured builds (native x86_64 and WASM). Native arm64 Linux has not been measured.

To rerun this focused diagnostic, prepare a separate harness directory with the
command above, replace its `suite.py` with `numerics/voicing.py`, run that script
natively, and run `node spikes/praat_browser/run.cjs SITE OUTPUT BROWSER`. Compare
the native JSON with the browser JSON's `result` field. The diagnostic observes
the production gate; it contains no acceptance allowance.

The current entry-point run did not reproduce this missingness difference.
The fix tracked in [#595](https://github.com/sophieships/vocal-analyzer/issues/595)
makes the 0.02-second boundary comparison exact, so that arm64, x86_64 and WASM
agree; it is a method change and needs a method version, benchmarks and a re-bless.
The runtime build flag `-ffp-contract=off` does not change the browser output: the
runtime built with it produced identical results on all 17 fixtures, because
WebAssembly has no FMA instruction. It is kept for build provenance and is not a
parity fix. Enforcing the gate in CI against a declared reference architecture is
[#596](https://github.com/sophieships/vocal-analyzer/issues/596).

## Scope of evidence

Playwright WebKit is a desktop engine harness. It does not establish physical
Safari, iPhone, or Android support. The harness page uses only a Web Worker,
`fetch`, `crypto.subtle` and WebAssembly; unlike the application, it does not use
`navigator.storage`, which Playwright's WebKit lacks on Linux and rejects on macOS,
so the missing storage support that stops the application from starting in
Playwright's WebKit does not affect it. The narrow-viewport screenshot records layout
only. These acoustic fixtures also do not establish long-session memory limits,
real microphone capture, persistence/reload behavior, or final-application offline
and network-privacy behavior. The integrated application must receive separate
lifecycle and deployment-artifact checks before release.
The first release candidate's checks are recorded in
[evidence/release-a4a3ecca.md](evidence/release-a4a3ecca.md).
