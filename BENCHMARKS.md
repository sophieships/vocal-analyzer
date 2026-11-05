# Local Benchmark Workflow

The benchmark harness is local-first. It downloads benchmark corpora, normalizes the inputs,
generates deterministic edge controls for the public seed suite, runs the analyzer in batch, and
writes structured artifacts plus an append-only history log. What each suite's results do and do
not show is in [docs/validation.md](docs/validation.md); the current blessed baseline for each
suite is in `benchmarks/baselines/registry.json`, which is the authority for baseline names.

Contents: [Layout](#layout) · [Suites](#suites) · [Commands](#commands) ·
[Corridor Legs](#corridor-legs) · [Compare and bless](#compare-and-bless) ·
[Bless a baseline](#bless-a-baseline) · [Benchmark pull requests](#benchmark-pull-requests) ·
[Local Heavy Runs vs. Hosted Smoke](#local-heavy-runs-vs-hosted-smoke) ·
[Artifacts and baseline policy](#artifacts-and-baseline-policy) ·
[Performance Benchmarks](#performance-benchmarks) ·
[Gold-standard comparison](#gold-standard-comparison) · [Scope notes](#scope-notes)

## Layout

- `benchmarks/manifest_*.py`: one corpus definition per suite; `benchmarks/suites.py` holds the
  suite registry, lane classification, subset filtering and baseline roots.
- `download.py`, `normalize.py` (mono, downsampled to the 16 kHz analysis rate), `controls.py`, `run.py`: the pipeline stages.
- `compare.py` (stability, bless, compare), `tolerances.py`, `validation_report.py`,
  `history.py`, `baseline_audit.py` (`make bench-audit`), `baseline_delta.py`.
- `repeatability.py`: headline-metric spread across re-encodes of the public corpus, the evidence
  for [the band-edge tolerance](docs/design/band-edge-tolerance.md) (`make bench-repeatability`).
- `neural_pitch.py`: SwiftF0 pitch candidate ([benchmarks/NEURAL_PITCH.md](benchmarks/NEURAL_PITCH.md)).
- `corridor_survey.py`: per-WAV formant-ceiling selection survey (see [Corridor Legs](#corridor-legs)).
- `perf/`: speed and memory harness. `validation/`: external acoustic anchors and comparators
  (PTDB-TUG, SpAA-LAB, synthetic formants, PVQD, openSMILE exports). `perception/`: PVQD CAPE-V
  voice-quality model training (`[perception]` extra).

Local working data lives under `benchmarks/.cache/{downloads,corpus,normalized}/`,
`benchmarks/.artifacts/runs/<timestamp>-<shortsha>/` and
`benchmarks/.artifacts/history/history.jsonl`. Installed wheels write it under the platform user
data directory; `VOCAL_ANALYZER_ARTIFACTS_DIR` overrides the output root, and
`VOCAL_ANALYZER_RUNS_DIR` and `VOCAL_ANALYZER_HISTORY_DIR` override single directories.

Public baselines are committed under `benchmarks/baselines/public/<baseline-name>/`; private
baselines stay local under `benchmarks/private_local/baselines/<baseline-name>/`.

## Suites

- `public-seed`: whole-recording continuity suite plus derived edge controls. Subsets: `smoke`
  (hosted CI) and `robustness` (recording stressors).
- `public-open`: CMU ARCTIC and Thorsten rows whose archive metadata permits commercial use and
  redistribution.
- `sustained-vowel`: 10 sustained-vowel anchors for formant checks.
- `gold-standard`: rows with manifest-level expected values: PTDB-TUG pitch, SpAA-LAB formants,
  synthetic KlattGrid formants and synthetic voice-quality seeded-noise checks (see
  [Gold-standard comparison](#gold-standard-comparison)).
- `klattwerk-anchors`: 96 exact-target synthetic cascade vowels from klattwerk 0.2.1 (MIT), pinned
  by Git commit in the dev-only `anchors` group; `make sync` installs it with access to the private
  source repository. Rows cross eight F0 values, three tracts and /u/, /ɔ/ (`o`), /ɑ/ (`a`) and
  /i/; the six-row smoke subset is /u/ at 120 and 300 Hz across the three tracts. `safe_domain`
  rows have F1 ≥ max(250 Hz, 2.5 × F0); the rest are `stress`. Proposed F1/F2/F3 criteria are
  80/120/150 Hz; stress deviations and relations warn, and F4 is diagnostic only. Provenance
  sidecars keep source specifications, version, spec hash and WAV hash. Run with
  `make bench BENCH_ARGS="--suite klattwerk-anchors --corridor on"` (or `off`). No baseline is
  blessed for this exploratory suite.
- `pvqd-pilot`: all 296 PVQD v4 human-rated connected-speech files, downloaded on demand from
  Mendeley Data and verified by per-file SHA256 and size. Natural-speech acoustic coverage for
  voice quality, not perceptual or clinical validation.
- `private-local`: local-only holdout suite loaded from `benchmarks/private_local/manifest.json`.

## Commands

```bash
uv run python -m benchmarks.download --suite <suite> [--subset smoke]   # --digests prints archive digests
uv run python -m benchmarks.normalize --suite <suite>
uv run python -m benchmarks.controls                                    # public-seed edge controls
uv run python -m benchmarks.run --suite <suite> [--subset smoke|robustness]
uv run python -m benchmarks.history --limit 10
VOCAL_ANALYZER_RUN_REGRESSION=1 uv run pytest -m regression             # opt-in pytest wrappers
```

## Corridor Legs

Every suite runs with `AnalysisConfig(optimize_formant_ceiling=False)` by default, so baselines
stay stable when the ceiling-search scoring changes. Preprocessing stays on as in production, so
every suite is analysed at 16 kHz (#1030). The production analyze path enables the search, so `--corridor on` runs a suite with it enabled to cover that code
(issue #452):

```bash
uv run python -m benchmarks.run --suite sustained-vowel --corridor on
uv run python -m benchmarks.compare stability --suite sustained-vowel --corridor on
make bench-compare SUITE=sustained-vowel CORRIDOR=on   # or: make bench-corridor
```

- `--corridor on` overrides **only** `optimize_formant_ceiling`, so a corridor-on/off delta comes
  from the ceiling search alone.
- Enabling the search is a request, not a guarantee. `prepare_formant_analysis` falls back to the
  heuristic ceiling per entry (fewer than two voiced frames, or every candidate failing), and
  formant analysis is skipped below `LOW_SAMPLE_RATE_SKIP_HZ`; only a log line records it. **A row
  identical across legs may mean the corridor never engaged**, so a green corridor-on leg does not
  by itself show the corridor ran.
- Each corridor mode blesses and compares against **its own** baseline. `bless` refuses to
  overwrite a baseline from the other leg even with `--force`, and `compare against-baseline`
  refuses a cross-leg comparison.
- Runs record `corridor` in `metadata.json` and tag history rows `<suite>:corridor-on` (or
  `<suite>:<subset>:corridor-on`). The registry key for the corridor-on leg is
  `<suite>:corridor-on`; corridor-off keeps the bare suite name.
- `make bench-audit` checks every registry key, rejecting a key that is not a suite name with an
  optional `:corridor-on` suffix, and a bundle whose `metadata.json` `corridor` does not match its
  key.
- The weekly `benchmark-baselines.yml` workflow runs a `sustained-vowel` corridor-on leg; a
  corridor-on leg whose key is not in the registry is skipped with a notice.
- Bundles without a `corridor` field are read as corridor-off. That holds from commit `7dbf156`,
  which pinned the ceiling. The older `public-seed-v1`–`v3` and `sustained-vowel-v1`–`v3` bundles
  were really corridor-on and must not be used as corridor-off comparison targets.

A corridor-on leg shows which formant values moved, not which ceiling was chosen.
`benchmarks/corridor_survey.py` records that per WAV over the 66-file corpus of PR #448
(gold-standard, the public-seed robustness subset and sustained-vowel): heuristic and corridor
ceilings, whole-recording F1–F3 at each, the search's cost fields, and the signed error against
the KlattGrid targets. Run it on two checkouts and compare them for a pull request; it is not a
gate.

```bash
uv run python -m benchmarks.corridor_survey run --output-dir /tmp/survey-main
uv run python -m benchmarks.corridor_survey run --output-dir /tmp/survey-branch   # on the branch
uv run python -m benchmarks.corridor_survey compare \
  /tmp/survey-main/survey.json /tmp/survey-branch/survey.json --output-dir /tmp/survey-diff
```

## Compare and bless

Render a reviewable validation report for a run directory (it writes into the run
directory unless `--json` and `--markdown` name other paths):

```bash
uv run python -m benchmarks.validation_report benchmarks/.artifacts/runs/<run>
```

Run the same suite twice and check local stability:

```bash
uv run python -m benchmarks.compare stability --suite public-seed
uv run python -m benchmarks.compare stability --suite public-seed --subset smoke
```

Compare a run against the suite's current baseline (`make bench-compare SUITE=<suite>`
does the run, the comparison and the report in one step):

```bash
uv run python -m benchmarks.compare against-baseline \
  benchmarks/.artifacts/runs/<timestamp>-<shortsha> \
  "$(jq -r '.["sustained-vowel"]' benchmarks/baselines/registry.json)" \
  --suite sustained-vowel
```

For a subset run such as the hosted smoke, add `--subset smoke`: rows missing from the
subset become informational findings. `--exit-nonzero-on-fail` makes a failure fail the
command.

`make bench-robustness` runs `public-seed:robustness`: clean source rows plus
deterministic stressors (noise, clipping, sample rate, codec, short clips, room
response, channel layout, high F0). Its validation report groups stressor rows by
family and severity.

Committed baselines must come from clean git metadata: `bless` refuses `public-seed`,
`public-open`, `sustained-vowel` and `gold-standard` runs whose `metadata.json` lacks git
provenance or records `git.dirty: true`. The only exception is the local-only
`private-local` lane, with `--allow-dirty-private-local`; never commit those bundles.

## Bless a baseline

`benchmarks.compare bless` copies a run into a bundle; the rest of the procedure is
manual. Name the baseline `<suite>-v<N+1>-<change>` (for example
`sustained-vowel-v20-<change>`), never an earlier name such as `public-seed-v1`.

1. Commit every change, including control warning expectations in
   `benchmarks/controls.py` (they are evaluated at compare time), and run the suite with
   `--subset all` from that clean commit.
2. Compare the run with the current baseline and review it by metric family. Pitch,
   whole-recording formants, HNR, CPPS and raw H1-H2 should not move unless the change
   is meant to move them.
3. `uv run python -m benchmarks.compare bless <run> <new-name> --suite <suite>`.
   A corridor-on run gets its own name; `bless` refuses to overwrite the other leg.
4. `uv run python -m benchmarks.compare against-baseline <run> <new-name> --suite <suite>`.
   This rewrites the run's `comparison.json` as a passing comparison against the new
   name; `make bench-audit` rejects a bundle whose comparison failed, and the first
   bless copied the failing comparison against the old baseline.
5. `uv run python -m benchmarks.validation_report <run>`, then bless again with
   `--force` so the bundle carries the passing comparison and both validation reports.
6. Point the suite's key in `benchmarks/baselines/registry.json` at the new name.
7. Write the delta report:
   `uv run python -m benchmarks.baseline_delta <old-name> <new-name> --out benchmarks/baselines/deltas/<old-name>-to-<new-name>.md`.
8. Run `make bench-audit`, and commit the bundle, registry and delta report in one
   dedicated commit.

Existing baselines were produced on macOS arm64; Linux CI smoke passes against them
within tolerance.

## Benchmark pull requests

State in the pull request:

- the regression risk and which corpus, tolerance or baseline changes it makes;
- the commands run (at least `make bench-compare SUITE=<suite>` for each affected suite,
  `make bench-corridor` or `CORRIDOR=on` legs when formant-ceiling selection can move,
  `make bench-audit`, and `make bench-gold` for gold-standard changes; for PVQD
  membership changes, `benchmarks.download` and `benchmarks.run --suite pvqd-pilot`;
  for perception model changes,
  `uv run --extra perception python -m benchmarks.perception.pvqd_voice_quality <run>`);
- the run directory reviewed, and an explanation for every comparison failure or warning;
- for a bless, why the previous baseline is no longer correct, and the delta report;
- gaps the harness still does not cover, and any threshold that is temporary.

## Local Heavy Runs vs. Hosted Smoke

`VOCAL_ANALYZER_RUN_REGRESSION=1` is only for local heavy runs: it enables the pytest wrappers
that run full suites and may download corpora. Hosted CI does not set it. PR CI runs the
`public-seed` smoke subset against its registry baseline. The weekly
`.github/workflows/benchmark-baselines.yml` runs `gold-standard`, `sustained-vowel` (corridor off
and on) and the `public-seed` robustness subset. The network-dependent PVQD fresh-run comparison
runs weekly and on manual dispatch of the `PVQD Pilot Baseline` workflow; it skips `pitch.mean`
for `pvqd-pt085-enss`, which differs between macOS and Linux (`BASELINE_METRIC_EXEMPTIONS` in
`benchmarks/tolerances.py`). Local runs remain the primary gate.

## Artifacts and baseline policy

Every run writes `metadata.json`, `results.json`, `failures.json`, `comparison.json`
(placeholder until `compare against-baseline` runs) and `summary.md`. `results.json` keeps the
full aggregate analysis payload; benchmark classifications track only `pitch` and
`formant_dispersion`, and everything else (raw formants, semitone variability, HNR,
`voice_quality`, legacy `spectral_tilt`) is descriptive continuity data. The history log appends
one JSON line per run: timestamp, git revision, branch, dirty state, environment, pass/warn/fail
counts and artifact directory.

- Raw downloads, normalized audio, derived controls, local history, private manifests and private
  audio are never committed.
- Review comparison output before changing tolerances or baselines, and rebless in a dedicated
  commit.
- `METRIC_TOLERANCES` in `benchmarks/tolerances.py` is the one tolerance table; baseline
  comparison, validation reports and the browser parity gate (`spikes/praat_browser/compare.py`)
  all read it. A metric's allowed delta is the larger of its absolute term and its relative term
  times the baseline value. `voice_quality.alpha_ratio_db` and `voice_quality.hammarberg_index_db`
  use 1.0 dB and 0.1, as H1-H2 and H1-A3 do; `voice_quality.spectral_slope_db_per_oct` uses
  2.0 dB/oct and 0.1, as CPPS uses 2.0 dB and 0.1.
- Gold-standard comparisons check `metadata.expected_values` and emit `gold_standard_deviation`
  findings. `pvqd-pilot` uses the global tolerances unchanged.
- Registry-pinned bundles also carry `validation-report.json` and `validation-report.md`.
  `make bench-audit` checks that each registry key's bundle exists, matches its suite and corridor
  mode, has clean git provenance and non-empty results, records a passing comparison and uses
  `validation-report-v2`.

## Performance Benchmarks

The performance harness measures analysis speed and memory, separate from the accuracy harness.

Install a voice recording as the fixture (2+ minutes recommended). The setup helper accepts
`.aif`, `.aiff`, `.flac`, `.mp3`, `.ogg` and `.wav`, and saves it as `sample-recording.<ext>`
under `benchmarks/perf/fixtures/` (gitignored):

```bash
uv run python -m benchmarks.perf.setup --source /path/to/recording.wav
uv run python -m benchmarks.perf.run [--runs 10] [--fixture /alt/path.wav]
uv run python -m benchmarks.perf.run --fixture spikes/fixtures/cmu-slt-a0001.wav --runs 5 \
  --include-cli --include-web --include-transcription --whisper-model tiny
uv run python -m benchmarks.perf.history [--limit 20]
uv run python -m benchmarks.perf.history --compare <prefix-a> <prefix-b>   # warn >15%, fail >30%
```

It measures:

- **Import time**: in-process reimport of parselmouth and vocal\_analyzer.
- **Analysis time**: per formant mode (whole, per\_vowel, both) after warmup, with median, min,
  max and std over N runs.
- **Memory**: peak process RSS and analysis-only tracemalloc allocations.
- **Scaling**: analysis of time slices to check that time grows linearly with duration; fewer than
  two usable slices is inconclusive and reported as linear.
- **Web-equivalent pipeline** (`--include-web`): load audio, optional Whisper transcription,
  acoustic analysis, timeline extraction, transcript segment formants, and display/summary/chart
  preparation.
- **CLI subprocesses** (`--include-cli`): `uv run vocal-analyzer analyze <fixture> --format json
  --no-save` and, with the `transcribe` extra, `vocal-analyzer transcribe`. Missing Whisper
  dependencies are reported as `skipped`.

Timings measure live computation and never use persisted job or result caches. Results go to
`benchmarks/.artifacts/perf/runs/<timestamp>-<shortsha>/{results.json,summary.md}` and the
append-only `benchmarks/.artifacts/perf/history.jsonl`.

## Gold-standard comparison

What each anchor shows is in [docs/validation.md](docs/validation.md#externally-anchored); corpus
licences are in `benchmarks/validation/CORPUS_SOURCING.md`. Mechanics a contributor needs:

- **PTDB-TUG pitch** (24 rows, six female and six male speakers, two utterances each from `sa`,
  `si` and `sx`): the adapter downloads only the selected MIC WAVs and REF `.f0` sidecars.
  `expected_values` hold REF-derived `pitch.mean` and `pitch.median`. Comparison adds frame-level
  REF metrics (voiced/unvoiced agreement, 20% gross pitch error, fine bias/MAE/RMSE, octave error,
  missing and false-voiced rates), sampling the analyzer track at the REF 10 ms cadence and
  centre-aligning it to the REF frame count. The `pitch.mean` tolerance is wider than
  `pitch.median` because the mean is more sensitive to short octave errors.
- **SpAA-LAB formants** (`gold-standard-spaa-{female,male}-{a,e,i,o,u}`): review-pinned
  whole-recording F1–F3 medians from the `sustained-vowel-v15-clean-provenance` run. They are
  reproducibility anchors; `sustained-vowel` stays the continuity baseline.
- **KlattGrid formants** (12 rows under `synthetic_formants`, /a/ and /i/ across F0 bands and
  formant intervals): `expected_values` are the known targets. Gold-standard formant tolerances are
  widened suite-wide to 120/180/220 Hz for F1/F2/F3, so they also apply to the SpAA-LAB rows.
- **Synthetic voice quality** (3 seeded-noise /a/ rows under `synthetic_voice_quality`): relation
  checks require the clean row to keep CPPS and HNR above the breathy and rough rows. Local jitter
  and shimmer are compared with a frozen openSMILE eGeMAPSv02 export; the CPPS seed remains a
  continuity fixture until a VoiceSauce or COVAREP-style export exists
  (`benchmarks/validation/VOICE_QUALITY_OFFLINE_EXPORT.md` defines the CSV shape).

## Scope notes

- Per-vowel metrics are additive in benchmark artifacts and comparisons; raw whole-recording and
  sustained-vowel F1–F3 stay in the benchmark contract as descriptive continuity metrics.
- `metric_evidence` and `formants.per_vowel.evidence` are stored in run JSON but stripped from
  stability comparisons by `_normalized_result_payload`, because their fields shift with segment
  selection.
- Recording-stressor controls carry expected warning reason contracts (low SNR, clipping, low
  sample rate, high-F0 formant risk). `make bench-robustness` compares the robustness subset with
  the suite-wide `public-seed` baseline from `benchmarks/baselines/registry.json`, which includes
  all 23 stressor controls and their warning-reason contracts, so no stressor row reports a
  missing baseline. The subset run reports no warnings; the baseline entries it does not run
  appear as `missing_in_current_run` info rows. The full `public-seed` comparison keeps four
  `relation` warnings (RAVDESS and EmoV-DB emotional deliveries that do not raise pitch
  variability above neutral); they are expected signal.
- Relation checks on expressiveness use semitone variability when present, with a Hz-SD fallback
  for older rows.
- `private-local` depends on your local manifest and recordings.
