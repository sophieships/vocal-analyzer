# Same-note vowel comparison

Keep the direct comparison experimental. Changing the source of a synthetic
high “oo” while holding the vocal tract fixed produced a sustained false cue
in 23 of 72 pairs in the original challenge. The three speakers with separate
public performances provide too few matched notes to validate a live cue.

## Reproduce the development runs

Use the Rust toolchain, `make sync` and `make web-install`. Run from the checkout
with temporary data and configuration directories. For the public comparison,
follow the [cohort instructions](validation/COHORTS.md#reproduce-the-audit)
to prepare `voice_data.csv` and `data.tail` in the temporary directory.
Keep the catalog and downloaded speech out of Git.

```sh
make -s bench-paired-vowels
make -s bench-paired-challenge
VOCAL_ANALYZER_CORPUS_CACHE="$work/corpus" make -s bench-paired-performances SVD_METADATA="$work"
```

The [paired runner](paired_vowels.py) uses nine frames of harmonic history.
It compares 20 ms frames from two holds. Both orders use the same samples.
The first reading uses 600 ms of each hold. Every 100 ms until the shorter
hold ends, a live reading can count only when the newest pitch frames match
each other. Confirmation needs two consecutive fresh readings in the same
direction, each over 3% in that playback order and within its 20 ms budget.
The timing model carries measured native computation across packets. Browser
scheduling, transport and rendering require separate measurements. The final
reading uses both complete holds, including delayed pitch frames.

For each stage, a false direction in either order counts against an unchanged
pair even if the other order is missing. For known shortening, both orders
must cross the threshold in the expected direction. Missing counts include
every pair lacking at least one answer. At the confirmation stage a steady
estimate supplies no directional cue. A pair can contribute to both the
missing and false counts.

## High “oo” challenge

The [generator](paired_vowel_challenge.py) starts with a 15.5 cm tube.
Each cell reuses 72 cases across three pitches (300, 320 and 340 Hz), two
assignments of the hold timings and twelve seed pairs. The two holds start
at 160 and 20 ms and last 780 and 960 ms, respectively. Pad each to 1.12 s.
A uses pulse shape Rd 0.9 and aspiration at −30 dB. B varies each separately.
The same and alternate contours refer to the programmed vibrato. Jitter and
shimmer use different seeds for A and B, fixed across conditions.

Each entry is the number of **false confirmations on the unchanged tract /
correct confirmations with the front third shortened by 20%**, each out of
72. All three transfer poles rose in the shortened condition.

| B pulse Rd | B aspiration | B contour | Same center pitch | B up 0.6 semitones |
| ---: | ---: | --- | ---: | ---: |
| 0.9 | −30 dB | Same | 0 / 36 | 0 / 72 |
| 0.9 | −30 dB | Alternate | 0 / 32 | 0 / 72 |
| 0.9 | −15 dB | Same | 0 / 35 | 0 / 69 |
| 0.9 | −15 dB | Alternate | 0 / 30 | 0 / 72 |
| 2.0 | −30 dB | Same | 26 / 50 | 34 / 72 |
| 2.0 | −30 dB | Alternate | 26 / 48 | 31 / 72 |
| 2.0 | −15 dB | Same | 1 / 71 | 25 / 65 |
| 2.0 | −15 dB | Alternate | 1 / 70 | 23 / 64 |

Changing the pulse shape alone was enough to trigger false movement.
The original combination in the last cell had 23 false confirmations
forward and 17 in reverse. Six appeared in only one order. At completion,
13 pairs still showed a false change in at least one order. With actual
shortening, 65 confirmed forward and 64 in reverse. Eight pairs lacked a
confirmation in at least one order. Five correct confirmations per order
lost support by completion. None reversed.

The grid contains 2,304 pairs across 32 conditions on one starting geometry.
The two native runs missed 4 and 6 of 27,648 update deadlines respectively.
All scored counts agreed. The synthetic cases do not estimate error rates
for people.

## Separate public performances

The [repeat selector](validation/svd_repeats.py) verifies both
[development manifests](VOWEL_SNAPSHOT.md#separate-performances-and-resynthesis)
before reading speech from Pützer and Barry’s [Saarbrücken Voice Database](https://doi.org/10.5281/zenodo.16874898),
Saarland University, CC BY 4.0. The replay resamples to 48 kHz float32.
It uses seven sessions from three development speakers, five session pairs
and nine held tasks per pair. The [calibrated comparison](contrast_replay.py)
uses the first eligible session’s glide for that person and vowel in both
orders. The direct method needs no glide.

| Input | Pairs | Calibrated answers both ways | Direct final answers both ways | Calibrated / direct final over 3% either way |
| --- | ---: | ---: | ---: | ---: |
| Separate sessions | 45 | 8 | 9 | 3 / 3 |
| Separate sessions, duplicate labels excluded | 41 | 8 | 9 | 3 / 3 |
| Exact copies | 63 | 49 | 63 | 0 / 0 |
| Exact copies, duplicate labels excluded | 61 | 49 | 61 | 0 / 0 |

Two task labels shared a decoded waveform. The sensitivity rows exclude both.
For separate performances, the direct method confirmed a direction in four
forward and four reverse orders, covering five pairs. One confirmation per
order lost support at completion. Articulation can differ between sessions,
so the actual direction is unknown. Neither method reported a false direction
on any exact copy. No validation or final speakers entered the comparison.
