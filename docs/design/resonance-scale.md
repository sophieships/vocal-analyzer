# Resonance scale

`resonance_scale` is a second resonance estimate beside formant dispersion, which stays
the canonical resonance field. Practice's Take settings panel shows the streaming live
connected-speech scale; saved Recordings (All measurements), Progress (when recordings
carry a scale), and Compare also show saved `resonance_scale` as a dimensionless ratio
and percent delta with explicit withholding notes and no target band or Hz/cm conversion.

## Estimator

Every 10 ms voiced frame with at least six harmonics between 150 and 5,500 Hz contributes the
harmonic levels from the 16 kHz sound. The Rust batch kernel fits them against the
64 envelope templates in `engine/artifacts/resonance_scale_templates_v1.json` (LibriSpeech
dev-clean, 40 speakers; `make bench-resonance-scale-train`) with each frame's gain and tilt
free. Frame pitch is rounded to a quarter of a grid bin (0.36 %), so frames of equal pitch
share their template samples; a constant-pitch recording can read up to 0.18 % off. `scale`
is the ratio of the recording's resonances to the training speakers' geometric mean, found
among shifts within a factor of 2**0.5 either way. `interval_low` and `interval_high` are its
95 % interval from resampling 50-frame blocks, `voiced_s` the usable voiced time, `fit_rms_db`
the RMS residual at the estimate, and `template_variety` the effective number of templates
used. Above 6,000 usable frames (60 s) the fit uses 6,000 evenly spaced frames; `voiced_s`
still counts them all.

The scale is an estimate of that ratio: on synthetic tube sentences a change of tract length
reads 0.82–0.93 of its size, and noise and narrow speech content move it
([benchmarks/RESONANCE_SCALE.md](../../benchmarks/RESONANCE_SCALE.md)).

## When it is withheld

The block is absent below 16 kHz (`metric_evidence["resonance_scale"]` reason
`sample_rate_below_16khz`), below 300 usable frames (`too_few_voiced_frames`), when the best
shift is the edge of the range (`scale_out_of_range`), when `template_variety` is under 6.5
(`too_little_sound_variety`: a sustained vowel or a few static sounds, where the scale follows
the sound and not the speaker), and when the summed cost curve has a close second minimum
(`competing_scale_minimum`). The reasons are checked in that order and the first that applies
is stored.

The second-minimum rule (`rust/crates/vocal-core/src/resonance_scale.rs`) reads the curve of summed
costs over the 49 shifts, as the engine sums them in 32-bit floats. Its depth is the maximum minus the arg-min's cost;
its competitor is the lowest local minimum (lower than both neighbors, an end point lower
than its one neighbor, a run of equal costs counted once) at least 8 bins (a ratio of 1.12)
from the arg-min; its margin is the competitor's cost above the arg-min's as a share of the
depth, 1.0 with no competitor. The scale is withheld when the margin is under 0.3. On known
formant changes of 40 held-out speakers this withheld 1 of 236 readings, a wrong one, and on
23 recordings of one speaker 7 of 14 wrong readings and 7 of 61 good ones
([benchmarks/RESONANCE_SCALE_CHECKS.md](../../benchmarks/RESONANCE_SCALE_CHECKS.md)). The
threshold is provisional: 0.1 to 0.4 gave the same result on the held-out speakers. In the current saved analysis, 455 of
480 two-utterance recordings, 238 of 240 four-utterance recordings and all 120
eight-utterance recordings yielded a reading. These counts include all reasons for
withholding a result. On the
synthetic tube voices it also withholds modal long-tract voices whose readings were in order
([benchmarks/RESONANCE_SCALE.md](../../benchmarks/RESONANCE_SCALE.md)). The statistic sees
strict minima only, so a second-best region without a strict minimum (a shoulder) reads 1.0,
and one very high cost elsewhere on the curve lowers every margin.

## Method versions

The six fields are version `"3"` under exact paths (`resonance_scale.scale` and so on).
The probabilistic pitch contour changes the voiced frames and their harmonic frequencies.
Version 2 introduced the second-minimum rule. Version `"1"` (15 Nov 2026) had no such rule, so a stored version 1
scale may come from a curve the current engine withholds; a scale the rule keeps has the same
value under versions 1 and 2. A new template set changes the numbers and bumps the versions.
