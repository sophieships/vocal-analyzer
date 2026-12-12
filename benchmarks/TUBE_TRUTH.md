# Tube-truth corpus

`make bench-tube-truth` renders voices from a one-dimensional acoustic tube model whose
resonances are computed from the same tract that filtered the audio, runs saved analysis
on each render with the default `AnalysisConfig`, and tabulates the error. It answers a
question no recorded corpus can: how far a reported formant or dispersion is from the
resonance that produced the sound. Set `VOCAL_ANALYZER_DATA_DIR` and
`VOCAL_ANALYZER_CONFIG_DIR` to temporary directories before running. The run takes several
minutes; `TUBE_TRUTH_ARGS="--workers 6"` sets the worker count. Output goes to
`benchmarks/.artifacts/tube-truth/` (`tube-truth.json`, `tube-truth.md`, `wav/`).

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
holds below about 5 kHz. Errors measured here are a lower bound on errors on recorded
speech: every difficulty in the corpus exists in real voices, and real voices add more.

## Result at `fa5f8bca6` (one deterministic run, macOS arm64, parselmouth 0.4.7)

Static vowels, error against the tract's true resonances. Formant cells are median
absolute error in percent (95th percentile); dispersion is median signed error in percent
(95th percentile of absolute error), against the shipped dispersion formula applied to the
true resonances.

**Run** — `make bench-tube-truth` (synthetic acoustic tube corpus) at `fa5f8bca6` (run date unknown). Numbers last changed on 2026-11-14 in `8d8133ed`.

| Quality | F0 band (Hz) | Renders | F1 | F2 | F3 | F4 | Dispersion |
|---|---|---|---|---|---|---|---|
| modal | 90-160 | 90 | 1.9 (6.7) | 0.4 (4.3) | 0.4 (2.3) | 0.4 (2.4) | +0.2 (4.4) |
| modal | 200-300 | 90 | 4.4 (18.1) | 1.4 (6.1) | 1.1 (3.7) | 0.7 (2.7) | +0.3 (3.4) |
| modal | 350-600 | 120 | 11.5 (88.9) | 3.5 (36.3) | 2.3 (40.1) | 1.7 (35.0) | -1.2 (32.8) |
| breathy | 90-160 | 90 | 4.0 (35.0) | 1.8 (29.8) | 0.8 (37.6) | 0.9 (28.8) | -0.4 (32.4) |
| breathy | 200-300 | 90 | 5.0 (23.6) | 1.7 (19.8) | 0.8 (4.9) | 0.4 (16.3) | +1.1 (27.3) |
| breathy | 350-600 | 120 | 18.4 (75.2) | 4.9 (39.3) | 1.3 (41.2) | 1.0 (37.9) | +0.5 (41.6) |

Sentences. Scale slope is the regression of log dispersion on log(17.5 cm / tract length)
across the five speakers of a row; 1.00 means a 10 % shorter tract reads 10 % higher.

**Run** — `make bench-tube-truth` (synthetic acoustic tube corpus) at `fa5f8bca6` (run date unknown). Numbers last changed on 2026-11-14 in `8d8133ed`.

| Quality | F0 (Hz) | Scale slope | Within-speaker SD (%) | VTL minus true length (cm) |
|---|---|---|---|---|
| modal | 110 | 0.95 | 2.0 | -1.37 |
| modal | 165 | 0.96 | 1.9 | -1.48 |
| modal | 220 | 0.99 | 1.8 | -1.34 |
| modal | 300 | 1.04 | 1.9 | -1.04 |
| breathy | 110 | 0.18 | 7.8 | -0.60 |
| breathy | 165 | 0.75 | 3.0 | -0.90 |
| breathy | 220 | 0.83 | 2.1 | -1.17 |
| breathy | 300 | 0.87 | 2.2 | -1.37 |

What the rows show:

- The typical error is small and the tail is large. 79 of 600 static renders read
  dispersion more than 10 % from truth. In 50 of them the selected formant ceiling sits
  within 8 % of the true F4 or below it, which pulls F4 down; in 15 a formant is skipped
  and F3 reads more than 25 % high. 39 of the 79 are on the 12.5 cm tract.
- When F0 is above F1 (106 renders), reported F1 sits a median 1.2 % from F0 and a median
  32.7 % from the true F1: it reports the first harmonic.
- The breathy 110 Hz sentence row fails as a scale: the ceiling stays at 4,500–5,250 Hz
  for the two shortest tracts, whose true F4 is 4,600–5,200 Hz, so their dispersion reads
  10–18 % low, and one 18.5 cm sentence selects a 6,500 Hz ceiling and reads 53 % high.
- VTL reads 0.6–1.5 cm below the tract's physical length. Part of that is expected: the
  dispersion formula assumes a uniform tube and these tracts are not uniform.
