# Browser release validation

The acoustic harness runs the production shared Python report pipeline in a
Web Worker with the owned runtime. Its fixture manifest covers committed speech,
80–350 Hz synthetic vowels, mono/stereo 44.1/48 kHz audio, noise, alternating
voicing, clipping, rejected short/silent recordings, repeated analysis, and
adaptive pitch, formant ceiling, preprocessing, and formant-mode settings.
Deterministic audio generation reuses `tests.helpers.streaming_audio`.

## Reproduce the acoustic matrix

Set `RUNTIME` to an owned runtime distribution, `OUT` to a new output directory,
and `NATIVE_ENV` to a Python environment matching the runtime manifest's Python,
NumPy, Parselmouth, and Praat versions. The comparator rejects version mismatch.
For the checked release tuple, prepare Python 3.13.2 with NumPy 2.2.5 and
praat-parselmouth 0.4.7 using `uv`. Install this repository into that environment.
Playwright and its Firefox/WebKit browsers must also be installed; `NODE_PATH`
may point to an existing Playwright installation. Chromium accepts an explicit
Chrome executable.

```sh
export VOCAL_ANALYZER_DATA_DIR="$OUT/data"
export VOCAL_ANALYZER_CONFIG_DIR="$OUT/config"
export UV_PROJECT_ENVIRONMENT="$NATIVE_ENV"
export PYTHONPATH=src:.
uv run --no-sync python spikes/praat_browser/prepare.py "$OUT/site" --runtime-dir "$RUNTIME"
uv run --no-sync python spikes/praat_browser/suite.py "$OUT/site" > "$OUT/native.json"
PRAAT_PROBE_TIMEOUT_MS=900000 uv run --no-sync python spikes/praat_browser/matrix.py \
  "$OUT/site" "$OUT/native.json" "$OUT/matrix" \
  --browser "chromium=$CHROME_EXECUTABLE" --browser firefox --browser webkit
```

The matrix writes browser reports, network requests, screenshots, execution logs,
comparisons, and a compact `matrix.json`. A timeout preserves observed stages in
`progress.json`. It exits unsuccessfully when a browser cannot complete, an
expected rejection changes, versions differ, an existing aggregate metric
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
`comparison.json` records the oracle's architecture and Python, NumPy, Parselmouth
and Praat versions under `gate.native_oracle`, with the gate result and its
failures under `gate`. On another architecture, such as an arm64 Mac, the
comparison is still written but the gate fails.

The **Browser acoustic runtime** workflow is the release gate. It runs Chromium
against a native oracle on the x86_64 CI runner whenever the runtime recipe, the
parity harness, the analysis modules bundled into `application.zip`, or the
aggregate tolerances change, and fails when `compare.py` fails. The Pages release
workflow accepts only a run whose `comparison.json` reports a passed gate for the
declared reference architecture. Firefox and WebKit parity are not yet part of CI
([#603](https://github.com/sophieships/vocal-analyzer/issues/603)).

Positive fixtures require populated finite pitch, HNR, CPPS, jitter, and shimmer,
plus nonempty pitch, formant, and intensity tracks. Repeated speech must reproduce
its complete timeline within one interpreter. The six binding-operation checks
also run against the same owned runtime.

## Observed gate and numerical boundary

The expanded 17-result suite completed in all three desktop engines on macOS
arm64. Each produced 15 full reports, rejected the two expected invalid inputs,
and passed all six binding-operation checks.

| Engine | Observed version | Execution exit | Parity gate exit |
| --- | --- | --- | --- |
| Installed Chrome | 153.0.8010.53 | 0 | 1 |
| Playwright Firefox | 153.0 | 0 | 1 |
| Playwright WebKit | 26.5 | 0 | 1 |

All three fail the exact missingness gate against the native arm64 macOS
reference at the same fixed-pitch speech frame.
All aggregate metrics remain within existing benchmark tolerances. Evidence,
warnings, summaries, settings, and method versions match native results. The
complete browser report payloads are identical across the three engines after
excluding the analysis timestamp and elapsed-time provenance. The longer Firefox run completed with the
explicit 900000 ms harness deadline; its earlier timeout was a runner deadline.
The generated comparison files of this macOS run were not kept. Recorded WASM
linear-memory capacity reached 238223360 bytes in each
engine; this value describes the linear-memory buffer rather than process RSS.

With `adaptive_pitch=false`, zero-based formant frame 396 is serialized at 2.5025 s.
The native reference for this matrix ran on arm64 macOS. There, Praat evaluates the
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

The release gate remains failing for this setting against the arm64 reference.
The fix tracked in [#595](https://github.com/sophieships/vocal-analyzer/issues/595)
makes the 0.02-second boundary comparison exact, so that arm64, x86_64 and WASM
agree; it is a method change and needs a method version, benchmarks and a re-bless.
The runtime build flag `-ffp-contract=off` does not change the browser output: the
runtime built with it produced identical results on all 17 fixtures, because
WebAssembly has no FMA instruction. It is kept for build provenance and is not a
parity fix. Enforcing the gate in CI against a declared reference architecture is
[#596](https://github.com/sophieships/vocal-analyzer/issues/596). The results above
were produced with a runtime built before that flag change; rebuilding the evidence
from the current commit is [#603](https://github.com/sophieships/vocal-analyzer/issues/603).

## Scope of evidence

Playwright WebKit is a desktop engine harness. It does not establish physical
Safari, iPhone, or Android support. The narrow-viewport screenshot records layout
only. These acoustic fixtures also do not establish long-session memory limits,
real microphone capture, persistence/reload behavior, or final-application offline
and network-privacy behavior. The integrated application must receive separate
lifecycle and deployment-artifact checks before release.
