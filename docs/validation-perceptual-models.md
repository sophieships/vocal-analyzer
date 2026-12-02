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
