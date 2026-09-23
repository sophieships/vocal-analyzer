# Browser speech candidate gates (#584, #585)

These runnable research harnesses leave browser transcription and phoneme
alignment unavailable in the product. The first real-browser measurements prove
execution and structured output. Production approval requires independently
labeled representative speech and the resource/browser matrix below.

## Pinned candidates and fixture

| Component | Pin | Method/license |
| --- | --- | --- |
| Whisper runtime | [whisper.cpp 1.7.6, a8d002cf](https://github.com/ggml-org/whisper.cpp/tree/a8d002cfd879315632a579e73f0148d06959de36) | MIT; synchronous single-thread SIMD inside a module worker |
| Whisper model | [tiny.en Q5_1, model revision 5359861c](https://huggingface.co/ggerganov/whisper.cpp/tree/5359861c739e955e79d9a303bcbc70fb988958b1) | MIT; English; 32,166,155 bytes; SHA-256 `c77c5766f1cef09b6b7d47f21b546cbddd4157886b3b5d6d4f709e91e66c7c2b` |
| Alignment runtime | [PocketSphinx 5.0.4, a9ec4b88](https://github.com/cmusphinx/pocketsphinx/tree/a9ec4b881de75771d8e6b8ded2823266589cbd5d) | BSD; two-pass `ps_set_align_text` / `ps_set_alignment`; separate method identity from MFA |
| Alignment model | Same PocketSphinx revision, `model/en-us/en-us` and `cmudict-en-us.dict` | Generic US English acoustic model; CMU dictionary; bundled copyright notices apply |
| Compiler | Emscripten 4.0.9 | SDK revision and download hashes in `../browser-runtime/runtime.lock.json` |
| Speech fixture | `fixtures/jfk.wav`, copied byte-for-byte from pinned whisper.cpp `samples/jfk.wav` | JFK inaugural excerpt distributed in upstream MIT source tree; 16 kHz mono PCM16, 11 seconds; SHA-256 `59dfb9a4acb36fe2a2affc14bacbee2920ff435cb13cc314a08c13f66ba7860e` |

The fixture's reference text is “And so my fellow Americans ask not what your
country can do for you ask what you can do for your country.” It has 22 words.
Its word and phone boundaries have **no independent human labels** in this
repository. Generated predictions cannot serve as accuracy ground truth.

`EMSCRIPTEN-LICENSE`, `WHISPER-LICENSE`, `WHISPER-MODEL-LICENSE`, `POCKETSPHINX-LICENSE`,
`POCKETSPHINX-MODEL-LICENSE`, and `CMUDICT-LICENSE` retain the applicable upstream notices.
`WHISPER-MODEL-LICENSE` is OpenAI's Whisper license, which covers the converted model
weights. `CMUDICT-LICENSE` is the CMU Pronouncing Dictionary license from
[cmudict 74790861](https://github.com/cmusphinx/cmudict/blob/74790861f652b15e4ac49015a90074ad62a27690/LICENSE);
it covers `cmudict-en-us.dict`. Model
distribution must retain the notices; the alignment probe packages model bytes
directly from the pinned PocketSphinx source tree.

## Reproduce

Use the Emscripten 4.0.9 SDK prepared by the acoustic runtime build, an empty
scratch directory for each build, CMake, Git, Node, and Playwright Chromium.
The package installer supplies caching and validation; speech has no second
installer.

```sh
export EMSDK=/absolute/path/to/emsdk
export SPEECH_BUILD_DIR=/tmp/browser-speech-build
bash web/browser-speech/build.sh
curl -fL https://huggingface.co/ggerganov/whisper.cpp/resolve/5359861c739e955e79d9a303bcbc70fb988958b1/ggml-tiny.en-q5_1.bin -o /tmp/ggml-tiny.en-q5_1.bin
node web/browser-speech/package.mjs "$SPEECH_BUILD_DIR/build" /tmp/ggml-tiny.en-q5_1.bin /tmp/browser-speech-package
node web/browser-speech/probe.mjs /tmp/browser-speech-package > /tmp/browser-speech-results.json
export ALIGNMENT_BUILD_DIR=/tmp/browser-alignment-build
bash web/browser-speech/build-alignment.sh
node web/browser-speech/alignment-probe.mjs "$ALIGNMENT_BUILD_DIR/build" > /tmp/browser-alignment-results.json
```

If Playwright is installed outside this project, set `PLAYWRIGHT_MODULE` to its
absolute `index.mjs` path. Build and inference commands should use the repository's
completion notification helper when launched as long-running agent work.

`package.mjs` validates the model hash before emitting the existing model-package
manifest with sizes, hashes, versions, required capabilities, and license links.
Assets larger than 24 MiB are split into hashed physical parts. The shared
`readPackageFile` helper assembles the declared logical file and verifies its
whole-file hash, keeping every deployed model asset below the Pages limit.
Install that manifest with `PackageInstaller.install`, acquire its `PackageLease`,
and pass the lease to `BrowserTranscriptionCandidate`. The class uses a single
worker, refuses overlapping jobs, and terminates the worker on cancellation,
failure, disposal, or the five-minute timeout. A disposed instance requires a new
lease. Package release is idempotent. The immutable package version stays leased
until disposal. Worker input rechecks the exact model digest. Unsupported SIMD
fails module loading.

The initial candidate accepts normalized mono Float32 PCM at exactly 16 kHz,
English, and durations in `(0, 30]` seconds. It refuses longer input before
inference. No chunking method has been validated. The C binding returns text and
word intervals directly; the adapter rejects malformed, overlapping, zero-length,
or out-of-recording intervals. Empty runtime segments are excluded by the binding.
Confidence is explicitly unknown (`null`). Word timing method identity is
`whisper-cpp-token-timestamps-split-on-word-v1`.

For a comparison with the current native backend, run in an environment with the
transcription extras and downloaded MLX models:

```sh
export VOCAL_ANALYZER_DATA_DIR=/tmp/browser-speech-native-data
export VOCAL_ANALYZER_CONFIG_DIR=/tmp/browser-speech-native-config
uv run python web/browser-speech/native-baseline.py > /tmp/browser-native-results.json
uv run python web/browser-speech/compare.py /tmp/browser-speech-results.json /tmp/browser-native-results.json > /tmp/browser-speech-comparison.json
```

The comparison calls `run_analysis_pipeline` with supplied `TranscriptResult`
objects. Existing word-gated sibilants, segment formants, timeline, and alignment
status functions calculate the results. Candidate model/backend identity is
retained. This establishes an injection path for validation; quality approval
must precede exposing it as a browser capability.

## First execution measurements

Measured 2026-09-21 on the development Apple Silicon host in headless Chromium
153.0.8010.12. These are single-host feasibility measurements.

| Measurement | Result |
| --- | --- |
| Whisper model load including hash verification | 135.3 ms |
| Whisper repeated inference | 8,220.0 ms, 8,129.7 ms; identical structured outputs |
| Whisper recognized text | All 22 reference words, punctuation/case ignored |
| Word interval structural coverage | 22/22 words, positive/nonoverlapping/in-bounds |
| Offline inference with loaded worker | Both runs completed with browser networking disabled |
| Cancellation during inference | Worker terminated, AbortError returned, lease released once |
| Over-limit input | 30 seconds + 1 sample refused before inference |
| Whisper runtime assets | 42,106-byte JS + 1,002,571-byte WASM |
| Whisper memory configuration | Initial WASM heap 256 MiB, maximum 1 GiB; total browser RSS unmeasured |
| PocketSphinx compile | Unmodified C library builds with Emscripten 4.0.9; binding links |
| PocketSphinx alignment | 79 positive ordered phone intervals in 415.1 ms |
| PocketSphinx assets | 93,185-byte JS + 380,068-byte WASM + 9,883,204-byte model/dictionary data |
| PocketSphinx memory configuration | Initial WASM heap 64 MiB, maximum 256 MiB; total browser RSS unmeasured |

Cold offline startup through the installed service worker, constrained-memory
failure/recovery, mobile devices, Firefox, and Safari remain unmeasured for these
speech packages. The generic installer has its own independent coverage. These
results establish loaded-worker offline execution only.

The existing native MLX path was measured with `mlx-whisper 0.4.3`, `mlx 0.31.2`,
and `praat-parselmouth 0.4.7`. Cached model revisions were
`mlx-community/whisper-tiny-mlx@6caf9c55601caafbe6508a8b0d216bdf4783c4e8`
and `mlx-community/whisper-small-mlx@45f3915923c7a79a5a5b5a7d909d39aeb0e5630e`.
Both native models also recognized the same 22 words. `compare.py` produced:

| Candidate difference from native | MLX tiny | MLX small (current default size) |
| --- | --- | --- |
| Mean absolute word boundary difference | 377.7 ms | 305.5 ms |
| p95 absolute boundary difference | 710.0 ms | 1,068.0 ms |
| Maximum boundary difference | 990.0 ms | 1,170.0 ms |
| Shared per-word F1 median/p95 absolute difference | 14.8 / 199.4 Hz | 33.8 / 138.0 Hz |
| Shared per-word F2 median/p95 absolute difference | 44.6 / 504.3 Hz | 48.7 / 330.2 Hz |
| Shared per-word F3 median/p95 absolute difference | 51.5 / 227.6 Hz | 40.9 / 167.4 Hz |

Formant comparisons have 21 matched words with valid values in both outputs.
All three transcripts produce unavailable word-gated sibilants with reason
`no_sibilant_frames_in_words` on this fixture; this supplies no positive sibilant
regression evidence. Phone layers remain `phone_model_unavailable` in all three
shared-pipeline outputs. The substantial boundary and downstream formant
differences support withholding production transcription. Native predictions
are comparison baselines, and independent labels are required to determine
accuracy.

## Release criteria

The criteria below are proposed explicit release gates, subject to domain review.
They are requirements for future measurements rather than validated tolerances.

| Gate | Required evidence | Current decision |
| --- | --- | --- |
| Word recognition | Human transcript fixtures spanning high-F0, noisy, short, paused, and boundary speech; aggregate WER <= 15%, each group <= 25% | Exact text on one fixture; representative coverage pending |
| Word boundaries | Independently labeled matching words; >= 95% coverage; median absolute boundary error <= 50 ms and p95 <= 150 ms | No human boundary labels; pending |
| Word-dependent metrics | Compare existing shared pipeline; sibilant gate frame overlap >= 90%; median per-word F1/F2/F3 difference <= 5% on valid labeled windows; review missingness changes | Native comparison is screening evidence; representative regression pending |
| Phone boundaries | Independently labeled phones, >= 95% coverage; median error <= 20 ms, p95 <= 50 ms; evaluate every speech group | Runnable 79-phone output; all accuracy measurements pending |
| Aligned vowels | Compare shared phonetic-vowel formants and coverage against independent reference intervals; median F1/F2/F3 difference <= 5%; review all missingness/method changes | Pending |
| Resource limits | Loaded offline and cold offline reinstall/reload; repeated jobs/cancel; peak process memory <= 1 GiB; real-time factor <= 2 on declared minimum desktop/mobile devices; explicit refusal/recovery at limits | One desktop timing/cancel/length run passes; memory/mobile/cold-start pending |
| Redistribution | Runtime/model/dictionary/fixture notices retained; hashes and sizes locked; review full selected model chain | Pinned source and notices recorded; release review pending |

The current native default is multilingual `small`, selecting MLX on Apple
Silicon or faster-whisper elsewhere. The candidate is English-only quantized
`tiny.en`, with greedy decoding and whisper.cpp token timestamp splitting.
Language, weights, quantization, decoding, and timing algorithm differ. A common
Whisper family name does not establish timing or scientific equivalence.

## Alignment feature inventory and decision

| Existing feature | Required interval source | Static browser decision |
| --- | --- | --- |
| Whole-recording acoustics, energy sibilants | Audio | Independently releasable |
| Acoustic-vowel regions and per-vowel resonance | Acoustic regions from existing engine | Independently releasable with existing method identity |
| Transcript text and word timeline | Word intervals | Unavailable until transcription gate passes |
| Per-word formants, orthography-gated sibilants | Word intervals | Same transcription gate |
| Phone timeline and /s z/ phone-gated sibilants | Phoneme intervals | Unavailable; `phone_model_unavailable` |
| Phonetic-vowel timeline, aligned-vowel resonance | Labeled phonetic vowel intervals | Unavailable; `phone_model_unavailable` |

The existing MFA adapter launches an external `mfa align` process against temporary
audio/transcript files and caller-supplied dictionary/acoustic models. It parses
only the word TextGrid tier. The current web/shared pipeline explicitly reports
word-only fallback when MFA is requested. Selecting the existing HTTP adapter can
use the native transcription path; it does not itself provide phone alignment.

[MFA's installation documentation](https://montreal-forced-aligner.readthedocs.io/en/latest/installation.html)
requires Conda and the Kaldi/OpenFst toolchain. Its documented container workflow
also initializes a PostgreSQL-backed server. The present subprocess/native-binary
adapter cannot run in browser Pyodide as written. This is concrete dependency and
adapter evidence; no complete MFA cross-compilation was attempted here.

PocketSphinx supplies an existing C aligner with actual two-pass phoneme alignment,
and the committed harness demonstrates browser execution. It uses its own English
acoustic model and dictionary. Its phoneme predictions require separate scientific
validation and method provenance before metric integration. Both candidates stay
gated; the core acoustic release can proceed independently.
