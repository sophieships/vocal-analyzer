# Perceptual Validation Methodology

Prepared 2026-06-02 for the Reception validation track.

## Scope

Perceptual models in this project are supervised regressions from acoustic
measurements to human listener ratings. A model is considered validated only
for the perceptual construct, population, rater group, corpus, and held-out
metric thresholds recorded with that model baseline.

The Phase 0 software is construct-neutral. It provides:

- A deterministic `AnalysisResult` feature vector schema.
- A dependency-light ridge baseline that can train, predict, and serialize
  without scikit-learn.
- Speaker-grouped cross-validation and held-out scoring with R2, MAE, and
  bootstrap confidence intervals.
- Optional dependency guards for heavier perception workflows
  (`uv sync --extra perception`).

## Feature Boundary

The feature vector exports acoustic measurements already produced by the
analyzer: F0 summaries, HNR, H1-H2 and corrected voice-quality measures, CPPS,
jitter, shimmer, LTAS tilt measures, and whole-recording plus per-vowel formant
summaries.

Whole-recording formants remain the continuity baseline for history,
benchmarks, and comparisons. Per-vowel formants are additive features and must
not replace whole-recording fields in validation reports unless a later
baseline explicitly proves that change.

Missing acoustic fields are encoded as `NaN` in the feature vector and imputed
from training-set feature means by the ridge baseline. Perceptual targets must
be finite; missing human labels are filtered before training. Feature columns
that are entirely missing in the training split are rejected rather than
imputed to a synthetic value.

## Split Discipline

Every validation split that estimates generalization must be grouped by
speaker, recording owner, or the closest available speaker identifier. A single
speaker must never appear in both train and held-out rows for the same score.

Reports must name:

- The grouping key.
- The random seed.
- The target names and rating scale.
- The number of speakers and recordings.
- R2 and MAE with bootstrap confidence intervals.
- Any pre-registered bless thresholds.

## Evidence Tiers

Validated voice-quality perception can become `externally_validated` only when
the model is pinned to a registry baseline trained and scored against an
external human-rated corpus such as PVQD, with clean provenance and a fresh-run
compare gate.

In this project, `externally_validated` for PVQD voice quality means the
supervised targets come from a published external human-rating corpus and the
reported scores use speaker-grouped PVQD-internal held-out/CV splits. It does
not mean cross-corpus validation on a second independent voice-quality corpus;
that stronger claim must be named separately if added later.

Perceived-gender modeling remains `experimental` until there is a blessed model
trained on consented perceived-gender ratings, with rater reliability floors and
held-out uncertainty recorded. The product must not surface a perceived-gender
score, percent feminine/masculine, or equivalent listener verdict without that
blessed model and uncertainty. The runtime gate lives in
`vocal_analyzer.perception.gender`; until the artifact is blessed it returns an
unavailable status with no score, label, probability, or classification fields.

The local blind listening-test platform follows the study, consent, and data
governance boundary in
[`docs/design/perceived-gender-study-protocol.md`](perceived-gender-study-protocol.md).
Its opt-in community validation mode limits session length, balances rating
stimuli by manifest `metadata.sampling_bucket`, hashes the browser-local
participant token, and rate-limits repeat tasks locally.

## Rater Groups

Rater identity can change the perceptual answer. Gender-perception studies
therefore model and report rater groups separately when data supports it,
including trans/nonbinary and cis listener groups. Pooled reports are allowed
only as summaries; they do not erase per-group held-out scores or reliability.

The rater-aware validation helper normalizes rater cohorts into `cis`,
`trans_nonbinary`, or `unspecified`, then runs speaker-grouped validation for
the pooled table and every cohort with enough speaker groups. Undersized
cohorts are reported as skipped rather than folded silently into the pooled
score.

## Reliability

For human rating datasets, validation reports should include inter-rater and,
when repeated items exist, intra-rater reliability. The modeling pipeline can be
dry-run with synthetic targets, but synthetic reports must be labeled as
synthetic and cannot raise an evidence tier.

The first reliability implementation reports ICC(2,1), interval
Krippendorff alpha, and mean absolute within-rater repeat difference. ICC uses
complete item rows; Krippendorff alpha tolerates missing item/rater cells.
Repeated ratings by the same rater for the same item are averaged for inter-
rater scoring and used directly for the intra-rater repeat score.

The synthetic perceived-gender dry run in
`benchmarks/perception/simulated_gender_ratings.py` exists only to exercise the
pipeline. It creates simulated speaker/rater rows, runs pooled and rater-group
cross-validation, and computes reliability. Its report is always
`synthetic_dry_run_only` and does not validate perceived-gender predictions.
`benchmarks/perception/gender_perception_gate.py` is the blessing gate for a
future real report; it blocks synthetic reports and any report below the
pre-registered rating-count, speaker-count, rater-count, reliability, or
held-out MAE floors.
