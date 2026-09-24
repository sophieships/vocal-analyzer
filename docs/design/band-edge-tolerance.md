# Band-edge tolerance

A headline value that sits close to a band edge can land on either side of it when the
same recording is saved in another format. Issue #674 records one case: a recording
scored 1167 Hz formant dispersion as WAV and 1188 Hz as MP3, and Studio's advice changed
because the feminine band starts at 1175 Hz. This page measures how far each headline
metric moves when nothing about the voice changes, and derives one tolerance per metric
from that spread. A value within the tolerance of a band edge cannot be placed on one
side of the edge with confidence.

## What was measured

Each recording is analysed as its reference file and as six variants of the same audio.
The spread is the absolute difference `|variant - reference|` for each recording, metric
and variant.

| Variant | What changes |
|---|---|
| `reanalysis` | Nothing: the reference WAV analysed a second time |
| `mp3-128k` | LAME MP3 at 128 kbps (ffmpeg `libmp3lame`), decoded by the analyzer's loader |
| `mp3-64k` | LAME MP3 at 64 kbps |
| `resample-48k` | Resampled to 48 kHz, the usual browser and device capture rate |
| `resample-22k` | Resampled to 22.05 kHz |
| `resample-16k` | Resampled to 16 kHz, the usual Bluetooth headset rate |

The headline metrics are the canonical default fields
([canonical-default-metrics.md](canonical-default-metrics.md)):

| Metric | Result field | Band edges it is compared with |
|---|---|---|
| Median F0 | `pitch.median` | 155 Hz, 165 Hz |
| Formant dispersion | `formants.formant_dispersion_hz` | 1100 Hz, 1175 Hz |
| Expressiveness | `pitch.std_dev_semitones` | 3 ST, 6 ST |

**Corpus.** The 50 entries of the `public-seed` benchmark suite
(`benchmarks/manifest_public.py`), 11 speakers: CMU Arctic (16 utterances from bdl,
clb, rms and slt), RAVDESS (16 from actors 01 and 02 across emotions and intensities),
EmoV-DB (12 from bea, jenie, josh and sam) and Thorsten Voice (6). The reference file is
the suite's normalized mono 44.1 kHz WAV. The derived controls of that suite are not
included; they are already transformed audio.

**Configuration.** Every analysis uses the default `AnalysisConfig()`, which is what the
app analyses with: preprocessing on and the formant ceiling search on. This is not the
pinned benchmark configuration, which turns both off. The formant corridor fix (#484)
had not landed when this was measured, so the ceiling search is the version on `main`
at commit `d941a0de` (re-run on `35d955a6` with identical results).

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

- Analysis is deterministic: re-analysing the same WAV reproduces every value exactly.
- Lossy encoding is the largest source of spread for all three metrics. Resampling
  barely moves F0 or expressiveness.
- Dispersion has a long tail, and the tail comes from the formant ceiling search, not
  from the codec's effect on the formant tracks. With the ceiling search off
  (`--no-ceiling-search`) F0 and expressiveness are unchanged and dispersion spreads far
  less:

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
- The corpus reproduces the case in #674. `cmu-slt-a0001` reads 1166.5 Hz as WAV and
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

| Metric | Largest per-variant p95 | Tolerance |
|---|---|---:|
| Median F0 | 1.91 Hz (`mp3-64k`) | **2 Hz** |
| Formant dispersion | 50.19 Hz (`mp3-64k`) | **51 Hz** |
| Expressiveness | 0.13 ST (`mp3-128k`, `mp3-64k`) | **0.2 ST** |

A value within the tolerance of a band edge is at the edge of the band. With these
figures, median F0 from 153 to 157 Hz or from 163 to 167 Hz, dispersion from 1049 to
1151 Hz or from 1124 to 1226 Hz, and expressiveness from 2.8 to 3.2 ST or from 5.8 to
6.2 ST are at an edge.

## Limits

- The dispersion tolerance is larger than half the 75 Hz width of the androgynous band
  (1100–1175 Hz), so every androgynous value is within the tolerance of an edge. That
  figure reflects the ceiling search on `main` before #484. Re-run
  `make bench-repeatability` after #484 lands and update this page and the published
  tolerance from the new numbers; the ceiling-search-off run above (largest per-variant
  p95 11.48 Hz) shows how small the codec's own effect is.
- The MP3 variants are decoded by the Python loader through ffmpeg. The browser build
  decodes with the browser's own decoder, which was not measured.
- The corpus is read and acted speech from 11 speakers. It contains no voice-training
  recordings, and none from phone microphones.
- One run on one machine. The other platform's figures may differ slightly (#421).
