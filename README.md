# vocal-analyzer

[![CI](https://github.com/sophieships/vocal-analyzer/actions/workflows/ci.yml/badge.svg)](https://github.com/sophieships/vocal-analyzer/actions/workflows/ci.yml)

Vocal Analyzer is a web app for people training their voice toward a feminine,
masculine or androgynous goal. It measures pitch, resonance and voice quality in a
recording, compares them with reference ranges and the user's own targets, and tracks
them over time and during live practice.

## Try it

Open <https://app.vocal-analyzer.com>. The browser version needs no account and no
installation, and it analyzes recordings on your device: recordings, results and settings
stay in the browser's storage and are not uploaded. Before the first analysis it asks to
download the analyzer; while the analyzer stays installed, analysis also works offline. A
new release downloads its update, and removing the analyzer or the browser clearing its
storage means downloading it again.

To see a result without recording anything, open the sample recording at
<https://app.vocal-analyzer.com/#recordings/sample>.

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
  ([ADR 0012](docs/adr/0012-rust-estimator-core.md)).

[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) describes the packages, the data flow and the
invariants that changes must keep.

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

[docs/validation.md](docs/validation.md) lists each metric's evidence tier and what each
check does and does not show; [docs/validation-method-changes.md](docs/validation-method-changes.md)
records method changes that moved stored numbers.

The measurements are acoustic correlates of how a voice is perceived. They do not
predict how listeners will hear the speaker's gender, and they are not a clinical
assessment.

## Run it from source

The supported Python versions are 3.11, 3.12, 3.13, and 3.14. You also need
[uv](https://docs.astral.sh/uv/), a C compiler, and [rustup](https://rustup.rs/).
The Rust toolchain version is pinned in `rust/rust-toolchain.toml`. The web UI
also needs Node.js 24 and npm.

Install the engine and analyze the committed sample clip (a CMU ARCTIC utterance,
described in [spikes/fixtures/README.md](spikes/fixtures/README.md)):

```bash
git clone https://github.com/sophieships/vocal-analyzer.git
cd vocal-analyzer
(cd rust && ~/.cargo/bin/rustup toolchain install)
uv sync
uv run vocal-analyzer analyze spikes/fixtures/cmu-slt-a0001.wav
```

`uv sync` builds the Rust binding. Each analysis is saved to the history in your user
data folder; `--no-save` skips that, and `VOCAL_ANALYZER_DATA_DIR` and
`VOCAL_ANALYZER_CONFIG_DIR` point the app at other folders. `--format json` prints the
full result, `uv run vocal-analyzer history` lists saved analyses, and
`uv run vocal-analyzer doctor` reports which optional parts (transcription, speaker
similarity) are installed.

Start the web UI at <http://localhost:8642>:

```bash
make web-install   # front-end build tools
make dev-serve     # builds the UI and starts the server
```

`make sync` installs the web, transcription and speaker-similarity extras and the docs
build in place of `uv sync`; the synthetic-anchor group and the other benchmark extras are
installed separately when needed. With Docker and Compose,
`make up` builds and starts the app at <http://localhost:8642>, `make logs` follows its
output and `make down` stops it. [The install guide](docs/user/en/install.md) covers both
paths, and [the remote-access guide](docs/user/en/remote-access.md) covers running it as
a service and opening it from a phone.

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
