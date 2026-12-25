# Tube-truth corpus

`make bench-tube-truth` renders voices from a one-dimensional acoustic tube model whose
resonances are computed from the same tract that filtered the audio, runs saved analysis
on each render with the default `AnalysisConfig`, and tabulates the error. It answers a
question no recorded corpus can: how far a reported formant or dispersion is from the
resonance that produced the sound. Set `VOCAL_ANALYZER_DATA_DIR` and
`VOCAL_ANALYZER_CONFIG_DIR` to temporary directories before running. The run takes several
minutes; `TUBE_TRUTH_ARGS="--workers 6"` sets the worker count. Output goes to
`benchmarks/.artifacts/tube-truth/` (`tube-truth.json`, `tube-truth.md`, `wav/`).

[RESONANCE_TRUTH.md](RESONANCE_TRUTH.md) uses the same tube to check how each resonance reading moves
when the tract changes, along with two other ways of making a voice.

## Model

- `tube/tract.py`: a chain of cylindrical sections with yielding-wall, viscous and heat
  losses (Sondhi and Schroeter 1987), a parallel resistance-inductance lip radiation load
  (Flanagan 1972) and an optional glottal opening that loads the tract from below. The
  transfer function is glottal flow to lip flow. `resonances` finds its poles by Newton
  iteration, so truth is a frequency and a bandwidth per resonance and does not depend on
  any spectral estimator.
- `tube/source.py`: Liljencrants-Fant flow-derivative pulses set by `Rd` (Fant 1995), with
  per-cycle jitter and shimmer and aspiration noise gated by the open phase.
- `tube/shapes.py`: six parametric area functions (schwa, i, e, a, o, u) on a 17.5 cm
  tract. They are built from a back cavity, a front cavity, one constriction and a lip
  section; they are placed in each vowel's formant region and are not measured area
  functions. Shortening the tract from 17.5 to 12.5 cm (a factor of 1.40) raises F2–F4 by
  1.36–1.40 and F1 by 1.23–1.33: wall losses and the radiation load do not scale with
  length, and they act most on F1.
- `tube/render.py`: the source is generated at four times the output rate and filtered
  frame by frame in the frequency domain, so a static tract is filtered exactly and no
  resonance is warped by a digital filter design.
- `tube/corpus.py`: 600 static vowels (5 tract lengths 12.5–18.5 cm × 6 shapes × 10 pitches
  90–600 Hz × 2 voice qualities) and 40 speakers (5 lengths × 4 pitch levels × 2 qualities)
  who each say 4 fixed vowel sequences. The breathy quality has `Rd` 2.0, aspiration at
  −15 dB and a 0.03 cm² glottal opening; modal has `Rd` 0.9 and aspiration at −30 dB.

Checks in `tests/test_benchmarks/test_tube_*.py`: a lossless closed-open tube resonates at
odd quarter wavelengths within 0.01 %, a two-tube tract matches its closed-form
resonances, the radiation load lowers F1 by the textbook end correction, and the harmonics
of a rendered vowel equal source spectrum times transfer function within 0.1 dB.

## What the model leaves out

No nasal tract, no side branches (piriform sinuses), no consonants or frication, no
source-tract interaction beyond the fixed glottal opening, and plane waves only, which
holds below about 5 kHz. The error rates below apply to these synthetic sounds.
Recorded speech introduces additional sources of variation.

## Saved analysis on December 12, 2026

**Run** — `make bench-tube-truth` on the saved engine at `c65fcd9ab` (macOS arm64,
Python 3.11.14). All 760 renders completed. One breathy “ah” at 600 Hz on the 15.5 cm
tract lacked a dispersion reading. The dispersion count excludes it.

## Static vowel errors against known resonances

| Quality | F0 band (Hz) | Renders | Failed | F1 | F2 | F3 | F4 | Dispersion n | Dispersion |
|---|---|---|---|---|---|---|---|---|---|
| breathy | 90-160 | 90 | 0 | 3.9 (33.2) | 1.7 (30.5) | 0.8 (37.5) | 1.1 (28.8) | 90 | -0.6 (29.8) |
| breathy | 200-300 | 90 | 0 | 5.2 (21.4) | 1.5 (13.3) | 0.5 (3.5) | 0.6 (10.9) | 90 | +1.1 (20.1) |
| breathy | 350-600 | 120 | 0 | 17.9 (74.5) | 4.9 (36.8) | 1.2 (45.8) | 1.1 (38.2) | 119 | +0.1 (42.8) |
| modal | 90-160 | 90 | 0 | 2.1 (7.4) | 0.4 (4.0) | 0.5 (2.9) | 0.3 (6.3) | 90 | +0.1 (8.7) |
| modal | 200-300 | 90 | 0 | 5.2 (16.5) | 1.6 (5.9) | 1.0 (3.1) | 0.8 (3.8) | 90 | +0.1 (4.7) |
| modal | 350-600 | 120 | 0 | 12.6 (91.5) | 3.4 (35.0) | 2.3 (41.9) | 1.8 (34.8) | 120 | -0.8 (37.2) |

Formant cells show median absolute error in percent (95th percentile). Dispersion shows the median signed error in percent (95th percentile of absolute error), against the shipped dispersion formula applied to the true resonances.

## Sentence dispersion and tract scale

| Quality | F0 (Hz) | Speakers | Sentences | Scale slope | Within-speaker SD (%) | VTL minus true length (cm) |
|---|---|---|---|---|---|---|
| breathy | 110 | 5 | 20 | 0.34 | 2.7 | -0.60 |
| breathy | 165 | 5 | 20 | 0.65 | 5.3 | -0.96 |
| breathy | 220 | 5 | 20 | 0.76 | 4.7 | -1.12 |
| breathy | 300 | 5 | 20 | 0.88 | 2.5 | -1.36 |
| modal | 110 | 5 | 20 | 0.96 | 1.8 | -1.38 |
| modal | 165 | 5 | 20 | 0.97 | 2.1 | -1.34 |
| modal | 220 | 5 | 20 | 0.99 | 2.0 | -1.27 |
| modal | 300 | 5 | 20 | 1.02 | 2.0 | -1.17 |

Scale slope is the regression of log dispersion on log(17.5 cm / tract length) across speakers. A slope of 1.00 means that measured dispersion scales inversely with tract length.

- Of 599 measured static vowels, 87 had dispersion errors above 10%. In 56 of those
  cases the selected ceiling was at most 8% above the true F4. In 15 cases the measured
  F3 exceeded the true F3 by more than 25%. The shortest tract accounted for 40 of the 87.
- In the 106 renders with F0 above F1, the reported F1 was a median absolute 1.0% from F0
  and 32.4% from the true F1. The estimate often followed the first harmonic.
- The breathy 110 Hz sentences show the weakest response to tract length. Dispersion
  read 13–18% low at 12.5 cm and 4–20% high at 18.5 cm.
- Across sentence groups, median apparent tract length was 0.6–1.4 cm below physical
  length. The conversion assumes a uniform tube. These tracts vary in cross section.
