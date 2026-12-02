# Band-edge tolerance

A headline value that sits close to a band edge can fall on either side of it when the
same recording is saved in another format. In one case a recording
scored 1167 Hz formant dispersion as WAV and 1188 Hz as MP3, and Studio's advice changed
because the feminine band starts at 1175 Hz. This page measures how far each headline
metric moves when nothing about the voice changes, and derives one tolerance per metric
from that spread. A value within the tolerance of a band edge cannot be placed on one
side of the edge with confidence.

## What was measured

Each recording is analyzed as its reference file and as six variants of the same audio.
The spread is the absolute difference `|variant - reference|` for each recording, metric
and variant.

| Variant | What changes |
|---|---|
| `reanalysis` | Nothing: the reference WAV analyzed a second time |
| `mp3-128k` | LAME MP3 at 128 kbps (ffmpeg `libmp3lame`), decoded by the analyzer's loader |
| `mp3-64k` | LAME MP3 at 64 kbps |
| `resample-48k` | Resampled to 48 kHz, the usual browser and device capture rate |
| `resample-22k` | Resampled to 22.05 kHz |
| `resample-16k` | Resampled to 16 kHz, the usual Bluetooth headset rate |

The headline metrics are the canonical default fields
([presentation-policy.md](presentation-policy.md#canonical-default-metric-per-family)):

| Metric | Result field | Band edges it is compared with |
|---|---|---|
| Median F0 | `pitch.median` | 155 Hz, 165 Hz |
| Formant dispersion | `formants.formant_dispersion_hz` | 1100 Hz, 1175 Hz |
| Expressiveness | `pitch.std_dev_semitones` | 3 ST, 6 ST |

**Corpus.** The 50 entries of the `public-seed` benchmark suite
(`benchmarks/manifest_public.py`), 11 speakers: CMU Arctic (16 utterances from bdl,
clb, rms and slt), RAVDESS (16 from actors 01 and 02 across emotions and intensities),
EmoV-DB (12 from bea, jenie, josh and sam) and Thorsten Voice (6). The reference file is
the suite's normalized mono WAV, then at 44.1 kHz (now 16 kHz). The derived controls of that suite are not
included; they are already transformed audio.

**Configuration.** Every analysis uses the default `AnalysisConfig()`, which is what the
app analyses with: preprocessing on and the formant ceiling search on. The pinned
benchmark configuration then turned both off. The first run used the ceiling
search on `main` at commit `a7800192` (re-run on `e4256c4e` with identical results),
before the formant corridor fix. After that fix merged the suite was run again on
`main` at `d26daaa0`; every figure below was reproduced exactly, so the tables hold for
both versions of the search.

**Environment.** macOS 27.0 on arm64, Python 3.14.2, Praat 6.1.38 through parselmouth
0.4.7, ffmpeg 7.1. Values are compared as the analysis result stores them, to one
decimal place.

**Reproduce.** `make bench-repeatability` runs `benchmarks/repeatability.py`, prints the
figures below (one table per result field, with an `unavailable` column that is zero
throughout this run) and writes per-recording values to `benchmarks/.artifacts/repeatability.json`.
It takes about a minute on a 12-core Mac with four worker processes. Add
`--no-ceiling-search` to the module command to repeat the run with the ceiling search off.

## Results

Absolute deltas against the reference WAV. `n` counts recordings where both sides
produced a value; no pair was unavailable.

### Median F0 (Hz)

**Run** — `make bench-repeatability` (public-seed, ceiling search on) at `a7800192`, reproduced at `e4256c4e` and `d26daaa0` (run dates unknown). Numbers first published on 2026-09-23 in `2551f754`.

| Variant | n | median | p90 | p95 | max |
|---|---:|---:|---:|---:|---:|
| reanalysis | 50 | 0.00 | 0.00 | 0.00 | 0.00 |
| mp3-128k | 50 | 0.30 | 1.03 | 1.77 | 2.80 |
| mp3-64k | 50 | 0.30 | 1.25 | 1.91 | 4.50 |
| resample-48k | 50 | 0.00 | 0.00 | 0.05 | 0.30 |
| resample-22k | 50 | 0.00 | 0.01 | 0.16 | 0.30 |
| resample-16k | 50 | 0.00 | 0.00 | 0.00 | 0.30 |
| all variants | 300 | 0.00 | 0.50 | 0.80 | 4.50 |

### Formant dispersion (Hz)

**Run** — `make bench-repeatability` (public-seed, ceiling search on) at `a7800192`, reproduced at `e4256c4e` and `d26daaa0` (run dates unknown). Numbers first published on 2026-09-23 in `2551f754`.

| Variant | n | median | p90 | p95 | max |
|---|---:|---:|---:|---:|---:|
| reanalysis | 50 | 0.00 | 0.00 | 0.00 | 0.00 |
| mp3-128k | 50 | 4.30 | 39.20 | 49.85 | 201.80 |
| mp3-64k | 50 | 6.35 | 39.92 | 50.19 | 113.70 |
| resample-48k | 50 | 0.05 | 1.31 | 3.48 | 26.10 |
| resample-22k | 50 | 0.20 | 6.45 | 39.78 | 68.10 |
| resample-16k | 50 | 0.10 | 4.12 | 13.63 | 36.60 |
| all variants | 300 | 0.30 | 23.65 | 38.14 | 201.80 |

### Expressiveness (ST)

**Run** — `make bench-repeatability` (public-seed, ceiling search on) at `a7800192`, reproduced at `e4256c4e` and `d26daaa0` (run dates unknown). Numbers first published on 2026-09-23 in `2551f754`.

| Variant | n | median | p90 | p95 | max |
|---|---:|---:|---:|---:|---:|
| reanalysis | 50 | 0.00 | 0.00 | 0.00 | 0.00 |
| mp3-128k | 50 | 0.02 | 0.08 | 0.13 | 0.19 |
| mp3-64k | 50 | 0.02 | 0.09 | 0.13 | 0.28 |
| resample-48k | 50 | 0.00 | 0.00 | 0.00 | 0.01 |
| resample-22k | 50 | 0.00 | 0.00 | 0.01 | 0.05 |
| resample-16k | 50 | 0.00 | 0.00 | 0.00 | 0.02 |
| all variants | 300 | 0.00 | 0.03 | 0.06 | 0.28 |

### What the numbers show

- Analysis is deterministic: re-analyzing the same WAV reproduces every value exactly.
- Lossy encoding is the largest source of spread for all three metrics. Resampling
  barely moves F0 or expressiveness.
- Dispersion has a long tail, and the tail comes from the formant ceiling search, not
  from the codec's effect on the formant tracks. With the ceiling search off
  (`--no-ceiling-search`) F0 and expressiveness are unchanged and dispersion spreads far
  less:

  **Run unknown** — `benchmarks.repeatability --no-ceiling-search` (public-seed). Numbers last changed on 2026-09-23 in `2551f754`.

  | Variant (ceiling search off) | n | median | p90 | p95 | max |
  |---|---:|---:|---:|---:|---:|
  | mp3-128k | 50 | 3.00 | 7.82 | 8.71 | 13.10 |
  | mp3-64k | 50 | 3.15 | 8.88 | 11.48 | 22.10 |
  | resample-48k | 50 | 0.10 | 1.72 | 4.02 | 7.30 |
  | resample-22k | 50 | 0.20 | 3.24 | 4.84 | 6.70 |
  | resample-16k | 50 | 0.10 | 2.92 | 4.84 | 9.20 |
  | all variants | 300 | 0.50 | 5.71 | 7.61 | 22.10 |

  With the search on, a small change in the audio can make the search select a
  different ceiling, and the dispersion moves by tens of hertz. The largest case,
  `cmu-slt-a0050`, reads 1195.1 Hz as WAV and 993.3 Hz as 128 kbps MP3; with the search
  off the three read 1191.5–1195.1 Hz.
- The corpus reproduces the case above. `cmu-slt-a0001` reads 1166.5 Hz as WAV and
  1185.8 Hz (64 kbps) or 1204.6 Hz (128 kbps) as MP3, on both sides of the 1175 Hz edge.
  With the ceiling search off the WAV reads 1202.9 Hz and both MP3s about 1204 Hz, so
  the flip there comes from the ceiling the search selected for the WAV.

## Tolerance

**Rule.** The tolerance for a metric is the largest per-variant 95th percentile of the
absolute delta, rounded up to a whole hertz for F0 and dispersion and to a tenth of a
semitone for expressiveness. The per-variant figure is used rather than the figure
across all variants because resampling rarely moves anything and would pull the pooled
percentile below what a user who uploads an MP3 sees. The 95th percentile is used rather than the maximum because the maximum is a
single ceiling-search outlier (201.8 Hz dispersion) that would cover every band.

**Run** — tolerance derived from `make bench-repeatability` (public-seed, ceiling search on) at `a7800192` (run date unknown). Tolerance table last changed on 2026-09-24 in `e74ea4c1`.

| Metric | Largest per-variant p95 | Tolerance | Published |
|---|---|---:|---|
| Median F0 | 1.91 Hz (`mp3-64k`) | **2 Hz** | yes |
| Formant dispersion | 50.19 Hz (`mp3-64k`) | **51 Hz** | no, held |
| Expressiveness | 0.13 ST (`mp3-128k`, `mp3-64k`) | **0.2 ST** | yes |

A value within the tolerance of a band edge is at the edge of the band. With these
figures, median F0 from 153 to 157 Hz or from 163 to 167 Hz, and expressiveness from
2.8 to 3.2 ST or from 5.8 to 6.2 ST are at an edge.

The published tolerances are `BAND_EDGE_TOLERANCES` in
`src/vocal_analyzer/summaries/presentation.py`, the single source. Every report carries
them as `band_edge_tolerances`, keyed like the report's `targets`, and Studio reads them
from there: in the verdict subline and the metric captions, a value within the tolerance
of an edge of its target band reads "at the edge of your band" instead of inside, near
or outside it, and is not emphasized as off target. Outside the tolerance, the near
margin decides between near and outside ([near-margin.md](near-margin.md)); the margin
is never less than twice the tolerance.

### Why dispersion is held

The dispersion tolerance measured after the formant corridor fix is still 51 Hz, the same as before it. That
is more than half the 75 Hz width of the androgynous band (1100–1175 Hz), so with it
every androgynous dispersion value would read "at the edge", and the wording would say
nothing about where the value sits. The size of the figure comes from the ceiling search
choosing different ceilings on re-encoded audio, not from the codec's effect on the
formant tracks: with the search off the largest per-variant p95 is 11.48 Hz. The rule
above is not changed to get a smaller number: dropping both MP3 variants would still
leave 39.78 Hz (`resample-22k`), and would hide what a user who uploads an MP3 sees.

So dispersion gets no published tolerance until the ceiling search selects the same
ceiling across codecs,
and its advice keeps the in, above and below wording. When it does, re-run
`make bench-repeatability`, update this page and publish the new figure.

## Limits

- Practice does not use these tolerances yet. Its live resonance gauge no longer compares
  against the offline band; Practice takes the same figures once it shows a band
  comparable to the offline one again.
- Home's suggested focus still compares the latest median F0 with the band edges
  directly, and session listings do not carry the tolerances, so for a median within
  2 Hz of an edge Home can say "below target" where Studio says "at the edge".
- The MP3 variants are decoded by the Python loader through ffmpeg. The browser build
  decodes with the browser's own decoder, which was not measured.
- The corpus is read and acted speech from 11 speakers. It contains no voice-training
  recordings, and none from phone microphones.
- One run on one machine. The other platform's figures may differ slightly.
