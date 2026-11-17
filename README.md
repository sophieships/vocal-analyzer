# vocal-analyzer

[![CI](https://github.com/sophieships/vocal-analyzer/actions/workflows/ci.yml/badge.svg)](https://github.com/sophieships/vocal-analyzer/actions/workflows/ci.yml)
[![codecov](https://codecov.io/gh/sophieships/vocal-analyzer/graph/badge.svg)](https://codecov.io/gh/sophieships/vocal-analyzer)

Vocal Analyzer is a web app for people training their voice toward a feminine,
masculine or androgynous goal: it measures pitch, resonance and voice quality in your
recordings, compares them with reference ranges and your own targets, and tracks them
over time and during live practice. It runs as a browser version that analyzes everything
on your device, or as an app you install and run yourself, which also has a command-line
interface.

## Try it

The browser version needs no account and no installation. Recordings, results and
settings stay in your browser's storage on your device; nothing is uploaded. Before the
first analysis it asks to download the analyzer, once; after that it also works
offline.

## Install it yourself

The installed app adds transcription, word-level sibilant analysis and a command line,
and keeps your data in a folder you control.

**Docker** (needs Docker with Compose):

```bash
git clone https://github.com/sophieships/vocal-analyzer.git
cd vocal-analyzer
make up        # then open http://localhost:8642
```

`make logs` follows the output and `make down` stops it. The speaker model download
and the Docker options are in [the install guide](docs/user/en/install.md).

**Native** (needs Python 3.11+, [uv](https://docs.astral.sh/uv/), Node.js 24, npm and the Rust
toolchain that `rust/rust-toolchain.toml` pins; [the install guide](docs/user/en/install.md)
sets it up with rustup):

```bash
make sync          # Python dependencies with every extra
make web-install   # front-end build tools
make dev-serve     # builds the UI and serves it at http://localhost:8642
```

`make service-install` keeps it running at login, and `make tailnet-on` makes it reachable
from your phone over Tailscale; see [the remote-access guide](docs/user/en/remote-access.md).
The command line is `uv run vocal-analyzer --help`.

To work on the code, follow [CONTRIBUTING.md](CONTRIBUTING.md) instead.

## User guide

Both versions serve the user guide at `/docs/` (for the installed app,
<http://localhost:8642/docs/>), and the Help button in the app's top rail opens
it. It covers recording, reading a result, practice, each metric and its
limits, and troubleshooting. Its source is Markdown in
[`docs/user/en/`](docs/user/en/).

## What it does not claim

The measurements are acoustic correlates of how a voice is perceived; they do not predict
how listeners will hear your gender, and nothing here is clinical assessment or speaker
verification. [docs/validation.md](docs/validation.md) states which measurements are checked
against external references and what each check does and does not show.

## Contributing

Setup, the verification gate and repository conventions are in
[CONTRIBUTING.md](CONTRIBUTING.md). The system design is in
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and the benchmark harness in
[BENCHMARKS.md](BENCHMARKS.md).

## License

MIT; see [LICENSE](LICENSE). The browser version's analyzer bundles GPL-3.0-or-later
components (Parselmouth and Praat) and is distributed as a whole under that license; see
[`web/browser-runtime/NOTICES.md`](web/browser-runtime/NOTICES.md). Files derived from
third-party speech datasets, and the attribution their licenses require, are listed in
[DATA-NOTICES.md](DATA-NOTICES.md).
