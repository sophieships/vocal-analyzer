# OPENGLOT I–IV voice-quality validation

OPENGLOT was published in *Speech Communication* (2019), DOI
[10.1016/j.specom.2019.01.005](https://doi.org/10.1016/j.specom.2019.01.005).
The [download page](https://research.spa.aalto.fi/projects/openglot/) grants
research use with citation and offers direct ZIP downloads. Public
redistribution of the recordings and source tables remains unverified.
This suite uses the research-local lane and keeps source media and per-clip
results in local files. The default public lanes and their baselines are separate.
See [Corpus Sourcing](CORPUS_SOURCING.md).

## Reproduce the tables

```sh
make bench-openglot
```

The first run downloads five ZIPs (183 MB total) into
`benchmarks/.cache/downloads/`. The [adapter](openglot.py) pins the SHA-256 of
each release. The suite verifies the ZIPs on both cold and warm runs and reads
only the selected WAV members into memory. It writes `tables.md` and a versioned
`rows.json` under `benchmarks/.artifacts/openglot/`. Use
`OPENGLOT_ARGS="--output /path/to/results"` to set the output directory.

**Run unknown** — `make bench-openglot` (OPENGLOT I–IV corpus inventory). Numbers last changed on 2026-11-20 in `efc209b6`.

| Repository | Pressure clips | Native rate | Channel roles and analysis scope |
| --- | ---: | ---: | --- |
| I | 336 | 8 kHz | Channel 1 is synthetic pressure and channel 2 is modeled glottal flow. Six vowels, four phonation types and 14 F0 settings from 100 to 360 Hz. |
| II | 96 | 44.1 kHz | Channels 1, 2 and 3 are modeled radiated pressure, glottal flow and glottal area. Includes both models and all three adduction levels. Segment D (0.70–0.90 s) holds F0 and adduction steady. |
| III | 287 | 44.1 kHz | Channel 1 is mouth pressure and channel 2 is the LF drive reference. Filenames define 41 F0 settings from 100 to 500 Hz. The archive records no phonation categories for these clips. |
| IV | 60 | 44.1 kHz | Separate mono pressure and EGG WAVs and an AVI per clip. The EGG and video are indexed as companions. Analysis reads the pressure WAV. Source-flow agreement is unavailable. |

The delivered filenames take precedence over the advertised count for I
and the range printed in the III README. II's female model filenames encode
175, 196, 220 and 294 Hz. III WAVs use 24-bit PCM. IV's EGG files are WAVs.
The synchronization bounds for IV are ±0.5 ms between video and EGG and
±0.08 ms between microphone and EGG. The suite computes no cycle-aligned
IV measurements.

## Source convention

For pressure-domain harmonic measurements, the OPENGLOT comparison uses
**differentiated glottal flow** as its source convention, following
[COVAREP's source H1–H2 implementation](https://raw.githubusercontent.com/covarep/covarep/master/glottalsource/get_vq_params.m).
The source projection multiplies each flow harmonic magnitude by its frequency.
This lowers H1–H2 by `20 log10(2)` (6.02 dB) relative to flow. The report
retains the flow-domain difference and measures the pressure-minus-source
H1–H2 difference directly on each pair so the estimated formant correction
can be checked against the observed transfer. This convention defines a
comparison target and sets no pass/fail tolerance.

Only repositories I and II are scored against the source. Repository III's
second channel swings by tens of decibels of flow-domain H1–H2 as F0 changes
(see the results below), which a glottal source cannot do, so III stays out
of the agreement table and the pooled rows.

H1*–A3* is not scored. The Iseli correction removes F1 and F2 from H1 and F1 to F3 from A3,
and leaves the boost from the other formants, so corrected H1*–A3* and the
source's H1–A3 differ by that residual even when the harmonics are read correctly.
In repository I the benchmark's Burg call (4 kHz ceiling, five formants)
also labels F2 as F3 on the 100 Hz clips, so A3 is read near F2. Scoring
H1*–A3* needs the known vocal tract to remove the residual.

The CPPS, HNR and tilt rows use the known source as a same-method control. They describe
periodicity and spectral changes through each tract and sample-rate path.

## Measurements

- These short clips exercise the shipped acoustic extractors directly.
  The application ingest minimum is 1 s. The application also skips harmonic
  correction at 8 kHz. The I diagnostic uses a Burg ceiling of 4 kHz to
  measure correction in-band. Its 4 kHz Nyquist cannot cover the upper
  Hammarberg or alpha-ratio band, which extends to 5 kHz.
- Pressure analysis uses the analyzer's adaptive pitch and formant methods.
  For I–III the benchmark measures F0 on the native-rate source within ±20%
  of the filename F0. It refines the strongest peak on a 0.1 Hz FFT grid with
  a quadratic fit to the log magnitudes. Both rate legs project mean-removed,
  Hann-windowed samples at the measured fundamental and its harmonics.
  The filename F0 remains the nominal grouping label.
- The [source convention](#source-convention)
  defines pressure-equivalent harmonics on the derivative. Raw and corrected
  H1–H2 errors use the same available pressure/source pairs. Observed transfer is the direct pressure
  projection minus the source derivative projection. Applied transfer is
  raw minus corrected H1–H2. The transfer MAE compares those two values.
- CPPS, HNR and LTAS descriptors on the recorded source describe how those
  same-method measurements change through the tract. The source HNR uses
  a fixed 75 Hz floor. The microphone HNR uses the analyzer's adaptive floor.
  CPPS summaries use the 60–330 Hz search band with a 0.0001 Hz tolerance at
  each boundary for F0 estimation. Paired clips require measured source F0,
  so a silent source stays out of paired CPPS summaries. IV uses microphone
  F0. Per-clip results retain the eligibility flag.
  LTAS slope fits from 100 Hz to the lower of 5,000 Hz and Nyquist. Aggregate
  pressure/source rows pool I and II within a common fit band, shown in the table.
- Production preprocessing converts 44.1 kHz to 16 kHz and preserves
  the 8 kHz input. It runs independently on pressure and source. The
  rate comparison counts clips with both measurements.

## Results for H1-family and CPPS references

One cache-only run of `make bench-openglot` measured 779 pressure clips with
the `openglot-source-v3` method; 432 of them, from I and II, are scored
against their source. The harmonic table uses the bench analysis rate
(8 kHz for I, 16 kHz for II–IV). Mean absolute errors compare pressure
readings with the differentiated source. The transfer column compares the
analyzer's correction with the transfer measured from the pair.

**Run unknown** — `make bench-openglot` (OPENGLOT I–IV, `openglot-source-v3`). Numbers last changed on 2026-11-20 in `08a930cc`.

| Repository | Matched pairs | Raw H1–H2 MAE (dB) | Corrected H1–H2 MAE (dB) | Transfer MAE (dB) |
| --- | ---: | ---: | ---: | ---: |
| I, linear synthetic | 336 | 7.86 | 4.80 | 4.48 |
| II, coupled model | 96 | 3.93 | 2.16 | 2.22 |
| I–II | 432 | 6.99 | 4.21 | 3.98 |

The corrected MAE measures how far the analyzer's formant-corrected H1*–H2*
lands from the source derivative's H1–H2 on the same clip. For I it depends
strongly on F0. At each F0 setting from 100 to 160 Hz, the corrected MAE for
each phonation was 0.30–2.26 dB. From 260 to 360 Hz it was 3.89–11.00 dB, and 7.91–10.86 dB
for normal phonation. The pooled 4.80 dB averages over all 14 F0 settings from 100 to 360 Hz. The cause
is not established. I's correction takes F1 and F2 from the same Burg call
that labels F2 as F3 on the 100 Hz clips, and that call's tracking at higher
F0 was not checked. The I diagnostic also corrects 8 kHz audio, which the
application never does.

For II's female model, corrected H1–H2 MAE was 2.20–3.18 dB across
the three adduction settings at 220 Hz and 1.87–4.85 dB at 294 Hz
(four vowels per setting).

On repository III, the second channel's flow-domain H1–H2 ranged from
−28.0 to +38.8 dB across F0 settings, and from −14.9 to +38.8 dB within the
female /i/ series alone. That is the reason III is not scored.

On the 336 pairs from I fit over 100–4,000 Hz, the median
pressure-minus-source LTAS slope was +4.12 dB/octave. On the 96 pairs
from II fit over 100–5,000 Hz it was +3.27 dB/octave.

The 44.1 kHz to 16 kHz pass moved median microphone H1–H2 by
0.45–0.49 dB for II and III, using the corrected field. The maximum
absolute shift in the matched source H1–H2 difference was 0.00 dB
across those two repositories. Across the 60 natural vowels in IV,
53 fell inside the CPPS search band, and the maximum paired CPPS shift
was 0.09 dB (median shift 0.00 dB). These rate deltas measure stability
on the same clips. They establish no external CPPS accuracy threshold.

`tables.md` expands these results by F0, phonation or adduction, and
signal role. Its IV table gives natural-vowel results by cohort,
phonation and pitch register. The voice-quality validation still to do includes
H1*–A3* against the known tract, connected speech and a numerical
reference for CPPS independent of the analyzer's implementation.
