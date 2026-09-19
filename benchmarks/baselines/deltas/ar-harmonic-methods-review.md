# Harmonic method revision review (#526–528)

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
sign illustrated in issue #526. The paper's formula and independent filter
response, rather than that illustrative number, define the reference.

## Per-suite extraction review

Runs were made on the initial uncommitted harmonic implementation (metadata
records dirty `ec2eb5c5`), before method-version persistence/model gating was
added. Their acoustic implementation was subsequently committed as
`75327d34`; they must not be represented as clean-commit final-engine runs.
Comparisons below use the clean-provenance baselines, not the older baseline
versions recorded by the initial run metadata. Deltas are new minus baseline,
in dB; min/median/max describe paired finite values.

| Suite | Successful rows | Corrected H1–H2 delta | H1–A3 delta | Retired residual |
| --- | ---: | --- | --- | --- |
| sustained-vowel / v15-clean-provenance | 10/10 | −8.20 / +3.42 / +5.61 | −44.81 / −13.49 / −4.71 | null in all 10 |
| gold-standard / v0.5-clean-provenance | 49/49 | −13.40 / +2.79 / +15.20 | −44.81 / −14.47 / −0.39 | null in all 49 |

Run identifiers: `20260919T182111Z-ec2eb5c5` (sustained-vowel) and
`20260919T182132Z-ec2eb5c5` (gold-standard). Both have empty failures.json.
Raw H1–H2 and CPPS are exactly unchanged on every paired row in both suites.
The large H1–A3 shifts are consistent with the signed correction above and
are not baseline noise. No baseline was blessed.

The historical residual field remains readable, but no new residual is
computed (owner-approved option 3). The experimental frame helper no longer
feeds a production summary; its own-F0/local-formant contract is tested
separately. Existing normalized baselines cannot establish population validity
for either the corrected measurements or the retired residual.

## Perception model boundary

The installed PVQD v1 artifact's training inputs predate these methods.
Runtime predictions on changed harmonic method versions are unavailable with
`incompatible_model` evidence. Its population validation must not transfer
silently. The current 39-field vector includes three changed harmonic inputs
but no sibilant inputs. A new model evaluation must use the complete rated
cohort and explicitly document the retired (all-missing) residual feature;
partial-corpus results cannot authorize a replacement production artifact.
