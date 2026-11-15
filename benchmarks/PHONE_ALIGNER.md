# Phone aligner measurement (#1236)

`benchmarks/phone_aligner/` measures phone-level forced aligners for the installed app's
per-vowel reading after a take, on supplied text and on an edited transcript. It is part of #585's
gate (accuracy, resources, redistribution, method identity) and changes no production code.

## Run

```sh
make bench-phone-aligner PHONE_ALIGNER_ARGS="--workers 6"
```

It runs `uv run --extra transcribe --extra neural python -m benchmarks.phone_aligner.run`: the
existing `transcribe` and `neural` extras, with nothing added to the default install. Options:
`--per-speaker N` and `--limit N` (0 = all), `--candidates ctc whisper`, `--ctc-variant
{int8,uint8,fp16,fp32}`, `--threads`, `--workers` (formant measurement processes), `--min-tokens`
(per speaker and vowel, default 10), `--out DIR`, and `--skip-align` to rescore the alignments
already in `--out`. Results land in `benchmarks/.artifacts/phone-aligner/<UTC timestamp>/`:
`report.md`, `report.json`, one `<candidate>.jsonl` with every alignment and one
`<candidate>.resources.json`.

Downloads, into `benchmarks/.cache/` and fetched once, each checked against a pinned digest:

| File | Size | Licence | Use |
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
and three edits at one hashed word position: a wrong word, a missing word and an extra word.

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

## Candidates

1. **CTC** (`ctc.py`): `facebook/wav2vec2-lv-60-espeak-cv-ft` in ONNX Runtime, Viterbi CTC
   alignment of the dictionary phones. The model's tokenizer phonemizes with espeak-ng (GPL-3.0);
   the harness maps CMUdict phones to the model's espeak symbols instead. Blank frames inside a
   word are split between its neighbouring phones; blanks between words stay unassigned. 20 ms
   frames.
2. **Whisper forced** (`whisper_forced.py`): the app's faster-whisper runtime, `small` at int8,
   aligning the given text with `WhisperModel.find_alignment`. This is openai-whisper's
   word-timestamp method:
   - The decoder is fed the start-of-transcript tokens, English, transcribe, no-timestamps, the
     text tokens and end-of-text.
   - The cross-attention weights of the ten alignment heads in the model's `config.json` are
     cropped to the audio's frames, softmaxed, standardised across tokens, median-filtered
     along time (width 7) and averaged over the heads.
   - DTW over the result assigns each token a 20 ms encoder frame.
   - A word starts at the frame of its first token and ends at the frame of the next word's first
     token, so words never leave gaps. Leading silence and pauses become part of the word that
     follows them.
   - Audio up to 29.5 s is one window; it is log-mel'd unpadded and the mel is zero-padded to
     30 s, as faster-whisper does when it transcribes.
   - The text is tokenized with the merge the pinned `tokenizer.json` lacks restored (see the
     module docstring).

   On the five smoke utterances, these word times equal openai-whisper 20250625's own
   `find_alignment` (fp32, PyTorch) within one 20 ms step on all 125 words, median difference
   0 ms. faster-whisper's transcription clean-up (clamping long words next to sentence-end
   punctuation) has no punctuation to act on in forced text. Phones are equal shares of each
   word.

For the full run, `--per-speaker 40` (1,576 utterances, 3.4 h of audio) gives every one of the
40 speakers at least 14 reference tokens of each of /i ɪ ɛ æ aɪ eɪ ʌ~ə/ (IY IH EH AE AY EY AH).
That leaves room for the formant measurement to reject about 30 % of vowels and still keep 10
tokens; it rejected 50 of 171 on the smoke. `--per-speaker 25` (1,000 utterances, 2.2 h) gives
every speaker 10 reference tokens of each vowel and 36 of 40 speakers 14. EY is the rarest
vowel.

Not run: MMS forced-alignment weights are CC BY-NC 4.0, which an MIT app cannot ship.
`charsiu/en_w2v2_fc_10ms` (10 ms frame classifier) states no licence on its model card and was
trained on LibriSpeech with MFA labels, which would inflate its agreement with this reference.

## Proposed phone-interval contract

`contract.py` is the harness form. For production:

- `AlignmentRequest` gains `pronunciations: tuple[tuple[str, ...], ...]`, one per transcript word,
  chosen by a shared lexicon step, so every backend labels vowels from the same text.
- `PhoneSegment` gains `word_index: int` and `confidence: float | None`, and `AlignedVowelSegment`
  gains `stress: int | None`, `word_index` and `confidence`; `vowel_class` comes from the
  dictionary vowel, never from measured formants.
- `AlignmentBackendName` gains one name per backend (for example `ctc_wav2vec2`), with the model
  revision in `AlignmentResult.metadata` and a method version per backend.
