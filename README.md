# vocal-analyzer

[![CI](https://github.com/sophieships/vocal-analyzer/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/sophieships/vocal-analyzer/actions/workflows/ci.yml?query=branch%3Amain)
[![Release](https://img.shields.io/github/v/release/sophieships/vocal-analyzer)](https://github.com/sophieships/vocal-analyzer/releases/latest)
[![Coverage](https://codecov.io/gh/sophieships/vocal-analyzer/graph/badge.svg?branch=main)](https://app.codecov.io/gh/sophieships/vocal-analyzer)
[![License: MIT](https://img.shields.io/github/license/sophieships/vocal-analyzer)](LICENSE)
[![Python](https://img.shields.io/python/required-version-toml?tomlFilePath=https%3A%2F%2Fraw.githubusercontent.com%2Fsophieships%2Fvocal-analyzer%2Fmain%2Fpyproject.toml)](pyproject.toml)

Vocal Analyzer is a web app for people training their voice toward a feminine,
masculine or androgynous goal. It measures pitch, resonance and voice quality in a
recording, compares them with reference ranges and the user's own targets, and tracks
them over time and during live practice.

## Try it

To see a result without recording anything, open the sample recording at
<https://app.vocal-analyzer.com/#recordings/sample>:

![The sample recording in the browser version: pitch 184 Hz and resonance 1205 Hz inside the bands of the feminine reference, expressiveness 2.3 ST under its band, and the transcript below](docs/images/sample-recording.png)

To record or upload your own voice, open <https://app.vocal-analyzer.com>. The browser
version needs no account and installs nothing on your computer, and it analyzes recordings
on your device: recordings, results and settings stay in the browser's storage and are not
uploaded. Live practice works right away. Before the first analysis, including saving a
practice take, it asks to download the analyzer into the browser and shows its size; while
the analyzer is there, analysis also works offline. A new release downloads only the parts
of the analyzer that changed, and removing the analyzer in Settings or clearing the site's
data means downloading it again.

## How it is built

- **One analysis engine.** `src/vocal_analyzer/engine/` measures a recording with
  Parselmouth (Praat) and NumPy and returns one `AnalysisResult`. The web UI, the
  command line and the benchmark harness all call it, so a recording analyzed with the
  same settings gives the same numbers on every path. The benchmark harness turns the
  formant-ceiling search off by default, where the app keeps it on.
- **Two ways to run the web UI.** The TypeScript UI in `web/app/` talks either to a local
  FastAPI server (the installed app) or to a Web Worker that runs the same Python engine
  compiled with Pyodide (the browser version, a static site). The browser version
  analyzes on the user's device; the installed app analyzes on the computer that runs its
  server, which can be another machine.
- **Live feedback in Rust.** The estimators behind live practice are a Rust crate
  (`rust/crates/vocal-core`) built as a Python binding for the server and as WebAssembly
  for the browser, so both give the same numbers
  ([ADR 0012](docs/adr/0012-rust-estimator-core.md)). In headless Chromium on a Mac, the
  browser's live worker analyzed a 20 ms frame in a median of 0.58–1.06 ms over 8 takes of
  30 s, and the core held 3.1 MB throughout. The Pyodide path it replaced took 1.1–1.2 ms a
  frame for Practice's metrics, where the Rust core took 0.38–0.39 ms, and its runtime held
  189–194 MB ([measurements](docs/deploy/live-worker-measurement.md#results)).

[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) describes the packages, data flow, and
invariants; [`docs/README.md`](docs/README.md) indexes the full documentation set.

## How the measurements are checked

- **Benchmark suites.** [BENCHMARKS.md](BENCHMARKS.md) describes the harness: it downloads
  public corpora, runs the engine over them and, for suites with a committed baseline,
  compares the metrics that suite checks with it. A ready pull request that changes the
  engine or the benchmarks runs the `public-seed` smoke subset; the gold-standard and
  sustained-vowel suites and the `public-seed` robustness subset run weekly.
- **External references.** Pitch is scored frame by frame against laryngograph and
  electroglottograph tracks (PTDB-TUG, CMU ARCTIC, the Saarbrücken Voice Database) and
  against musician-corrected singing (vocadito). Jitter and shimmer are compared with
  openSMILE. The voice-quality readout is validated against published PVQD listener
  ratings.
- **Synthetic voices with known answers.** Vowels synthesized with known formants
  (Praat KlattGrid and klattwerk), speech resynthesized under authored pitch contours
  ([benchmarks/PITCH_REFERENCES.md](benchmarks/PITCH_REFERENCES.md)) and tube-model voices
  with known resonances ([benchmarks/TUBE_TRUTH.md](benchmarks/TUBE_TRUTH.md)) check the
  extraction against exact values.

Results of four of these checks, one run each; each source gives the method, the
breakdowns and the intervals:

**Runs** — `benchmarks.ptdb_expansion` (PTDB-TUG, 2026-11-08, `0cc52a52c`), `benchmarks.validation.svd_report` (Saarbrücken Voice Database, 2026-11-08, `dd5b301cd`), `benchmarks.perception.pvqd_voice_quality` (PVQD input run 2026-11-23 UTC at `cbba2dcfe`) and `make bench-no-change` (RAVDESS, PTDB-TUG and CMU ARCTIC, run date unknown, `a157e5400`). Summary numbers last changed on 2026-12-01 in `ee22905e`.

| Check | Data | Result | Source |
| --- | --- | --- | --- |
| Pitch against laryngograph-derived reference tracks | PTDB-TUG: 400 read sentences from 10 women and 10 men | 2.6 % of the frames both tracks call voiced are more than 20 % off; on the other frames the mean absolute error is 3.4 Hz. 14 % of the reference's voiced frames are unvoiced in the analyzer's track. | [benchmarks/PTDB_EXPANSION.md](benchmarks/PTDB_EXPANSION.md) |
| Octave errors against tracks derived from the electroglottograph | Saarbrücken Voice Database: 919 high and gliding vowels from 233 speakers | 0.31 % of high-vowel frames (95 % interval 0.04–0.67 %) and 0.63 % of glide frames | [benchmarks/validation/SVD_EGG.md](benchmarks/validation/SVD_EGG.md) |
| Voice-quality readout against listener ratings | PVQD: 296 recordings with published CAPE-V ratings; 60 held out from training | Mean absolute error on the 0–100 CAPE-V scale: 13.1 for severity (95 % interval 10.7–15.9), 11.1 averaged over severity, roughness, breathiness and strain | [pvqd_voice_quality_v3_report.json](benchmarks/perception/pvqd_voice_quality_v3_report.json) |
| Repeatability of a voice that did not change | 848 recordings of read speech (RAVDESS, PTDB-TUG, CMU ARCTIC) | Two recordings of one sentence each differ in median pitch by more than about 26 Hz 5 % of the time; two 48 s recordings, by more than 7.6 Hz | [benchmarks/NO_CHANGE.md](benchmarks/NO_CHANGE.md) |

[docs/validation.md](docs/validation.md) lists each metric's evidence tier and what each
check does and does not show; [docs/validation-method-changes.md](docs/validation-method-changes.md)
records method changes that moved stored numbers.

The measurements are acoustic correlates of how a voice is perceived. They do not
predict how listeners will hear the speaker's gender, and they are not a clinical
assessment.

## Tests and CI

`ci.yml` runs on each pull request marked ready and every night on `main`. A pull
request that changes code runs Ruff, mypy, `tsc` and the pytest suite on Python 3.11,
plus the node tests, the Playwright end-to-end tests in Chromium and the Rust job when its
changed paths call for them. The nightly run adds Python 3.12 to 3.14, Firefox, WebKit and
coverage.

- **Coverage.** The nightly run measures line and branch coverage of `src/vocal_analyzer`,
  fails below 93 % (`fail_under` in `pyproject.toml`) and uploads the report to
  [Codecov](https://app.codecov.io/gh/sophieships/vocal-analyzer).
- **Mutation testing.** One run per package, recorded with its tool, commit and scope in
  [`scripts/metrics-baseline.json`](scripts/metrics-baseline.json): mutmut killed 12,678
  of the 17,245 mutants that tests reach in the Python engine, models, summaries and
  realtime packages (73.5 %), and Stryker killed 1,389 of 3,090 mutants in the web
  application layer (45.0 %). The target for both is 80 %.
- **Rust live core.** On 50 replay streams (4,192 packets), every field of every packet
  the Rust analyzer produces matches the Python reference to rounding, except one packet
  where the reference sits on a rounding tie
  ([`test_analyzer_parity.py`](tests/test_rust_core/test_analyzer_parity.py)). The native
  and WebAssembly builds produce byte-identical output on the same streams
  ([`test_wasm_bit_identity.py`](tests/test_rust_core/test_wasm_bit_identity.py)).
- **Ratchets.** CI fails a pull request that moves a tracked metric away from its target
  (import cycles, duplicated code, unused code, files over the 20,000-byte cap) or grows
  past the pull-request size limit; [`.repo-gates.toml`](.repo-gates.toml) lists the
  metrics and limits.

## Run it from source

The supported Python versions are 3.11, 3.12, 3.13, and 3.14. You also need
[uv](https://docs.astral.sh/uv/), a C compiler, and [rustup](https://rustup.rs/).
The Rust toolchain version is pinned in `rust/rust-toolchain.toml`. The web UI
also needs Node.js 24 and npm.

Install the core engine and analyze the committed sample clip (a CMU ARCTIC utterance
described in [spikes/fixtures/README.md](spikes/fixtures/README.md)):

```bash
git clone https://github.com/sophieships/vocal-analyzer.git
cd vocal-analyzer
(cd rust && ~/.cargo/bin/rustup toolchain install)
make sync
uv run vocal-analyzer analyze spikes/fixtures/cmu-slt-a0001.wav
```

`make sync` installs the `web`, `transcribe`, and `neural` extras plus the `docs` group
and builds the Rust binding (use `uv sync` for the minimal CLI-only engine without extras).
Each analysis saves to your user data folder (`--no-save` skips saving;
`VOCAL_ANALYZER_DATA_DIR` and `VOCAL_ANALYZER_CONFIG_DIR` override the folders).
`--format json` prints the full result, `uv run vocal-analyzer history` lists saved
analyses, and `uv run vocal-analyzer doctor` reports which optional capabilities are
installed.

Start the web UI at <http://localhost:8642>:

```bash
make web-install   # front-end build tools
make dev-serve     # builds the UI and starts the server
```

Synthetic-anchor (`anchors`) and other benchmark extras are installed separately when
needed. With Docker and Compose, `make up` builds and starts the app at
<http://localhost:8642>, `make logs` follows its output, and `make down` stops it.
[The install guide](docs/user/en/install.md) covers both paths, and
[the remote-access guide](docs/user/en/remote-access.md) covers running it as a service
and opening it from a phone.

## User guide

Both versions serve the user guide at `/docs/`, and the Help button in the app opens it.
It covers recording, reading a result, practice, each metric and its limits, and
troubleshooting. Its source is Markdown in [`docs/user/en/`](docs/user/en/).

## Contributing

Setup, the checks to run before a pull request and the repository conventions are in
[CONTRIBUTING.md](CONTRIBUTING.md). Report security problems as described in
[SECURITY.md](SECURITY.md). Participation follows the
[code of conduct](CODE_OF_CONDUCT.md).

## License

MIT; see [LICENSE](LICENSE). The browser version's analyzer bundles Parselmouth
(GPL-3.0-or-later) and the Praat code it includes (GPL-2.0-or-later). The combined analyzer
is distributed under GPL-3.0-or-later; see
[`web/browser-runtime/NOTICES.md`](web/browser-runtime/NOTICES.md). Files derived from
third-party speech datasets, and the attribution their licenses require, are listed in
[DATA-NOTICES.md](DATA-NOTICES.md).
