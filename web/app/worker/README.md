# Acoustic worker ownership

`BrowserAnalysisRuntime` serializes `analyze` and `editTranscript` requests. Each
request carries the store's job generation plus a unique request ID. The scheduler
also maintains an internal worker epoch; termination invalidates every callback
from that worker even when a retry reuses a store generation.

The application adapter saves the source `File` in the local store before calling
`analyze`, renews its durable claim while running, and commits the result through
`completeJob` with the original owner and generation. A false completion result
means another claimant took over the job, the job was cancelled, or its session
was deleted. The adapter discards that result and reports the job's stored state. The scheduler sends PCM and MPEG blobs to the worker and transfers Web Audio
samples for compressed sources that require a page decoder. The worker and
installed loader use the same scalar MPEG decoder in `vocal-core`, with Praat's
frame boundaries. Callers retain their original source for retries.

The worker validates the complete report and attaches a UTF-8 JSON Blob to the
version-2 result. The event carries a report artifact descriptor and a small index
for listing and committing the recording. The scheduler checks the descriptor
against the attachment and still accepts inline results from earlier workers.
The page commits the Blob directly, leaving timelines and transcripts encoded.
A retry can reuse a compatible speaker embedding from the analysis journal.
The acoustic pipeline still runs as one Python call.

`cancel` terminates active native computation. Queued work is removed before audio
bytes are read. The next request recreates the worker lazily. Pipeline checkpoints
also handle cancellation received during asynchronous initialization. Worker
errors terminate its heap; successful requests delete Python globals and temporary
files, collect Python garbage, and clear main-thread callbacks. WebAssembly memory
never shrinks, so each `result` and `edit-transcript-result` carries `heapBytes`, the
worker's memory size after the operation. Above 384 MiB the scheduler terminates the
idle worker and the next request starts a new one; a 10 s take leaves about 290 MB
and keeps its worker, a 60 s analysis leaves about 690 MB and retires it.

`reserveLive(signal?)` waits for the active batch, then grants exclusive ownership.
Reservations made while the worker is leased wait their turn in request order, ahead of
queued batches; aborting the signal withdraws a waiting reservation. New batches stay
queued until the lease is released. The lease supplies the raw
worker port to the typed live/inference protocol adapter. `release(true)` returns an
idle worker to the scheduler for the next operation; `release()` terminates it. Either
resumes queued work. Callers must release a lease in `finally`.

Reading and Compare present stored measurements directly in the browser application.
The shell's pinned WebAssembly core resolves the current profile and computes metric
rows, summary text and Resonance (F1–F3) from the stored formant tracks. The generated
catalog supplies labels, tooltips and evidence tiers. Opening a recording or editing
bands requires no worker lease, analyzer download or consent. During a new analysis
the Python pipeline calls the same core through the worker's bindings.

The browser application builds the Practice picker and guided plan directly through
`liveCore()` from the selected goal, band overrides, saved pitch summaries, and saved
anchor. Opening Practice requires only the application shell.

A live session runs in the WebAssembly core (`rust/crates/vocal-core-wasm`, loaded through
`web/vocal-core/vocal-core.ts`), not in Pyodide: a live start loads no Python runtime, so
a take runs on a device that has not downloaded the analyzer. The worker loads the core once (`live-core.ts`) and reuses it for every take; each
take is one session, created from the request's configuration, whose normalized
configuration the worker echoes in `started` and whose `acceptPcmJson` answers each feed.
A configuration or frame the core rejects answers `ENGINE_ERROR` with the Python
reference's `ValueError` message. `close` frees the session, and so does any failed packet,
because the capture abandons its preview after an error. A trap (a Rust panic) also drops the
loaded core, so the next start instantiates the module again. When a take ends (Stop, Discard
or a recording limit), the capture sends
`close`, waits for `closed` and releases the worker for reuse, so the take's analysis
and the next take run without a new worker boot. A cancel before `started`, a worker
crash, an error response, an unreadable message, or a `close` that is not answered
with `closed` within 30 s terminates the worker instead. Each take has its own session
id, and a message for another id is ignored.

The runtime checks the manifest's worker protocol and pinned scientific versions
before loading code. SHA-256 and size checks cover the Python application,
Parselmouth, NumPy, runtime JavaScript/WASM, lockfile and standard library. Internal
Pyodide fetches consume the verified bytes. The manifest URL pins one runtime per
worker; an application hash can additionally pin a release.

Run lifecycle tests with:

```sh
node_modules/.bin/tsx --test tests/test_web/browser-worker.test.ts
make web-typecheck web-build
```

## The WebAssembly module

The release ships the module committed at `web/vocal-core/vocal_core_wasm.wasm`, so
`make web-build` needs no Rust toolchain. Vite emits it as a hashed file of the application
shell (`assets/vocal_core_wasm-<hash>.wasm`), which `shell-manifest.json` lists and the
package service worker verifies and caches with the rest of the shell. The worker fetches
it, checks its size and SHA-256 against `web/vocal-core/module-pin.ts`, which is compiled
into the worker, and compiles it; a mismatch answers `ENGINE_ERROR` with
`Package integrity check failed: vocal_core_wasm.wasm`.

After a change under `rust/` that changes the module, run `make rust-wasm-pin` and commit the
module and the pin. CI job "Rust core" runs `make rust-wasm-check`, which rebuilds the module
and fails unless the committed module and pin are that build. The build is reproducible
across checkout, target and Cargo home directories: workspace paths are relative, the
standard library's are `/rustc/<commit>/`, and the Makefile remaps `CARGO_HOME` to `/cargo`.
It is also reproducible across build hosts: macOS arm64 and Linux x86_64 build the same
bytes. Cargo hashes the host into each crate's symbol names, so the release profile strips
the names from the module. A trap's function index names the same function in a local
build that keeps them (`rust/Cargo.toml`).

`scripts/live-worker-bench.mjs` measures the live handler in a real browser worker
(`docs/deploy/live-worker-measurement.md`).

## Browser verification

On 2026-09-22, Chromium 153.0.8010.53 on macOS executed this worker against the
source-built `parselmouth-0.4.7-pyodide-0.29.5-r1` distribution and the shared Python
application bundle. Three consecutive analyses of `cmu-slt-a0001.wav` completed
in one worker. All three analyses passed the
public report validator, included 31 display metrics, and reported median pitch
188.8 Hz, matching the native adapter run. Invalid WAV bytes returned
`INVALID_AUDIO`. The repeated-job check caught a terminal-publication race; the
worker now finishes asynchronous Python cleanup before releasing its result.
The deferred-cleanup regression test executes the bundled worker and verifies
that the next request begins after ownership is released.
