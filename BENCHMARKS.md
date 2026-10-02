# Local Benchmark Workflow

The benchmark harness is intentionally local-first. It downloads benchmark
corpora, normalizes the inputs, generates deterministic edge controls for the
public seed suite, runs the analyzer in batch, and writes structured artifacts
plus an append-only history log.

## Layout

- `benchmarks/manifest_public.py`: public-seed corpus definition
- `benchmarks/manifest_public_open.py`: strictly permissive public-open suite
- `benchmarks/manifest_gold_standard.py`: external-reference acoustic anchors
- `benchmarks/manifest_pvqd_pilot.py`: PVQD connected-speech pilot suite
- `benchmarks/manifest_sustained_vowel.py`: sustained-vowel anchor suite
- `benchmarks/manifest_private_local.py`: private-local manifest loader
- `benchmarks/suites.py`: suite registry, lane classification, subset filtering, and baseline roots
- `benchmarks/download.py`: archive download and raw-file extraction
- `benchmarks/normalize.py`: mono 44.1 kHz normalization for benchmark suite files
- `benchmarks/controls.py`: deterministic derived controls
- `benchmarks/run.py`: batch benchmark runner and artifact emission
- `benchmarks/compare.py`: stability checks, baseline blessing, and baseline comparison
- `benchmarks/tolerances.py`: per-metric tolerances for baseline regression comparison
- `benchmarks/validation_report.py`: renders reviewable `validation-report.{json,md}` from run artifacts
- `benchmarks/history.py`: append-only run history summary
- `benchmarks/reporting.py`: shared reporting helpers for benchmark artifacts
- `benchmarks/models.py` / `benchmarks/paths.py`: shared data models and filesystem paths for the harness
- `benchmarks/baseline_audit.py`: audits registry-pinned baseline bundles (`make bench-audit`)
- `benchmarks/baseline_delta.py`: human-readable delta summary between two blessed baselines
- `benchmarks/license_matrix.py`: renders the public corpus license matrix
- `benchmarks/repeatability.py`: headline-metric spread across re-encodes of the public corpus, the evidence for [the band-edge tolerance](docs/design/band-edge-tolerance.md) (`make bench-repeatability`)

Subpackages:

- `benchmarks/perf/`: performance harness — import/analysis timing, memory, scaling, and optional web/CLI/transcription phases (`perf/run.py`, `perf/measure.py`)
- `benchmarks/validation/`: external/offline acoustic anchors and comparators — PTDB-TUG pitch (`ptdb_tug.py`), SpAA-LAB and synthetic formants (`spaa_vowels.py`, `synthetic_formants.py`), PVQD ingestion (`pvqd.py`), and openSMILE exports (`comparators.py`, `export_opensmile.py`)
- `benchmarks/perception/`: PVQD CAPE-V voice-quality perception model training helpers (`[perception]` extra)

Local-only working data:

- `benchmarks/.cache/downloads/`
- `benchmarks/.cache/corpus/`
- `benchmarks/.cache/normalized/`
- `benchmarks/.artifacts/runs/<timestamp>-<shortsha>/`
- `benchmarks/.artifacts/history/history.jsonl`

Committed public baselines:

- `benchmarks/baselines/public/<baseline-name>/`

Local-only private baselines:

- `benchmarks/private_local/baselines/<baseline-name>/`

## Suites

- `public-seed`: whole-recording continuity suite plus derived edge controls
- `public-open`: CMU ARCTIC + Thorsten rows whose archive metadata permits commercial use and redistribution
- `sustained-vowel`: 10 sustained-vowel anchors for formant-focused checks
- `gold-standard`: acoustic reference rows with manifest-level expected
  values; v0.5 includes PTDB-TUG pitch, SpAA-LAB formant, synthetic
  KlattGrid formant, and synthetic voice-quality seeded-noise smoke checks
- `klattwerk-anchors`: 96 project-generated exact-target cascade vowels from
  klattwerk 0.2.0 (MIT), pinned by Git commit in the dev-only `anchors` group.
  `make sync` installs it using authorized access to the private source repository.
  All eight F0 values cross three tracts and the catalogue's /u/, /ɔ/ (`o`),
  /ɑ/ (`a`), and /i/. The catalogue has no /ʊ/; `a` and /ɑ/ describe one vowel.
  Retaining every back-vowel combination plus matched /i/ controls requires 96 rows.
  The six-row smoke subset spans /u/ at 120/300 Hz across all three tracts.
  `safe_domain` means only F1 ≥ max(250 Hz, 2.5 × F0); remaining rows are `stress`.
  Proposed F1/F2/F3 criteria are 80/120/150 Hz; stress deviations and relations warn.
  F4 targets are diagnostic, without a numeric acceptance gate. Source specifications,
  version, spec hash and rendered WAV hash are retained in provenance sidecars.
  These are synthetic fixtures; natural speech requires separate validation.
  Run with `make bench BENCH_ARGS="--suite klattwerk-anchors --corridor on"`
  (or `off`). These legs pin preprocessing off, as other benchmark suites do.
  No baseline is blessed for this exploratory suite.
- `pvqd-pilot`: the full 296-file PVQD v4 human-rated connected-speech cohort
  downloaded on demand from Mendeley Data, verified by file-level SHA256/size
  metadata, and pinned as `pvqd-rated-v0.1`. This is natural-speech acoustic coverage for
  voice-quality/timbre behavior, not perceptual, listener, diagnostic,
  pathology, clinical, or outcome validation
- `private-local`: local-only holdout suite loaded from `benchmarks/private_local/manifest.json`

## Commands

Download and extract one suite:

```bash
uv run python -m benchmarks.download --suite public-seed
uv run python -m benchmarks.download --suite sustained-vowel
uv run python -m benchmarks.download --suite gold-standard
uv run python -m benchmarks.download --suite pvqd-pilot
uv run python -m benchmarks.download --suite public-seed --subset smoke
```

Print computed archive digests for downloaded archives:

```bash
uv run python -m benchmarks.download --suite sustained-vowel --digests
```

Normalize one suite for deterministic analysis:

```bash
uv run python -m benchmarks.normalize --suite public-seed
uv run python -m benchmarks.normalize --suite sustained-vowel
uv run python -m benchmarks.normalize --suite gold-standard
uv run python -m benchmarks.normalize --suite pvqd-pilot
```

Generate deterministic edge controls:

```bash
uv run python -m benchmarks.controls
```

Run one benchmark suite and emit artifacts:

```bash
uv run python -m benchmarks.run --suite public-seed
uv run python -m benchmarks.run --suite sustained-vowel
uv run python -m benchmarks.run --suite gold-standard
uv run python -m benchmarks.run --suite pvqd-pilot
uv run python -m benchmarks.run --suite public-seed --subset smoke
uv run python -m benchmarks.run --suite public-seed --subset robustness
```

## Corridor Legs

Every suite runs with `AnalysisConfig(optimize_formant_ceiling=False,
preprocess=False)` by default. Pinning the ceiling keeps baselines stable across
corridor-code changes — the search is itself deterministic, but it re-selects
whenever the scoring changes. The interactive/production analyze path defaults
`optimize_formant_ceiling` to `True`, so the ceiling search had no benchmark
coverage at all and corridor changes showed zero drift (issue #452).

`--corridor on` runs the same suite with the ceiling search enabled:

```bash
uv run python -m benchmarks.run --suite sustained-vowel --corridor on
uv run python -m benchmarks.compare stability --suite sustained-vowel --corridor on
make bench-compare SUITE=sustained-vowel CORRIDOR=on   # or: make bench-corridor
```

Rules for the corridor dimension:

- `--corridor on` overrides **only** `optimize_formant_ceiling`. `preprocess`
  stays off, so a corridor-on/corridor-off *config* delta is attributable to the
  ceiling search alone. This is deliberately not the full production
  configuration, which preprocesses — the leg covers the search, not the exact
  settings users run.
- Enabling the search is a request, not a guarantee. `prepare_formant_analysis`
  falls back to the heuristic ceiling per entry (fewer than two voiced frames, or
  every candidate failing), and formant analysis is skipped entirely below
  `LOW_SAMPLE_RATE_SKIP_HZ`. Only a log line records it. **A row identical across
  legs may mean the corridor never engaged, not that it agreed** — so a green
  corridor-on leg is not by itself evidence the corridor ran.
- Each corridor mode blesses and compares against **its own** baseline. `bless`
  refuses to overwrite a baseline from the other leg even under `--force`, and
  `compare against-baseline` refuses to score a run against one — a cross-leg
  comparison is either a spurious regression or a silent pass that hides a real
  one.
- Runs record `corridor` in `metadata.json` and tag history rows with a
  `:corridor-on` suffix: `<suite>:corridor-on`, or `<suite>:<subset>:corridor-on`
  for a subset run.
- The baseline registry reserves `<suite>:corridor-on` for the corridor-on leg;
  corridor-off keeps the bare suite name, so every pre-existing registry entry
  and bundle keeps its identity. `make bench-compare CORRIDOR=on` runs the leg
  and compares it against that key.
- `make bench-audit` audits every registry key, not only the four required
  release keys. It rejects a key that is not a suite name with an optional
  `:corridor-on` suffix, and a bundle whose `metadata.json` `corridor` does not
  match its key's suffix.
- The weekly `benchmark-baselines.yml` workflow has a `sustained-vowel`
  corridor-on leg that compares against `sustained-vowel:corridor-on`
  (`sustained-vowel-corridor-on-v1`). A corridor-on leg whose key is not in the
  registry is skipped with a notice.
- Bundles blessed before this leg existed carry no `corridor` field and are read
  as corridor-off. That is correct from the commit that pinned the ceiling
  (`7dbf156`) onward, which covers all four registry-pinned baselines. The six
  bundles blessed *before* it — `public-seed-v1`/`v2`/`v3` and
  `sustained-vowel-v1`/`v2`/`v3` — inherited the production default and were
  really corridor-**on**; they are unpinned historical artifacts and must not be
  used as corridor-off comparison targets.

A corridor-on leg shows which formant values moved, not which ceiling the search
chose. `benchmarks/corridor_survey.py` records that per WAV over the 66-file
corpus PR #448 used (gold-standard, the public-seed robustness subset and
sustained-vowel): the heuristic and corridor ceilings, whole-recording F1–F3 at
each, the search's own cost fields, and the signed error against the known
targets of the KlattGrid synthetic anchors. Run it on two checkouts and compare
them to get the ceiling-selection change table for a corridor change. It is
evidence for the pull request, not a gate.

```bash
uv run python -m benchmarks.corridor_survey run --output-dir /tmp/survey-main
uv run python -m benchmarks.corridor_survey run --output-dir /tmp/survey-branch   # on the branch
uv run python -m benchmarks.corridor_survey compare \
  /tmp/survey-main/survey.json /tmp/survey-branch/survey.json --output-dir /tmp/survey-diff
```

Render a reviewable validation report for a run directory:

```bash
uv run python -m benchmarks.validation_report benchmarks/.artifacts/runs/<run>
uv run python -m benchmarks.validation_report benchmarks/.artifacts/runs/<run> \
  --json /tmp/validation-report.json \
  --markdown /tmp/validation-report.md
```

Run the exact same suite twice and check local stability:

```bash
uv run python -m benchmarks.compare stability --suite public-seed
uv run python -m benchmarks.compare stability --suite public-seed --subset smoke
```

Bless a run as a suite baseline:

```bash
uv run python -m benchmarks.compare bless \
  benchmarks/.artifacts/runs/<timestamp>-<shortsha> \
  public-seed-v1 \
  --suite public-seed
```

```bash
uv run python -m benchmarks.compare bless \
  benchmarks/.artifacts/runs/<timestamp>-<shortsha> \
  sustained-vowel-v1 \
  --suite sustained-vowel
```

Committed baseline blessings must come from clean git metadata. The bless
command refuses `public-seed`, `public-open`, `sustained-vowel`, and
`gold-standard` runs whose `metadata.json` is missing git provenance or records
`git.dirty: true`; commit or stash local changes, rerun the suite, then bless
the clean run. The only dirty-metadata escape hatch is for local-only
`private-local` baselines:

```bash
uv run python -m benchmarks.compare bless \
  benchmarks/.artifacts/runs/<timestamp>-<shortsha> \
  private-holdout-v1 \
  --suite private-local \
  --allow-dirty-private-local
```

Use that flag only for private/local lanes under
`benchmarks/private_local/baselines/`; do not commit those bundles.

Compare a run against the blessed baseline:

```bash
uv run python -m benchmarks.compare against-baseline \
  benchmarks/.artifacts/runs/<timestamp>-<shortsha> \
  public-seed-v1 \
  --suite public-seed
```

For hosted smoke runs, compare the subset against the registry-pinned full
baseline and demote missing full-suite rows to informational findings:

```bash
uv run python -m benchmarks.compare against-baseline \
  benchmarks/.artifacts/runs/<timestamp>-<shortsha> \
  "$(jq -r '.["public-seed"]' benchmarks/baselines/registry.json)" \
  --suite public-seed \
  --subset smoke \
  --exit-nonzero-on-fail
```

Run the local robustness subset:

```bash
make bench-robustness
```

This uses `public-seed:robustness`: clean source rows plus deterministic
recording stressors for noise, clipping, sample-rate, codec/transcode,
duration/short-clip, room-response, channel-layout, and high-F0/source-filter
risk. The validation report groups synthetic stressor rows by family and
severity and reports warning recall/precision, metric missing rates,
confidence downgrades, and control-minus-clean bias/drift. These artifacts
describe constructed transforms in the checked rows; they are not universal
device, room, codec, microphone, accent, or population robustness evidence.

```bash
uv run python -m benchmarks.compare against-baseline \
  benchmarks/.artifacts/runs/<timestamp>-<shortsha> \
  sustained-vowel-v1 \
  --suite sustained-vowel
```

Review recent benchmark history:

```bash
uv run python -m benchmarks.history --limit 10
```

Run the opt-in pytest wrappers:

```bash
VOCAL_ANALYZER_RUN_REGRESSION=1 uv run pytest -m regression
```

## Local Heavy Runs vs. Hosted Smoke

`VOCAL_ANALYZER_RUN_REGRESSION=1` is only for local heavy runs: it enables the
pytest wrappers that run full suites and may download corpora. Hosted CI does
not use that environment variable. CI runs the `public-seed` smoke subset and
compares it against the registry-pinned blessed baseline. The PVQD pilot is
network-dependent and expensive, so its fresh-run baseline compare runs only on
manual dispatch of the `PVQD Pilot Baseline` workflow.

## Artifact Contents

Every benchmark run writes:

- `metadata.json`
- `results.json`
- `failures.json`
- `comparison.json` (placeholder until `compare against-baseline` is run)
- `summary.md`

`results.json` keeps the full aggregate analysis payload, including descriptive
raw formants, semitone variability, HNR, and the newer resonance / voice-quality
fields. Benchmark classifications track only `pitch` and
`formant_dispersion`. Structured `voice_quality` and the legacy
`spectral_tilt` field stay in the payload as descriptive continuity data only.

The local history log appends one JSON line per run with the timestamp, git
revision, branch, dirty state, environment, pass/warn/fail counts, and artifact
directory.

## Baseline Policy

- Public baselines are committed under `benchmarks/baselines/public/`.
- `benchmarks/baselines/registry.json` is the authoritative pointer to the
  current blessed baseline for each suite.
- Public, sustained-vowel, and gold-standard blessings must be produced from a
  clean worktree. `benchmarks.compare bless` rejects missing git provenance and
  `git.dirty: true` metadata for committed lanes.
- The `--allow-dirty-private-local` escape hatch is limited to the
  local-only `private-local` lane and should never be used for committed
  baseline artifacts.
- Gold-standard baselines may be blessed once a reviewable run exists. Before
  blessing, the v0.2 PTDB-TUG pitch anchor is exercised through manifest,
  adapter, and comparison tests; after blessing, baseline comparison checks
  `metadata.expected_values` and emits `gold_standard_deviation` findings. Keep
  the PTDB-TUG REF F0 comparison framed as acoustic pitch validation only.
- The `pvqd-pilot` baseline is a natural-speech acoustic continuity baseline
  for voice-quality/timbre extraction. It uses the global metric tolerances
  unchanged and remains acoustic-only, not perceptual or clinical validation.
- Private-local baselines stay under `benchmarks/private_local/baselines/`.
- Raw downloads, normalized audio, derived controls, and local history are not
  committed.
- Private manifests, private downloads, and private baselines are not committed.
- Re-blessing a baseline should happen in a dedicated reviewable commit.
- Comparison output should be reviewed before changing tolerances or baselines.
- Release-grade registry-pinned baseline bundles carry the same reviewable
  artifact family across `gold-standard`, `pvqd-pilot`, `public-seed`, and
  `sustained-vowel`:
  `metadata.json`, `results.json`, `failures.json`, `comparison.json`,
  `summary.md`, `validation-report.json`, and `validation-report.md`.
- `make bench-audit` (wrapping `uv run python -m benchmarks.baseline_audit`)
  validates that every registry-pinned bundle exists, matches its key's suite
  and corridor mode, has clean git provenance, contains non-empty results,
  records a passing comparison, and uses `validation-report-v2`.

## Performance Benchmarks

Track analysis speed and memory usage over time. Separate from the
accuracy regression harness — performance benchmarks measure *how fast*,
not *how correct*.

### Setup

Copy a WAV voice recording into the fixture location (2+ minutes recommended):

```bash
uv run python -m benchmarks.perf.setup --source /path/to/recording.wav
```

The setup helper currently accepts `.wav` only. Transcode other formats before
installing the fixture. The fixture is gitignored and never committed.

### Run

```bash
uv run python -m benchmarks.perf.run
uv run python -m benchmarks.perf.run --runs 10
uv run python -m benchmarks.perf.run --fixture /alt/path.wav
uv run python -m benchmarks.perf.run \
  --fixture spikes/fixtures/cmu-slt-a0001.wav \
  --runs 5 \
  --include-cli \
  --include-web \
  --include-transcription \
  --whisper-model tiny
```

`--include-web` adds a local web-equivalent phase breakdown:
load audio, optional Whisper transcription, acoustic analysis, timeline
extraction, transcript segment formants, and web display / summary / chart
preparation. `--include-cli` measures the real subprocess commands
`uv run vocal-analyzer analyze <fixture> --format json --no-save` and, when
the `transcribe` extra is installed, `uv run vocal-analyzer transcribe
<fixture> --format json --model <model>`. Missing Whisper dependencies are
reported as `skipped` instead of failing the whole perf run.

Performance benchmarks intentionally measure live computation. They do not use
persisted job/result caches, and any future persisted result cache should stay
disabled by default for these runs so timings cannot become cache-hit timings.

### View history

```bash
uv run python -m benchmarks.perf.history
uv run python -m benchmarks.perf.history --limit 20
```

### Compare two runs

```bash
uv run python -m benchmarks.perf.history --compare <prefix-a> <prefix-b>
```

Flags regressions at >15% (warn) and >30% (fail) thresholds.

### What it measures

- **Import time**: in-process reimport timing for parselmouth and vocal\_analyzer
- **Analysis time**: per-mode timing (whole, per\_vowel, both) with warmup
  and statistical summary (median, min, max, std over N runs)
- **Memory**: peak process RSS and analysis-only allocations via tracemalloc
- **Scaling linearity**: analysis on time slices of the fixture to verify
  wall-clock time grows linearly with recording duration. Fewer than two
  usable slice rows are treated as inconclusive and reported as linear.
- **Web-equivalent pipeline**: optional phase timings for the local web path,
  including reusable acoustic workspace consumption by the timeline and
  transcript formant steps.
- **CLI subprocesses**: optional wall-clock timings for `analyze` and
  `transcribe` as users run them from `uv`.

### Artifacts

- `benchmarks/.artifacts/perf/runs/<timestamp>-<shortsha>/results.json`
- `benchmarks/.artifacts/perf/runs/<timestamp>-<shortsha>/summary.md`
- `benchmarks/.artifacts/perf/history.jsonl` (append-only)

## Gold-Standard Acoustic Anchors

The v0.4 gold-standard suite includes 24 PTDB-TUG rows across six female and
six male speakers, with two utterances per selected speaker and a mix of
`sa`, `si`, and `sx` utterance families. The adapter downloads only selected
official per-file MIC WAVs and paired REF `.f0` sidecars instead of the full
multi-gigabyte archive. Manifest `expected_values` store REF-derived
`pitch.mean` and `pitch.median`; REF voiced fraction, REF SHA256, REF byte
size, source URLs, ODbL/DbCL notices, and frame-metric thresholds are retained
as provenance.

Gold-standard comparison keeps the existing summary checks and adds
frame-level REF metrics: voiced/unvoiced agreement, gross pitch error at 20%,
fine pitch bias/MAE/RMSE, octave error rate, missing-rate, and false-voiced
rate. The analyzer pitch track is sampled at PTDB-TUG's REF 10 ms cadence and
center-aligned to the REF frame count before scoring. The summary
`pitch.mean` tolerance is intentionally wider than `pitch.median` because mean
F0 is more sensitive to short octave-error regions and voiced-boundary
mismatches; the frame-level gross/octave metrics carry that evidence directly.
Thresholds are conservative and describe this benchmark suite's acoustic
behavior; they are not listener, gender-perception, or clinical validation
claims.

The v0.3 gold-standard suite adds 10 SpAA-LAB Vowels rows:
`gold-standard-spaa-female-{a,e,i,o,u}` and
`gold-standard-spaa-male-{a,e,i,o,u}`. These rows reuse the CC-BY-4.0 Zenodo
archive from the sustained-vowel suite but carry review-pinned
`expected_values` for whole-recording `formants.f1_median`,
`formants.f2_median`, and `formants.f3_median`. These values come from the
reviewed `sustained-vowel-v15-clean-provenance` acoustic benchmark run on
licensed audio; they are reproducibility anchors, not independent published
formant measurements.
The `sustained-vowel` suite remains the continuity baseline for history and
benchmark comparisons. The SpAA-LAB rows do not validate perception, listener
outcomes, gender classification, or clinical status.

The v0.5 gold-standard suite adds project-generated acoustic fixtures:

- 12 Praat KlattGrid vowels under `synthetic_formants`, crossing low/mid/high
  F0 bands and male-like/female-like formant intervals for /a/ and /i/.
  Manifest `expected_values` carry the known KlattGrid F1/F2/F3 targets.
  Gold-standard formant tolerances are widened to 120 Hz for F1, 180 Hz for
  F2, and 220 Hz for F3 because Burg LPC estimates shift at high F0 and under
  ceiling stress even when the synthetic resonances are exact. These overrides
  are suite-wide, so they also apply to the SpAA-LAB formant rows in the same
  gold-standard comparison.
- 3 seeded-noise KlattGrid /a/ rows under `synthetic_voice_quality`.
  Relation checks require the clean fixture to keep CPPS and HNR above the
  breathy and rough variants, and the validation report aggregates CPPS, HNR,
  residual H1*, corrected/raw H1-H2, H1-A3, alpha ratio, local jitter,
  local shimmer, confidence counts, warning counts, and missing rates. Local
  jitter and shimmer also carry a frozen openSMILE eGeMAPSv02 comparator export
  so the report can show real analyzer-vs-openSMILE perturbation deltas. CPPS
  remains on the analyzer-captured continuity fixture pending a VoiceSauce or
  COVAREP-style export.

These generated rows are acoustic pipeline checks only. They do not replace
natural-speech validation and do not claim perceptual, listener,
gender-classification, diagnostic, pathology, or clinical validity.

PVQD now provides the registry-pinned `pvqd-rated-v0.1` natural-speech
voice-quality/timbre baseline outside the v0.5 gold-standard suite. The Zenodo
Saarbruecken Voice Database mirror remains a CC-BY-4.0 candidate for future
default or extended voice-quality anchors. Stable Vowel Corpus and Hillenbrand
audio remain blocked from default public/gold lanes by license or permission
constraints. VoiceSauce remains a methodology/cross-tool reference, not a
MATLAB runtime dependency. The offline comparator workflow in
`benchmarks/validation/VOICE_QUALITY_OFFLINE_EXPORT.md` defines the CSV shape
for openSMILE-style exports without adding those tools to the default runtime.
The committed v2 openSMILE fixture externally anchors local jitter/shimmer on
the synthetic voice-quality rows; the older synthetic CPPS seed remains a
parser/continuity fixture, not external-tool evidence.

## Validation Reports

`benchmarks.validation_report` renders benchmark run artifacts into
`validation-report.json` and `validation-report.md`. The report includes run
metadata, corpus provenance and license lane, comparison failure/warning/info
counts, expected-value deviations, aggregate expected-value statistics
(bias/MAE/MedAE/RMSE/max error and pass/fail counts), baseline drift findings,
per-metric evidence tiers, warning expectation summaries, validation-scope
text, and machine-readable non-claims. The report is an acoustic evidence
review artifact only; it does not make perceptual, listener,
gender-classification, or clinical validation claims.

## Current Scope

- `public-seed-v20-voicing-boundary` is the active whole-recording continuity
  baseline with clean git provenance and complete review artifacts.
- `sustained-vowel-v17-voicing-boundary` is the active formant-anchor baseline
  for sustained vowels with clean git provenance and complete review artifacts.
- `sustained-vowel-corridor-on-v1` (registry key `sustained-vowel:corridor-on`)
  is the active corridor-on baseline for the same ten sustained vowels, blessed
  after the ceiling-search fix (#484) with clean git provenance and complete
  review artifacts.
- `gold-standard-v0.7-voicing-boundary` is the active registry-pinned blessed
  baseline for selected acoustic pitch, formant, and synthetic voice-quality
  acoustic checks with clean git provenance and complete review artifacts.
- `pvqd-rated-v0.1` (296 human-rated files, suite `pvqd-pilot`) is the active
  registry-pinned natural-speech voice-quality/timbre baseline with clean git
  provenance and complete review artifacts.
- Per-vowel metrics remain additive inside benchmark artifacts and comparisons.
- Structured per-metric confidence (`metric_evidence`) and per-vowel coverage
  evidence (`formants.per_vowel.evidence`) are stored in run JSON for
  inspection but stripped from stability comparisons by
  `_normalized_result_payload` — both carry fields (mean stability, reasons)
  that shift with segment selection and would otherwise turn every run into
  a regression signal.
- Recording-stressor controls now carry expected warning reason contracts,
  including low-SNR, clipping, low-sample-rate, and high-F0 formant-risk
  invariants. The robustness subset additionally summarizes warning behavior,
  missing rates, confidence downgrades, and control-minus-clean drift by
  stressor family/severity. Baselines were re-blessed alongside the original
  warning-contract change; the newest stressor rows still surface
  missing-baseline warnings until a dedicated robustness baseline is blessed.
- Relation checks that reason about emotional expressiveness use semitone
  variability when available, with legacy Hz-SD fallback for older rows.
- Raw whole-recording and sustained-vowel F1/F2/F3 values remain part of the
  benchmark contract as descriptive continuity metrics, not as benchmark
  classifications.
- `private-local` is workflow-ready but depends on your local manifest and recordings.
- Hosted CI runs the `public-seed` smoke subset on PRs, and runs
  `gold-standard`, `sustained-vowel` (corridor off and corridor on), and the `public-seed` robustness subset weekly via
  `.github/workflows/benchmark-baselines.yml`. The network-dependent
  PVQD fresh-run compare is manual-dispatch only. Local runs remain the primary
  gate.
