# Browser speaker inference

Browser speaker inference is an optional installed package. `BrowserSpeakerInference`
uses the shared `compute_speaker_features` function, then runs the pinned
WeSpeaker VoxCeleb ResNet34 LM ONNX artifact in a dedicated ONNX Runtime Web
1.24.3 worker with the CPU/WASM provider and one thread.

The acoustic worker owns Praat resampling and the existing NumPy Fbank code:
resample above 16 kHz with precision 50, average channels, 25 ms frames with a
10 ms hop, frame DC removal, preemphasis 0.97, Povey window, 80 mel bins from
20 to 7600 Hz, natural log floor 1e-10, utterance mean subtraction, and
`float32[1,T,80]` input. The output is a finite, L2-normalized 256-vector.
`compute_speaker_embedding` uses the same feature function for native inference.

## Installation and lifecycle

Build the optional package from the pinned local model and `npm ci` dependencies:

```sh
uv run python web/app/inference/speaker-package.py /path/to/voxceleb_resnet34_LM.onnx /path/to/speaker-package
```

The output directory must be empty. The builder splits files exceeding 24 MiB
into hashed parts for static hosting. Logical-file metadata preserves the original
size and SHA-256; `readPackageFile` reconstructs and verifies the exact bytes.

Publish that directory and pass its `manifest.json` URL to `PackageInstaller.install`.
The package holds 26,530,309 bytes of model weights, 12,361,745 bytes of WASM, and
24,274 bytes of runtime module code. It also carries the model attribution
(`WESPEAKER-MODEL-NOTICE.txt`), the CC BY 4.0 license text that the VoxCeleb-trained
model follows, and the ONNX Runtime license and third-party notices, copied from
`web/app/inference/speaker-licenses/`. The installer verifies each asset and publishes
the version atomically. Inference reads installed bytes through its package lease.
The app service worker serves those versioned packages offline.

The inference service validates the exact model, WASM, module, and preprocessing
identities. Capability states are `uninstalled`, `incompatible`, `unsupported`,
`failed`, and `available`. No model is fetched during ordinary acoustic analysis.

Feature extraction and ONNX inference hold one exclusive acoustic scheduler lease.
The feature worker is terminated before the ONNX assets are allocated. Completion,
failure, and cancellation terminate the ONNX worker and release both leases.
Model removal cancels active inference, waits for cleanup, then asks the installer
to remove its cache. Another tab's lease prevents removal until that tab releases
it. The manifest's 512 MiB memory estimate is a planning allowance; peak process
memory depends on the browser and recording duration.

## Artifact cohorts and upgrades

Private browser embedding records have schema version 2, model name/version,
`artifact_sha256`, `preprocessing_id`, and the normalized vector. The preprocessing
identity hashes this UTF-8 recipe string:

```text
praat-resample-16000-precision50-if-higher;mono-mean-float64;fbank-source:e181809843a7327fec0af093dacbd5c58a62cdabe8b583a05aa22181015cca05;batch-float32;embedding-l2-float32
```

The Fbank source hash identifies `engine/neural/features.py`. Recipe or artifact
changes require a new identity and package version. Runtime upgrades require
numerical parity evidence before they can produce records in the same cohort.

`asPipelineEmbedding` validates identities and the normalized vector before
passing the existing `(vector, name, version)` boundary to the shared pipeline.
History comparison calls the shared Python `cosine_similarity`, including its
six-decimal result rounding. Enrollment names follow the existing ASCII
letter/digit/hyphen/underscore policy and normalize to lowercase.

`BrowserSpeakerHistory` stores private reference and session records under
`speaker-references` and `speaker-embeddings` in the settings store. Full local
export/import retains these records and their identities. Storage mutations use atomic IndexedDB updates. The storage deletion transaction
removes the session embedding and prevents late completions from restoring it.

Only the currently pinned artifact/preprocessing cohort is eligible. The earliest
eligible saved session anchors the default trajectory. Missing, legacy, and
incompatible session embeddings increase `unavailable_session_count`. Incompatible
named references fail explicitly. Imported native records that only carry name
and version remain ineligible because their artifact identity cannot be proven.
Upgrade recovery is deliberate re-enrollment or recomputation from retained audio.
Model removal retains enrolled references and history for later reinstallation.

## Verification and release matrix

`spikes/speaker_browser/evidence.json` records a native/browser comparison of the
committed public CMU SLT speech fixture and its deterministic stereo 44.1 kHz
resampling case. `prepare.py` compiles the actual production speaker worker;
`worker.js` invokes it after shared Python feature extraction. `compare.py` fails
unless feature maximum absolute error is at most 1e-4, normalized embedding error
is at most 1e-4, and embedding cosine agreement is at least 0.999999.

The recorded run uses the owned Parselmouth 0.4.7/Praat 6.1.38 build, Pyodide
0.29.5, and NumPy 2.2.5. Native ONNX Runtime was 1.24.4 and browser runtime was
1.24.3. Features match exactly in both cases; the evidence records embedding
errors and elapsed times. The `neural` extra now pins native ONNX Runtime to
1.24.3, the browser version; the evidence has not been re-recorded since. The network trace is written beside the raw browser
result and contains the local probe assets only.

| Browser/device | CPU/WASM numerical proof | Release status |
| --- | --- | --- |
| Chrome 153, macOS arm64 | Passed on both fixtures | Verified scientific baseline |
| Safari, macOS/iOS | Pending | Unverified |
| Firefox | Pending | Unverified |
| Chromium, Android/Windows | Pending | Unverified |
| WebGPU | Pending | Disabled |

Lifecycle tests cover freeing the acoustic worker before allocating model assets,
cancellation during model removal, reference/history reload, and exclusion of
legacy or incompatible imports. These tests exercise the inference service and
history layer. Application release tests must also exercise enrollment, trajectory,
installed-package offline reload, and removal through the assembled adapter.
