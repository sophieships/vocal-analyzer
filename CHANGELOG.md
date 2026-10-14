# Changelog

## Unreleased

Everything since the `v0.2.0` release (PRs ~#257–#427). The headline is a
full front-end redesign into four hash-routed surfaces, a coached practice
loop, live microphone feedback, and an installable PWA, on top of a steady
stream of realtime-performance, correctness, and CI hardening work. The
front-end was then converted to Vite and strict TypeScript, and the same UI
now also builds as a static browser product that analyzes on the user's
device. Grouped by theme rather than one line per PR.

### Vite/TypeScript front-end and browser product

- Convert the front-end to strict TypeScript ES modules under `web/app/`,
  built by Vite into `src/vocal_analyzer/web/build/` (`make web-build`),
  which FastAPI, the wheel and Docker serve. This replaces the
  window-global script modules.
- Route every surface through one typed `ApplicationOperations` interface
  with contracts generated from the Python models; the build mode selects the
  HTTP adapter (local server) or the browser adapter.
- Add the browser product: the shared Python analysis pipeline runs in a Web
  Worker on Pyodide with a pinned, source-built WASM Parselmouth/Praat
  runtime; sessions, recordings and preferences persist in IndexedDB and OPFS;
  Practice runs the streaming analysis in the same worker.
- In the browser product, Settings exports a full `.vab` backup and imports
  one, reporting how many recordings were imported and skipped; an import
  never replaces data saved on the device. Settings also shows storage use,
  requests persistent storage (also requested when a recording is saved),
  lists downloaded packages with their size, removal and source links, and
  offers files left without a database entry for download or deletion. The
  header shows the analysis runtime download with its size (#591). The
  runtime downloads when something needs it: an analysis, live capture,
  Practice, opening a saved report, or Install in Settings. Loading a page,
  Home and the Studio library do not download it, so after Remove package it
  stays removed until then (#643).
- Replace the classic app-shell service worker with a package service worker
  that installs hash-verified runtime packages and the app shell for offline
  use, and assemble immutable Cloudflare Pages releases with source and
  license delivery (`docs/deploy/browser-pages-release.md`).
- Browser/native parity is not yet a passing gate: native arm64 macOS differs
  from x86_64 and the WASM build on a voicing boundary (#595, #596).
- The first browser release does not include speaker similarity: no speaker
  model ships with it, and a take analyzed with a speaker reference says so
  in Studio under "Not measured" (#630). Shipping the speaker model is
  tracked in #633.

### Four-surface UI redesign (#302–#325, #340, #344, #349–#357, #405)

- Replace the single Analyzer/Benchmarks dashboard with a single-page app
  across four hash-routed surfaces — **Home**
  (`#home`), **Studio / Analyze** (`#analyze`), **Practice** (`#practice`),
  and **Settings** (`#settings`) — with SPA routing, a shared top rail, and
  a redesigned gender-spectrum app icon.
- Build the front-end on a Tailwind v4 design system compiled to a committed
  CSS bundle: tokens, light/dark theming, component styles, and web fonts
  (documented in `docs/design/design-system.md`).
- Drive Home from a block registry (`descriptors.ts`): hero verdict, progress
  trend chart, standing strip, recordings/sessions list, and a monthly
  consistency read, with a **Customize** layout mode to reorder, hide, add,
  or swap blocks per surface.
- Rebuild Studio as a master-detail recording **library** with an anchored
  gender-perception spectrum, family "patch-bay" metric tiles, and a
  pitch + formant-dispersion timeline (Phrase / Full zoom).
- Add preference and UI-catalog infrastructure (`preferences.json`,
  `ui_catalog.py`) so per-surface layout and display choices are validated
  against a served catalog. Several rounds of visual-parity and load-flash
  polish followed the initial port.

### Guided practice loop (#316, #326, #357, #393, #394)

- Turn Practice from a live-measurement panel into a **coached session
  loop**: a warmup → drill → phrase → carryover session ladder with a
  per-visit stage machine and a "switch to free practice" escape hatch.
- Add self-controlled feedback fading — **Guide / Glance / Blind** modes
  (persisted per surface) — with carryover stages forced to Blind so the
  ear leads.
- Score a live exercise contour from realtime packets, show a stabilized
  resonance gauge and a pitch centre marker with per-metric dwell, and add
  an external-focus cue card.
- Add an **ear-first take recap**: listen-back player, a 1–5 self-rating
  blurred until you rate or reveal it, and a delta versus your recent
  average. Resonance stays reported as formant dispersion in Hz — never a
  0–100 score.
- Cluster practice takes into per-day, per-exercise **sessions** on Home
  with deltas and honest trend copy, plus a practiced-days consistency row.

### Live microphone preview (#257–#277)

- Stream microphone audio over a same-origin WebSocket to a local streaming
  analyzer and show low-latency pitch, level, and experimental resonance
  previews while you speak; **Stop** finalizes the take through the normal
  batch pipeline and **Discard** drops it.
- Add the realtime contract, engine primitives, streaming sibilant
  accumulation, browser transport, and cap-triggered finalization, with
  review-driven hardening passes.
- Remove Studio's live microphone panel, which no control could open;
  Practice is the live-recording surface (#651, #755).

### A/B compare & phrase consistency (#404)

- Add A/B comparison in Studio (deep-linked via `#analyze/<a>/vs/<b>`) and a
  phrase-consistency read across takes.

### Realtime & render performance (#388, #389, #425, #427)

- Coarse-to-fine Burg corridor ceiling search in the offline formant engine.
- Batch realtime packets per drain and denormalize session headlines.
- Coalesce render-hot paths (#425, M8/M9/M10): patch just the in-flight Home
  row on progress frames instead of rebuilding the surface, rAF-coalesce
  batched practice packets, and throttle timeline resize rebuilds.
- Realtime correctness/perf wave (#427): fix a disconnect-ack session-slot /
  worker / tempfile leak, move recorder disk writes off the live-feedback
  path via an ordered background writer, and decimate the live-resonance
  stream to 16 kHz once at ingest (correct formant physics; ~26x throughput).

### Installable PWA & personal server (#380, #381, #382, #425)

- Vendor Chart.js to drop the CDN dependency; add a PWA manifest and install
  icons.
- Add a personal-server story: a launchd service and tailnet HTTPS exposure
  (`docs/deploy/remote-access.md`).
- Ship a minimal, robust app-shell **service worker** (#425): navigations and
  static assets are network-first with a versioned offline cache; `/api/*`,
  the WS upgrade, and cross-origin requests always bypass; an offline cold
  launch renders an app card instead of a browser error page. (Replaced by
  the package service worker; see the browser product section.)

### Gender-coding display model & preferences (#383, #321, #419)

- Make gender coding a **display-only** choice resolved client-side
  (`gender-prefs.ts`): a per-surface `surface_display` override falls back to
  the global `show_classification` default, and the Settings global switch
  resets per-page overrides. Web session reads always carry classification;
  the CLI still honors its own config flag.
- Add the Settings surface: editable targets, the gender-coding toggle, and
  display preferences; make preference updates resilient to partial failures.

### Correctness & robustness fixes (#367, #369, #370, #373, #374, #378, #408, #416, #420, #422, #423, #424)

- Fix the #421 Class-A out-of-band formant bug: discard formant readings
  above the Burg ceiling.
- Crash-safe atomic writes for `config.toml` and `preferences.json`; local
  JSON persistence hardened against partial writes and corrupt blobs; a
  watchdog blob-scan, lost-update guard, result double-send fix, fsync, and
  event-loop offload in the web/storage layer.
- Keep saved-analysis statuses honest and harden the practice
  saved-analysis watcher lifecycle; surface engine failures instead of
  swallowing them; CLI compare and migrate paths report clean errors and
  recover backups on failure.

### CI, benchmarks & engine hygiene (#386, #387, #395, #406, #407, #409–#414, #418, #426, #376, #379)

- Cut test + CI wall time ~4–6x and CLI cold start ~2x; gate the whisper
  backend selector on server capabilities.
- Enforce a coverage floor, test on Python 3.11–3.13, make generated assets and
  the committed CSS bundle deterministic, and add a benchmark baseline gate
  with a recoverable scheduled PVQD run.
- Refactor the web layer (raise-style structured errors, split `api.py` into
  cohesive modules, typed response models) and decompose the
  `voice_quality.py` / metric-evidence monolith.
- Retrain the PVQD perception model on the current voice-quality and formant
  methods with the formant ceiling search on (`pvqd-perception-v2`, #560):
  held-out macro MAE 11.181 against v1's 11.515 on the same split. The
  artifact declares the method versions it was trained on, and analyses
  measured with other versions are refused.

### Scope

- Remove the exploratory listening-test, PROM, and perceived-gender modeling
  work (#278–#300, reverted by #303): those research instruments belong in a
  separate app so the core stays focused on understanding your own voice.

## v0.2.0

### Validation roadmap — Tier A closure

- Bless `pvqd-pilot-v0.1` as a registry-pinned PVQD v4 natural-speech
  voice-quality/timbre baseline with clean git provenance, full review
  artifacts, baseline audit coverage, and a passing fresh compare.
- Keep `pvqd-pilot` on the global metric tolerances after repeated clean
  same-machine runs showed no connected-speech drift beyond those limits.
- Add a nightly/manual PVQD fresh-run baseline workflow with corpus caching
  and an injected-drift guard; PRs keep the lighter hosted smoke gate.
- Document the v0.2 validation boundary and version naming: product releases
  such as `v0.2.0` are distinct from benchmark bundle names such as
  `gold-standard-v0.5-clean-provenance` and `pvqd-pilot-v0.1`.

## v0.1.0

### Validation roadmap — audit response

- Register a `gold-standard` benchmark suite skeleton so the harness CLI,
  lane classifier, and baseline registry can route the lane before any
  corpus clears primary-source verification.
- Add the `validation-comparators` optional extra backed by `librosa`, plus
  a `pyin_pitch` adapter that returns a structured `ComparatorResult` with
  a skip path when the extra is absent. Comparator outputs feed a new
  `comparator_delta` warning finding in `compare_to_baseline`.
- Add a reproducible openSMILE eGeMAPSv02 offline export for the
  gold-standard synthetic voice-quality rows. Local jitter/shimmer now have
  real analyzer-vs-openSMILE acoustic agreement deltas; CPPS remains a
  documented VoiceSauce/COVAREP follow-up.
- Add `expected_warnings` on `CorpusEntry` plus `expected_warning_missing` /
  `unexpected_warning_fired` failure findings so sweep and gold-standard
  rows can gate the warning-ladder invariant end-to-end. Machinery only;
  no baseline rows wire it yet.
- Generate Markdown baseline-delta changelogs via
  `python -m benchmarks.baseline_delta`; retro-generate deltas for
  `public-seed-v14→v15`, `v15→v16`, and `sustained-vowel-v13→v14`.
- Document a regression guard for the CI smoke-compare chain: a dedicated
  injected-drift test proves a mutated metric surfaces as a failure.
- Resolve primary-source terms for PTDB-TUG (ODbL-1.0), PVQD (CC-BY-4.0),
  and Saarbrücken Voice Database (CC-BY-4.0) in
  `benchmarks/validation/CORPUS_SOURCING.md`. Hillenbrand stays blocked;
  two v0.2 unblock paths documented.
- Narrow comparator exception handling to concrete librosa failure modes,
  stamp the exception class into the `reason` string, and `logger.exception`
  before returning so the `ComparatorResult` stays actionable rather than
  opaque.
- Ship the v0.1 release checklist at `docs/release/v0.1-checklist.md` and
  update the README status block to point at it. The checklist spells out
  what is externally anchored (nothing, yet), what is continuity-tested,
  and what remains descriptive-only.

### Validation governance (from earlier v0.1 batches)
- Reframe package metadata around descriptive acoustic analysis and add
  validation-boundary docs for release claims.

### User-facing documentation site
- New `/docs/*` surface served inline by the FastAPI web app:
  offline-first, renders pre-built HTML from `docs/user/en/*.md`
  via `scripts/build_docs.py` (wired to `make docs`). Content covers
  getting started, a narrative first-analysis walkthrough, a per-
  metric reference for every tile on the dashboard, methodology /
  confidence / warning-code enumeration, goal profiles, glossary,
  FAQ, and troubleshooting.
- Metric tiles gain a "Learn more →" link to the matching reference
  page, wired through a new `/api/docs-links` endpoint backed by
  `src/vocal_analyzer/web/docs_registry.py`. A drift test fails CI
  if a new metric ships without a docs pointer.
- App header gains a **Docs** link; the docs layout has a matching
  "← Back to app" link so moving between surfaces is one click.

### Transcription backend
- **Breaking**: `faster-whisper` (CTranslate2) is now the only
  transcription backend. `openai-whisper`, the `transcribe-openai`
  extra, the `VOCAL_WHISPER_BACKEND` env var, the `backend` kwarg on
  `transcribe_audio`, and the backend dispatcher are all removed.
  `torch` is no longer a dependency and the `pytorch-cpu` uv source/
  index blocks in `pyproject.toml` are gone with it. The default
  Docker image is ~1.02 GB on macOS arm64 (down from ~1.62 GB under
  the old backend) with equivalent transcript quality and ~1.4x-2.7x
  faster runtime (see #127, #128).
- **Breaking**: The `transcribe` extra now installs faster-whisper. The
  prior `transcribe-faster` / `transcribe-openai` extra pair is
  collapsed into this single extra.

### Developer tooling
- Add top-level `Makefile` wrapping docker compose and uv dev commands;
  `make up` builds and runs the web UI with all three extras
  (`web,transcribe,neural`) by default.

### WeSpeaker speaker-similarity integration
- New optional speaker-similarity metric (#104) compares the current
  recording against a user-enrolled reference using cosine similarity
  over L2-normalised WeSpeaker VoxCeleb ResNet34 LM speaker embeddings.
- Descriptive tracking cue only: not speaker verification, not a
  judgement of the voice, not a substitute for the acoustic measures.
  Confidence caps at `moderate` with a single `descriptive_cue` reason
  so no renderer can mis-frame the value.
- No default references ship. Enrollment is deliberate and available
  from the CLI, dashboard, or local API. The CLI command
  `vocal-analyzer enroll-reference AUDIO --name SLUG` saves a
  sanitised-name JSON file under
  `platformdirs.user_data_dir("vocal-analyzer") / "enrollments"`;
  `vocal-analyzer list-references` prints the set.
- `vocal-analyzer analyze --speaker-reference NAME` (plus optional
  `--speaker-similarity-method {off,cosine}`) threads through the
  new `AnalysisConfig.speaker_similarity_method` and
  `AnalysisConfig.speaker_reference_name` fields. Default is `off` so
  fresh installs stay silent until the user opts in.
- New `AnalysisResult.speaker_similarity: SpeakerSimilarityResult | None`
  carries the cosine, reference name, and both (embedding / reference)
  model identifiers; legacy payloads without the field deserialize to
  `None` and malformed payloads degrade with a warning.
- `engine/neural/features.py` adds a pure-numpy Kaldi-style log-mel
  fbank extractor (80 bins, 25 ms / 10 ms Hamming, pre-emphasis 0.97,
  CMVN) matching the WeSpeaker training configuration.
  `engine/neural/speaker_embedding.py` wraps the full pipeline
  (preprocess → fbank → ONNX session → L2-normalise) and pins the
  `WESPEAKER_VOXCELEB_RESNET34_MANIFEST` constant.
  `engine/neural/speaker_similarity.py` provides a guarded
  `cosine_similarity` helper with bounded, deterministic output.
- `_build_metric_evidence` gains a `speaker_similarity` key with eight
  reason codes covering every gate failure. Rich CLI, Markdown, HTML,
  and web surfaces all render the tile with the non-judgemental
  framing inline. `/api/v1/speaker-references` exposes enrolled names
  to the web form, and reference enrollment is available through the
  CLI, dashboard, and local API.
- Benchmark baselines remain valid: the feature is off by default so
  no existing baseline contains the field, and the normalization
  helper preserves it when a new run does.
- See `docs/neural/wespeaker.md` for the model download URL, expected
  sha256, and enrollment workflow.

### Optional ONNX Runtime inference tier
- New `vocal_analyzer.engine.neural` package provides the tier-3
  infrastructure for optional neural models (#103): a runtime
  availability guard (`is_available`, `OnnxRuntimeNotAvailableError`),
  platformdirs-backed cache path helpers (`default_model_cache_dir`,
  `resolve_model_path`), an immutable `NeuralModelManifest` with
  sha256 integrity verification, and a minimal `load_inference_session`
  wrapper returning a standard `onnxruntime.InferenceSession`.
- `[neural]` is a new `pyproject.toml` optional extra. Default
  installs are unaffected; consumers opt in via
  `uv sync --extra neural` when they need an ONNX-backed path.
- No models ship with the repo. Callers supply their own artifact
  (manifest + file) so tier-3 stays opt-in and storage-neutral.
- `VOCAL_ANALYZER_MODEL_CACHE` environment variable overrides the
  default cache root for CI, testing, or shared deployments.
- Regression tests lock the rule that importing `vocal_analyzer`,
  `engine.analyzer`, and all `engine.neural` submodules succeeds
  without `onnxruntime` installed. `load_inference_session` surfaces
  `OnnxRuntimeNotAvailableError` with the `uv sync --extra neural`
  hint when the extra is missing.

### Heuristic sibilant analysis
- New `vocal_analyzer.engine.sibilants.extract_sibilant_moments`
  computes dependency-free, energy-heuristic /s/-like fricative
  measures (#102): center of gravity, spread, skewness, kurtosis,
  segment count, total duration, and method.
- `AnalysisConfig.sibilant_method` defaults to `energy`; `off`
  disables extraction. The CLI exposes `--sibilant-method energy|off`,
  and the web advanced settings form sends the same option for uploads
  and reruns.
- `AnalysisResult.sibilants` serializes only aggregate fields when
  present. Legacy payloads without `sibilants` still load as `None`,
  and malformed sibilant payloads are ignored with a warning.
- New `MetricEvidence` key `"sibilants"` reports unavailable, low, or
  moderate confidence with reasons including
  `sample_rate_below_16khz`, `no_sibilant_detected`,
  `sibilant_low_coverage`, `low_snr`, and `heuristic_detector`.
  Confidence is intentionally capped below high because v1 is a
  descriptive heuristic, not phone-level forced alignment.
- Metric displays add a SECONDARY "Sibilant-Like Fricative CoG" tile
  plus DETAIL rows for spread, skewness, and kurtosis. CLI rich output,
  Markdown, HTML reports, and web JSON include the same values without
  classification or coaching language.
- Benchmark comparisons register aggregate sibilant tolerances while
  old baselines without sibilants remain compatible. Raw frames and
  segments are not serialized.

### LTAS-derived voice-quality measures
- New `extract_ltas_measures` helper in `vocal_analyzer.engine.voice_quality`
  computes one Praat LTAS (100 Hz bandwidth) per recording and derives
  three descriptive scalars (#106):
  - `alpha_ratio_db`: mean energy 1-5 kHz minus mean energy 50 Hz-1 kHz
    (Frokjaer-Jensen & Prytz 1976; Nordenberg & Sundberg 2004)
  - `hammarberg_index_db`: max level 0-2 kHz minus max level 2-5 kHz
    (Hammarberg et al. 1980)
  - `spectral_slope_db_per_oct`: OLS slope of bin dB vs log2(f) across
    100 Hz-5 kHz
- `VoiceQualityResult` gains three optional float fields and the
  `analyze_sound` orchestrator stitches them in alongside CPPS, behind
  the existing `LOW_SAMPLE_RATE_SKIP_HZ` (16 kHz) guard so Hammarberg's
  2-5 kHz band stays inside Nyquist.
- New `MetricEvidence` reason token `"ltas_unavailable"` rides on
  `voice_quality` (and is inherited by `f0_tilt_coherence`) when LTAS
  fields are None while the rest of voice_quality succeeded. Confidence
  is intentionally not degraded — LTAS is a complement to the H1-H2 /
  CPPS verdict, not a gate.
- Three new SECONDARY tiles (`alpha_ratio`, `hammarberg_index`,
  `spectral_slope`) appear in the dashboard auto-rendered surfaces; the
  CLI and HTML detailed-results add an inline LTAS line / dl rows
  alongside the existing CPPS hardcoding.

### F0 / spectral-tilt coherence
- New `F0TiltCoherence` record on `AnalysisResult.f0_tilt_coherence`
  with score (0.0-1.0) and classification
  (`matched` / `neutral` / `divergent`). Captures the descriptive
  percentile-position correlation cue from Buckley, Abur & Stepp 2023
  (#101). The field is `None` when voice quality is missing or both
  H1-H2 fields are unavailable.
- New `compute_f0_tilt_coherence` helper in
  `vocal_analyzer.engine.coherence`; populated by `analyze_sound`.
  Score = `1 - abs(pitch_pos - tilt_pos)`; matched at `>=0.7`,
  divergent at `<=0.3`, neutral in between. The score is profile-
  agnostic percentile math (consumes `MetricRanges.position()`), so it
  applies under every profile including `custom_tracking_only`.
- New `MetricEvidence` key `"f0_tilt_coherence"` inheriting the worse
  of pitch/voice_quality confidence with deduped union of their
  reasons; `"insufficient_data"` reason when the helper returned None.
- New `MetricCategory.COHERENCE` peer to PRIMARY/SECONDARY. The CLI
  and HTML reports add a "Coherence" section after the primary
  metrics; web payload exposes the tile via the existing
  `metric_displays` array and the analysis blob carries
  `f0_tilt_coherence`.
- All four built-in profiles now expose `SPECTRAL_TILT_RANGES` under
  the `"spectral_tilt"` key in `metric_targets` so coherence can be
  computed without extra wiring; no profile classifies spectral_tilt
  yet (descriptive cue, not a primary tile).

### Goal profiles
- New `VoiceGoalProfile` type and four built-in profiles
  (`feminine_reference`, `masculine_reference`, `androgynous_reference`,
  `custom_tracking_only`) replace the implicit "feminine reference is
  the only profile" assumption (#100). Acoustic extraction is
  unchanged; the profile only affects which reference band the
  renderer overlays and which band is the user's target.
- `AnalysisConfig.goal_profile` selects the active profile per
  analysis. `UserConfig.goal_profile` persists a default in
  `config.toml` (mirrors the `whisper_model` pattern). New CLI flag
  `--goal-profile` and new `vocal config set goal-profile` subcommand.
- New `GET /api/profiles` endpoint exposes profile metadata for the
  web frontend; `POST /api/upload` accepts a `goal_profile` form
  field; `GET /api/config` surfaces the persisted default.
- The active profile travels on each `AnalysisResult` so saved
  analyses re-render under their original overlay. CLI and HTML
  reports show the active profile in the header. Tracking-only
  profile suppresses band classification labels in the metrics
  table.

### Removed
- `PitchResult.min_p5_hz` retired after its one-cycle compatibility
  window. Use `p5_hz` instead. Stored payloads carrying the legacy
  key still load cleanly — the key is silently ignored.

## Descriptive-framing and structured-uncertainty release

### Framing and summaries
- README, ARCHITECTURE, and QUICKSTART rewritten around descriptive
  tracking against configurable reference bands rather than categorical
  feminine / androgynous / masculine "perception" language.
- Summary prose says cues "fall within the current <band>-labeled
  reference band" rather than "are in the <band> range"; renamed the
  primary formant tile to "Resonance Proxy (Formant Dispersion)" and
  softened pitch / voice-quality tooltips to correlate-not-verdict
  phrasing.
- Per-vowel grouping now carries an explicit English-inspired heuristic
  disclaimer in both the README and the module comment block.

### Pitch distribution statistics
- `PitchResult` gains optional `p5_hz`, `p25_hz`, `p75_hz`, `p95_hz`,
  `iqr_hz`, and `pitch_dynamism_quotient` fields (Leyns 2024). Raw
  min/max `Pitch Range` is demoted to DETAIL when percentile stats are
  present; a new `F0 Distribution` secondary tile renders
  "p5 / median / p95 Hz (IQR X Hz)".

### CPPS parameter alignment
- CPPS averaging windows aligned with the 2026 audit / Buckley, Abur &
  Stepp 2023: `_CPPS_TIME_AVERAGING_WINDOW` 0.02 → 0.01 s,
  `_CPPS_QUEFRENCY_AVERAGING_WINDOW` 0.0005 → 0.001 s. Baselines were
  re-blessed in the same tranche.

### Structured per-metric uncertainty
- New `MetricEvidence` record on `AnalysisResult.metric_evidence` keyed
  by metric name ("pitch" / "resonance" / "voice_quality"), with a
  four-level confidence ordinal
  (`high` / `moderate` / `low` / `unavailable`) and token reason codes
  (`low_snr`, `high_f0_burg_instability`, `source_filter_coupling`,
  `sample_rate_below_16khz`, `insufficient_usable_formants`,
  `high_f0_suppression`, `correction_failed`,
  `voice_quality_extraction_failed`).
- Populated by `_build_metric_evidence`, a sibling of
  `_build_measurement_warnings` driven by the same measurement
  conditions. Warnings remain human-readable prose; evidence is the
  structured view surfaced in the dashboard, CLI, and HTML report.
- `MetricDisplay.extras` widened to `dict[str, object]` so confidence
  state can travel alongside legacy string entries; the web payload now
  includes a top-level `metric_evidence` field.
- CLI primary-metric labels gain a `(… confidence)` suffix when
  evidence is below "high"; the HTML report shows a muted
  `[… confidence]` badge next to gauge and spectrum headers.
- `generate_summary` appends a compact "Measurement confidence:" line
  naming any degraded metrics and rendering token reasons through a
  shared display table.

### Low-SNR warning rewording
- The low-SNR measurement warning now ranks measurement robustness
  explicitly: pitch most robust, whole-recording resonance cautionary,
  voice-quality and HNR most biased. Old "pitch and formant measures
  remain usable … voice-quality and HNR may be biased" two-way split is
  retired.

### Per-vowel coverage evidence
- New `PerVowelEvidence` record on `PerVowelFormantAnalysis.evidence`
  with segment count, vowel class count, mean stability, and the
  vowel-classification language model name.
- Populated by `extract_per_vowel_formants`; surfaced in the summary
  prose (with an explicit "Narrow coverage:" prefix when
  `vowel_class_count < 3` on multi-second recordings) and as a
  structured `per_vowel_coverage` DETAIL tile in the metric registry.

### Benchmark normalization
- `benchmarks.compare._normalized_result_payload` now strips
  `metric_evidence` and `formants.per_vowel.evidence` alongside the
  existing `estimated_snr_db`, `vowel_segments`, and `vowel_summaries`
  entries so descriptive fields don't gate CI.
- Baselines re-blessed: `public-seed-v15` and `sustained-vowel-v14`
  replace the `-v14` / `-v13` bundles respectively.

### Explicitly deferred
- Goal-profile architecture, F0–spectral-tilt coherence,
  sibilant /s/ CoG, ONNX Runtime inference, WeSpeaker speaker
  embeddings, ABI, LTAS measures, composite continuous femininity /
  masculinity scoring, and benchmark analysis-mode split are all filed
  as follow-up GitHub issues (#100–#108).
