# vocal-analyzer

[![CI](https://github.com/sophieships/vocal-analyzer/actions/workflows/ci.yml/badge.svg)](https://github.com/sophieships/vocal-analyzer/actions/workflows/ci.yml)
[![codecov](https://codecov.io/gh/sophieships/vocal-analyzer/graph/badge.svg)](https://codecov.io/gh/sophieships/vocal-analyzer)

A command-line voice analysis tool for tracking pitch, resonance, and voice-quality changes over time.

Analyzes voice recordings and reports core acoustic cues (pitch, resonance proxy, voice quality) against configurable reference bands, with descriptive context for supporting metrics. Acoustic measures are correlates of perception, not determinants of it.

> **Status:** v0.2 closes the validation-story follow-up from the v0.1
> audit response: the PVQD natural-speech pilot is now a registry-pinned
> baseline, local jitter/shimmer have a reproducible openSMILE eGeMAPSv02
> offline comparator anchor, and the core models/engine surface is
> type-checked in CI. "Externally anchored" currently means selected
> acoustic pitch checks against PTDB-TUG REF F0 tracks, selected formant
> reproducibility checks on licensed SpAA-LAB sustained vowels,
> project-generated synthetic acoustic formant checks, and openSMILE
> jitter/shimmer agreement on synthetic voice-quality rows. PVQD is
> natural-speech acoustic continuity coverage for voice-quality/timbre
> behavior, not a perceptual anchor. Deterministic recording-stressor
> controls report warning behavior, missing rates, confidence downgrades,
> and drift versus clean source rows for constructed transforms; they do not
> prove universal device, microphone, room, codec, accent, or population
> robustness. It does **not** mean perceptual, listener,
> gender-classification, clinical, speaker-identity, or outcome validation.
> The current boundary is in
> [docs/release/v0.2-checklist.md](docs/release/v0.2-checklist.md);
> evidence tiers are in [docs/validation.md](docs/validation.md) and known
> limits are in [docs/known-limits.md](docs/known-limits.md). More
> confirmatory work (expanded natural-speech voice-quality anchors,
> perceptual correlation, diversity sweeps, and broader device/microphone
> robustness) is
> needed before v1.0.
> A reviewer-oriented packet is prepared in
> [docs/review/acoustic-validation-packet.md](docs/review/acoustic-validation-packet.md);
> it is a review aid, not evidence of external approval.

## Features

- **Fundamental frequency (F0) analysis** - pitch mean, median, range, and semitone variability
- **Resonance proxy** - whole-recording formants plus formant dispersion and estimated VTL, shown as a size/resonance cue rather than a direct anatomical measurement
- **Voice quality analysis** - structured descriptive voice-quality metrics with HNR retained as clarity context
- **Voice-quality perception (optional)** - PVQD-trained ridge model that predicts CAPE-V severity, roughness, breathiness, and strain ratings (0–100) with an uncertainty estimate. This is a CAPE-V voice-quality cue only — not perceived gender, clinical, or speaker-identity validation — and degrades to unavailable if the optional model cannot run.
- **F0 / spectral-tilt coherence** - descriptive cue (Buckley, Abur & Stepp 2023) indicating whether your pitch and spectral-tilt values sit at similar percentile positions within the active reference bands
- **Sibilant-like fricative analysis** - optional energy-heuristic /s/-like center-of-gravity and spectral moments for descriptive articulation tracking
- **Speaker similarity (optional, user-enrolled)** - cosine similarity between today's recording and a reference you recorded yourself, using a WeSpeaker ResNet34 embedding. A descriptive tracking cue only, against your own enrollment — not speaker verification, not a judgement of the voice, and not a substitute for the acoustic measures. No default references ship. See [docs/neural/wespeaker.md](docs/neural/wespeaker.md).
- **Reference-band overlays** - visual bars showing where your acoustic cues fall relative to configurable reference bands
- **Plain-English summaries** - actionable feedback without requiring an acoustics background
- **Progress tracking** - save sessions and view trends over time
- **Session comparison** - compare recordings side by side
- **Live microphone preview** - local browser microphone streaming for
  level, pitch, rolling F0, backpressure, clipping, and experimental
  resonance preview before a stopped take is finalized through the
  normal batch report pipeline. See
  [Live microphone preview](docs/user/en/realtime.md).
- **Local-first storage** - recordings, result JSON, and speaker enrollments stay on the machine or Docker volume you run; there is no built-in account, authentication, or encryption-at-rest layer. See [Storage and privacy](docs/user/en/storage-privacy.md).

## Requirements

- Python >= 3.11
- [uv](https://docs.astral.sh/uv/) for project management
- Node.js 24+ and npm for frontend development and building Python distributions from source

## Installation

```bash
git clone https://github.com/sophieships/vocal-analyzer.git
cd vocal-analyzer
make sync
```

`make sync` pulls the `web`, `transcribe`, and `neural` extras so the
full web UI (including Whisper transcription and WeSpeaker similarity)
works out of the box — equivalent to `uv sync --extra web --extra transcribe --extra neural`.

The `transcribe` extra installs two Whisper backends: `faster-whisper`
(CTranslate2), the cross-platform default, and `mlx-whisper`, which is installed
and auto-selected on Apple Silicon (macOS arm64). The backend is chosen by the
`--backend auto|faster-whisper|mlx` option (default `auto`, which prefers MLX on
Apple Silicon and otherwise falls back to faster-whisper) and can be persisted
with `config set whisper-backend`. On the faster-whisper path, repeated calls
within one running process with the same `(model, device, compute_type)` reuse a
warm model instead of constructing it for every transcription. That in-process
cache keeps only the most recently used model, so switching model sizes may
trigger one fresh load but does not retain every selected model for the lifetime
of the web server.

## Running the web UI

### Docker (recommended)

```bash
make up
```

Then open http://localhost:8642. `make up` builds the image with all
three extras and starts it in the background. `make logs` tails
output, `make down` stops it. See
[docs/deploy/docker.md](docs/deploy/docker.md) for the security posture,
volume layout, local-storage lifecycle, Whisper model warmup, and how
to trim the extras baked into the image.

### Local (without Docker)

After `make sync`:

```bash
make web-install
make dev-serve
```

`make dev-serve` builds the frontend before starting FastAPI. For frontend
iteration, run `make web-dev` alongside FastAPI; Vite proxies `/api` and `/docs`
to port 8642 (`VOCAL_ANALYZER_API_URL` selects another backend). `make web-typecheck` checks TypeScript separately from bundling.
`make web-build` writes `src/vocal_analyzer/web/build/`; serve that directory
at the origin root for a static preview (`make web-preview`). The HTTP adapter
requires the existing backend for data operations.

The server checks the bundle at startup and exits with an error naming
`make web-build` when `src/vocal_analyzer/web/build/` is missing or, in a
source checkout, was built from different frontend sources (for example after
a `git pull`).

Python wheels include the production frontend; installed wheels need only
Python. Building a wheel runs Vite, and runs `npm ci` first unless
`node_modules` was installed from the current `package-lock.json`. Building or
installing from a source distribution therefore needs Node.js 24+, npm and
access to the npm registry. Docker builds the frontend in its Node stage.

### Personal server (run at login, use from your phone)

`make service-install` (needs Node.js 24+ and npm, like the rest of the
local setup) builds the frontend and keeps the server running natively as a
login service, and `make tailnet-on` exposes it to your private Tailscale
network over HTTPS — the web UI then installs on a phone straight from
Safari. See [docs/deploy/remote-access.md](docs/deploy/remote-access.md)
for setup, the security model, and privacy notes.

## User documentation

The web UI serves a full, offline-first docs site at `/docs/` — after
`make up` or `make dev-serve`, open
<http://127.0.0.1:8642/docs/> for the
tutorial, per-metric reference pages, and methodology / FAQ /
troubleshooting. The Markdown sources live under `docs/user/en/` and
are rendered to HTML at build time via `make docs` (pre-commit
validates freshness).

In the app, the Help button in the top rail opens the docs in a new
tab, and each metric's ⓘ explanation in Studio's **All metrics** ends
with a "Read more" link to the matching reference page.

The Live Mic panel is documented in
[Live microphone preview](docs/user/en/realtime.md), including
microphone permission requirements, local-only streaming behavior,
Discard versus Stop storage behavior, and why live preview values can
legitimately differ from the final report.

## Usage

### Analyze a recording

```bash
uv run vocal-analyzer analyze recording.wav
```

Options:
- `--label, -l` - Label this session (e.g. "week 3 practice")
- `--pitch-floor` - Pitch floor in Hz (default: the saved analysis default, 75.0 unless changed)
- `--pitch-ceiling` - Pitch ceiling in Hz (default: the saved analysis default, 600.0 unless changed)
- `--no-save` - Don't save to history
- `--no-save-audio` - Save results without copying the recording into managed history storage
- `--format, -f` - Output format: `rich` (default), `json`, `md`, or `html`
- `--output, -o` - Output file path for `md` or `html` format (defaults to a sibling of the input file)
- `--goal-profile` - Voice goal profile to overlay (see below)
- `--sibilant-method` - Sibilant analysis method: `energy`, `word_gated`, or `off` (default: the saved analysis default, `energy` unless changed)
- `--speaker-reference NAME` - Compare this recording against an enrolled reference (see [docs/neural/wespeaker.md](docs/neural/wespeaker.md))
- `--speaker-similarity-method` - `cosine` or `off`; defaults to `cosine` when `--speaker-reference` is supplied

### Goal profiles

Acoustic cues are interpreted against a chosen reference profile.
Four profiles ship today:

| key | overlay |
| --- | --- |
| `feminine_reference` | feminine band is the target (default) |
| `masculine_reference` | masculine band is the target |
| `androgynous_reference` | androgynous band is the target |
| `custom_tracking_only` | no target — render raw values without band labels |

Reference profiles share the same underlying band data; what differs
is which band is highlighted as your target. The tracking-only
profile suppresses classification labels entirely, so you can track
changes over time without committing to a goal.

```bash
# Per-analysis override
uv run vocal-analyzer analyze recording.wav --goal-profile masculine_reference

# Persist a default for every future run
uv run vocal-analyzer config set goal-profile masculine_reference
uv run vocal-analyzer config show
```

The web dashboard reads the same persisted default and exposes a
profile selector in the upload form.

### View session history

```bash
uv run vocal-analyzer history
uv run vocal-analyzer history --limit 5
```

Saved web sessions keep the uploaded audio sidecar and result JSON in
the local platform-data directory (or Docker `vocal-data` volume) until
you delete the session or remove that storage yourself. CLI exports
created with `--output` are separate files and are not managed by the
web history cleanup flow.

### Compare sessions

```bash
# Compare the two most recent sessions
uv run vocal-analyzer compare

# Compare specific sessions by ID prefix
uv run vocal-analyzer compare abc123 def456
```

## How it works

The tool uses [parselmouth](https://github.com/YannickJadoul/Parselmouth) (a Python wrapper for [Praat](https://www.fon.hum.uva.nl/praat/)) to extract acoustic features from voice recordings:

- **Pitch (F0)** - The fundamental frequency of your voice. It remains one of the strongest single acoustic cues, but it is not sufficient on its own; the current reference bands use `90-155 / 155-165 / 165-255 Hz`.
- **Resonance proxy** - Whole-recording formant dispersion and estimated vocal tract length are shown as a size/resonance proxy for trend tracking. Raw F1/F2/F3 remain descriptive context. Formant dispersion has less direct perceptual validation than speaking F0 — treat it as a tracking cue, not a clinical cutoff.
- **Voice quality** - Structured descriptive metrics (residual H1*, `H1*-A3*`, corrected H1*-H2*, or raw H1-H2 fallback) are shown as context only; HNR remains a descriptive measure of clarity/noise. CPPS adds a periodicity / clarity cue, and three LTAS-derived scalars — alpha ratio, Hammarberg index, spectral slope — describe overall spectral balance from one whole-recording long-term average spectrum.
- **Sibilant-like fricatives** - The default `energy` detector uses 25 ms / 10 ms-hop Hamming frames, high-band energy, zero-crossing rate, and unvoiced gating to find /s/-like frication, then reports center of gravity, spread, skewness, and kurtosis. Optional word/phone-gated paths can use transcript words or aligned `/s z/` phone intervals when available. These values are descriptive articulation cues only; alignment layers are timing aids and do not classify pronunciation.

Pitch and formant-dispersion cues are overlaid on reference bands derived from published acoustic phonetics research and displayed as visual spectrum bars in the terminal. The bands are reference overlays, not a judgement of the person. Descriptive metrics remain visible in summaries, history, comparisons, and reports without labels.

> **Note on formant analysis:** Raw whole-recording F1/F2/F3 medians are inherently vowel-dependent and are shown descriptively only. Whole-recording formant dispersion keeps continuity as the resonance-proxy baseline, and sustained vowels remain the best anchor when you want more controlled raw formant review.

> **Per-vowel grouping is an English-inspired heuristic.** The per-vowel classes (`close-front`, `mid-front`, `open`, `mid-back`, `close-back`, `mid-central`) are grouped using approximate American-English vowel-space centres. Speakers of other languages or dialects with different vowel inventories may be grouped imperfectly; the per-vowel aggregate is descriptive-only and is not a clinical assessment.

> **Alignment layers are optional and narrow.** Transcript word timing is the default alignment source. Experimental phone/vowel layers require an external aligner such as Montreal Forced Aligner and are currently scoped to English (`en`). They can localize sibilant and per-vowel analysis, but they are not pronunciation scoring, accent assessment, speaker verification, or listener-outcome validation.

Internally, the analyzer prepares one reusable acoustic workspace per recording:
the validated/preprocessed sound, pitch track, voiced-frame data, and selected
Praat Burg formant object stay together for downstream web timeline and
transcript-formant work. Praat/Parselmouth remains the acoustic source of truth;
the workspace avoids recomputing the same Praat analyses inside one local run.

### Methodology and framing

- Pitch has stronger perceptual validation than whole-recording formant-dispersion categories.
- The resonance output is a proxy, not a direct anatomical measurement.
- Acoustic measures are correlates of gender perception, not determinants; self-perception and listener perception are separate dimensions (Dacakis et al. 2017).
- Goal profiles are configurable: today's bands ship as the `feminine_reference` overlay, with `masculine_reference`, `androgynous_reference`, and `custom_tracking_only` as peer profiles. Acoustic extraction is unaffected by the profile choice — only how the resulting numbers are interpreted and labelled.

### Limitations & methodology notes

- **Source-filter coupling at high F0.** When F0 exceeds ~200 Hz, Burg LPC formant estimation becomes less reliable because harmonics are too widely spaced to define formant peaks accurately (Titze 2008). This is the pitch range most relevant to the tool's users, so formant/dispersion/VTL estimates should be interpreted with wider confidence margins at higher pitches.
- **Voice quality above 175 Hz needs extra caution.** When median F0 rises above ~175 Hz, raw H1-H2 becomes a weaker proxy for the breathiness-style contrasts people often care about. The tool keeps raw values for compatibility, but it no longer promotes raw-only H1-H2 as the preferred human-facing voice-quality metric in that range.
- **Recording conditions affect measurements.** Background noise and telephone-quality sample rates can bias resonance and voice-quality measures. For the most reliable results, record in a quiet environment with minimal reverb and a sample rate of at least 16 kHz.
- **Sibilant analysis is heuristic.** It is most useful on clean recordings with audible /s/-like frication and at least 16 kHz sample rate. Microphone frequency response, compression, background hiss, and off-axis speech can move high-frequency spectral moments; use the values for within-user trend tracking rather than as a perceptual verdict.
- **Formant ceiling uses corridor optimization when voiced frames are available.** Whole-recording analysis evaluates a fixed corridor of candidate ceilings and picks the ceiling whose combined F1/F2/F3 tracks have the lowest roughness cost. Helper flows that do not have voiced-frame context still fall back to the legacy 5000 / 5250 / 5500 Hz pitch-guided heuristic.
- **No single metric guarantees perception.** WPATH Standards of Care (Version 8) recommend individualized voice goals. Acoustic metrics are useful tracking tools but do not fully determine how a voice is perceived.

## Development

For a **system architecture** overview, see:

- [docs/ARCHITECTURE_QUICKSTART.md](docs/ARCHITECTURE_QUICKSTART.md) for the fast onboarding view
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the full diagram-rich reference
- [docs/architecture-map.html](docs/architecture-map.html) for an interactive visual map
- [docs/api/README.md](docs/api/README.md) for the committed `/api/v1` contract

For contributor and agent workflows, see [CONTRIBUTING.md](CONTRIBUTING.md).

```bash
# Run tests
uv run pytest -q

# Run linter
uv run ruff check src tests benchmarks

# Run the CLI
uv run vocal-analyzer --help
```

Agent guidance lives in `AGENTS.md`; `CLAUDE.md` is a one-line `@AGENTS.md`
import, so edit only `AGENTS.md`. Enable the repo hooks once per clone with
`make hooks` — the hook rebuilds changed user docs, checks the OpenAPI
artifact, and runs Ruff.

## Benchmarks

The repository includes a local-first regression harness under `benchmarks/`.
It is designed for reproducible benchmark runs on a developer machine before we
spend CI minutes on a hosted smoke suite.

See [BENCHMARKS.md](BENCHMARKS.md) for:

- public-seed, sustained-vowel, and private-local suite workflows
- corpus download and normalization
- derived edge-control generation
- run artifact layout and local history logging
- baseline blessing, clean-provenance policy, and comparison workflow
- hosted CI smoke wiring
- opt-in pytest regression commands
- local performance commands for acoustic analysis, web-equivalent phases, and
  CLI subprocess timings

## License

MIT. See [LICENSE](LICENSE). The browser version's acoustic runtime bundles
GPL-3.0-or-later components (Parselmouth and Praat) and is distributed as a whole
under that license; see `web/browser-runtime/NOTICES.md`.

Installed wheels store writable benchmark output under the platform user data
directory instead of site-packages. Override the output root with
`VOCAL_ANALYZER_ARTIFACTS_DIR`, or individual directories with
`VOCAL_ANALYZER_RUNS_DIR` and `VOCAL_ANALYZER_HISTORY_DIR`. Checkout defaults
remain `benchmarks/.artifacts`. Realtime performance cases use 48 kHz and the
browser’s six enabled metrics, including resonance.
