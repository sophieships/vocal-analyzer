# Praat native arm64/WASM frame-window residuals

The owned prototype runtime runs the full report with Parselmouth 0.4.7, Praat
6.1.38, Python 3.13.2 and NumPy 2.2.5, matching the native oracle's versions. This
investigation identifies a floating-point frame-window cause for remaining speech
formant differences and the CPPS intermediate. Scientific code is unchanged.

**Provenance:** observed with the owned prototype source-built wheel SHA-256
`040f65c9e8c38a49b7debe2833b9af7913bbefa278cf5301987ec546388f08dd`, Chrome
153.0.8010.53 on macOS ARM64, September 22, 2026. The prototype used Emscripten
4.0.9 and disabled floating-point contraction; its CMake Release defaults permitted
`-O3`. The final release recipe's independent browser validation is a separate gate.

The native oracle is the macOS ARM64 Parselmouth wheel. Matching package versions
does not imply matching native compiler flags. [summary.json](summary.json) preserves
compact empirical observations. Raw matrices and logs are generated outputs.

**Attribution.** The residuals below come from the native arm64 build, not from
WASM. The arm64 macOS Parselmouth wheel computes frame times with fused
multiply-add (FMA). A later run of native x86_64 with the same Parselmouth, Praat
and NumPy versions produced output identical to the browser WASM build on all 17
parity fixtures, with no aggregate, track or missingness differences
([#595](https://github.com/sophieships/vocal-analyzer/issues/595)). Where this
report says "native", read "native arm64 macOS".

## Observed report differences

For the committed CMU SLT speech fixture:

- 84 serialized F1/F2/F3 values differ across 31/529 timeline frames, all odd
  zero-based indices. Median nonzero difference: 0.4 Hz.
- Largest difference: F3 at frame 501, 3.1587 s, 2486.6 Hz native versus 2471 Hz WASM.
- Per-vowel aggregate F3 differs 0.1 Hz; CPPS differs 0.01 dB.
- Serialized pitch, intensity and waveform tracks agree. Track counts/missingness,
  evidence, warnings and summary agree. Existing aggregate benchmark tolerances pass.

## Verified formant mechanism

Parselmouth v0.4.7 bundles Praat's
[`Sound_to_Formant.cpp`](https://github.com/YannickJadoul/Parselmouth/blob/v0.4.7/praat/fon/Sound_to_Formant.cpp)
(first-center calculation at lines 305–313; window selection at 331–337) and
[`Sampled.h`](https://github.com/YannickJadoul/Parselmouth/blob/v0.4.7/praat/fon/Sampled.h)
(lines 32–34), defining:

```text
frame time = x1 + index * dx
low sample = floor((frame time - sound.x1) / sound.dx + 1)
```

The 10 kHz resampled sound has identical spacing, first-sample center and sample
count. Its sample amplitudes differ by at most 4.44e-16. Formant first centers are:

```text
native: 0.027499999999999677
WASM:   0.027499999999999636
```

Both values are reproduced exactly from the same first-center expression, with
and without contracting its inner multiply-subtract into `math.fma`. All 529
native frame timestamps equal `math.fma(index, dx, x1)` exactly. All WASM timestamps
equal separate multiplication and addition exactly. Maximum timestamp difference:
4.44e-16 seconds.

The tiny differences cross integer sample boundaries. Exactly 50 raw formant frames
select adjacent samples, shifted by one 10 kHz sample (0.1 ms). Exactly those same
50 frames have substantive raw frequency differences. Maximum raw difference on
unshifted frames is 1.02e-9 Hz.

Raw unvoiced frames can differ by 109.94 Hz. The existing voicing gate leaves 31
affected report frames, with maximum 15.6 Hz. That maximum is an observation for
this recording; it does not establish a universal bound.

## CPPS intermediate and attribution limit

[`PowerCepstrogram.cpp`](https://github.com/YannickJadoul/Parselmouth/blob/v0.4.7/praat/LPC/PowerCepstrogram.cpp)
(lines 344–346) computes frame times and sends their starting positions to
[`Sound_into_Sound`](https://github.com/YannickJadoul/Parselmouth/blob/v0.4.7/praat/dwtools/Sound_extensions.cpp)
(lines 1445–1450), which selects the nearest sample.

Cepstrogram spacing and first center agree. Reconstructing its timestamps with
native FMA and WASM separate operations predicts 236/1628 one-sample shifts.
Exactly those 236 columns show substantive differences in the power-cepstrogram
matrix. Maximum normalized column difference is approximately 0.00279 on shifted
columns and 1.96e-14 on unshifted columns.

This verifies the upstream boundary affecting CPPS inputs. Swapping matrices into
the final robust trend/smoothing fit was outside this investigation, so individual
downstream rounding contributions to the final 0.01 dB residual remain unmeasured.

## Reproduce

Use the owned runtime distribution and a native environment matching its manifest.
Python 3.13+ provides `math.fma`. Run from the repository root:

```sh
export UV_PROJECT_ENVIRONMENT=/path/to/matching-native-environment
export VOCAL_ANALYZER_DATA_DIR="$PWD/tmp/praat-numerics/data"
export VOCAL_ANALYZER_CONFIG_DIR="$PWD/tmp/praat-numerics/config"
export PYTHONPATH=src:.
DIAGNOSTIC_OUTPUT="$PWD/tmp/praat-numerics"
RUNTIME_DIRECTORY=/path/to/owned-runtime/distribution
mkdir -p "$DIAGNOSTIC_OUTPUT"
uv run --no-sync python spikes/praat_browser/prepare.py "$DIAGNOSTIC_OUTPUT/site" --runtime-dir "$RUNTIME_DIRECTORY"
uv run --no-sync python spikes/praat_browser/numerics/install.py "$DIAGNOSTIC_OUTPUT/site"
uv run --no-sync python spikes/praat_browser/numerics/diagnostics.py "$DIAGNOSTIC_OUTPUT/site/cmu-slt-a0001.wav" > "$DIAGNOSTIC_OUTPUT/native.json"
node spikes/praat_browser/run.cjs "$DIAGNOSTIC_OUTPUT/site" "$DIAGNOSTIC_OUTPUT/browser" /path/to/chrome
uv run --no-sync python spikes/praat_browser/numerics/compare.py "$DIAGNOSTIC_OUTPUT/native.json" "$DIAGNOSTIC_OUTPUT/browser/browser.json" > "$DIAGNOSTIC_OUTPUT/summary.json"
```

The runner needs Playwright available to Node; set `NODE_PATH` to its installed
`node_modules` directory if using the bundled workspace runtime. `install.py`
selects this diagnostic as the suite in the separately prepared site. The existing
worker owns runtime verification/loading and executes the same binding probes.

`diagnostics.py` exports raw resampled samples, Burg timestamps/formants and the
power-cepstrogram matrix. `compare.py` asserts exact correspondence with predicted
sample-shift locations. Its 1e-6 separator distinguishes roundoff-sized differences
from shifted-window output on this fixture; **it is a diagnostic assertion, not
an application acceptance tolerance**. An oracle using different contraction
semantics may legitimately fail the diagnostic's specific platform hypothesis.

Keep large raw matrices, browser screenshots and logs in the output directory.

## Gate recommendation

For #571, require reproducible pinned artifacts, working binding operations and
full-report execution, matched-version comparisons using existing aggregate
benchmark tolerances, and exact categorical/structural checks. Preserve this
residual as evidence of observed platform behavior.

For #581, retain broader scientific release validation across corpus, browsers,
devices and boundary cases. Avoid deriving a 15.6 Hz tolerance from this fixture.

The native x86_64 comparison in #595 settled the attribution that a native build
with `-fno-fast-math -ffp-contract=off` was proposed to test. Adding
`-ffp-contract=off` to the browser runtime build produced identical output on all
17 fixtures, because WebAssembly has no FMA instruction; that flag is build
provenance, not a parity fix
([#596](https://github.com/sophieships/vocal-analyzer/issues/596)). The voicing
boundary fix is tracked in #595.

Keep the production engine unchanged. A future frame-boundary convention change
requires a shared numerical-method decision, validation and provenance.
