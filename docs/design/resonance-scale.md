# Resonance scale

`resonance_scale` (#1477) is a second resonance estimate beside formant dispersion, which stays
the canonical resonance field. No page shows it.

## Estimator

Every 10 ms voiced frame with at least six harmonics between 150 and 5,500 Hz contributes the
harmonic levels from the 16 kHz sound. `engine/resonance_scale.py` fits them against the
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
shift is the edge of the range (`scale_out_of_range`), and when `template_variety` is under 6.5
(`too_little_sound_variety`: a sustained vowel or a few static sounds, where the scale follows
the sound and not the speaker).

## Method versions

The six fields are version `"1"` under exact paths (`resonance_scale.scale` and so on). A new
template set changes the numbers and bumps the versions.
