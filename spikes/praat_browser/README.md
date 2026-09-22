# Praat browser report feasibility probe

**Result: the current acoustic engine executes in a real Chrome Web Worker.**
This probe runs production `prepare_analysis_workspace`, `analyze_workspace`,
`extract_timeline_from_workspace`, metric/evidence builders, summary generation,
and vowel SVG renderers. The engine source is bundled without changes.

The browser uses an experimental historical Parselmouth wheel. Its bundled Praat
version differs from our native lockfile. Rebuilding the locked version and proving
parity remains the next gate. The harness emits the scientific report fields;
server job/storage metadata, transcript/alignment and saved preference plumbing are
outside this probe. It does not load optional inference models.

## Observed evidence

Source baseline: `c3082b95`. Run September 21, 2026 (Pacific time).
Machine-readable metric and track comparisons: [evidence.json](evidence.json).

| Measurement, committed speech fixture | Native | Browser |
| --- | --- | --- |
| Median pitch | 188.8 Hz | 188.8 Hz |
| Whole-recording formant dispersion | 1166.5 Hz | 1166.5 Hz |
| HNR | 18.4 dB | 18.4 dB |
| CPPS | 7.49 dB | 7.51 dB |
| Jitter local | 1.659% | 1.659% |
| Shimmer local | 6.008% | 6.008% |

The committed public-domain CMU SLT fixture is 3.35 seconds, mono, 16 kHz.
The probe additionally generates a 120 Hz vowel, a 250 Hz stereo/44.1 kHz vowel,
and silence using `tests.helpers.streaming_audio`. It repeats the speech report in
the same interpreter after the rejected silent input.

All positive inputs produced populated CPPS, jitter, shimmer and HNR. All compared
aggregate values satisfy `benchmarks.tolerances.METRIC_TOLERANCES`. Serialized
pitch, intensity, and waveform tracks matched exactly on these inputs. Speech
formant-track values differ by up to 15.6 Hz; their frame counts and missingness
match. Synthetic formant tracks match. CPPS differs by 0.02 dB on speech and 0.01 dB
on the high vowel. The speech per-vowel aggregate F3 differs by 0.1 Hz. Evidence,
warnings and generated summary agree; metric display values reflect the numerical
CPPS differences. Silence produces the same `UnusableAudioError` message.

These are existing aggregate regression tolerances, not a browser parity standard.
No frame-track tolerance is asserted. One speech sample and two synthetic tones do
not establish scientific equivalence across recordings or a production support matrix.

| Component | Native oracle | Browser experiment |
| --- | --- | --- |
| Python | 3.14.2 | 3.12.1 |
| NumPy | 2.4.4 | 1.26.4 |
| Parselmouth | 0.4.7 | 0.5.0.dev0 |
| Praat | 6.1.38 | 6.3.14 |
| Pyodide | — | 0.26.2 |

The browser NumPy version is below the application's declared dependency minimum.
This experiment loads source directly, so it establishes behavior for these calls
without claiming packaging compatibility. No Python algorithm shims were added.

## Artifact provenance

The wheel was linked by Anirudh Thommandram in the
[Parselmouth WASM discussion](https://groups.google.com/g/parselmouth/c/HaJlzWfKG6Y).
The inspected archive contains one WASM extension and package metadata/license.
The exact source revision and complete original patch set are unverified.

- Filename: `praat_parselmouth-0.5.0.dev0-cp312-cp312-pyodide_2024_0_wasm32.whl`
- SHA-256: `641e4607cd2dd7478085a000fc1b1602c026cafee7cac01800450b88ec018471`
- Compressed download: 9,750,002 bytes.
- Uncompressed extension: 122,268,369 bytes.
- Distribution license: GPL-3.0-or-later.

`prepare.py` verifies the inspected wheel hash. The wheel is fetched only for this
local experiment. It is not a release artifact. A distributable runtime needs an
owned reproducible build, matching source and license materials, and a pinned
runtime/package manifest. The CDN-loaded Pyodide packages are also a prototype
convenience; final offline distribution must own and verify those assets.

## Reproduce

Run from the repository root with its synced native environment. Use a directory
outside the repository for generated runtime packages and full report snapshots:

```sh
export VOCAL_ANALYZER_DATA_DIR=/tmp/vocal-praat-spike/data
export VOCAL_ANALYZER_CONFIG_DIR=/tmp/vocal-praat-spike/config
export PYTHONPATH=src:.
mkdir -p /tmp/vocal-praat-spike
curl -L --fail 'https://www.dropbox.com/scl/fi/zzvn0kw3ypqk51p39awke/praat_parselmouth-0.5.0.dev0-cp312-cp312-pyodide_2024_0_wasm32.whl?dl=1&rlkey=t80y8h2z3uxcmprjbmeryh1xn' -o /tmp/vocal-praat-spike/praat_parselmouth-0.5.0.dev0-cp312-cp312-pyodide_2024_0_wasm32.whl
uv run python spikes/praat_browser/prepare.py /tmp/vocal-praat-spike/site --wheel /tmp/vocal-praat-spike/praat_parselmouth-0.5.0.dev0-cp312-cp312-pyodide_2024_0_wasm32.whl
uv run python spikes/praat_browser/suite.py /tmp/vocal-praat-spike/site > /tmp/vocal-praat-spike/native-suite.json
node spikes/praat_browser/run.cjs /tmp/vocal-praat-spike/site /tmp/vocal-praat-spike/output '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
uv run python spikes/praat_browser/compare.py /tmp/vocal-praat-spike/native-suite.json /tmp/vocal-praat-spike/output/browser.json > /tmp/vocal-praat-spike/comparison.json
```

The automated runner requires Node's `playwright` package and a Chrome executable.
Use the workspace's bundled Playwright through `NODE_PATH` when available; pass the
actual browser executable as the final argument. It starts a temporary loopback-only
static server, runs headless Chrome, saves full result JSON, a request inventory,
and screenshots, then stops both processes. No analysis server runs.

For manual inspection, serve `/tmp/vocal-praat-spike/site` using a static server
and open `index.html`, then select **Run fixture suite**. The page offers the full
result as a JSON download. Initial runtime installation requires network access.
The probe's package ZIP includes Python/JSON source broadly for expedience; a
production artifact needs an audited minimal import closure.

## Remaining proof gates

1. Rebuild Parselmouth 0.4.7 with its bundled Praat 6.1.38 against a pinned supported
   Pyodide toolchain. Preserve conservative floating-point options and all required
   command registrations. Determine whether the historical GUI callback patch is
   needed with this source version.
2. Compare against a matching-version native oracle, expanding to the existing
   benchmark corpus and raw tracks, warning/evidence transitions and malformed
   formats. Agree on measured parity thresholds.
3. Validate Safari, Firefox, Android and iOS; actual device memory, repeated jobs,
   cancellation and suspension; offline operation; full UI integration.
4. Extract production pipeline/presentation boundaries rather than adopting this
   probe's hand-assembled subset of the web response as the application API.

A source-build setup was investigated but no new wheel was built. The installed
Docker client has no running daemon. Historical `pyodide-build==0.29.3` requires
`--prerelease allow` and `wheel==0.45.1` with current package resolution; its default
cross-build metadata URL returns HTTP 404. Future build work should start from the
current maintained cross-build tooling with pinned compatible dependencies.

## Harness verification

The positive reports must contain finite pitch, HNR, CPPS, jitter and shimmer, plus
populated pitch/formant/intensity tracks. Silence must be rejected; repeated speech
must produce the same timeline. The aggregate comparison exits nonzero for a metric
outside existing tolerances or a timeline missingness mismatch. An injected +100 Hz
pitch regression verified the nonzero exit. An injected worker failure verified the
browser runner's nonzero exit. Native and real-browser suites exited successfully.
Python spike lint, formatting checks, and Node syntax checks passed. Desktop and
390-pixel layout screenshots were inspected; this viewport check is not a mobile
runtime test. Request capture contained 17 GET requests: six external runtime/NumPy
assets and local harness/source/fixture files. No requests uploaded analysis data.

Full fixture outputs, network inventory and screenshots from this run are preserved
locally in `tmp/praat-browser-evidence/`; generated snapshots are excluded from commits.
