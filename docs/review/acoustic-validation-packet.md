# Acoustic Validation Review Packet

This packet collects the current benchmark evidence, reproduction commands,
source and license decisions, known limits, and open questions for an outside
acoustic-methods review.

Prepared means "ready for review." It does not mean an external expert has
approved the tool. The public project overview is in [README.md](../../README.md),
and the validation boundary is in [docs/validation.md](../validation.md).

## Review Boundary

Vocal Analyzer is a descriptive acoustic analysis tool. The current benchmark
evidence supports selected acoustic checks and continuity testing only. It does
not validate perceptual outcomes, listener judgments, gender classification,
clinical screening, diagnosis, treatment guidance, speaker identity, or broad
population/device/accent robustness.

## Current Baselines

| Suite | Active baseline | Role |
| --- | --- | --- |
| `gold-standard` | `gold-standard-v0.5-clean-provenance` | Selected acoustic expected-value checks for pitch, formants, and synthetic voice-quality smoke behavior. |
| `public-seed` | `public-seed-v18-clean-provenance` | Whole-recording continuity baseline plus recording-stressor warning invariants. |
| `sustained-vowel` | `sustained-vowel-v15-clean-provenance` | Sustained-vowel formant continuity anchor. |
| `pvqd-pilot` | `pvqd-rated-v0.1` | Natural-speech voice-quality/timbre acoustic continuity over the 296-file PVQD v4 human-rated cohort. |

Baseline delta notes live under `benchmarks/baselines/deltas/`, including:

- `gold-standard-v0.4-to-v0.5-synthetic-formant-vq-anchor.md`
- `gold-standard-v0.5-synthetic-formant-vq-anchor-to-clean-provenance.md`
- `public-seed-v16-to-v17-warning-invariants.md`
- `public-seed-v17-to-v18-clean-provenance.md`
- `sustained-vowel-v13-to-v14.md`
- `sustained-vowel-v14-to-v15-clean-provenance.md`

New committed baseline blessings must come from clean git metadata. The bless
command rejects dirty or missing git provenance for `gold-standard`,
`public-seed`, `public-open`, and `sustained-vowel`; the only documented dirty
escape hatch is `--allow-dirty-private-local` for local-only private holdout
bundles that are not committed.

## Evidence Matrix

| Evidence lane | Sources | What is checked | What it does not claim |
| --- | --- | --- | --- |
| External pitch acoustic anchor | PTDB-TUG official MIC/REF pairs | REF-derived pitch mean/median and frame-level voiced/unvoiced, gross-error, fine-error, octave-error, and missing-rate metrics. | Perceptual pitch, gender perception, clinical or outcome validation. |
| Licensed formant reproducibility anchor | SpAA-LAB Vowels | Review-pinned whole-recording F1/F2/F3 medians on licensed sustained vowels. | Independent published formant ground truth or population formant validity. |
| Synthetic formant anchor | Project-generated Praat KlattGrid fixtures | Known-resonance F1/F2/F3 expected-value checks across low/mid/high F0 and male-like/female-like formant intervals. | Natural-speech performance or listener perception. |
| Synthetic voice-quality smoke checks | Project-generated seeded-noise KlattGrid variants | CPPS/HNR direction, missing rates, confidence counts, and warning counts for clean/breathy/rough acoustic variants. | Clinical voice-quality, pathology detection, or perceptual voice-quality ratings. |
| Whole-recording continuity | Public seed speech corpora plus derived controls | Stability of pitch, formants, voice-quality fields, HNR, sibilants, intensity, and warning reason contracts. | External accuracy or fairness across accents, devices, languages, or populations. |
| Sustained-vowel continuity | SpAA-LAB Vowels | Reproducible sustained-vowel formant behavior and comparison stability. | General conversational-speech validity. |
| Natural-speech voice-quality continuity | PVQD v4 rated cohort (296 connected-speech files) | Stability of the acoustic voice-quality and timbre fields over human-rated natural connected speech. | Perceptual voice-quality prediction outside the separately blessed `pvqd-perception-v1` CAPE-V boundary. |

## Source And License Table

| Source | Current use | License decision | Default lane |
| --- | --- | --- | --- |
| PTDB-TUG | Gold-standard pitch anchor, download-on-demand MIC/REF files. | ODbL-1.0 database / DbCL-1.0 contents; committed artifacts keep expected values and provenance, not raw bulk data. | `gold-standard` |
| SpAA-LAB Vowels | Sustained-vowel continuity and gold-standard formant reproducibility rows. | CC-BY-4.0, attribution required. | `public-open` / `gold-standard` |
| Project-generated KlattGrid fixtures | Synthetic formant and seeded-noise voice-quality rows. | MIT project-generated fixtures, materialized on demand. | `gold-standard` |
| CMU ARCTIC | Public-seed continuity rows and source audio for controls. | CMU ARCTIC license, notice required. | `public-open` eligible |
| RAVDESS and EmoV-DB | Public-seed continuity rows. | Non-commercial terms; not a strict public-open lane. | `public-extended` |
| Thorsten Voice | Public-seed continuity rows. | CC0-1.0. | `public-open` eligible |
| PVQD | Natural-speech voice-quality/timbre acoustic continuity rows; raw WAVs download-on-demand against a committed metadata manifest. | CC-BY-4.0, attribution required. | `pvqd-pilot` |
| SVD Zenodo mirror | Candidate voice-quality/coverage extension. | CC-BY-4.0; large selective-download work remains. | Future extended/gold candidate |
| Stable Vowel Corpus | Blocked/default-excluded. | CC-BY-NC-ND-4.0, no derivatives and non-commercial. | Private/local only unless permission changes |
| Hillenbrand 1995 vowels | Blocked/default-excluded. | Primary redistribution license unresolved. | Private/local only unless permission changes |
| VoiceSauce | Methodology and cross-tool reference. | No normal test/runtime dependency; use precomputed outputs only if separately licensed. | Reference only |

The executable source of truth for suite membership is in
`benchmarks/manifest_*.py`; the audit trail for license decisions is
`benchmarks/validation/CORPUS_SOURCING.md` and
`benchmarks/CORPUS_LICENSES.md`.

## Metrics And Report Fields

Validation reports are generated with:

```bash
uv run python -m benchmarks.validation_report benchmarks/.artifacts/runs/<run>
```

The current report schema is `validation-report-v2`. Reports include:

- run metadata, license lane, corpus provenance, validation boundary, validation scope, and machine-readable non-claims;
- comparison failure/warning/info counts;
- expected-value deviations for rows with acoustic references;
- aggregate expected-value statistics: bias, MAE, median absolute error, RMSE, max absolute error, missing counts, pass/fail counts, unchecked counts, and descriptive limits of agreement when a metric has at least 10 measured rows;
- PTDB-TUG pitch REF frame aggregates;
- synthetic voice-quality aggregate metrics and warning/confidence counts;
- warning expectation summaries for recording-stressor controls;
- metric-level evidence tiers.

Continuity tolerances are defined in `benchmarks/tolerances.py`; suite-specific
overrides are stored on the suite manifest. Reports must not use correlation as
a substitute for agreement/bias statistics.

## Reproduction Commands

Set up the repository:

```bash
make sync
```

Run repository hygiene checks:

```bash
uv run pytest -q
uv run ruff check src tests benchmarks
make docs
git diff --check
```

Run validation-evidence checks:

```bash
make bench-smoke
make bench-gold
```

Inspect the generated gold-standard report:

```bash
uv run python -m benchmarks.validation_report benchmarks/.artifacts/runs/<gold-run>
less benchmarks/.artifacts/runs/<gold-run>/validation-report.md
```

For a full public-seed run and comparison:

```bash
uv run python -m benchmarks.run --suite public-seed --json
uv run python -m benchmarks.compare against-baseline \
  benchmarks/.artifacts/runs/<public-run> \
  public-seed-v18-clean-provenance \
  --suite public-seed \
  --exit-nonzero-on-fail
uv run python -m benchmarks.validation_report benchmarks/.artifacts/runs/<public-run>
```

## Latest Local Artifacts

These are local-only run directories from the packet-preparation branch. They
are useful as handoff breadcrumbs, but reviewers should regenerate them on the
commit they are reviewing rather than treating the paths as durable artifacts.
Refresh this section whenever handing the packet to a reviewer.

| Command | Artifact | Status |
| --- | --- | --- |
| `benchmarks.run --suite public-seed` | `benchmarks/.artifacts/runs/20260508T200502Z-d9fd9ed` | Passed comparison: 69 files, 0 failures, 4 reviewed relation warnings. |
| `benchmarks.run --suite sustained-vowel` | `benchmarks/.artifacts/runs/20260508T200547Z-d9fd9ed` | Passed comparison: 10 files, 0 failures, 0 warnings. |
| `benchmarks.run --suite gold-standard` | `benchmarks/.artifacts/runs/20260508T200602Z-d9fd9ed` | Passed comparison: 49 files, 0 failures, 0 warnings. |

## Known Limits

- Pitch, formants, HNR, voice-quality fields, sibilants, and speaker similarity remain descriptive acoustic outputs.
- Current external acoustic anchors do not validate perception, listener ratings, clinical outcomes, or gender classification.
- SpAA-LAB formant rows are a small licensed reproducibility anchor, not a population formant reference.
- Synthetic formant and voice-quality rows are deterministic algorithm checks, not natural-speech validation.
- Warning-invariant controls verify cautioning behavior under constructed stressors; they do not repair recordings or prove robustness across all devices/codecs/rooms.
- Speaker similarity is a user-enrolled tracking cue only and is not speaker verification.
- Accent, dialect, L2, multilingual, device, and microphone diversity sweeps remain future work.

## Open Review Questions

1. Are the selected acoustic anchors and tolerances adequate for a v0.1 descriptive-audio claim?
2. Are the validation-report aggregate statistics sufficient for review, or should additional agreement plots/tables be required outside the repo?
3. Are the warning-invariant controls framed narrowly enough as measurement-quality cautions?
4. Which natural-speech voice-quality corpus should be prioritized next: PVQD, SVD, or a smaller private-local pilot?
5. What minimum evidence would be required before any future perceptual-correlation claim could be scoped?
6. Are there license or ODbL/DbCL concerns with the current expected-value/provenance-only PTDB-TUG use?

## Reviewer Checklist

- Confirm the report non-claims match the README, validation docs, API/dashboard copy, and release checklist.
- Run or inspect `make bench-gold` and confirm `validation-report-v2` contains aggregate expected-value statistics and machine-readable non-claims.
- Run or inspect `make bench-smoke` and confirm warning expectations remain green.
- Review `benchmarks/validation/CORPUS_SOURCING.md` and `benchmarks/CORPUS_LICENSES.md` for source/lane consistency.
- Review `benchmarks/tolerances.py` and suite manifest overrides for tolerance plausibility.
- Record any requested wording changes as acoustic-boundary issues, not as product validation approval.
