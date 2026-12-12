# Perceptual model methodology

How perceptual models are trained and validated. The evidence tiers themselves are in
[validation.md](validation.md).

A perceptual model is a supervised regression from acoustic measurements to human
listener ratings, validated only for the construct, population, rater group, corpus
and held-out thresholds recorded with its baseline. The feature vector
(`perception/`) exports measurements the analyzer already produces: F0 summaries,
HNR, H1-H2 and corrected voice-quality measures, CPPS, jitter, shimmer, LTAS
measures and whole-recording plus per-vowel formant summaries. Per-vowel features
never replace whole-recording fields. Missing acoustic fields are `NaN` and imputed
from training-set means; a feature column missing from the whole training split is
rejected, and so is a training table with any row missing its human ratings.

Every split that estimates generalization is grouped by speaker (or the closest
identifier), so no speaker is in both training and held-out rows. Reports give the
target names, the corpus and held-out file counts, the cross-validation groups, R2 and
MAE with bootstrap confidence intervals, and the bless thresholds; the PVQD training
code groups by PVQD file ID and uses random seed 0 by default. A model reaches the externally validated perception tier only when it is
pinned to a registry baseline trained and scored on an external human-rated corpus,
with clean provenance and a fresh-run compare gate.

## PVQD perception v4

The [training report](../benchmarks/perception/pvqd_voice_quality_v4_report.json)
uses all 296 rated sentence recordings in manifest order, one file ID per
speaker group. The saved Rust estimators supply acoustic measurements at
16 kHz with automatic formant-ceiling search. The model pins each nested
whole-recording measurement separately, including F4 and voiced frame count.
The range feature still uses the extrema. The two rate features also pin
recording duration. The runtime refuses incompatible methods.

The Rust pitch decoder found no voiced frames for PT008 and PT118. Both
contribute measured voicing fraction, HNR, CPPS and LTAS. Unavailable
pitch-dependent features enter as missing, with means estimated on each
training split. The app still rejects unvoiced recordings. Six recordings
triggered the reduced-order search and none adopted the F4 refit.
The [corridor-on baseline](../benchmarks/baselines/public/pvqd-pilot-corridor-on-v4-rust/comparison.json)
covers all 296 recordings. The runtime returned predictions for 274,
withheld 20 for low signal quality and rejected the two unvoiced inputs.

With seed 0 and ridge penalty 1, each of five folds held out disjoint
speaker groups. Pooled out-of-fold MAE was 10.936 and R² was 0.527.
The separate 80/20 split trained on 236 groups and scored 60, with no
shared groups. The table compares the published v3 report with v4 on this
split. Spearman ρ uses the unrounded held-out predictions and mean ranks
for ties. The macro row averages the four target scores.

| CAPE-V | v3 MAE | v4 MAE | v3 R² | v4 R² | v4 ρ |
| --- | ---: | ---: | ---: | ---: | ---: |
| Severity | 13.126 | 13.731 | 0.563 | 0.546 | 0.730 |
| Roughness | 8.734 | 9.370 | 0.481 | 0.359 | 0.620 |
| Breathiness | 12.063 | 11.344 | 0.535 | 0.579 | 0.784 |
| Strain | 10.327 | 10.634 | 0.560 | 0.479 | 0.658 |
| Macro | 11.062 | 11.270 | 0.535 | 0.491 | 0.698 |

For Roughness, the held-out 95% bootstrap intervals were 7.177–11.613
for MAE and 0.058–0.563 for R². These intervals condition on the 60
held-out groups. To measure sensitivity to the split, we refit v4 on
100 grouped 80/20 splits (seeds 0–99). The 5th to 95th percentiles of
R² ranged from 0.170 to 0.621. The pooled five-fold R² was 0.386.

The v3 to v4 comparison includes the pitch tracker change and changes
to other estimators. Replacing only the 14 pitch features with the
[archived v3 summaries](../benchmarks/baselines/public/pvqd-rated-corridor-on-v1-perception-v3/results.json)
and refitting on seed 0 gave Roughness MAE 9.864 and R² 0.373. The other
features still used v4 voicing decisions, so this check cannot isolate
the full effect of the pitch tracker.

The release gates require at least 296 files, macro MAE at most 25 and
each target MAE at most 35 on the 0–100 scale. R² and Spearman ρ have
no release thresholds. The report includes 1,000-resample bootstrap
intervals for MAE and R². The shipped fit uses all 296 recordings.

To reproduce the artifact, run `make bench BENCH_ARGS="--suite pvqd-pilot --corridor on"`
and pass its run directory to
`uv run --extra perception python -m benchmarks.perception.pvqd_voice_quality RUN_DIR`.
The normalized baseline omits per-vowel evidence needed for training.
