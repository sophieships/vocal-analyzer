# Phone aligner: long takes in windows (#1530)

A mode of the phone aligner benchmark (`benchmarks/PHONE_ALIGNER.md`), in
`benchmarks/phone_aligner/long_takes.py`.

The backend reads a take over 30 s in windows (`src/vocal_analyzer/engine/ctc_windows.py`):
one model call over a whole long take grows with the square of its frames (4.54 GB at 120 s,
over 12 GB at 300 s, one run each). `--long-takes` measures the windows:

```sh
make bench-phone-aligner PHONE_ALIGNER_ARGS="--long-takes --threads 2"
```

- **Takes**: the first speaker's usable test-clean utterances (29.5 s or less, MFA words equal
  to the transcript) in id order, joined end to end until the take reaches 60 s, and the second
  speaker's until 300 s. Each utterance is padded with zeros to a whole number of 320-sample
  model strides, so it starts on the take's frame grid. An utterance whose words Whisper splits
  differently is left out.
- **Word times** given to the backend: MFA's (`windowed-reference`), and Whisper's forced
  alignment of each utterance (`whisper_forced.py`; `windowed-recogniser`). On these takes
  Whisper's word starts sit a median 50 to 65 ms from MFA's, and it folds pauses into the next
  word, so its gaps of 0.3 s or more are mostly the joins between utterances.
  `windowed-recogniser-padded` takes Whisper's times and treats no gap as a pause, so every
  cut is a padded cut at a word boundary with a filler at each edge.
- **Baseline**: each utterance's own file aligned in one call (`per-utterance`), times moved
  onto the take's clock. A vowel is paired by word and position in the word; *near edge* is a
  vowel whose baseline midpoint is within 1 s of a window's start or end, the edges coming
  from the backend's planner. *Missing* counts baseline vowels with no windowed vowel; *no
  overlap*, pairs whose intervals do not overlap.
- Each row runs in its own process; its peak RSS is that process's.

Result (15 Nov 2026, one run per row, int8, two ONNX threads, while another benchmark used four CPU
workers on the machine; the take lengths came out at 70.06 s, 10 utterances of speaker 1089,
and 309.68 s, 25 utterances of speaker 1188):

| Take | Row | Windows (padded cuts) | Vowels | Onset median / p90 / within 20 ms | Offset median / p90 / within 20 ms | Missing / no overlap | Peak RSS |
| --- | --- | ---: | ---: | --- | --- | ---: | ---: |
| 70 s | per-utterance | 10 | 245 | | | | 820 MB |
| 70 s | windowed-reference | 3 (0) | 245 | 0 / 10 ms / 99.2 % | 0 / 10 ms / 99.2 % | 0 / 0 | 942 MB |
| 70 s | near edge | | 8 | 0 / 10 ms / 100 % | 5 / 13 ms / 100 % | 0 / 0 | |
| 70 s | windowed-recogniser | 3 (0) | 245 | 0 / 10 ms / 99.2 % | 0 / 10 ms / 99.6 % | 0 / 0 | 1,380 MB |
| 70 s | near edge | | 10 | 5 / 11 ms / 100 % | 10 / 20 ms / 100 % | 0 / 0 | |
| 70 s | windowed-recogniser-padded | 3 (2) | 245 | 0 / 10 ms / 99.2 % | 0 / 10 ms / 98.8 % | 0 / 0 | 1,169 MB |
| 70 s | near edge | | 17 | 0 / 10 ms / 100 % | 0 / 14 ms / 100 % | 0 / 0 | |
| 300 s | per-utterance | 25 | 1,190 | | | | 1,310 MB |
| 300 s | windowed-reference | 14 (0) | 1,190 | 0 / 10 ms / 98.5 % | 0 / 10 ms / 99.1 % | 0 / 6 | 1,218 MB |
| 300 s | near edge | | 64 | 0 / 10 ms / 96.9 % | 0 / 10 ms / 100 % | 0 / 0 | |
| 300 s | windowed-recogniser | 14 (0) | 1,190 | 0 / 0 ms / 98.7 % | 0 / 0 ms / 98.9 % | 0 / 5 | 1,225 MB |
| 300 s | near edge | | 57 | 0 / 4 ms / 98.2 % | 0 / 10 ms / 100 % | 0 / 0 | |
| 300 s | windowed-recogniser-padded | 15 (14) | 1,190 | 0 / 0 ms / 99.0 % | 0 / 0 ms / 99.1 % | 0 / 2 | 1,117 MB |
| 300 s | near edge | | 133 | 0 / 0 ms / 99.2 % | 0 / 10 ms / 99.2 % | 0 / 0 | |

- Peak RSS of the windowed runs is 0.94 to 1.38 GB at 70 s and 1.12 to 1.23 GB at 310 s,
  against 0.82 and 1.31 GB for the per-utterance runs; the longest model call, at most 30 s,
  sets it. Each figure is one run on a machine running another benchmark.
- Every vowel of the baseline has a windowed vowel, with a median difference of 0 ms. The
  differences that remain come from a window and an utterance giving the model different
  context and normalisation: the pairs with no overlap (at most 6 of 1,190) all lie more than
  1 s from a window edge.
- Near the padded cuts the windowed vowels agree with the baseline as often as elsewhere
  (99.2 % of onsets within 20 ms on 133 vowels at 300 s).
- An earlier run with the edges given the backend's wildcard (best non-blank token) in place
  of the filler gave the same rows except the 300 s padded near-edge offsets, 97.7 % within
  20 ms against the filler's 99.2 % (one run each). The filler is kept because on hand-built
  emissions whose pad held whole words with the window's own phones, the single wildcard let
  the trellis move the window's first word onto them (`tests/test_engine/
  test_ctc_windowed_alignment.py`).
