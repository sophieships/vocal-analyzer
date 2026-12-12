# WeSpeaker speaker model

Speaker similarity compares a 256-d speaker embedding of a recording with a
stored embedding: an enrolled reference, or the earliest compatible saved
session. This page covers the pinned model, how the native and browser
pipelines run it, the gate chain and the browser package. What a user sees
and how to read it is in the user guide (`docs/user/en/speaker-similarity.md`).

The value is a descriptive tracking cue. It is not speaker verification and
not a judgment against a population, so no default references ship with
the project, and the analyzer caps reported confidence at `moderate`.

## Pinned model

| Field        | Value                                                     |
|--------------|-----------------------------------------------------------|
| Name         | `wespeaker_voxceleb_resnet34`                             |
| Version      | `LM`                                                      |
| Filename     | `voxceleb_resnet34_LM.onnx`                               |
| SHA256       | `7bb2f06e9df17cdf1ef14ee8a15ab08ed28e8d0ef5054ee135741560df2ec068` |
| Input spec   | `float32[1, T, 80]` (T = fbank frames)                    |
| Output spec  | `float32[1, 256]` (L2-normalized after inference)         |
| Source       | Hugging Face: `Wespeaker/wespeaker-voxceleb-resnet34-LM`  |

The manifest is in `src/vocal_analyzer/engine/neural/manifest.py`. The SHA256
must match the exact bytes of the downloaded `.onnx`; if it does not,
`load_inference_session` raises `ModelIntegrityError` instead of running the
model. If the publisher re-releases the file, bump `version` and `sha256`
together; changing one without the other is a bug.

No model ships with the package. The model path is
`resolve_model_path(name, version, filename)`, which is
`<model root>/<name>/<version>/<filename>`. The model root is
`<user_cache_dir>/models`, or `VOCAL_ANALYZER_MODEL_CACHE` used as given
when it is set. The download steps for users, with the path on each platform
and in Docker, are in the user guide (`docs/user/en/install.md`).

## Features

Native and browser inference share `compute_speaker_features`
(`engine/neural/features.py`): resample above 16 kHz with precision 50,
average channels, 25 ms frames with a 10 ms hop, frame DC removal,
pre-emphasis 0.97, Povey window, 80 mel bins from 20 to 7600 Hz, natural log
with a 1e-10 floor, utterance mean subtraction, and `float32[1,T,80]` input.
The output is a finite, L2-normalized 256-vector.

## Enrollment

References are created from Settings → Speaker references, with
`vocal-analyzer enroll-reference`, or through `POST /api/v1/references`.
The enrollment JSON lives at `<user_data_dir>/enrollments/<sanitized-name>.json`
and records the L2-normalized embedding, the model name and version, the
source audio path and sha256 (provenance only; the source is never re-read),
and an ISO 8601 creation timestamp.

Names are sanitized to lowercase ASCII letters, digits, hyphen and
underscore, capped at 64 characters, and may not start with a dot or contain
path separators. Enrolling an existing name overwrites it, because people
re-record their references as their voice changes.

## Gate chain

`--speaker-reference NAME` on `analyze` implies
`--speaker-similarity-method cosine` unless the user passed `off`. The
analyzer checks these gates in order and returns `None` plus the reason code
of the first one that fails:

| Reason code                      | Failing condition                                     |
|----------------------------------|-------------------------------------------------------|
| `speaker_similarity_disabled`    | method is `"off"`                                     |
| `no_reference`                   | `--speaker-reference` was not supplied                |
| `sample_rate_below_16khz`        | audio below the Nyquist required for 7600 Hz fmax     |
| `onnxruntime_not_available`      | the `[neural]` extra is not installed                 |
| `model_not_downloaded`           | the pinned ONNX file is missing on disk               |
| `native_inference_not_loaded`    | the engine ran without `native_inference`             |
| `enrollment_not_found`           | the named enrollment file does not exist              |
| `enrollment_malformed`           | the enrollment file exists but failed to parse        |
| `embedding_model_mismatch`       | enrollment was computed under a different model       |
| `model_integrity_mismatch`       | sha256 of the file does not match the manifest        |
| `audio_too_short`                | input is shorter than one 25 ms frame                 |
| `embedding_unusable`             | model returned an embedding with non-positive L2 norm |
| `inference_failed`               | `onnxruntime` raised mid-session                      |

The reason codes ride on the `speaker_similarity` `MetricEvidence` entry, so
every surface can render an "unavailable because X" state.

## Saved-session trajectory

When the extra and model are available, each completed web analysis stores
its model-versioned embedding as a private sidecar (`speaker-embedding.json`)
in the session's job directory. This is best-effort: a missing extra or model,
short audio or a failed write never fails the acoustic analysis.

When the vector cannot be saved, the installed app and the browser version
both complete the job as `done` without it and record the failure in the
job's `speaker_vector_error` (`{"code": "speaker_vector_save_failed",
"message": "The speaker vector could not be saved (OSError)."}`, returned by
`GET /api/v1/jobs/{id}` and kept on the browser's stored job). The message
names only the error class; the full error goes to the log. The next similarity-trajectory read recomputes that session's
vector from its stored audio, saves it and clears the field; until then, or if
recomputing fails, the session counts toward `unavailable_session_count`.

Progress plots the optional **Similarity** series against the earliest usable
session in the newest usable model cohort, so an embedding from an older
pinned model does not hide a compatible run of newer sessions.
`GET /api/v1/sessions/similarity-trajectory?reference=earliest` returns the
same scores; passing an enrolled reference name instead compares compatible
sessions with that reference. The response holds cosine scores, session
labels and timestamps, and reference metadata. It never returns raw
embeddings. The anchor session scores exactly `1.0` against itself.

## Browser package

The browser build can run the same model as an optional installed package.
`BrowserSpeakerInference` (`web/app/inference/speaker.ts`) runs the ONNX file
in a dedicated ONNX Runtime Web worker with the CPU/WASM provider and
one thread. The acoustic worker decodes mono PCM and computes the 80-bin
filterbank in TypeScript. It uses the pinned precision-50 resampling recipe
above 16 kHz. The trajectory computes cosine scores directly from compatible
vectors and rounds to six decimal places. Neither operation loads Pyodide. The
browser release publishes the package under `/models/<manifest-sha256>/` and
names it in `release.json` as `speakerPackage`
([browser release](../deploy/browser-pages-release.md#assemble-a-release)).
Settings → Analyzer installs and removes it with the shared package
controls (`web/app/settings-device.ts`); removal goes through
`BrowserSpeakerInference.remove`, which stops a running inference first.
Until it is installed, a browser analysis records `model_not_installed`.

Build the package from the pinned local model and `npm ci` dependencies:

```sh
uv run python web/app/inference/speaker-package.py /path/to/voxceleb_resnet34_LM.onnx /path/to/speaker-package
```

The output directory must be empty. Files over 24 MiB are split into hashed
parts for static hosting; logical-file metadata keeps the original size and
SHA-256, and `readPackageFile` reconstructs and verifies the bytes. Release
assembly publishes the directory (`--speaker-package-dir`); its `manifest.json`
URL is what `PackageInstaller.install` takes. The
package holds 26,530,309 bytes of model weights, the WASM and runtime module,
plus the model attribution
(`WESPEAKER-MODEL-NOTICE.txt`), the CC BY 4.0 license text the
VoxCeleb-trained model follows, and the ONNX Runtime license and third-party
notices from `web/app/inference/speaker-licenses/`. The installer verifies
each asset and publishes the version atomically; the service worker serves
installed packages offline.

The builder and the browser validate the runtime version and file hashes against
`web/app/inference/speaker-runtime.json`. Update that pin with the npm dependency
and the native `neural` extra in `pyproject.toml`. The inference service also
validates the model and preprocessing identities. Capability states are `uninstalled`,
`incompatible`, `unsupported`, `failed` and `available`. No model is fetched
during ordinary acoustic analysis.

Feature extraction and ONNX inference hold one exclusive acoustic scheduler
lease. The feature worker is terminated before the ONNX assets are allocated.
Completion, failure and cancellation terminate the ONNX worker and release
both leases. Model removal cancels active inference, waits for cleanup, then
asks the installer to remove its cache; another tab's lease blocks removal
until that tab releases it. The manifest's 512 MiB memory estimate is a
planning allowance; peak memory depends on the browser and recording length.

### Cohorts and upgrades

Private browser embedding records and native session sidecars
(`speaker-embedding.json` in the job directory) have schema version 2, model
name and version, `artifact_sha256`, `preprocessing_id` and the normalized
vector. Native enrollments carry the same two identity fields. Both sides
stamp the same preprocessing identity, which hashes this UTF-8 recipe string:

```text
praat-resample-16000-precision50-if-higher;mono-mean-float64;fbank-source:e181809843a7327fec0af093dacbd5c58a62cdabe8b583a05aa22181015cca05;batch-float32;embedding-l2-float32
```

The Fbank source hash identifies `engine/neural/features.py`. A recipe or
artifact change requires a new identity and package version;
`WESPEAKER_PREPROCESSING_ID` in `engine/neural/manifest.py` and
`web/app/inference/speaker-identity.ts` change together. A runtime
upgrade requires numerical parity evidence before it can produce records in
the same cohort.

`asPipelineEmbedding` validates identities and the vector before passing
`(vector, name, version)` to the shared pipeline. History comparison calls
the shared Python `cosine_similarity`, including its six-decimal rounding.
`BrowserSpeakerHistory` stores reference and session records under
`speaker-references` and `speaker-embeddings` in the settings store. Full
local export and import keep these records and their identities. Storage
mutations use atomic IndexedDB updates, and the delete transaction removes
the session embedding so a late completion cannot restore it.

Only the current artifact and preprocessing cohort is eligible. Missing,
legacy and incompatible session embeddings count toward
`unavailable_session_count`; incompatible named references fail explicitly.
Imported native records that carry only name and version stay ineligible,
because their artifact identity cannot be proven.

The native server applies the same rule to
`/api/v1/sessions/similarity-trajectory`. Session sidecars written before
schema version 2 and enrollments without `artifact_sha256` and
`preprocessing_id` load as legacy records and are never compared: legacy
sidecars count toward `unavailable_session_count`, a legacy or other-identity
named reference returns HTTP 409 `embedding_model_mismatch`, and analysis
against it reports `embedding_model_mismatch`. The earliest-session reference
is the oldest sidecar in the current cohort. Apart from a session whose
vector save failed, nothing is recomputed automatically. Recovery after an upgrade is deliberate re-enrollment or
recomputation from retained audio. Model
removal keeps enrolled references and history for a later reinstall.

### Verification

`spikes/speaker_browser/evidence.json` (Chrome) and
`spikes/speaker_browser/evidence-firefox.json` (Firefox) record native/browser
comparisons on the committed public CMU SLT speech fixture and its
deterministic stereo 44.1 kHz resampling. `prepare.py` compiles the
production ONNX worker. The historical probe runs it after Python feature
extraction. `compare.py` fails unless the feature maximum absolute error is
at most 1e-4, the normalized embedding error is at most 1e-4, and embedding
cosine agreement is at least 0.999999.

The recorded runs used native ONNX Runtime 1.24.3, Parselmouth 0.4.7 and
NumPy 2.4.4, and a browser runtime of ONNX Runtime Web 1.24.3 with
Parselmouth 0.4.7 / Praat 6.1.38, Pyodide 0.29.5 and NumPy 2.2.5. Features
matched exactly on both fixtures in both browsers, and the embedding maximum
absolute error was below 1.2e-7. The network traces beside the raw browser
results contain only the local probe assets.

| Browser/device | CPU/WASM numerical proof | Release status |
| --- | --- | --- |
| Chrome 154, macOS arm64 | Passed on both fixtures | Verified scientific baseline |
| Safari, macOS/iOS | Pending | Unverified |
| Firefox 146 (Playwright build), macOS arm64 | Passed on both fixtures | Numerical parity verified |
| Firefox, other platforms | Pending | Unverified |
| Chromium, Android/Windows | Pending | Unverified |
| WebGPU | Pending | Disabled |

Lifecycle tests cover freeing the acoustic worker before allocating model
assets, cancellation during model removal, reference and history reload, and
exclusion of legacy or incompatible imports. They exercise the inference
service and history layer; application release tests must also exercise
enrollment, trajectory, offline reload of the installed package and removal
through the assembled adapter.
