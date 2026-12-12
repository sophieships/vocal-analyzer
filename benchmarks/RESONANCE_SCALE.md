# Resonance scale templates and held-out repeatability

The resonance scale factor (`engine/resonance_scale.py`) fits a recording's harmonic
levels against envelope templates trained on many speakers. This page covers the command that
trains the packaged set, `src/vocal_analyzer/engine/artifacts/resonance_scale_templates_v1.json`,
and the command that measures how far the scale moves between recordings of one held-out speaker.
The estimator itself is described in
[docs/design/resonance-scale.md](../docs/design/resonance-scale.md).
The checks with known changes are in [RESONANCE_SCALE_CHECKS.md](RESONANCE_SCALE_CHECKS.md).

## Training

```sh
make bench-resonance-scale-train RESONANCE_SCALE_ARGS="--workers 6"
```

- **Corpus**: LibriSpeech dev-clean (openslr.org/12, CC BY 4.0), 40 speakers. The archive is
  downloaded to `benchmarks/.cache/downloads/` and its FLAC files are extracted under
  `benchmarks/.cache/corpus/librispeech/dev-clean/`. Each speaker contributes at most 60
  utterances: every ⌊n / 60⌋-th of its n files in file-name order, the first 60 of those, so a
  speaker with fewer than 120 files gives its first 60 (`benchmarks/resonance_scale/corpus.py`).
- **Frames** (`frames.py`): every usable voiced frame of each utterance, from a 10 ms pitch
  track with adaptive bounds, read by the engine's own `voiced_harmonic_frames` without its
  6,000-frame cap. Each speaker's frames are cached in
  `benchmarks/.cache/resonance_scale/harmonic-frames-v1/<split>/<speaker>.npz`, so a rerun or
  a run resumed after a crash extracts only missing speakers. Remove that directory after a
  change to the engine's frame extraction.
- **Training** (`train.py`): 8,000 frames drawn from each speaker with seed 0 (320,000
  frames), 64 templates, 20 iterations, seed 0. The module docstring describes the iteration.
  The frame cost is the engine's `frame_costs`, so training and analysis score a template the
  same way.
- **Output**: the artifact at `--out` (the packaged path by default), with the provenance of
  the run: corpus, license, speakers, frames, iterations, seed and trainer. The trained
  templates and each speaker's shift are also saved as
  `benchmarks/.artifacts/resonance-scale/templates-dev-clean-k64.npz`. `--out PATH` writes
  the artifact elsewhere, to compare it with the packaged one before replacing it.
- A new template set changes the numbers and needs the `resonance_scale.*` method versions
  bumped (`engine/method_versions.py`).

## Held-out repeatability

```sh
make bench-resonance-scale-heldout HELDOUT_ARGS="--workers 6" NO_CHANGE_ARGS="--workers 6"
```

- **Groups** (`heldout.py`): LibriSpeech test-clean, 40 speakers the templates never saw.
  Per speaker, the utterances with at least 100 usable voiced frames are shuffled with one
  generator (seed 0) over all speakers in name order, the first 24 are kept and cut into
  consecutive runs of 2, 4 and 8. Each run is written end to end as one WAV under
  `benchmarks/.cache/no_change/concat/`. The groups go to
  `benchmarks/.artifacts/resonance-scale/heldout-groups.json`, one stratum per run length.
- **Statistics**: the second step runs the no-change harness
  ([NO_CHANGE.md](NO_CHANGE.md)) on those strata only. Its `resonance_scale` and
  `formant_dispersion_log` rows are 100 times the natural log of the value, so the SEM reads
  as a percentage. Output: `benchmarks/.artifacts/resonance-scale/heldout.json` and
  `heldout.md` beside it.

## Result

**Run** — `make bench-resonance-scale-heldout` (LibriSpeech test-clean) on 2026-12-12
with the saved engine at `c65fcd9ab`, macOS arm64. Each length uses the same 40 speakers
and source utterances. All 840 analyses completed. The scale was available for 813.
Voiced time is the median usable duration among scale readings at each length. The
intervals use 2,000 speaker bootstrap samples.

| Utterances | Scale readings | Median usable voiced | Scale SEM (95% CI) | Scale MDC95 (95% CI) | Dispersion SEM | Dispersion MDC95 |
|---|---|---|---|---|---|---|
| 2 | 455/480 | 7.78 s | 2.21% (1.71 to 2.73) | 6.12% (4.75 to 7.56) | 7.04% | 19.5% |
| 4 | 238/240 | 15.46 s | 1.52% (1.20 to 1.83) | 4.20% (3.31 to 5.09) | 6.77% | 18.8% |
| 8 | 120/120 | 32.31 s | 1.16% (0.87 to 1.50) | 3.21% (2.40 to 4.15) | 4.94% | 13.7% |

All percentages in the table use 100 times the natural log of the ratio.
MDC95 = 1.96 × √2 × SEM estimates the absolute difference that two independent readings
of an unchanged voice would exceed 5% of the time under a normal error model. The measured
95th percentiles of absolute scale differences were 5.97%, 4.12% and 2.76%. Within-speaker
pairs share recordings. This test varies the text and duration in read speech. It does
not measure day-to-day variation or establish a false-positive rate for new microphones.

Compare and Progress use the three scale MDC95 estimates above. They interpolate on log
axes between the measured durations and use the nearest endpoint outside that range.
When a duration is missing they use the short-reading estimate. For example, at 33 s
of voiced speech a ratio of 1.03 gives 2.96 log percent, below the 3.21% threshold.
Dispersion in Hz has a separate [repeatability benchmark](NO_CHANGE.md).

## Limits measured on 15 Nov 2026

One run each with one-off scripts on the templates of 1c1231049. Changes are in 100 × natural
log.

**Sound variety.** `template_variety` is the effective number of templates the frames use.

**Run** — One-off sound-variety scripts (LibriSpeech test-clean and synthetic tube speech) on 2026-11-15 (run commit unknown). Numbers last changed in `a5891cea` on 2026-11-15.

| Material | Variety | What the scale does |
|---|---|---|
| Read speech, 819 held-out utterances | 16.6–53.8 | the result above |
| Synthetic tube sentences, 7 voices | 8.0–11.8 | tract-length ratios read within 5 % |
| Six static synthetic vowels in sequence | 2.2–5.2 | a ±20 % formant change reads +16.6 % and −9.5 %; F0 from 140 to 70 Hz moves the scale −2.9 %, to 550 Hz +14.2 %; a −6 dB per octave source tilt −3.1 % |
| One sustained synthetic vowel | 1.0 | two vowels of one voice read 17.7 % apart, each with an interval of zero width |

The engine gives no estimate under a variety of 6.5 (`too_little_sound_variety`), halfway
between the highest value that read wrong and the lowest that read right. Between 6.5 and
16.6 only the tube sentences have been tested.

**A close second minimum.** The engine also gives no estimate when the summed cost curve
has a local minimum at least 8 bins from the arg-min whose cost is less than 0.3 of the curve's
depth above the best (`competing_scale_minimum`); the definitions are in
[docs/design/resonance-scale.md](../docs/design/resonance-scale.md) and the
measurement behind the threshold in [RESONANCE_SCALE_CHECKS.md](RESONANCE_SCALE_CHECKS.md).
On the synthetic tube voices of `benchmarks/tube/corpus.py` (5 tract lengths, 4 F0s, modal
and breathy; 4 sentences each; one run on 15 Nov 2026 with a one-off script), 34 of the 40
voices have an estimate without the rule and the rule withholds 14 of them. Seven are modal
voices with the longest tracts: 17 cm at 110, 165 and 220 Hz and all four at 18.5 cm. Their
scales without the rule, 0.99 to 1.08, keep the order of the tract lengths, so on these
voices the rule removes readings that were in order. The other seven are the breathy 15.5 cm
(1.16 to 1.19) and 17 cm (1.12 to 1.31) voices; three of the four 17 cm ones read above every
breathy 14 cm voice (1.22 to 1.26).

**Above the limit, on synthetic voices.** A voice of 80 five-resonance filters with
transitions, prosody and vibrato has a variety of 16 to 22. Its formant ratios of 0.80, 0.90,
0.95, 1.05, 1.10 and 1.20 read 0.827, 0.920, 0.965, 1.028, 1.082 and 1.193, each within the
two recordings' intervals. Twelve static filters (variety 8 to 9) read a ratio of 1.50 as 1.44,
outside the intervals. The breathy tube sentences (variety 7 to 11) read a 17 cm and a 14 cm
tract in the wrong order. The interval is the spread of the fit over the recording's frames;
it does not contain these errors, or those from noise and channel.

**Channel.** The suite's CMU ARCTIC sentence played twice (4.1 s voiced) reads 1.104
[1.095, 1.129]; through an 8th-order low-pass at 4 kHz it reads 1.071 [1.068, 1.077] and at
3.4 kHz 1.032 [0.896, 1.069]. Audio recorded at 8 kHz and resampled to 16 kHz reads 8 % low
on the synthetic voice. Nothing withholds these.

Noise and narrow content on real speech are measured by the checks with known changes in
[RESONANCE_SCALE_CHECKS.md](RESONANCE_SCALE_CHECKS.md), which replace that day's one-off tables.
