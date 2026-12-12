# Harmonic method revision review

## Independent mathematical check

The implementation follows the signed, DC-normalized conjugate-pole response
in Iseli, Shue & Alwan (2007), equation 1 and appendix A4–A5:
https://www.seas.ucla.edu/spapl/paper/Iseli_JASA_07.pdf
Tests independently construct the conjugate-pole polynomial and compare its
complex transfer-function magnitude across frequencies, bandwidths and sample
rates. Synthetic source/filter fixtures also recover the original source
amplitude. These are mathematical validation, not accuracy validation of
estimated formant locations or bandwidths.

The response can be **negative** above a formant. It must not be clipped to
zero or interpreted as a positive-only peak boost. On the repository CMU SLT
fixture at 16 kHz, current median F/B estimates give corrections of +0.881 and
+0.109 dB at H1=188.8 Hz, +4.158 and +0.442 dB at H2=377.6 Hz, and −26.674,
−5.393 and +23.994 dB at A3=3020.8 Hz (F1/F2/F3 respectively). The resulting
corrected H1–H2 is 8.38 dB and H1–A3 is 21.06 dB. The large negative
lower-formant terms explain why the H1–A3 change need not have the positive
sign of the example that prompted this revision. The paper's formula and independent filter
response, rather than that illustrative number, define the reference.

## Per-suite extraction review

Runs were made on the initial uncommitted harmonic implementation (metadata
records dirty `7ef0a179`), before method-version persistence/model gating was
added. Their acoustic implementation was subsequently committed as
`202ce22f`; they must not be represented as clean-commit final-engine runs.
Comparisons below use the clean-provenance baselines, not the older baseline
versions recorded by the initial run metadata. Deltas are new minus baseline,
in dB; min/median/max describe paired finite values. Every H1–A3 delta reported
here, including the 44.1 kHz PVQD and 22.05 kHz Thorsten rows, was produced with
the correction evaluated at each recording's native sample rate, before it was
fixed to the 16 kHz canonical rate.

**Runs** — `benchmarks.run` (sustained-vowel and gold-standard, dirty `7ef0a179`; public-seed, `be46a117`) on 2026-09-19, compared with the clean-provenance baselines.

| Suite | Successful rows | Corrected H1–H2 delta | H1–A3 delta | Retired residual |
| --- | ---: | --- | --- | --- |
| sustained-vowel / v15-clean-provenance | 10/10 | −8.20 / +3.42 / +5.61 | −44.81 / −13.49 / −4.71 | null in all 10 |
| gold-standard / v0.5-clean-provenance | 49/49 | −13.40 / +2.79 / +15.20 | −44.81 / −14.47 / −0.39 | null in all 49 |
| public-seed / v18-clean-provenance | 73/73 (69 baseline IDs) | +0.75 / +3.69 / +11.14 | −27.58 / −17.81 / −10.40 | null in all 69 paired rows |

Run identifiers: `20260919T182111Z-7ef0a179` (sustained-vowel) and
`20260919T182132Z-7ef0a179` (gold-standard). Both have empty failures.json.
Raw H1–H2 and CPPS are exactly unchanged on every paired row in both suites.
The large H1–A3 shifts are consistent with the signed correction above and
are not baseline noise. No baseline was blessed.

The historical residual field remains readable, but no new residual is
computed (owner-approved option 3). The experimental frame helper no longer
feeds a production summary; its own-F0/local-formant contract is tested
separately. Existing normalized baselines cannot establish population validity
for either the corrected measurements or the retired residual.

The public-seed run `20260919T194152Z-be46a117` completed on clean commit
`be46a117` with zero failures after one upstream HTTP 500 retry. Of 69 paired
rows, 68 have finite harmonic measurements; the silent control remains null.
Raw H1–H2 and CPPS are exactly unchanged on all 68 finite pairs. Four controls
(mu-law, mild/heavy room, stereo offset) have no rows in the older pinned
baseline and are not included in numerical drift claims. This full run includes
method-version persistence and model incompatibility gating.

## Perception model boundary

The installed PVQD v1 artifact's training inputs predate these methods.
Runtime predictions on changed harmonic method versions are unavailable with
`incompatible_model` evidence. Its population validation must not transfer
silently. The current 39-field vector includes three changed harmonic inputs
but no sibilant inputs. A new model evaluation must use the complete rated
cohort and explicitly document the retired (all-missing) residual feature;
partial-corpus results cannot authorize a replacement production artifact.

## Full PVQD evaluation

The full rated cohort completed: **296/296, zero failures**, run
`20260919T192611Z-ab8209c7`. The run started with uncommitted method-version and
model-gating work (subsequently committed as `6991c954`); metadata records that
dirty state. The harmonic extraction itself is unchanged from `202ce22f`.
Corrected H1–H2 deltas are −19.99 / +3.625 / +12.08 dB and H1–A3 deltas are
−43.68 / −24.105 / −5.84 dB (min/median/max). Raw H1–H2 and CPPS are exactly
unchanged on all 296 pairs; the residual is absent on every new row.

[Machine-readable evaluation](ar-harmonics-pvqd-evaluation.json) records the
input hashes, complete scores, bootstrap intervals, feature names and split
parameters. Rows are aligned in the pinned baseline order by entry ID and
mapped to published CAPE-V targets. A grouped 80/20 split uses the existing
file-identifier grouping, random seed 0, ridge alpha 1, and 1,000 bootstrap
iterations; 60 files are held out. This does not establish independence of
speakers beyond what the existing file identifiers represent.

The normalized historical baseline omits all three per-vowel evidence
features, so it cannot exactly reconstruct the original 39-feature training
matrix. For a controlled harmonic comparison, the reference matrix retains
the fresh extraction's unchanged features and replaces **only** corrected
H1–H2, H1–A3 and residual H1 with their pinned historical values. The reference
is explicitly counterfactual, not a claimed rerun of the original artifact's
validation. Raw baseline-to-fresh differences also include +0.1 Hz formant
dispersion on 36 rows and −0.01 cm VTL on five rows; these are held fixed
between the counterfactual and new-input matrices, so they cannot explain the
paired model difference. They are not fixed or reblessed by this change.

**Run** — harmonic feature evaluation (PVQD; input from `benchmarks.run` on 2026-09-19 at dirty `ab8209c7`). Evaluation command and revision unrecorded. Numbers last changed on 2026-09-19 in `45799000`.

| Same held-out 60 files | Macro MAE | Macro R² |
| --- | ---: | ---: |
| Ridge trained on counterfactual old methods, evaluated on those methods | 11.5056 | 0.4832 |
| Same fitted ridge, evaluated on changed inputs | 13.9465 | 0.1756 |
| Experimental ridge retrained on 38 new-method features | 11.3122 | 0.4979 |

The candidate drops the retired residual column: it is entirely missing, and
the existing training code correctly refuses to invent a training mean for
an all-missing feature. Five-fold cross-validation across all 296 files gives
macro MAE 10.9461 and R² 0.4036. These are evaluation results for a proposed
38-feature schema, not a packaged 39-feature replacement artifact.

A separate probe applies the **installed** v1 artifact to the complete cohort:
MAE changes from 9.1504 on the reference matrix to 11.0620 on new inputs. That
cohort includes its training data, so those two values are descriptive input
shift evidence, **not held-out accuracy**.

The score degradation supports retaining `incompatible_model` refusal.
No runtime artifact, feature schema, or benchmark baseline is promoted here.
A future model release must explicitly adopt the 38-feature schema, persist
its measurement-method compatibility, and review eligibility/protocol limits
before replacing the installed artifact. Per-suite baseline blessing remains
a separate, reviewed change on the integrated engine.
