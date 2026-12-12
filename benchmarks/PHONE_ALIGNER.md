# Phone aligner measurement

`benchmarks/phone_aligner/` measures phone-level forced aligners for the installed app's
per-vowel reading after a take, on supplied text and on an edited transcript. It is part of the
gate that decides whether a phoneme-alignment path ships (accuracy, resources, redistribution,
method identity). The CTC candidate is the
engine's own backend (`src/vocal_analyzer/engine/ctc_alignment.py`, alignment backend
`ctc_wav2vec2`) and its pronunciations come from the engine's lexicon step
(`src/vocal_analyzer/engine/pronunciation.py`); the harness downloads their pinned files and
adapts its request shape to theirs.

## Run

```sh
make bench-phone-aligner PHONE_ALIGNER_ARGS="--workers 6"
```

It runs `uv run --extra transcribe --extra neural python -m benchmarks.phone_aligner.run`: the
existing `transcribe` and `neural` extras, with nothing added to the default install. Options:
`--per-speaker N` and `--limit N` (0 = all), `--candidates ctc whisper`, `--ctc-variant
{int8,uint8,fp16,fp32}`, `--threads`, `--workers` (formant measurement processes), `--min-tokens`
(per speaker and vowel, default 10), `--out DIR`, `--skip-align` to rescore the alignments
already in `--out`, and `--long-takes` for the chunked model calls on long takes
(`benchmarks/PHONE_ALIGNER_LONG_TAKES.md`). Results land in `benchmarks/.artifacts/phone-aligner/<UTC timestamp>/`:
`report.md`, `report.json`, one `<candidate>.jsonl` with every alignment and one
`<candidate>.resources.json`.

Downloads, into `benchmarks/.cache/` and fetched once; CMUdict and the CTC model go to
`benchmarks/.cache/models/<name>/<revision>/`, the layout of the app's model cache. Each is
checked against a pinned digest, except the TextGrids: they are range-read from the ZIP and
checked by each member's CRC-32, so the ZIP's pinned MD5 is never compared:

| File | Size | License | Use |
| --- | ---: | --- | --- |
| LibriSpeech test-clean (openslr.org/12) | 346 MB | CC BY 4.0 | audio and transcripts |
| LibriSpeech alignments (Lugosch 2019, zenodo 2619474): the test-clean TextGrids, range-read from the 623 MB ZIP | 3.3 MB | CC BY 4.0 | MFA reference phones |
| CMUdict at `74790861` | 3.6 MB | BSD-2-Clause | pronunciations |
| wav2vec2-lv-60-espeak-cv-ft ONNX, int8 (onnx-community, rev `c69750f`) | 318 MB | Apache-2.0 | candidate 1 |
| faster-whisper-small (Systran, rev `536b066`) | 486 MB | MIT | candidate 2 |

`--ctc-variant fp32` downloads the 1,264 MB fp32 model instead of the int8 one.

## What is measured

The utterances are LibriSpeech test-clean (40 speakers, held out from the CTC model's
fine-tuning; Whisper's training data is not published), up to 29.5 s each because Whisper aligns
one 30 s window, first by utterance id per speaker. An utterance is left out when its MFA word
tier differs from the LibriSpeech transcript: 199 of the 2,620 do, mostly because MFA wrote
`<unk>` for a word outside its dictionary (no reference phones), and in a few because the shared
TextGrid parser reads the word "silence" as a pause. Each candidate aligns the clean transcript
and four variants at one hashed word position: a wrong word, a missing word, an extra word and the
clean text with that word's pronunciation left out. A transcript of fewer than four words gets
only the clean text.

- **Boundaries**: vowel onset and offset against the reference, share within 10 / 20 / 25 / 50 ms
  and the median absolute difference; *missed* (paired intervals that do not overlap) and *merged*
  (one candidate vowel covering half of each of two reference vowels). The reference is MFA's
  automatic alignment, so these numbers measure agreement with another aligner. Vowels pair by
  word and position in the word, only where both pronunciations have the same vowel count.
- **Robustness**: the same table per edit, for all unchanged words and for the words next to the
  edit.
- **Per-vowel spread**: within-speaker, within-vowel SD of ln F1, ln F2 and their mean (percent),
  measured by the app's aligned-vowel measurement (`measure_aligned_vowel_segments`) at each row's
  own vowel intervals, for all vowels and for primary-stressed vowels of 60 ms or more. Rows are
  compared on the speaker-vowel groups where every row has `--min-tokens` tokens. The MFA
  reference is one row; the floor row splits each reference word's interval into equal shares per
  dictionary phone.
- **Resources**: peak RSS of the candidate's own process, model size on disk, load time and the
  median alignment time per second of audio, from one run on the machine that ran it.

The vowel label of every interval comes from the text: CMUdict's first pronunciation of the word,
or, for a word CMUdict lacks, the reference's phones for that token (counted in the report).

- **A word outside the dictionary**: the `unknown` transcript keeps the clean words and gives
  the word at the hashed edit position no phones, as the app has no reference to borrow from.
  The CTC backend gives such a word one wildcard token (each frame's highest non-blank
  log-probability), so it takes time of its own and yields no phones. Its `next_to_edit` row
  reads beside the `delete` row.
- **Frame origin**: the `ctc-cells-from-0ms` row is the CTC row's clean alignments with every
  boundary moved 2.5 ms earlier, so frame k covers [20k, 20k + 20) ms instead of the geometry's
  [20k + 2.5, 20k + 22.5) ms. It is boundary agreement only; it has no spread row.

## Candidates

1. **CTC** (`ctc.py` over `engine/ctc_alignment.py`): `facebook/wav2vec2-lv-60-espeak-cv-ft`
   in ONNX Runtime, Viterbi CTC alignment of the dictionary phones. The model's tokenizer
   phonemizes with espeak-ng (GPL-3.0-or-later); the backend maps CMUdict phones to the model's
   espeak symbols instead. Blank frames inside a word are split between its neighboring phones;
   blanks between words stay unassigned, except that a word without a pronunciation takes in
   the blanks on both sides of it. Frame times come from the feature encoder's geometry:
   a 320-sample (20 ms) stride and a 400-sample (25 ms) receptive field, so frame k reads
   samples [320k, 320k + 400) and stands for the 20 ms cell centered on that window,
   [20k + 2.5, 20k + 22.5) ms. A recording of N samples gives (N - 400) // 320 + 1 frames,
   which the backend checks against the model's output. The 15 Nov run below spread the
   recording's duration over the emission count instead: on a 10 s file (499 frames, 20.04 ms
   each) that puts frame 0 at 0 ms, 2.5 ms before the geometry, and the last frame's end at
   10,000 ms, 17.5 ms after the geometry's 9,982.5 ms.
2. **Whisper forced** (`whisper_forced.py`): the app's faster-whisper runtime, `small` at int8,
   aligning the given text with `WhisperModel.find_alignment`. This is openai-whisper's
   word-timestamp method:
   - The decoder is fed the start-of-transcript tokens, English, transcribe, no-timestamps, the
     text tokens and end-of-text.
   - The cross-attention weights of the ten alignment heads in the model's `config.json` are
     cropped to the audio's frames, softmaxed, standardized across tokens, median-filtered
     along time (width 7) and averaged over the heads.
   - DTW over the result assigns each token a 20 ms encoder frame.
   - A word starts at the frame of its first token and ends at the frame of the next word's first
     token, so words never leave gaps. Leading silence becomes part of the first word, and a pause
     between words is split at the DTW boundary between them.
   - Audio up to 29.5 s is one window; it is log-mel'd unpadded and the mel is zero-padded to
     30 s, as faster-whisper does when it transcribes.
   - The text is tokenized with the merge the pinned `tokenizer.json` lacks restored (see the
     module docstring).

   On the five smoke utterances, these word times equal openai-whisper 20250625's own
   `find_alignment` (fp32, PyTorch) within one 20 ms step on all 125 words, median difference
   0 ms. The harness takes `find_alignment`'s word times as they are; faster-whisper's
   transcription clean-up, which shortens long words after a pause or next to sentence-end
   punctuation, is not applied. Phones are equal shares of each word.

For the full run, `--per-speaker 40` (1,576 utterances, 3.4 h of audio) gives every one of the
40 speakers at least 14 reference tokens of each of /i ɪ ɛ æ aɪ eɪ ʌ~ə/ (IY IH EH AE AY EY AH).
That leaves room for the formant measurement to reject about 30 % of vowels and still keep 10
tokens; it rejected 50 of 171 on the smoke. `--per-speaker 25` (1,000 utterances, 2.2 h) gives
every speaker 10 reference tokens of each vowel and 36 of 40 speakers 14. EY is the rarest
vowel.

Not run: the MMS forced-alignment weights (torchaudio `MMS_FA`) are CC BY-NC 4.0, which forbids
commercial use. The app is MIT and allows commercial use, so it does not ship them.
`charsiu/en_w2v2_fc_10ms` (10 ms frame classifier) states no license on its model card and was
trained on LibriSpeech with MFA labels, which would inflate its agreement with this reference.

## Result with the engine backend (16 Nov 2026, one run)

`make bench-phone-aligner PHONE_ALIGNER_ARGS="--per-speaker 25 --workers 4 --candidates ctc"`
at `a06f42567`, the engine's `ctc_wav2vec2` backend with the geometry's frame times: the same
1,000 utterances and 29,884 vowels as the run below.

**Run** — `make bench-phone-aligner` (LibriSpeech test-clean, engine CTC) on 2026-11-16 at `a06f42567`.

| Row | Transcript | Vowels | Onset within 20 / 50 ms | Onset median | Offset within 20 / 50 ms | Missed |
| --- | --- | ---: | --- | ---: | --- | ---: |
| floor | clean | 29,884 | 57.7 % / 84.0 % | 16.0 ms | 55.8 % / 82.5 % | 4.3 % |
| ctc | clean | 29,884 | 70.3 % / 91.8 % | 12.5 ms | 56.6 % / 84.4 % | 0.9 % |
| ctc, cells from 0 ms | clean | 29,884 | 76.7 % / 93.3 % | 10.0 ms | 62.0 % / 84.6 % | 2.0 % |
| ctc | next to a substituted word | 2,718 | 68.8 % / 90.1 % | 12.5 ms | 54.5 % / 82.2 % | 3.1 % |
| ctc | next to a deleted word | 2,718 | 66.3 % / 87.0 % | 12.5 ms | 51.9 % / 77.8 % | 5.6 % |
| ctc | next to an inserted word | 2,747 | 56.9 % / 76.3 % | 17.5 ms | 42.9 % / 67.3 % | 23.1 % |
| ctc | next to a word outside the dictionary | 2,718 | 68.3 % / 89.8 % | 12.5 ms | 53.9 % / 80.3 % | 3.4 % |

**Run** — `make bench-phone-aligner` (LibriSpeech test-clean, engine CTC) on 2026-11-16 at `a06f42567`.

| Row | All vowels, F1 / F2 / joint | Stressed, 60 ms or more, F1 / F2 / joint |
| --- | --- | --- |
| MFA | 14.29 / 14.48 / 10.31 | 12.96 / 12.45 / 9.31 |
| ctc | 16.01 / 16.34 / 11.17 | 13.16 / 13.03 / 9.48 |
| floor | 18.17 / 17.16 / 12.49 | 16.69 / 15.56 / 11.67 |

- The geometry's frame times raise the onset agreement within 20 ms from 68.2 % to 70.3 % and
  leave 0.9 % of vowels missed. Cells from 0 ms agree with MFA more often (76.7 %) and miss
  twice as many vowels (2.0 %). The backend keeps the geometry: the 2.5 ms offset is a property
  of the model, and MFA's own 10 ms frames are no reference for it.
- A word without a pronunciation, given the wildcard token, costs its neighbors about what a
  substituted word does (3.4 % missed against 3.1 %) and less than a deleted word (5.6 %).
- The spread rows have 503 groups (402 stressed) against 486 (385) below. The tables count only
  the speaker-vowel groups that have 10 tokens in every row. Without the Whisper row the old
  frame times give 504 groups (407 stressed); the geometry's frame times move some vowels
  across the 60 ms limit and give 503 (402). CTC's stressed-vowel spread is 9.48 against
  MFA's 9.31.
- A word without a pronunciation gets the time between the phones around it. Its wildcard
  token alone holds a median 13 % of MFA's length for the word, and the time between its
  neighbors a median 129 % (start within 28 ms and end within 43 ms of MFA's in the median;
  the full alignment's own word intervals are within 33 and 28 ms). Measured on the middle
  word of 185 of the utterances, one run.
- Peak RSS was 1,656 MB with five transcripts per utterance (1,327 MB with four on 15 Nov);
  the machine ran other jobs during both.

## Result (15 Nov 2026, one run, the benchmark's own CTC copy)

`make bench-phone-aligner PHONE_ALIGNER_ARGS="--per-speaker 25 --workers 4"` at `bc842faf6`:
1,000 test-clean utterances, 40 speakers, 7,917 s, 29,884 vowels. Agreement is with MFA's
automatic alignments, which are another aligner's output and no hand labels. The floor row
splits each of MFA's own word intervals into equal shares per phone, so it starts from word
boundaries the app would not have.

**Run** — `make bench-phone-aligner` (LibriSpeech test-clean, benchmark CTC) on 2026-11-15 at `bc842faf6`.

| Row | Transcript | Vowels | Onset within 20 / 50 ms | Onset median | Offset within 20 / 50 ms | Missed |
| --- | --- | ---: | --- | ---: | --- | ---: |
| floor | clean | 29,884 | 57.7 % / 84.0 % | 16.0 ms | 55.8 % / 82.5 % | 4.3 % |
| ctc | clean | 29,884 | 68.2 % / 91.6 % | 13.4 ms | 55.5 % / 85.0 % | 1.0 % |
| ctc | next to a substituted word | 2,718 | 66.8 % / 89.7 % | 13.9 ms | 53.6 % / 82.4 % | 3.1 % |
| ctc | next to a deleted word | 2,718 | 64.5 % / 86.5 % | 14.4 ms | 51.1 % / 78.1 % | 5.6 % |
| ctc | next to an inserted word | 2,747 | 56.4 % / 76.3 % | 16.9 ms | 42.4 % / 67.4 % | 23.2 % |
| whisper | clean | 29,600 | 17.9 % / 37.0 % | 75.0 ms | 18.1 % / 35.3 % | 45.7 % |

Spread of F1 and F2 within one speaker and vowel, measured at each row's own intervals (SD
in percent; 486 groups, 385 for stressed vowels of 60 ms or more):

**Run** — `make bench-phone-aligner` (LibriSpeech test-clean, benchmark CTC) on 2026-11-15 at `bc842faf6`.

| Row | All vowels, F1 / F2 / joint | Stressed, 60 ms or more, F1 / F2 / joint |
| --- | --- | --- |
| MFA | 14.31 / 14.41 / 10.25 | 13.05 / 12.53 / 9.42 |
| ctc | 16.40 / 16.37 / 11.42 | 13.69 / 13.39 / 9.83 |
| floor | 18.22 / 17.15 / 12.50 | 17.04 / 15.67 / 11.75 |
| whisper | 25.82 / 22.31 / 16.75 | 25.26 / 22.14 / 17.29 |

**Run** — `make bench-phone-aligner` (LibriSpeech test-clean, benchmark CTC) on 2026-11-15 at `bc842faf6`.

| Candidate | Model on disk | Peak RSS | Failed alignments |
| --- | ---: | ---: | --- |
| ctc | 318 MB | 1,327 MB | 0 |
| whisper | 486 MB | 1,344 MB | 7 of 1,000 |

Reading:

- The CTC candidate places vowel onsets closer to MFA's than the floor does (68.2 % against
  57.7 % within 20 ms) and misses 1.0 % of vowels. Its offsets match the floor within 20 ms and
  beat it by 2.4 points within 50 ms. Without the 255 word tokens outside CMUdict the clean row
  reads 68.15 % and 0.99 %.
- On stressed vowels of 60 ms or more, the CTC intervals give a per-vowel spread 0.4 points
  above MFA's (9.83 against 9.42), and 1.9 points under the floor's.
- A wrong word in the transcript costs its neighbors little when it replaces or drops a
  spoken word. A word in the text that was not spoken costs more: 23.2 % of the neighboring
  vowels are missed.
- Whisper's cross-attention timing with equal shares per phone misses 45.7 % of vowels. The
  median onset distance from MFA is 75 ms over all paired vowels and 37 ms over those that
  overlap. It is not usable for vowel intervals. All seven failed alignments are transcripts
  with an apostrophe word (`o'clock`, `cap'n`) that Whisper's tokens split and the harness's
  word grouping then rejects.
- Every inserted word in this run is `garden`, and 17 of the 1,000 transcripts are too short to
  edit, so each edit row holds 983 utterances.
- Time per audio second was recorded (CTC 0.096, Whisper 0.193, medians) while other
  benchmarks shared the machine, so the timing is inconclusive.
- Unmeasured: a hand-labeled reference, voices outside read American English, and the
  browser's memory with a 318 MB model.

Review measurements (one run each, scripts outside the repo; the stored alignments and the
recorded tables were recomputed first and every cell matched):

- **Whisper's word boundaries are the cause, the harness is not.** On 50 utterances the
  ordinary `transcribe(word_timestamps=True)` word boundaries sit a median 0 ms from the
  harness's. On the same 1,498 vowels, equal shares of the harness's words miss 43.4 %, of the
  ordinary transcription's words 41.3 %, and of MFA's words 3.4 %.
- **The floor is given MFA's word boundaries.** The whole utterance split equally per phone
  puts 3.9 % of onsets within 20 ms and misses 81.4 %.
- **The CTC percentages depend on how frames map to time.** The harness spreads the
  recording's duration over the emission count. The same paths with fixed 20 ms cells from 0
  give 76.7 % of onsets within 20 ms, 62.0 % of offsets and 2.0 % missed; from 2.5 ms, 70.3 %,
  56.6 % and 0.9 %. The engine's backend takes the origin from the model's geometry (2.5 ms) and reports the
  0 ms origin beside it.
- **The spread order holds on shared tokens.** On the stressed vowels of 60 ms or more that
  every row measured (6,777 tokens, 371 groups) the joint spread is 8.70 for MFA, 9.11 for CTC,
  10.51 for the floor and 16.45 for Whisper.
- **CTC vowels can leave MFA's word.** 355 of the 29,884 clean vowels extend past their MFA
  word interval; the trellis orders phones and has no word-time anchor.

## Phone-interval contract

`contract.py` is the harness form. The production form:

- `AlignmentRequest` gains an optional `pronunciations: tuple[tuple[str, ...], ...] | None`, one
  per transcript word, chosen by a shared lexicon step, so both benchmark candidates label vowels
  from the same text. The CTC backend requires it; the installed report's transcript fallback
  uses word timestamps without it.
- `PhoneSegment` gains `word_index: int | None` and `confidence: float | None`, and
  `AlignedVowelSegment` gains `stress: int | None`, `word_index: int | None` and `confidence`; `vowel_class` comes from the
  dictionary vowel, never from measured formants.
- `AlignmentBackendName` gains one name per backend (`ctc_wav2vec2`), with the model revision
  in `AlignmentResult.metadata` and a method version per backend (`ALIGNMENT_METHOD_VERSIONS`).
- A diphthong's `vowel_class` is the class of its first element: AY and AW are `open`, OY is
  `mid-back`.

## Stressed vowel formants on cached speech

Run `uv run python -m benchmarks.passage_vowels` with the cached CMU ARCTIC SLT
0.95 release. It checks the pinned digest and makes no downloads. ARCTIC BDL, CLB,
RMS, SLT and Palette were cached. SLT includes recorded phone boundaries and
syllable stress in the Festival utterances.

On SLT a0001–a0040, group stressed vowels with a complete aligned Burg triple and
voiced frames at least 25 ms inside each boundary. Skip utterances where the
syllable and vowel counts differ. For groups of at least five tokens, compare
median Burg F1–F3 with the first three peaks of a pooled harmonic envelope.
Add 6 dB/octave to the frame-relative harmonic levels, smooth with a Gaussian
kernel (90 Hz standard deviation) and require 2 dB prominence and 300 Hz separation.

Seven of 13 groups yielded three peaks. For AE the medians were 798, 1984 and
3046 Hz and the peaks were 790, 1830 and 3070 Hz. For IY only one peak remained.
This is a coverage and agreement check on one speaker. The archive supplies no
reference formants, and a missing peak can change the order of the others.
