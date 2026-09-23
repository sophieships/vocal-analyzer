# Vocal Analyzer on Cloudflare Pages: full browser port

Proposed specification, September 21, 2026. Source baseline: `c3082b95`.
This document specifies a static-hosted product whose processing and personal data
live on the visitor's device. Browser compatibility and performance are acceptance
gates. A Chrome Web Worker now runs the existing acoustic engine, timelines,
summaries, metric/evidence builders, and vowel SVG renderers on real speech and
synthetic fixtures. The owned Parselmouth 0.4.7 / Praat 6.1.38 source build now
passes matched Python/NumPy fixture comparisons and binding-operation probes.
[Recorded evidence](../../spikes/praat_browser/README.md) preserves numerical
residuals and the remaining reproducibility and device validation gates.
Implementation is tracked in [GitHub epic #569](https://github.com/sophieships/vocal-analyzer/issues/569).

**Decision and intended product**

Pursue Pyodide plus a reproducible WebAssembly build of Parselmouth/Praat, retaining
the project's Python acoustic algorithms. Migrate all first-party frontend source
incrementally to TypeScript and ES modules with Vite, retaining the existing
four-surface UI, and ship it from Cloudflare Pages. Run optional speech and speaker models through browser inference
runtimes. Store history, recordings, preferences, and references locally.

The target is the full acoustic report, live practice, comparisons, and optional
transcription/similarity on supported devices. Release milestones are capability
gates on that full port. The final goal includes the existing analysis semantics.

A visitor opens a custom domain, loads the app and analysis package, grants microphone
permission or selects a local file, and receives a locally computed report. Saved
history survives ordinary reloads. The app works offline once its selected packages
have been installed. Transcription and similarity require additional explicit model
downloads. Users export their data to move devices or create backups.

There is concrete precedent: a developer reported a working Pyodide Parselmouth wheel
in June 2024, and the Parselmouth maintainer confirmed an earlier WASM build. That
experiment reported a command-dispatch problem and a source patch. It establishes
feasibility evidence, with production correctness still requiring verification.
[Maintainer discussion](https://groups.google.com/g/parselmouth/c/HaJlzWfKG6Y).

**Hosting boundary**

Pages delivers HTML, JS, CSS, Python packages, WASM binaries, catalogs, and model
assets. Every recording and inference stays inside the browser. Static delivery
has no access to local history and cannot authenticate or synchronize it between
devices. A browser Web Worker runs on the visitor's device; its memory and compute
are governed by that device and browser, independently of Cloudflare Workers quotas.

Two static deployment arrangements are possible:

- Preferred: Pages for the application and small runtime files; a static R2 asset
  origin for large immutable model/runtime files. R2 holds distributed program data.
- Strictly Pages-only: build artifacts are split into individually hashed parts below
  the per-file cap, with a loader that reassembles the original bytes. This increases
  packaging complexity and can increase peak memory, especially for WASM compilation.

Pages currently caps each asset at 25 MiB. Both arrangements remain free of an
analysis backend. Model/runtime download sizes must be measured from actual release
artifacts. Register the final custom hostname with Pages and configure its DNS before
inviting users; local storage is tied to that origin.
[Pages limits](https://developers.cloudflare.com/pages/platform/limits/),
[Pages custom domains](https://developers.cloudflare.com/pages/configuration/custom-domains/).

**Feature difficulty**

Difficulty here reflects engineering uncertainty and integration complexity. Rows
marked conditional depend on the shared Praat-WASM foundation passing validation.

| Feature | Difficulty | Implementation and completion condition |
| --- | --- | --- |
| Home/Studio/Practice/Settings layout, charts, themes, documentation | Easy | Reuse existing DOM modules, styles, renderers, and generated docs |
| Reference profiles, target bands, gender display preferences | Easy | Reuse Python definitions and client display logic; replace persistence |
| Recording playback, waveform UI, JSON/result export | Easy | Existing views consume local artifacts and object URLs |
| Local microphone capture and levels/clipping | Somewhat difficult | Existing AudioWorklet capture plus browser storage and permission lifecycle |
| Saved sessions, preferences, practice history, comparisons | Somewhat difficult | IndexedDB transactions, audio blobs, version migrations, multitab coordination |
| Live pitch, rolling statistics, pitch practice scoring | Somewhat difficult | Run existing NumPy streaming code in a worker; prove deadlines on supported devices |
| Live resonance, quality, sibilants | Somewhat difficult | Preserve frame scheduling, quality gates, numerical behavior and bounded backlog |
| Praat/Parselmouth runtime | Hard, foundational | Reproducible cross-build, required commands, bindings, exception and filesystem behavior |
| Batch pitch, intensity, HNR, formants, dispersion/VTL | Somewhat difficult after foundation | Reuse current engine and preprocessing; compare native/WASM outputs |
| Adaptive pitch and optimized formant ceiling | Somewhat difficult after foundation | Preserve search/selection logic and measure its CPU/memory cost |
| Per-vowel acoustic segmentation and summaries | Somewhat difficult after foundation | Reuse intensity/voicing/formant-stability detector; transcription is optional |
| CPPS, jitter/shimmer, harmonic corrections, spectral metrics | Hard validation after foundation | Full Praat command coverage and near-threshold numerical parity |
| Timelines, vowel charts, generated summaries, evidence labels | Somewhat difficult after foundation | Reuse prepared workspace, shared presentation code and serialization |
| PVQD perception predictions | Easy runtime port; model compatibility gated | Existing NumPy ridge model and JSON artifact; preserve unavailable states pending [#560](https://github.com/sophieships/vocal-analyzer/issues/560) |
| Speaker enrollment, WeSpeaker similarity, trajectory | Somewhat difficult to hard | Same model through ONNX Runtime Web, exact Fbank and normalized embeddings |
| Offline Whisper transcription | Hard | Browser inference backend, model download/install, bounded memory and timestamp contract |
| Word-gated sibilants and word-level formant views | Hard dependency | Current analysis becomes available when trustworthy word intervals are produced |
| MFA-compatible forced phone alignment | Very hard | Port its dependency stack or introduce and validate a different browser aligner |
| MP3/AIFF import parity | Somewhat difficult | Retain/test bundled Praat decoders and input validation in WASM |
| Long recordings and large speech models on phones | Hard and device-limited | Explicit supported budgets, measured peak memory, cancellation and recovery |
| Background completion after the browser closes | Cannot guarantee | A static web app has no persistent execution owner after browser termination |
| Automatic cross-device accounts/history | Requires added infrastructure | Use manual export/import in the static-only scope |
| Recovery after all local data and backups are lost | Impossible in this scope | No surviving copy exists |

No core acoustic measurement is known to be fundamentally impossible in a browser.
The hard limits concern device resources, execution lifecycle, and data availability.

**Runtime architecture**

```mermaid
flowchart TD
  P[Cloudflare Pages: app and runtime assets] --> UI[TypeScript UI compiled by Vite]
  A[Optional static R2: large model assets] --> M[Local package installer]
  UI --> M
  UI --> S[Local session and preference store]
  S --> DB[IndexedDB: records and transactions]
  S --> F[OPFS: recordings and large blobs]
  MIC[Microphone AudioWorklet] --> W[Pyodide analysis Web Worker]
  UI --> W
  W --> PY[Shared Python engine and presentation]
  PY --> PR[Parselmouth and Praat WASM]
  W <--> N[Lazy inference Web Worker]
  N --> O[ONNX Runtime Web: WeSpeaker]
  N --> T[whisper.cpp WASM: transcription]
  W --> UI
```

Use one acoustic worker initially. Live preview takes priority; batch work waits
until microphone capture stops. Optional inference is loaded on demand and scheduled
to avoid concurrent peak allocations. A second acoustic worker for simultaneous
practice and batch reports is a later measured capability: a second Pyodide instance
duplicates interpreter and numerical-library memory.

The service worker owns asset caching and offline navigation. It does not own live
analysis or reliable background jobs. Browsers can terminate service workers, making
them unsuitable as a continuously running analysis service.
[Background lifecycle](https://developer.mozilla.org/en-US/docs/Web/Progressive_web_apps/Guides/Offline_and_background_operation).

**Work package 1: produce a real Praat browser distribution**

The repository locks Parselmouth 0.4.7. Start from that exact source and bundled Praat
revision so changing runtime does not also change the measurement implementation.
Record the native versions and CPU architecture used by the parity oracle. If newer Python/pybind11 support
requires a newer binding, keep the acoustic source version pinned where possible;
any necessary Praat upgrade becomes an explicit measurement-version decision.

Create `web/browser-runtime/` with a pinned Pyodide/Python ABI, Emscripten toolchain,
NumPy version, source revisions, patch set, and repeatable build recipe. Build in
the repository's CI environment, then upload finished static artifacts to Pages.
Build the extension against the target Python/NumPy headers and target libraries.
Host-native wheel artifacts cannot be reused. Follow the current Pyodide cross-build
tooling and package loading format. [Pyodide build tooling](https://github.com/pyodide/pyodide-build).

Parselmouth already builds Praat with `NO_GUI`, `NO_AUDIO`, `NO_GRAPHICS`, and
`NO_NETWORK`. The work includes fixing platform assumptions and link behavior inside
that existing headless build. Inspect the unconditional Unix `-pthread` path, bundled
libraries, C++ exception propagation, function-pointer signatures, native callbacks,
and WASM dynamic linking. Use a single-threaded Pyodide-compatible extension first.
Retain required command registration even when trimming unused sources. Diagnose
ABI faults with minimal reproductions and properly typed callbacks.
[Pinned Praat build](https://github.com/YannickJadoul/Parselmouth/blob/v0.4.7/praat/CMakeLists.txt).

The native-operation acceptance inventory must cover:

- Sound construction from original file bytes and sample arrays; channel averaging;
  exact sample-rate and duration handling; resampling through the current Praat path.
- Autocorrelation pitch and frame access, adaptive bounds, harmonicity and intensity.
- Burg formants, bandwidth lookup, interpolation, optimized ceiling search.
- Cepstrogram/CPPS commands, point-process creation, jitter, shimmer, LTAS and spectrum
  operations, including multi-object calls and commands using string options.
- NumPy array views, ownership and lifetime, nonfinite values, warnings, Python
  exceptions, temporary files, and repeated allocation/release.

Maintain float64 acoustic calculations and conservative floating-point compiler
behavior. Avoid introducing fast-math as a port shortcut. Test direct methods and
`praat.call` separately: success of `Sound.to_pitch_ac()` does not establish command
registry correctness for CPPS or perturbation measures.

Deliverables: reproducible wheel, manifest with hashes and versions, compatible
Pyodide runtime bundle, source/patch archive, and browser-run operation results.
Parselmouth is GPL-3.0-or-later; the browser distribution must carry the applicable
licenses and corresponding source/build materials. Review the combined distribution
terms and model redistribution permissions before publishing artifacts.
[Parselmouth license](https://github.com/YannickJadoul/Parselmouth/blob/master/README.md#license),
[GNU distribution guidance](https://www.gnu.org/licenses/gpl-faq.en.html).

An alternative if the extension approach proves unmaintainable is a headless Praat
WASM library with a small C interface for sample buffers, object handles, operations,
and errors. That route requires rebuilding the Python-facing integration around the
new interface. Select it only from concrete cross-build evidence; maintaining both
Praat browser bindings would add avoidable numerical and packaging divergence.

**Work package 2: extract the reusable application core**

The batch engine is already separated from the web framework, but the complete job
pipeline in `web/analysis_runtime.py` still interleaves calculation, model loading,
configuration, presentation, filesystem storage, thread scheduling, and events.
Extract its execution sequence into `engine/pipeline.py`, called by both the current
local application and the browser adapter. Keep pure presentation in a shared module
derived from `web/results_view.py` and the existing summaries/visualizations modules.

Inputs are samples or an explicitly mounted file, immutable analysis settings,
resolved profile/display preferences, optional transcript/alignment data, optional
embedding/reference data, and a progress callback. Outputs retain the existing
analysis, timeline, alignment, transcript status, metrics, evidence, summary, ranges,
targets, settings, and vowel-chart payload shapes.

Reuse `prepare_analysis_workspace`, `analyze_workspace`, timeline extraction,
vowel/segment analysis, the metric registry, `generate_summary`, and SVG renderers.
Keep the prepared workspace and its voiced-time data alive through dependent stages.
Do not serialize and rehydrate an incomplete intermediate `AnalysisResult` to move
between these stages. Current code explicitly depends on that live workspace data.

Changes required at existing coupling points:

- `web/results_view.py`: pass resolved config/preferences to shared presentation
  instead of calling `load_config()` and `load_preferences()` internally.
- `engine/analyzer.py`: separate embedding availability from the Python ONNX-runtime
  import gate. Currently `_try_compute_speaker_similarity` checks the local runtime
  and model path even when a precomputed embedding is supplied. Accept a verified
  embedding plus explicit enrollment at the calculation boundary.
- `engine/neural/speaker_embedding.py`: separate existing sample/Fbank preparation,
  backend inference, and normalization. Both native and browser adapters call the
  same numerical helpers.
- `engine/transcription.py` and alignment selection: browser orchestration supplies
  typed backend output without invoking native MLX/CTranslate2/MFA code.
- `capabilities.py`: expose actual installed browser packages, backend/model identity,
  execution state and supported input limits through the browser adapter.
- Config, preferences, enrollments and `storage/atomic.py`: keep OS locks, paths and
  thread-based stores outside the browser computation import graph.

Pyodide's documented restrictions include Python threads, multiprocessing, sockets,
and missing platform modules such as `fcntl`. Browser worker messages replace the
current transport thread pools and WebSockets. Files inside the WASM virtual filesystem
are temporary calculation inputs; browser storage is the persistent source of truth.
[Python compatibility](https://pyodide.org/en/stable/usage/wasm-constraints.html).

**Work package 3: a browser execution protocol**

Extend `web/static/api-client.js` into explicit application operations. Preserve the
current server transport for local installs and add browser implementations of those
same operations. Replace scattered direct fetches in app/history/studio/practice/
settings with calls through that boundary. This covers writes as well as reads.

The worker protocol has a version, request ID, job/session ID, generation, operation,
settings snapshot, and explicit payload. Operations include initialization, preparing
audio, batch stages, starting/feeding/stopping live preview, presentation refresh,
and cancellation. Responses include ready, progress, preview packet, optional-backend
request, complete, and structured error. Transfer PCM and feature ArrayBuffers; use
serializable data for summaries. Destroy PyProxy references when ownership ends.

Keep transient Praat objects in one worker under job-scoped handles. For neural
inference, prepare features there, transfer them to the inference worker, return the
embedding, and resume using the original workspace. For transcription, produce the
typed transcript before stages requiring word intervals. Existing report renderers
continue consuming the canonical final payload.

Use job generations to fence stale worker responses. Cancel between stages; for an
uninterruptible native call, terminate its worker and mark the attempt cancelled.
Retain original input in browser storage so retry reconstructs computation. Python
interrupt support cannot guarantee that every native C++ routine yields promptly.
[Pyodide interruption](https://pyodide.org/en/stable/usage/keyboard-interrupts.html).

**Work package 4: audio ingestion and live practice**

For uploaded WAV, MP3 and AIFF, initially mount original bytes in the worker's virtual
filesystem and use the current Praat decoder. Test each supported format and malformed
input. This preserves preprocessing provenance and avoids browser-dependent resampling
before analysis. `decodeAudioData()` resamples to the AudioContext sample rate, so using
it for the canonical analysis path requires an explicit validation decision.
[Browser decoding](https://developer.mozilla.org/en-US/docs/Web/API/BaseAudioContext/decodeAudioData).

For microphone capture, reuse `mic-capture-worklet.js`. Preserve sample timing and
the current channel-mixing/recording encoding contract. Keep UI playback preparation
separate from canonical analysis samples. Request available unprocessed capture
settings and record actual settings; browser and device preprocessing must remain
visible in provenance and quality limitations.

Port transport around `StreamingAnalyzer`, keeping its NumPy DSP, rolling statistics,
decimator, gates and exercise scoring. Extract the reusable sibilant frame primitives
from `engine/sibilants.py` so the light preview package can import them independently
of Parselmouth. Reuse the same functions from the batch implementation.

The AudioWorklet only captures and packetizes. Send bounded batches to the analysis
worker, retain original sample timestamps, and report queue depth/dropped samples.
Do not let a slow consumer accumulate unbounded PCM. Persist the recording through a
separate bounded storage path so preview packet drops cannot silently cut audio from
the final take. On recording storage failure, stop capture and report the failure.

Preserve Start, Stop, Discard and held-take semantics. Discard removes the unsaved
recording; Stop finalizes durable local audio before enqueueing a full report. A held
take remains playable pending the user's save/analyze decision. Loss of mic permission,
audio-route changes and mobile suspension create explicit interrupted state.

**Work package 5: browser persistence and history**

Use IndexedDB for jobs, settings, practice records, references, result metadata and
searchable headline metrics. Use OPFS for large immutable audio/model blobs. Keep
result objects in IndexedDB initially, moving unusually large payloads to blob storage
behind the same repository boundary if measured sizes require it. Avoid adding a
second SQLite runtime solely to preserve the server's storage mechanism.

Minimum stores: jobs with attempt generation and input/settings provenance; sessions
with existing headline metrics and method versions; recordings with format/sample
metadata; preferences with schema/revision; practice records with existing deduplication
identity; enrollments with model identity; model installations with manifests/hashes.

Write a blob and close it before publishing its metadata transaction. Use immutable
object keys and reconcile orphan blobs on startup. A job state becomes complete only
after its result transaction commits. Tombstone deletions before asynchronous blob
cleanup and reject late completions. Mark interrupted work on reopen and offer retry
from retained inputs. Coordinate multiple tabs through transactionally claimed jobs
and generation checks; use BroadcastChannel for UI invalidation.

Request persistent storage and display quota usage. Export a versioned archive with
metadata, results, optional audio, references and a checksum manifest. Import checks
schemas, method/model versions and duplicate IDs before writing. Imported stored
results remain viewable even when their optional model is not installed.
Storage can be cleared or evicted; origin changes and separate browser profiles create
separate histories. [Storage behavior](https://developer.mozilla.org/en-US/docs/Web/API/Storage_API/Storage_quotas_and_eviction_criteria).

Resolve presentation using current preferences when opening old sessions, matching
`results_view.py`. Keep acoustic values and their original method provenance fixed.
Provide explicit on-demand browser migration from exported desktop sessions.

**Work package 6: optional models and alignment**

For WeSpeaker, reuse the current manifest and pure NumPy `compute_fbank_features`:
Praat resampling, frame-local DC removal/pre-emphasis, Povey window, 80-bin log-mel
features, utterance mean subtraction, then ONNX inference and L2 normalization.
Feed the same tensor to ONNX Runtime Web and compare embeddings/cosine scores to the
native oracle. Begin with its WASM execution provider; add WebGPU after operator,
accuracy and device-loss checks. Preserve reference provenance and model mismatch
checks. Any quantized model gets a new identity and a reference compatibility policy.
[ONNX browser runtime](https://onnxruntime.ai/docs/tutorials/web/).

For transcription, use a pinned whisper.cpp WASM build as the first backend candidate.
It has an upstream browser example. Extend its bindings to return structured words,
intervals and confidence information required by `TranscriptResult`; console transcript
output and coarse segment timestamps are insufficient. Choose one validated small
model package first, with larger packages exposed only on tested devices. The model
runtime and quantization identity are saved with each transcript.
[Whisper browser example](https://github.com/ggml-org/whisper.cpp/tree/master/examples/whisper.wasm).

Word intervals must be monotonic, bounded by the input, compatible with the existing
normalization and tested on pauses/repeated words. Validate downstream word-gated
sibilants and segment-formant selection separately from transcription readability.
Changed word boundaries can change those measurements even when acoustic code matches.
The general browser speech-recognition API does not provide a consistent offline,
word-timestamp contract for this application; browser implementations can use remote
recognition. [Speech recognition behavior](https://developer.mozilla.org/en-US/docs/Web/API/SpeechRecognition).

MFA's current native subprocess workflow cannot execute as-is in the browser. Full
support requires porting its native dependencies/model execution and replacing process
orchestration, or adopting a browser-compatible acoustic aligner and implementing its
token/lexicon/phone mapping and alignment algorithm. Treat a replacement as a new
backend with its own fixtures and provenance. Transcript word timestamps cannot
substitute for phone boundaries. Separately, the existing intensity/voicing-based
per-vowel mode remains available through the core Praat port.

PVQD runtime prediction uses NumPy and a serialized ridge model. Reuse that calculation
after CPPS, jitter/shimmer, HNR and other required features pass parity. Training and
validation dependencies do not need to ship as part of prediction. Preserve missing
feature thresholds, uncertainty, and evidence wording.

**Work package 7: package delivery, memory and browser support**

Publish a content-addressed manifest containing engine/runtime ABI, package versions,
hashes, byte sizes, compatible feature groups and license/source links. Cache engine
and optional models independently. Installation is complete only after every required
asset is present and verified. Support interrupted downloads and deliberate package
removal; protect user recordings when evicting disposable model caches.

Use Pages `_headers` to set the isolation needed for shared-memory features:

```text
/*
  Cross-Origin-Opener-Policy: same-origin
  Cross-Origin-Embedder-Policy: require-corp
```

Serve auxiliary static origins with suitable CORS/resource policies and load them
through compatible fetch modes. Test the full headers on production and preview URLs.
Threaded whisper.cpp/ONNX builds may need SharedArrayBuffer; these headers do not enable
Python threading in a single-threaded Pyodide runtime. Cross-origin isolation can
affect embedding and popup integrations, which the standalone app should avoid.
[Pages headers](https://developers.cloudflare.com/pages/configuration/headers/),
[WASM pthread requirements](https://emscripten.org/docs/porting/pthreads.html).

Memory budgeting is an implementation requirement. Account for original bytes,
decoded samples, float64 Praat objects, copied NumPy windows, intermediate spectra,
WASM heaps, and model buffers. Release stage intermediates and unload optional
inference sessions before the next heavy stage. Bound jobs and input duration before
allocating them. Device capability cannot be reduced to `hardwareConcurrency` or
the presence of WebGPU; published support comes from device testing.

Keep whole-recording algorithms intact for supported inputs. Arbitrarily splitting
large recordings changes statistics, search decisions and frame boundaries. A future
chunked implementation needs method-specific overlap/aggregation and parity tests.
For initial full-report parity, reject inputs beyond measured support and offer trim
or desktop analysis. Recoverable rejection is preferable to browser process loss.

Target desktop Chrome/Edge, Firefox and Safari for core reports, plus explicitly
tested iOS Safari and Android Chrome for supported mobile recording sizes. Publish
per-capability readiness with reasons: unavailable runtime, package not installed,
insufficient supported resources, or failed validation. All bundled capabilities need
an offline path after installation. Current UI must remain responsive during computation.

**What a completed app looks like across its surfaces**

- Home opens local history immediately, shows trends from compatible methods, and
  refreshes profile-dependent displays using the shared presentation code.
- Studio accepts local files and recordings, reports local stages and cancellation,
  shows full reports/timelines, plays audio, compares results and exports archives.
- Practice starts microphone capture after its required runtime is ready, renders the
  current live metrics and scores, and saves locally finalized takes for batch analysis.
- Settings controls existing profiles/layout/display preferences and adds installed
  analysis packages, storage use, export/import and model download/removal. Capability
  state determines available backend choices. The static edition requires no API key.

**Delivery gates**

Concrete code ownership for implementation:

| Location | Responsibility |
| --- | --- |
| `web/browser-runtime/` (new) | Pinned cross-build, source patches, package and license manifests |
| `scripts/build_browser.py` (new) | Assemble versioned runtime, shared Python package, catalogs, static docs and Pages output |
| `engine/pipeline.py` (extracted) | Shared stages from `web/analysis_runtime.py`, with explicit inputs and progress |
| `browser/` Python adapter (new) | Worker-facing operations, job/workspace handles, browser capability data |
| TypeScript application operations and HTTP/browser adapters, derived from `web/static/api-client.js` | Validated shared contracts and transport selection |
| TypeScript browser runtime module | Worker lifecycle, typed messages, scheduling and cancellation |
| TypeScript browser store module | IndexedDB/OPFS persistence and archive import/export |
| TypeScript analysis worker | Pyodide loading and calls to the shared Python code |
| TypeScript inference worker | Browser model loading and inference adapters |
| TypeScript service worker and pure cache logic, derived from `sw.js`/`sw-logic.js` | Coherent offline engine/model cache lifecycle |
| Existing engine/web tests and a browser harness | Native/WASM parity, transport contracts and real browser behavior |

The existing UI scheduler can broker inference messages or connect workers with a
MessageChannel. All model requests are asynchronous and cancellable at the job level.
New module names are proposed implementation locations; existing equivalent helpers
must be reused when found during implementation. Add canonical build/check/preview
Makefile targets. Keep generated runtime outputs out of source commits and publish
versioned release artifacts; retain the repository's existing committed CSS workflow.

The browser Python package includes only required shared modules and resource files,
with dependencies pinned to the browser manifest. Verify import closure so installing
it cannot accidentally pull FastAPI, Uvicorn, native ONNX Runtime or desktop transcription
backends. Capture both the native lockfile baseline and the browser dependency lock in
the parity report, including any different Python/NumPy versions.

| Gate | Required proof | User-visible result |
| --- | --- | --- |
| 1. Core runtime | Pinned native-operation inventory passes in browser; real fixture report matches native within existing tolerances | Full acoustic report on a supported desktop |
| 2. Application boundary | Shared pipeline/presentation accepts explicit settings; local storage and frontend operations work | Four surfaces usable without `/api/v1` |
| 3. Live capture | Streaming fixtures pass; queue stays bounded; saved samples and stop/discard semantics verified | Local live practice and finalized reports |
| 4. Complete core metrics | Per-vowel and voice-quality/evidence payloads pass browser parity | Full current acoustic feature coverage |
| 5. Distribution | Static asset limits, headers, clean install, updates, offline restart and real mobile checks pass | Custom-domain Pages release |
| 6. Optional inference | WeSpeaker feature/embedding parity; Whisper words and dependent metrics validated | Local similarity and transcription |
| 7. Advanced alignment | Selected phone-alignment backend independently validated | Phone-aligned features exposed with provenance |

The initial static harness now loads a historical runtime and analyzes a committed
WAV through the real engine. It emits acoustic/report fields including pitch,
formants, HNR, CPPS, perturbation, and timelines. Its native comparison also covers
two synthetic vowels, stereo/44.1 kHz input, silence rejection, and a repeated job.
All compared aggregates pass existing benchmark tolerances; speech CPPS differs by
0.02 dB and serialized frame formants by up to 15.6 Hz. The harness excludes server
job metadata, saved-preference plumbing, transcription/alignment, and optional
inference. [Proof issue #570](https://github.com/sophieships/vocal-analyzer/issues/570)
tracks the source and evidence. Replacing its unverified historical wheel with a
source-built pinned runtime is the next decisive gate.

**Implementation sequence and ownership**

The issue numbers give a reading order. Work branches at agreed interfaces:

| Sequence | Issues | Completion gate |
| --- | --- | --- |
| Establish feasibility | [#570](https://github.com/sophieships/vocal-analyzer/issues/570) | Runnable harness, metric coverage, measured differences and provenance |
| Parallel foundations | [#571 runtime](https://github.com/sophieships/vocal-analyzer/issues/571), [#572 TypeScript build](https://github.com/sophieships/vocal-analyzer/issues/572), [#573 contracts](https://github.com/sophieships/vocal-analyzer/issues/573), [#574 shared Python pipeline](https://github.com/sophieships/vocal-analyzer/issues/574) | Reproducible engine; typed application operations; explicit calculation inputs |
| One complete Studio flow | [#575 storage](https://github.com/sophieships/vocal-analyzer/issues/575), [#576 worker](https://github.com/sophieships/vocal-analyzer/issues/576), [#577 Studio](https://github.com/sophieships/vocal-analyzer/issues/577) | Import, analyze, save, reload, play, compare, delete |
| Complete core application | [#578 Practice](https://github.com/sophieships/vocal-analyzer/issues/578), [#579 remaining surfaces/TypeScript](https://github.com/sophieships/vocal-analyzer/issues/579), [#580 installation/offline](https://github.com/sophieships/vocal-analyzer/issues/580) | All surfaces local, durable takes, complete first-party TS source, offline startup |
| Release | [#581 validation](https://github.com/sophieships/vocal-analyzer/issues/581), [#582 Pages/domain](https://github.com/sophieships/vocal-analyzer/issues/582) | Declared browser/device support, resource limits, private-data network audit, deployment smoke |
| Optional models | [#583 speaker](https://github.com/sophieships/vocal-analyzer/issues/583), [#584 transcription](https://github.com/sophieships/vocal-analyzer/issues/584), [#585 alignment](https://github.com/sophieships/vocal-analyzer/issues/585) | Per-capability inference, timing/embedding, resource and downstream metric validation |

Begin parity evidence with the proof and extend it in each feature issue. Runtime
builds and Python extraction can proceed alongside Vite setup. Agree on contracts
before parallel worker/storage implementation. After Studio proves the integration,
Practice, Home/Settings, and package installation can proceed independently.
Final TypeScript closure includes service/audio workers owned by those feature
issues. The core Pages launch is independent of optional-model completion.

Use a temporary `allowJs` boundary during conversion, strict checking for migrated
modules, and a separate type-check command. First convert shared pure logic and new
runtime/storage code, then convert each screen as its data source changes. Remove
superseded IIFEs and window globals as modules take ownership. Preserve existing
DOM helpers, logic/golden tests, design tokens, and canonical CSS compilation.
The final frontend includes TypeScript for every first-party entrypoint and worker;
Vite emits JavaScript for browsers. Python remains the shared scientific engine.

Keep the HTTP adapter working throughout so current local users and UI fixtures
exercise the same operations. Establish runtime validation at network, worker,
persistence, and archive boundaries; derive types from canonical schemas where
practical. React can be assessed after these interfaces and the browser product are
stable. Next.js adds no required capability to this static application design.

Coordinate with existing preference revisions (#469), speaker artifact identity
(#470), perception compatibility (#560), live resonance scoring (#561), displayed
method resolution (#563), and responsive/legacy-shell work (#493–#495). Reuse those
contracts and fixes without folding unrelated scientific changes into the port.

Use existing engine/realtime fixtures and benchmark tolerances as the oracle. Compare
frame tracks, voiced masks, missingness, method IDs, chosen ceilings, warnings, evidence
states and summaries as well as aggregate values. Preserve the repository's aggregate
benchmark normalization; add focused raw interval checks for browser parity where
needed. Browser variation close to thresholds requires investigation and documented
tolerances. A runtime change alone should not inflate scientific evidence claims.

Reuse current golden UI tests and add browser contract checks for all four surfaces,
model installation failures, cancellation during native work, quota exhaustion,
multitab ownership, deletion/retry races, mixed-version caches and offline reloads.
Inspect network traffic to verify recordings/transcripts/embeddings never leave the
device. Run native tests after shared-code extraction so desktop behavior remains
covered. Use isolated data/config directories for all experimental processes.

**Boundaries that remain**

- Closing or suspending the browser can interrupt computation. Save inputs and retry
  on reopen; a PWA cannot promise desktop-daemon behavior.
- Device RAM, storage and thermal limits bound recording/model sizes. Full reports
  can be a supported-device capability without promising identical performance on
  every phone.
- Cross-device synchronization, shareable hosted recordings and account recovery
  require some remote persistence or explicit user transfer.
- Native CLI automation, direct desktop filesystem access and arbitrary subprocess
  execution require a native runtime. Their user-facing analysis outcomes can often
  be implemented with browser APIs or ported libraries.
- Browser delivery exposes shipped code and model weights to visitors. Public static
  assets cannot contain secrets or models whose distribution forbids that access.
- Audio processing remains subject to microphone/browser preprocessing and existing
  measurement/evidence limits. Porting does not resolve those scientific constraints.

The ambitious target is therefore a downloadable local analysis application delivered
as a website: full Praat reports on supported devices, browser-native persistence,
live practice, and optional on-device models. The primary research gate is a complete,
reproducible Parselmouth build followed by numerical and resource validation.
