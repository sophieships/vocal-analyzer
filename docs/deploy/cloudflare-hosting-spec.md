# Cloudflare hosting feasibility and specification

Assessment date: September 21, 2026. Repository examined: `c3082b95`.
This is a proposed design based on source inspection and current platform documentation.
Container deployment and browser engine compatibility require the validation gates below.

The selected implementation direction is now the browser-local Pages port, tracked
in [epic #569](https://github.com/sophieships/vocal-analyzer/issues/569). A browser
worker has executed the existing acoustic report functions on speech and synthetic
fixtures using an owned source-built WASM runtime and matched native versions. The linked browser specification contains
the current TypeScript migration sequence and remaining reproducibility/parity
gates. The container comparison below describes the earlier deployment alternative.

The [Pages browser-port specification](pages-browser-port-spec.md) expands the fully
local option into a full Praat/Python port, including existing WASM feasibility
evidence, feature difficulty, build requirements, and implementation gates.

Vocal Analyzer can run under an owned domain with Cloudflare managing all hosting
infrastructure. The closest path to the current feature set uses Cloudflare Containers
for Python analysis. A site that performs every analysis on the visitor's device is
also a plausible product, with a substantial runtime port and a smaller initial scope.

| Approach | Where analysis runs | What changes | Main sacrifice |
| --- | --- | --- | --- |
| Static assets plus Containers | Cloudflare-managed Linux containers | Hosted storage, identity, job lifecycle, deployment | Compute bills, uploads, cold starts |
| Browser-only static site | Visitor's device | Browser engine, local storage, frontend data access | Device-dependent performance and initially fewer metrics |
| Ordinary Workers alone | Cloudflare isolates | Native dependency port plus hosted storage | Tight memory ceiling and considerable engine work |
| Cloudflare Tunnel | An origin machine you operate | Public-access controls and domain routing | An origin must remain available |

The recommendation for preserving today's product is static assets plus Containers.
The browser-only path fits a requirement that recordings remain on each visitor's
device and analysis incur no hosted compute usage.

**Evidence from this repository**

- `web/static/` contains a buildless JavaScript UI, committed CSS, fonts, microphone
  capture, and a service worker. Its static shell is readily deployable.
- `web/static/api-client.js` centralizes route names, while individual screens still
  issue HTTP requests. Static hosting alone leaves jobs, history, settings, references,
  exercises, catalogs, and live analysis dependent on `/api/v1`.
- `web/static/sw-logic.js` deliberately bypasses API requests. The current offline
  support caches the shell; offline analysis needs a new execution path.
- `engine/audio.py`, `pitch.py`, `formants.py`, and `voice_quality.py` use native
  Praat through `praat-parselmouth`. Audio preprocessing and several secondary
  measurements also depend on this stack.
- `pyproject.toml` adds faster-whisper/CTranslate2 for transcription and ONNX Runtime
  for speaker similarity. MLX is an Apple Silicon backend. Forced alignment can
  invoke an external MFA process through `engine/alignment.py`.
- `web/analysis_runtime.py` submits work to an in-process thread pool, defaults to
  two analysis workers, publishes local events, reads local configuration, and stores
  results through the SQLite/filesystem `JobStore`. Its upload cap is 500 MiB.
- `storage/jobs.py`, `storage/enrollments.py`, `storage/session_embeddings.py`,
  `web/preferences.py`, and `web/practice_records.py` use local persistent storage.
  These stores lack a public multi-user ownership model.
- `web/security.py` optionally checks one shared secret on writes and realtime
  WebSockets. HTTP reads remain open. A public deployment must protect personal
  reads, audio downloads, events, and derived comparisons as well as writes.
- `web/realtime_sessions.py` keeps live state in process, starts analysis threads,
  and defaults to two active sessions. Microphone samples travel over a WebSocket
  to this backend; capture in the browser does not imply analysis in the browser.
- `realtime/pitch.py`, `resonance.py`, `quality.py`, and related modules contain useful
  NumPy preview algorithms. The full streaming import graph still reaches
  `engine/sibilants.py`, which imports Parselmouth. Reusing streaming code through
  Pyodide requires separating those numerical primitives from native imports.

**Cloudflare constraints that determine the design**

Workers Static Assets can serve the frontend, and a Worker Custom Domain can attach
an owned domain or subdomain in a Cloudflare zone with managed DNS records and TLS.
A hostname such as `voice.example.com` keeps application routing together. The actual
hostname and DNS zone must be selected before deployment. Domain registration may
remain with the existing registrar. [Static assets](https://developers.cloudflare.com/workers/static-assets/),
[custom domains](https://developers.cloudflare.com/workers/configuration/routing/custom-domains/).

Python Workers accept pure Python, supported Pyodide packages, and compatible
PyEmscripten wheels. Existing native Linux dependencies therefore need compatible
WebAssembly builds before use in that environment. Ordinary Workers currently have
128 MB per isolate; paid HTTP invocations permit up to five minutes of CPU time.
These constraints make a direct deployment of this native analysis stack unsuitable.
FastAPI support alone does not establish engine compatibility.
[Python packages](https://developers.cloudflare.com/workers/languages/python/packages/),
[Worker limits](https://developers.cloudflare.com/workers/platform/limits/).

Containers run Linux AMD64 images and support substantially more memory. Their disk
is ephemeral across stops, so the current Docker volumes need external persistence.
Cloudflare documents WebSocket forwarding to containers and access to storage bindings
through Worker outbound handlers. These are suitable building blocks for the proposed
deployment. [Lifecycle](https://developers.cloudflare.com/containers/concepts/architecture/),
[instance limits](https://developers.cloudflare.com/containers/platform/limits/),
[WebSockets](https://developers.cloudflare.com/containers/examples/websocket/),
[binding access](https://developers.cloudflare.com/containers/configuration/workers-connections/).

**Specification A: preserve full reports with managed compute**

1. **Separate static delivery from analysis execution.** Add a Cloudflare deployment
   directory containing Wrangler configuration, Worker routing, the Container class,
   and database migrations. Publish `web/static/` and the existing generated docs.
   Preserve root-relative asset URLs, manifest paths, service-worker scope, hash
   routes, and `/api/v1` routing. Static pages, docs, and history reads should avoid
   starting an analysis container. Route API errors explicitly so an unknown API
   path cannot return the SPA HTML. Keep private responses out of shared caches.

2. **Reuse the existing Docker image and analysis pipeline.** Build `linux/amd64`
   with `web,transcribe,neural` and the existing non-root runtime. Implement a
   private compute entry point accepting a job identifier, attempt token, explicit
   analysis settings, and scoped artifact access. Separate `_run_analysis`'s
   execution from local persistence and process-wide `load_config()` calls.
   Reuse `prepare_analysis_workspace`, `run_workspace_analysis`, timeline extraction,
   transcription adapters, result presentation, and model verification. Route both
   local and hosted execution through the extracted pipeline to maintain one
   implementation of acoustic analysis.

3. **Replace hosted filesystem persistence.** Use D1 for user-owned settings,
   practice records, and the searchable history index; R2 for audio, large result
   payloads, and private embedding artifacts; Durable Object storage for live job
   coordination. Container disk holds scratch files and warm caches. Use the
   documented outbound-handler bridge for scoped storage operations from Python.
   Avoid treating R2 as a mounted SQLite disk: existing file-locking and atomic
   rename assumptions require a storage implementation designed for object storage.

   Minimum data contracts:

   - User record: internal ID and stable identity-provider subject.
   - Job coordinator: owner ID, job ID, state, settings snapshot, attempt generation,
     lease, progress sequence, model/engine versions, artifact references, deletion state.
   - Session index: owner ID, session/job ID, label, creation date, canonical metric
     headlines, result reference, and method versions.
   - Preferences and practice records: owner ID, existing schema-versioned payload,
     and revision for concurrent updates.
   - Enrollments: owner ID, reference ID/name, model version, and private embedding
     reference. Reference names are unique within an owner.

   Preserve existing schemas, headline extraction, layout validation, method versions,
   and embedding privacy contracts. Store large JSON outside database rows. Scope
   every object reference and query to the authenticated owner. Local CLI storage
   continues to use the current `JobStore` through the shared execution boundary.

4. **Add real user identity and authorization.** Use a supported OIDC provider and
   secure, HttpOnly browser sessions. An invite-only deployment can use Cloudflare
   Access identity at the edge, with the same application ownership checks. Validate
   JWT signatures, issuer, audience, and expiry before trusting identity claims.
   [Access token validation](https://developers.cloudflare.com/cloudflare-one/access-controls/applications/http-apps/authorization-cookie/validating-json/).
   Require
   identity for uploads, history, individual results, audio, references, comparisons,
   preferences, practice records, SSE, and WebSockets. Verify origin/CSRF protection
   on cookie-authenticated mutations. Strip user-supplied internal identity headers
   and pass verified identity through a trusted internal channel. Derive object keys
   on the service. A shared site password cannot provide personal histories.

5. **Make jobs survive container shutdown.** Assign each job a Durable Object that
   owns its state transitions and attempt generation. Persist admission before
   starting compute. Pass an idempotent job/attempt pair to the container; use
   durable alarms to reconcile interrupted dispatch and expired leases. A retry
   increments the generation so late writes from a previous attempt are rejected,
   extending the repository's existing attempt fencing. Alarm handlers must be
   idempotent, bound their retries, and stop scheduling after terminal states;
   platform retries are finite and exhausted retries need an explicit failure state.
   [Durable Object alarms](https://developers.cloudflare.com/durable-objects/api/alarms/).

   Use the logical states `uploading → queued → running → complete/error`, plus the
   existing held-take behavior and deletion/cancellation state. Upload artifacts to
   attempt-specific R2 keys before publishing completion. Treat the history index as
   a recoverable projection of durable completion state, with idempotent repair for
   interrupted index updates. SSE reconnects read persisted progress before subscribing
   to new updates. Losing the browser connection must not cancel a batch job.

   Admission must atomically reserve per-user and deployment capacity. Bound the
   waiting queue, active jobs, attempts, and maximum resource consumption. Busy
   deployments return a structured retry response. Prevent idle sleep during active
   compute through explicit job leases and activity-expiry handling. A rollout or
   crash may still interrupt computation; preserve input and restart safely.

6. **Adapt uploads and resource limits.** The current 500 MiB upload allowance exceeds
   Cloudflare's usual 100 MB request-body limit on Free/Pro zones. Choose a smaller
   published hosted cap, or implement authenticated multipart R2 uploads whose parts
   stay within the applicable request limit. Publish the chosen cap through capabilities
   so the UI rejects oversized files before sending them. Validate completion,
   checksums, ownership, aggregate bytes, and orphan cleanup.

   Enforce decoded duration, sample count, channel count, memory, and allowed model
   choices as well as compressed byte size. Stream large transfers through the Worker.
   Reuse current supported-format and audio-validation rules. For the simplest
   initial public deployment, use a smaller upload cap and bounded recording duration.
   [Request limits](https://developers.cloudflare.com/workers/platform/limits/).

7. **Package models deliberately.** Pin one hosted Whisper configuration and the
   existing WeSpeaker manifest. Bake verified weights into the image where practical,
   or fetch pinned artifacts into scratch space during initialization. Expose actual
   readiness through `capabilities.py` and the config API. The `neural` extra installs
   the runtime; the current project still requires explicit WeSpeaker model placement.
   Select container size from measured peak usage for the allowed recordings and
   concurrency. Use the Linux faster-whisper path. Provision optional MFA explicitly
   if hosted forced alignment is included.

8. **Preserve live practice with explicit routing.** Admit each authenticated live
   session to a specific container and keep that WebSocket attached to it. Reuse the
   existing packet protocol, quality gates, scoring, backpressure, and stop/discard/hold
   semantics. Reserve live capacity separately from expensive batch work. Save a
   finalized take to R2 before reporting durable success or scheduling its batch report.
   Handle disconnects and restarts visibly; an interrupted stream cannot be reconstructed
   from process memory. A browser-side temporary recording can support recovery if
   retaining unsaved takes through backend interruptions is a requirement.

9. **Define hosted data lifecycle.** Offer audio retention separately from result
   retention, show usage, and provide exports. For guest access, use an unguessable
   server-issued session credential and an expiry policy; explain loss of access when
   that credential is cleared. Account-based history is the recommended default.
   Mark deletions durably before artifact cleanup, reject late job completion after
   deletion, and retry failed cleanup. Delete associated audio, result payloads, and
   embedding artifacts. Keep transcripts, recordings, credentials, and embeddings
   out of logs. Update the local-storage privacy wording for hosted users.

10. **Make deployment reproducible.** Add canonical Makefile targets for isolated
    preview deployment, hosted checks, and production deployment. Use separate
    preview/prod bindings and scoped secrets. Retain compatible Worker/container
    versions for rollback. During local experiments set `VOCAL_ANALYZER_DATA_DIR`
    and `VOCAL_ANALYZER_CONFIG_DIR` to temporary locations. Record resource metrics
    and implement admission limits rather than relying on billing alerts as a cap.

**Sacrifices and alternatives for specification A**

- Audio and derived data are processed by the hosting provider. The hosted edition
  needs an explicit privacy and retention experience.
- Sleeping containers reduce idle compute charges but introduce initialization waits.
  Keeping model-loaded instances warm improves responsiveness and costs more.
- Live server analysis requires an active connection and compute for the duration of
  practice. Browser-side preview is an optional subsequent reduction in that dependency.
- A public service needs quotas; unlimited uploads, duration, concurrency, and model
  selection would expose unbounded resource consumption.
- Hosting introduces provider services and operational ownership for releases,
  deletion, capacity, and failures. Cloudflare manages the machines.
- A smaller hosted variant could return results to browser-local history and discard
  cloud artifacts after a short retention window. It would still need isolated jobs,
  resource limits, and temporary private storage, while giving up cross-device history.
- Cloudflare Containers currently requires the Workers Paid plan, starting at $5/month,
  with additional compute/storage/service usage. CPU is billed for active consumption;
  allocated memory and disk accrue while an instance runs. The application's total
  bill depends on usage. [Container pricing](https://developers.cloudflare.com/containers/platform/pricing/).

Workers AI could replace container-based transcription with a managed model call.
The documented Whisper model is a candidate, but its output must be adapted to the
current word-timestamp contract and verified on transcript-dependent features.
Changed model behavior affects word-gated sibilants and alignment. This substitution
adds service usage and does not solve native acoustic analysis.
[Whisper model](https://developers.cloudflare.com/workers-ai/models/whisper-large-v3-turbo/).

**Specification B: analysis entirely in the browser**

The initial scope should be live pitch, levels, clipping, rolling statistics,
supported practice scoring, local recordings, and local history. Add experimental
resonance only after browser parity and device checks. Full Praat reports are a
separate capability with their own acceptance gate.

1. **Create an execution boundary in the existing frontend.** Extend the current
   API client into explicit operations for settings, catalog, exercises, recordings,
   analysis, history, references, and subscriptions. Screens call these operations
   instead of directly coupling to `fetch` and WebSocket transport. Keep the current
   UI renderers, descriptors, charts, routing, and pure logic modules. Browser builds
   select the local implementation through a capability contract.

2. **Reuse numerical Python where feasible.** First evaluate a pinned Pyodide runtime
   with NumPy in a dedicated module Web Worker. Extract the existing shared sibilant
   frame primitives into a native-independent module used by both batch and streaming
   code. Remove other native imports from the browser execution graph. Call the
   streaming analyzer directly; replace Python transport threads with browser message
   delivery. Pyodide in a Web Worker is documented, but sustained realtime performance
   on target phones remains an experiment. [Pyodide workers](https://pyodide.org/en/stable/usage/webworker.html).

   If that experiment fails the device gate, port the measured bottlenecks to a shared
   JS/WASM kernel and verify it against the existing Python fixtures. Avoid maintaining
   casually divergent copies of pitch tracking, voicing, and scoring rules.

3. **Keep microphone capture lightweight.** Reuse `mic-capture-worklet.js` for PCM
   capture. Transfer bounded sample blocks to the analysis worker. Run numerical
   analysis outside the AudioWorklet and UI thread. Preserve sample rate, timestamps,
   windowing, decimation, ambiguity handling, and dropped-sample semantics. Reuse the
   realtime packet shape so the dashboard can consume local results. Stop/discard
   must retain their existing user meaning through local persistence.

4. **Move state onto the device.** Store structured metadata/preferences/practice
   records in IndexedDB and recordings/model blobs in IndexedDB or OPFS. Use schema
   versions and transactional metadata updates. Generate profiles, registry entries,
   exercise definitions, UI catalog, and evidence metadata from existing Python
   definitions at build time. Reuse validation/scoring code where the selected runtime
   permits it. Provide export/import and storage usage controls; request persistent
   storage and handle quota failure. Browser storage can be cleared or evicted and is
   tied to the origin. Choosing the production hostname before launch matters.
   [Browser storage](https://developer.mozilla.org/en-US/docs/Web/API/Storage_API/Storage_quotas_and_eviction_criteria).

5. **Treat full reports as a native port.** Compile the required Praat/Parselmouth
   functionality to WASM or obtain a maintained compatible package, then prove audio
   preprocessing, pitch, formants, HNR, CPPS, jitter/shimmer, harmonic corrections,
   timelines, and aggregate results against repository fixtures. Investigate decoding,
   filesystem assumptions, numerical differences, memory copies, and package/license
   requirements. Community and maintainer WASM build reports provide feasibility
   evidence; this project's required operation set still needs a reproducible build
   and validation, detailed in the linked Pages specification.

   Substituting a lightweight pitch detector or live LPC resonance changes the
   measurement method. Preserve distinct method IDs and evidence labels, exclude
   unsupported measurements, and prevent silent mixing in history comparisons.
   Whole-recording formant dispersion remains the continuity baseline; VTL remains
   a derived display unit. Preview values cannot stand in for the batch report merely
   because their fields have similar names.

6. **Make neural features explicit downloads.** Browser Whisper can be investigated
   through a browser-capable runtime such as whisper.cpp WASM. Speaker similarity can
   be investigated with ONNX Runtime Web, retaining the pinned model, feature
   extraction, normalization, and reference semantics. Check actual model operators,
   memory, word timestamps, and target browser support before advertising capability.
   Large assets need a delivery plan: Worker static assets currently cap individual
   files at 25 MiB, so use R2 for large versioned runtime/model assets or a supported
   sharding approach. Configure CORS and any cross-origin isolation required by
   threaded WASM, then verify the deployed headers. Cache by version and integrity.
   [Whisper WASM](https://github.com/ggml-org/whisper.cpp/tree/master/examples/whisper.wasm),
   [ONNX Web deployment](https://onnxruntime.ai/docs/tutorials/web/deploy.html),
   [asset limits](https://developers.cloudflare.com/workers/platform/limits/).

7. **Make offline behavior complete.** Update the service worker to cache the chosen
   runtime, generated catalogs, docs, and installed models with a coherent version.
   Make download progress and storage failures visible. Serve the static site over
   HTTPS for microphone access. Cancel or explicitly interrupt analysis when a tab
   closes or a mobile browser suspends it; never report unsaved work as complete.

**Initial browser-only feature boundary**

| Feature | Initial browser edition | Requirement for expansion |
| --- | --- | --- |
| Mic recording, levels, clipping | Include | Browser capture/storage verification |
| Live pitch and rolling statistics | Include after parity gate | Streaming engine reuse or validated port |
| Pitch practice and local summaries | Include | Existing scoring and catalog available locally |
| Live resonance/quality/sibilants | Capability-gated | Native-independent imports and device validation |
| Full pitch/formant/voice-quality reports | Deferred | Praat-compatible WASM pipeline and benchmark parity |
| Transcripts and word-dependent analysis | Deferred | Browser model plus compatible word timestamps |
| Speaker enrollment/similarity | Deferred | ONNX model and preprocessing parity |
| PVQD perception predictions | Deferred with full features | Exact required acoustic features and model artifact |
| Cross-device history | Export/import | Optional hosted identity and synchronization |
| Background completion after closing the app | Unavailable guarantee | Managed backend execution |

The sacrifices are initial runtime/model downloads, battery and memory use, device
variability, reduced initial analysis coverage, browser storage durability limits, and
interruption when the browser suspends execution. Full browser feature parity is a
technical investigation rather than an established property of the current app.

**Acceptance gates and implementation order**

For managed hosting, first demonstrate the existing AMD64 engine on representative
fixtures inside a Cloudflare Container. Record memory and CPU for supported recordings
and models. Next deliver owner-scoped persistence and a complete durable job round
trip. Add private history/settings/references, authenticated live practice, then the
domain and public admission controls. Gate public release on:

- Equivalent acoustic results and provenance for identical inputs/settings, using
  existing engine tests and benchmark tolerances.
- Two users cannot read, modify, stream, compare, or delete one another's resources.
- Killing a container during upload, analysis, publication, and deletion produces
  recoverable state; retries cannot duplicate sessions or resurrect deleted data.
- A stopped container can be replaced without losing saved sessions/preferences.
- Upload boundaries, queue saturation, model failures, and storage failures produce
  actionable UI states with no false success.
- Mic permission, WebSockets, SSE reconnect, audio playback, held takes, and exports
  work on the intended desktop/mobile browsers over the production HTTPS routing.
- Private API/audio responses stay out of CDN and service-worker shared caches.

For browser-only hosting, first prove sustained streaming analysis and storage on
the weakest supported device using existing synthetic/realtime fixtures. Then wire
the reusable UI to local operations, catalogs, and persistence. Gate each additional
metric/model on its own parity and device checks. Verify no audio/transcript/embedding
leaves the device, offline operation after installation, storage-full handling, and
export/import recovery. Full reports require the separate Praat-port gate.

Reuse `tests/test_engine`, `tests/test_storage`, `tests/test_web`, realtime fixtures,
web golden tests, and benchmark normalization. Run the canonical Python verification
and frontend checks relevant to implementation. This assessment changes documentation;
it does not establish deployed performance or browser compatibility.
