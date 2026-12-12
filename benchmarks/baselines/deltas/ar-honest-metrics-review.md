# Honest metric policy review

This is a policy replay of the registry-pinned normalized result payloads at
`7ef0a179`, not a fresh acoustic benchmark run or a baseline blessing. Each
stored result was deserialized and passed through the new PVQD eligibility
policy; the preferred ladder was independently evaluated against its retained
raw/corrected fields. No committed baseline was modified.

**Run** — metric-policy replay (gold-standard, PVQD, public-seed and sustained-vowel) at `7ef0a179` (run date and command unknown). Numbers last changed on 2026-09-19 in `6176cf56`.

| Suite / pinned baseline | Rows | Preferred selection changes | PVQD replay |
| --- | ---: | --- | --- |
| gold-standard / v0.5-clean-provenance | 49 | 49 residual H1 → H1-A3 | 49 insufficient features |
| pvqd-pilot / pvqd-rated-v0.1 | 296 | 296 residual H1 → H1-A3 | 288 experimental predictions; 8 low signal quality |
| public-seed / v18-clean-provenance | 69 | 68 residual H1 → H1-A3; 1 unchanged | 69 insufficient features |
| sustained-vowel / v15-clean-provenance | 10 | 10 residual H1 → H1-A3 | 10 insufficient features |

All 424 stored HNR values are finite and nonzero. The unavailable-HNR fix has
no deterministic numeric transformation to apply to those payloads. Fresh
extraction is needed to assess any previously undefined harmonicity frames;
zero values must never be mechanically rewritten as null because zero is a
valid measurement.

The older acoustic baselines lack required perturbation features, so their
PVQD refusal counts reflect stored feature availability, not the eligibility
of newly analyzed recordings. The PVQD baseline's accepted rows contain
missing optional features, so their evidence is downgraded to experimental.
These are expected policy differences, not evidence that score changes are
scientifically validated.

A dedicated follow-up must run each suite on the integrated engine, inspect
its per-entry changes (including summary/insight changes and metric evidence),
and bless only reviewed changes. The simultaneous correction and residual
retirement work changes feature semantics and requires its own compatible
model evidence; this replay cannot certify that model or substitute for its
retraining/evaluation.
