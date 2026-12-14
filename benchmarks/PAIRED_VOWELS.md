# Same-note vowel comparison

Withhold live direction from this comparison in Practice. Changing the source of a synthetic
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
The native timing model carries measured computation across packets. The
[paced replay](#paced-browser-delivery) measures scheduling and transport. The final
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

## Paced browser delivery

Run `make web-e2e-install` once, then `make -s bench-paired-browser`.
The [runner](paired_browser.py) builds on the same native example and uses
a standalone WebAssembly build of it in a dedicated [worker](paired-worker.mjs).
This example stays outside the application bundle. The three headless
Playwright browsers run concurrently. Allow about six minutes for playback.

The 29 synthetic pairs include uniform shortening, repeats and pitch changes
at 140 and 320 Hz, independently timed holds with and without front shortening,
partial packets, silence after 500 ms in one or both holds, 20 versus 30 seconds
and two 30-second holds. The high “oo” subset uses 320 Hz, the first timing
assignment, seeds 0–2, the alternate contour and a breathier B up 0.6 semitones,
with and without front shortening. These cases reuse development inputs.

Both targets widen the same 48 kHz float32 samples to float64. The page sends
one packet at a time on a fixed schedule. A slow reply delays the next send.
Latency runs from the scheduled end of the packet to receipt on the page.
It includes sender backlog, transfer, computation and return. The two flush
times run from the scheduled end of each hold through its final reply.
The runner compares every raw update and final reading against native Rust
before scoring confirmations with the measured delays. This covers synthetic
packet delivery only. Microphone capture and display paint are outside the test.

On macOS (arm64), each browser received 17,064 packets per run. The timing
table lists the first and second runs in order.
The first run overlapped local tests and compilation. The repeat used the
Make target without that work. Browser schedules and timer precision vary.

| Engine | Updates over 20 ms | Update p95 (ms) | Slowest update (ms) | Median confirmation from second hold start (ms) | Slowest final reply (ms) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Chromium 159.0.8154.6 | 0 / 0 | 5.6 / 5.6 | 8.5 / 9.1 | 702.4 / 702.5 | 37.7 / 44.7 |
| Firefox 159.0 | 11 / 9 | 5.0 / 3.0 | 68.0 / 55.0 | 701.0 / 701.0 | 68.0 / 34.0 |
| WebKit 27.2 | 1 / 0 | 4.0 / 4.0 | 79.0 / 9.0 | 702.7 / 703.0 | 46.0 / 54.0 |

Confirmation times include false cues and exclude orders without a cue.
Finalization is separate from the live deadline. Across both runs, module
initialization took 11–31.9 ms. The first hold’s final reply arrived within
41 ms of its scheduled end.
The memory table uses the second run, which separated playback from result
transfer.

| Engine | Initial RSS (MiB) | Peak playback RSS (MiB) | Peak including setup and transfer (MiB) |
| --- | ---: | ---: | ---: |
| Chromium | 240.4 | 625.5 | 754.0 |
| Firefox | 899.0 | 1347.1 | 1347.1 |
| WebKit | 118.5 | 385.0 | 385.0 |

Every 250 ms the harness samples RSS for descendants of the browser launcher.
These totals include fixtures and browser overhead. They can count shared
pages more than once, miss brief spikes and omit processes owned by system
services. In all six replays, WebAssembly linear memory grew from 1,114,112
to 9,371,648 bytes. Live Rust allocations peaked at 6,784,064 bytes between
calls and returned to zero after reset. Short-lived allocations inside a
call can exceed the sampled byte total.

### What reached the page

In each run, all three engines returned 1,264 updates and 58 final readings
that matched native Rust exactly. Of the 13 pairs with unchanged geometry,
two confirmed falsely forward and two in reverse. These were the same two
high “oo” cases (seeds 0 and 2). They already crossed the threshold at
600 ms and still did at completion. The other 11 pairs supplied no confirmed
direction. The two pitch-only pairs lacked both raw and final estimates.

Of 14 shortening pairs without dropout, 13 crossed the expected threshold
in both orders at 600 ms. All three engines confirmed 13 both ways on the
repeat. In the first run, WebKit confirmed 12 forward and 13 in reverse
while Chromium and Firefox confirmed all 13 both ways. WebKit returned the
700 ms update 79 ms after its scheduled time on the 140 Hz “oo” with front
shortening. The breathier 320 Hz “oo” in the independently timed controls
did not confirm either way on any engine. In the high “oo” challenge, seed 0
with front shortening lost its confirmed direction in both orders at
completion. That left 12 correct pairs. No confirmation reversed.

The two separate dropout pairs showed a raw shift in both orders at 600 ms
because pitch decisions lag the audio. No reading was fresh from 700 ms on.
Neither pair confirmed. The final comparison returned an estimate when both
holds went silent together and abstained when only one did.

### Decision

Retire this version as a candidate for live direction in Practice. The
source changes that produced false cues in the larger grid also produced
them on the browser workers. A faster worker cannot resolve those errors.
Keep the replay for research. A future method needs to distinguish changes
in the source from changes in the tract and demonstrate coverage on more
independent performances before testing a live cue.
