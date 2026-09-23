# Praat browser report proof

The shared production acoustic pipeline runs in a real Chromium Web Worker using
our source-built Parselmouth 0.4.7 / Praat 6.1.38 runtime. Python 3.13.2 and NumPy
2.2.5 match the native oracle. Pyodide 0.29.5 loads entirely from local static assets.
The acoustic report includes metrics, evidence, summaries, timelines, acoustic
vowel regions, charts, settings and method provenance. Optional inference and the
product's storage/job lifecycle have separate integration gates.

## Recorded evidence

The September 22, 2026 run used Chrome 153 on macOS ARM64. Exact artifact hashes,
versions, binding results, loading observations and request inventory are in
[provenance.json](provenance.json); native/browser comparisons are in
[evidence.json](evidence.json).

The public-domain CMU SLT speech fixture, generated 120 Hz vowel, stereo 44.1 kHz
250 Hz vowel, silence rejection, and repeated speech report all pass. Six binding
probes cover array ownership, stereo/resampling, direct and command dispatch,
CPPS/spectrum/perturbation, WAV/AIFF/FLAC roundtrips, and exception recovery.
MP3 decoding requires additional format coverage.

All aggregate metrics satisfy the existing benchmark tolerances. Pitch, intensity
and waveform serialized tracks match exactly on these fixtures. Report evidence,
warnings, summary, settings, method versions, frame counts and missingness match.
Speech CPPS differs by 0.01 dB, per-vowel aggregate F3 by 0.1 Hz, and serialized
speech formant values by up to 15.6 Hz. Displayed values reflect these differences.

The native oracle for this run was arm64 macOS. [The numerical
investigation](numerics/REPORT.md) reproduced native arm64 FMA versus WASM
separate multiply/add frame times. Native x86_64 matches the WASM build exactly
on the parity fixtures ([#595](https://github.com/sophieships/vocal-analyzer/issues/595)). Last-bit time differences move selected
analysis windows by one sample. All substantive raw formant differences and
power-cepstrogram column differences match the predicted window shifts. The
investigation used an earlier owned build with the same engine versions; its
provenance is recorded separately. Broader scientific validation belongs to #581.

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
uv pip install --python /tmp/vocal-native-oracle/bin/python numpy==2.2.5 praat-parselmouth==0.4.7 platformdirs==4.11.12
export VOCAL_ANALYZER_DATA_DIR=/tmp/vocal-praat-proof/data
export VOCAL_ANALYZER_CONFIG_DIR=/tmp/vocal-praat-proof/config
export PYTHONPATH=src:.
/tmp/vocal-native-oracle/bin/python spikes/praat_browser/prepare.py /tmp/vocal-praat-proof/site --runtime-dir /tmp/vocal-wasm-build/distribution
/tmp/vocal-native-oracle/bin/python spikes/praat_browser/suite.py /tmp/vocal-praat-proof/site > /tmp/vocal-praat-proof/native.json
node spikes/praat_browser/run.cjs /tmp/vocal-praat-proof/site /tmp/vocal-praat-proof/browser /path/to/chromium
/tmp/vocal-native-oracle/bin/python spikes/praat_browser/compare.py /tmp/vocal-praat-proof/native.json /tmp/vocal-praat-proof/browser/browser.json > /tmp/vocal-praat-proof/comparison.json
```

The runner needs Node's Playwright package (set `NODE_PATH` if installed outside
the checkout) and a Chromium executable. It starts a loopback static server,
saves result JSON, request inventory and screenshots, and closes both processes.
Generated runtime binaries, reports and logs stay outside Git. CI runs the same
source build and fixture gate and preserves its artifacts.

## Release boundaries

The source recipe records hashes, exact toolchain, patches, compiler flags and
corresponding source/license materials. Two clean builds succeeded. Their wheel
differences revealed macOS logical/resolved path aliases escaping compiler path
normalization; the recipe now maps both aliases. Byte identity must be checked on
corrected builds before claiming reproducible binary outputs.

Cross-browser and physical-device coverage, longer recordings, interruption,
cancellation, storage, offline installation and optional inference extend this
proof as their owning product issues land. The comparator rejects mismatched
versions, aggregate regressions, structural/missingness differences, and changed
displayed metrics, evidence, warnings, summaries, settings or method versions. It
also rejects a native oracle that does not run on the reference architecture declared
in `web/browser-runtime/runtime.lock.json`, so a comparison run on an arm64 Mac
records its deltas but fails. Its output's `gate` object records the result, the
failures and the oracle's architecture and versions. Raw-track deltas remain
visible evidence for the scientific release gate.
