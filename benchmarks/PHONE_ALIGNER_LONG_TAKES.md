# Phone aligner: long takes in chunked model calls

A mode of the phone aligner benchmark (`benchmarks/PHONE_ALIGNER.md`), in
`benchmarks/phone_aligner/long_takes.py`.

One model call over a whole long take grows with the square of its frames (4.54 GB at
120 s, over 12 GB at 300 s, one run each). The backend
(`src/vocal_analyzer/engine/ctc_alignment.py`) therefore reads a take over 30 s in calls of 1,499 frames (479,760 samples) that start on
the model's frame grid 1,399 frames apart, the last one ending on the take's last frame. It
joins them into one emission matrix: each overlap is split at its middle, so a frame comes
from the call in which it lies farther from an inner edge, and the 50 frames (1 s) nearest a
call's inner edge are not used. One trellis (`engine/ctc_trellis.py`) then aligns the whole
transcript over the whole take; the transcript's word times are not read. `--long-takes`
measures this:

```sh
make bench-phone-aligner PHONE_ALIGNER_ARGS="--long-takes --threads 2"
```

- **Takes**: usable test-clean utterances (29.5 s or less, MFA words equal to the
  transcript) in id order, joined end to end. Each utterance is padded with zeros to a whole
  number of 320-sample model strides, so it starts on the take's frame grid. Accuracy takes:
  the first speaker's utterances until 60 s, and the second speaker's until 300 s. Resource
  takes: the utterances of the third speaker onward until 600 s and until 1,800 s.
- **Baseline** for the accuracy takes: each utterance's own file aligned in one call
  (`per-utterance`), times moved onto the take's clock. A vowel is paired by word and
  position in the word. *Near a join* is a vowel whose baseline midpoint is within 1 s of a
  frame where the joined matrix changes calls. *Missing* counts baseline vowels with no
  chunked vowel; *no overlap*, pairs whose intervals share no time. Differences are counted
  in tenths of a millisecond, rounded, so a difference of exactly 20 ms is within 20 ms and
  two intervals that only touch do not overlap.
- **Margin**: each accuracy take is also read in calls every 250 frames, so each frame is
  read by several calls. A frame's reference is the call in which it lies farthest from an
  inner edge; every other call that reads the frame is one pair, binned by its distance from
  its own nearer inner edge, and the table gives the share of pairs whose most likely token
  differs from the reference's.
- Each alignment runs in its own process; its peak resident memory is that process's.
  *Model* is the time inside model calls, *trellis* the time inside `ctc_viterbi`.

## Result

15 Nov 2026, one run per row, int8, two ONNX threads, on a shared machine whose load
average was between 5 and 31 during the runs. The accuracy takes came out at 70.06 s (10
utterances of speaker 1089) and 309.68 s (25 utterances of speaker 1188).

**Run** — `benchmarks.phone_aligner.run --long-takes` (LibriSpeech test-clean) on 2026-11-15 (run commit unknown). Numbers last changed in `3d5bbe4d` on 2026-11-16 when the overlap count was corrected.

| Take | Vowels | Onset median / p90 / within 20 ms | Offset median / p90 / within 20 ms | Missing | No overlap |
| --- | ---: | --- | --- | ---: | ---: |
| 70 s, all | 245 | 0 / 10 ms / 99.2 % | 0 / 10 ms / 99.6 % | 0 | 1 |
| 70 s, near a join | 9 | 10 / 20 ms / 100 % | 0 / 12 ms / 100 % | 0 | 1 |
| 310 s, all | 1,190 | 0 / 10 ms / 99.7 % | 0 / 10 ms / 99.7 % | 0 | 6 |
| 310 s, near a join | 76 | 0 / 0 ms / 98.7 % | 0 / 10 ms / 100 % | 0 | 1 |

The pair without overlap at 70 s is the 20 ms vowel of "a" (word 118), moved by one frame
so that the two intervals touch at 49.0425 s, 0.03 s from a join. The six pairs without overlap at 310 s are vowels of 20 to 40 ms in short words ("it",
"a" three times, "and", "you") moved by 20 to 40 ms; five lie 5.6 to 12.6 s from the nearest
join and "and" (84.44 s) 0.48 s from one. The same words 83, 88, 91, 236 and 351 had no
overlap in the review's runs of the earlier windowed design, which cut the take at other
places; they follow from a call that reads 30 s of context against one that reads a single
utterance.

Resources, one process per row (one run each, measured on the shared machine):

**Run** — `benchmarks.phone_aligner.run --long-takes` (LibriSpeech test-clean) on 2026-11-15 (run commit unknown). Numbers last changed in `361d424b` on 2026-11-15.

| Take | Run | Model calls | Wall | Model | Trellis | Peak RSS |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 70 s | per-utterance | 10 | 12.8 s | 12.7 s | 0.06 s | 845 MB |
| 70 s | chunked | 3 | 20.4 s | 20.2 s | 0.18 s | 1,209 MB |
| 310 s | per-utterance | 25 | 59.7 s | 59.2 s | 0.33 s | 1,268 MB |
| 310 s | chunked | 11 | 73.9 s | 70.7 s | 3.0 s | 1,399 MB |
| 613 s (speakers 121, 1221) | chunked | 22 | 182.5 s | 168.8 s | 12.9 s | 1,400 MB |
| 1,801 s (5 speakers) | chunked | 65 | 742.5 s | 636.3 s | 99.8 s | 1,176 MB |

Peak RSS of the chunked runs stays between 1.18 and 1.40 GB from 70 s to 1,801 s: a model
call over 30 s sets it, and on single runs on a loaded machine the 1,801 s take came out
lower than the 613 s one. Every call held 479,760 samples or fewer. Trellis time grows
faster than the take (0.18 s at 70 s, 99.8 s at 1,801 s), since frames and states both grow
with the take and the checkpointed trellis runs its forward pass twice; at 1,801 s it is
13 % of the wall time.

Margin, share of pairs whose most likely token differs from the reference call's (10 calls
over the 70 s take, 57 over the 310 s take, every 250 frames):

**Run** — `benchmarks.phone_aligner.run --long-takes` (LibriSpeech test-clean) on 2026-11-15 (run commit unknown). Numbers last changed in `361d424b` on 2026-11-15.

| Frames from the call's inner edge | 70 s pairs | 70 s differ | 310 s pairs | 310 s differ |
| --- | ---: | ---: | ---: | ---: |
| 0-4 | 90 | 20.0 % | 560 | 11.8 % |
| 5-9 | 90 | 6.7 % | 560 | 5.4 % |
| 10-19 | 180 | 3.9 % | 1,120 | 5.1 % |
| 20-49 | 540 | 3.9 % | 3,360 | 4.4 % |
| 50-99 | 900 | 3.4 % | 5,600 | 4.2 % |
| 100-199 | 1,800 | 4.6 % | 11,200 | 3.7 % |
| 200-399 | 3,600 | 3.1 % | 22,400 | 3.4 % |
| 400-749 | 4,288 | 2.6 % | 25,160 | 2.7 % |

- **Margin of 50 frames (1 s).** The share is highest within 5 frames of an inner edge (12 %
  and 20 %) and falls to 5 to 7 % at 5 to 9 frames. Past 10 frames it declines slowly, on
  the 310 s take from 5.1 % to 2.7 % in mid-call, where two calls still differ because each
  reads different context. A 50-frame margin keeps every used frame past the steep
  part for 7 % more model calls than calls that only touch (1,399 against 1,499 frames
  apart); a 200-frame margin would lower the share at the join from about 4.2 % to 3.4 % on
  the 310 s take for 36 % more calls (1,099 frames apart).
- **Columns kept.** The joined matrix holds the blank, the transcript's phones and the
  wildcard: 42 or 43 of 393 columns (392 vocabulary tokens and the wildcard) on these takes. The full matrix would hold 90,000
  frames x 393 columns x 8 bytes = 283 MB at 1,800 s, and the wildcard column's copy as much
  again, beside a model call's peak of about 1.3 GB.
- **Checkpoint spacing** is `sqrt(8 * frames)` frames: 351 at 310 s, 848 at 1,800 s. The
  trellis then keeps 45 score vectors and one block of back-pointers at 310 s (about 4 MB in
  all, against 94 MB for one back-pointer per frame and state) and 63 MB at 1,800 s (90,073
  frames, 36,781 states; computed from the array sizes, against 3.3 GB). That memory grows with the
  take's length to the power 1.5.
