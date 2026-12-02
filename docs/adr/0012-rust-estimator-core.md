# 0012. The live estimators move to one Rust core that both hosts call; Python stays the reference until the hosts switch

Status: accepted, 2026-11-15 (proposed 2026-11-14; point 3 revised on acceptance). Deciders: Sophie
(proposal 4 approved 2026-11-14,
`2026-11-14-sota-investigation/proposals.md` §4). Scenarios: S4, S9, S1, S11, S6, S5.
The exercise-list amendment below is proposed.

## Context

The live path (Practice and Studio feedback) runs `src/vocal_analyzer/realtime/` once per 20 ms
packet in two hosts: the installed app's server, on a worker thread behind the WebSocket
(`src/vocal_analyzer/web/realtime_sessions.py:33, 105`), and the browser, through Pyodide in the live worker
(`web/app/worker/live-worker.ts:34–36`). ADR 0005 point 4 places every engine computation in Python,
in the browser inside the Pyodide worker, so both hosts run the same Python. They do not compute the
same bits: server NumPy sums dot products through BLAS, Pyodide's NumPy has no BLAS, and the two
platforms' `libm` differ in last bits. ADR 0007's parity gate judges saved analysis
(`browser_entry`) and has no live-path case.

Proposal 4 aims at one estimator core in Rust, compiled natively with a Python binding and to
WebAssembly, with identical numbers on arm64, x86_64 and WebAssembly. Its first three stages
build the core, port the live estimators unchanged, and switch the hosts. Saved analysis, the
engine, Praat and every estimator change come after the stop line and are out of scope here.

The live estimators' rules are NumPy expressions whose exact results depend on NumPy's evaluation
order: `np.sum` is a pairwise sum, `np.convolve` and `np.dot` go through BLAS, `np.roots` is LAPACK's
eigenvalue solver, `np.fft` is pocketfft. A port is therefore equal to the Python to rounding, and
the question this ADR answers is where the rules live and what judges a port.

## Decision

1. **Location.** A Cargo workspace at `rust/` with three crates:
   `rust/crates/vocal-core` holds the estimators, with no I/O, no Python and no JavaScript;
   `rust/crates/vocal-core-py` is the PyO3 binding, imported as `vocal_analyzer_core` (abi3 for
   CPython 3.11 and later, built by maturin as a path dependency of the package, so every
   `uv sync` builds it); `rust/crates/vocal-core-wasm` exports a C ABI over linear memory for
   `wasm32-unknown-unknown`, which `web/vocal-core/vocal-core.ts` instantiates with
   `WebAssembly.instantiate` (no wasm-bindgen, no generated glue). `rust/rust-toolchain.toml` pins
   the toolchain, `rust/Cargo.lock` is committed and CI builds with `--locked`. Build output
   (`rust/target/`, wheels) is never committed, with one exception from stage 3: the WebAssembly
   module the browser release ships, `web/vocal-core/vocal_core_wasm.wasm` (point 6), which
   `make rust-wasm-pin` writes and CI job "Rust core" rebuilds and compares byte for byte.
2. **Where the numerical rules live (supersedes ADR 0005 point 4 for the live path).** Once stage 3
   switches both hosts, the live estimators' rules live in `rust/crates/vocal-core`, and both hosts
   call them: the server through the binding, the browser's live worker through the WebAssembly
   module, so Python no longer runs per packet in the browser. Until then the Python modules are the
   reference the port is judged against; a final contract step commits their outputs on the
   replay set as fixtures and then deletes them. Saved analysis keeps ADR 0005 point 4 unchanged:
   the engine runs in Python, in the browser inside the Pyodide worker. ADR 0005 points 1–3 (one
   conversion function, generated constants, the parity fixture) are unchanged.
3. **Reproducibility.** The core computes in scalar float64 with IEEE basic operations, which every
   target rounds alike; Rust never contracts a multiply and an add into a fused operation, and
   transcendental functions come from the `libm` crate built without default features, which is
   plain Rust on every target. The core carries its own FFT and polynomial-root solver instead of
   platform libraries. Native and WebAssembly builds are bit-identical. A test judges that on the
   replay set (`tests/test_rust_core/test_wasm_bit_identity.py`): for the decimator from stage 1,
   and for every packet field once stage 2 ports the analyzer and its WebAssembly entry point. Until
   then the estimators ported in between have no WebAssembly test, and a Clippy rule
   (`rust/clippy.toml`) refuses the standard library's math methods, which call the platform's
   library, everywhere in the workspace. Multithreading stays out because it would change
   summation orders. SIMD stays out for other reasons. Stage 3 wrote NEON (aarch64) and SSE2
   (x86_64) butterflies that kept every bit. Without the NEON ones a native packet on an M2 Max
   takes 1.21 times the CPU time, 1.29 ms against 1.06 ms median per 20 ms packet (6 paired
   runs); the SSE2 ones were not timed. That gain is on the host with the most headroom,
   and the WebAssembly build the browser runs has no such path. They were the only `unsafe` code
   in the core, and they added one code path per architecture, each tested only on machines of
   that architecture. `vocal-core` forbids `unsafe` code; it remains in the two binding crates.
4. **The parity gate for the live path (extends ADR 0007).** The replay set is synthetic and
   recorded streams at 48 kHz and 44.1 kHz, cast to float32 as the capture worklet sends them,
   chunked in 20 ms and in awkward sizes (`tests/test_rust_core/replay.py`). Each PR that ports a
   module compares every output field of every packet, Rust against the Python reference, with a
   tolerance per field stated and justified in the test. Decisions on a strict threshold (pole
   verdicts, voicing, confidence labels) agree exactly except at documented ties, and the PR reports
   the tie count. After the contract step the reference is the committed fixture of the Python reference's packets
   (`tests/fixtures/rust_core/`), and the Python live estimators are gone. The comparison and the
   bit-identity test run in CI job "Rust core" for every PR that touches the core, its hosts, the
   fixtures, a Python module the tests import or the files that configure the job
   (`scripts/ci_changes.py`, `RUST_CORE_PATHS`).
5. **Estimator identity.** The port keeps estimator IDs (`live_lpc_f1_f3_v1`,
   `rust/crates/vocal-core/src/resonance.rs:21`) and method versions as long as the tolerances hold. A module that
   cannot meet them stops the port for Sophie's decision; it is not renamed or re-versioned to fit.
6. **Build and delivery.** CI installs the pinned toolchain inside the job
   (`scripts/ci_rust_toolchain.sh`; on the Linux fleet host it persists in the runner user's cache,
   and on each Mac runner in its tool cache). Stage 3 ships the WebAssembly module with the browser
   release under a manifest hash, following the browser runtime's pinned, lockfile-driven pattern,
   so `make web-build` needs no Rust toolchain; the Docker image and the personal server build the
   binding and need the toolchain from then on.

### Exercise list amendment

The browser serves a generated starter list. With saved readings or a saved pitch anchor, it
calls `web/browser-runtime/browser_entry.py` through the analyzer. A browser without that
download can leave the exercise picker empty even though it already has the pitch data.

Move the exercise list and its goal-profile rules to `rust/crates/vocal-core`. Move the
built-in goal profiles and band overrides from `src/vocal_analyzer/models/profiles.py`.
Move the history and saved-anchor rules from `src/vocal_analyzer/exercises/targets.py`.
Move exercise selection, targets, cues, and the guided plan from
`src/vocal_analyzer/exercises/library.py` and `src/vocal_analyzer/exercises/vowel_chains.py`.
Both apps will build the same list from the recent pitch summaries, the chosen goal profile,
the band overrides, and the saved pitch anchor. Reuse the definition and sequence support in
`rust/crates/vocal-core/src/exercise_config.rs`. Keep the `ExerciseLibrary` response contract.

The installed app calls the PyO3 binding in `rust/crates/vocal-core-py` from
`src/vocal_analyzer/web/api.py`. The browser adapter in `web/app/application/browser.ts`
calls `rust/crates/vocal-core-wasm` through `web/vocal-core/vocal-core.ts`. Ship the list
with the pinned core so Practice can show it on a fresh browser or with saved readings,
whether or not the analyzer is installed. The hosts read history and preferences and keep
their history limits, caching, and reload behavior. Rust receives the pitch median, minimum,
and maximum for each eligible reading. Neither binding reads saved reports or the filesystem.

Python keeps acoustic analysis, classification ranges, saved-report reading and presentation,
and transcript editing. The browser still runs those Python operations in Pyodide. Use
Rust-generated base profile data where Python needs the built-in profiles. The browser analyzer
receives the resolved profile and uses the browser binding for shared target-state checks. The
installed Python callers use the PyO3 binding for the same rules. Opening a saved reading and
editing a transcript are outside this amendment.

Move one rule set per pull request. Before deleting its Python implementation, run the
existing Python rule, the new PyO3 binding, and the actual WebAssembly binding on the same
public inputs. Cover all goal profiles, empty and saved history, older readings, saved pitch
anchors, partial and invalid band overrides, and centered goals at the band edges. Compare
profile values, exercise IDs and order, target points, cues, and the guided plan. Require exact
agreement for discrete results and rounded values. Document and justify any tolerance for
unrounded numbers. Save the Python reference outputs before deleting the Python rule in the
same pull request. Run the comparisons in Rust core CI when the rules, bindings, callers, or
fixtures change. Keep a browser test that opens Practice with the analyzer unavailable and
shows the expected list and plan from saved history.

Stop for maintainer review if a rule cannot match the reference, if the list needs the analyzer,
or if deleting the old rule would require moving saved-report or transcript logic. The
maintainer reviews this amendment before any code moves.

## Alternatives considered

- Keep Python per packet, in Pyodide in the browser (today). It leaves the two hosts different at
  rounding and keeps Python per packet in the browser, which proposal 4's goals (no 120 s browser cap,
  identical numbers on every platform) rule out.
- C++ through Emscripten, as `web/browser-speech/` does. Rejected in proposal 4 in favor of Rust:
  Cargo's lockfile, PyO3 and maturin for the binding, and a `wasm32-unknown-unknown` build with no
  Emscripten runtime.
- wasm-bindgen and wasm-pack. Rejected: generated glue and another pinned tool for an ABI of a few
  functions per estimator.
- A Pyodide build of the core, so the browser's saved analysis could call it too. Deferred: saved
  analysis is out of scope until the stop line.
- Platform math (`f64::sin` and friends). Rejected: those call the platform's `libm`, so native and
  WebAssembly results would differ in last bits.
- Bit-exact parity with NumPy. Rejected: BLAS and LAPACK orders differ by platform and library, so
  no single Rust order matches every NumPy build.

## Scenario scoring

| S1 | S2 | S3 | S4 | S5 | S6 | S7 | S8 | S9 | S10 | S11 | S12 | S13 | S14 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| + | 0 | 0 | + | − | − | 0 | 0 | + | 0 | + | 0 | 0 | 0 |

S1 +: estimator IDs and stored-number continuity are guarded by the tolerances in point 4. S4 +: one
implementation, bit-identical in both hosts. S5 −: a second language and toolchain to navigate. S6 −:
during stages 2–3 each live rule exists twice (closed by the contract step), and the live sibilant decisions keep a
lasting copy (Risks). S9 +: the target of stage 3, judged by its measurements. S11 +: the core runs
under `cargo test` with no server, browser or data directory.

## Sensitivity and tradeoff points

Sensitivity: the strict-threshold decisions. A float64 difference at rounding level flips a verdict when
an input sits on the threshold, and a flipped verdict changes downstream fields of that packet; the tie
count makes this visible per PR. Tradeoff: CI time for job "Rust core" on PRs that select it, against a
gate that judges every packet; and a toolchain on the deploy hosts from stage 3, against Python no
longer running per packet in the browser.

## Risks and non-risks

Risk: a tolerance hides a real port error. Mitigation: each tolerance is derived from the operation
(for the decimator, Higham's bound on float64 summation plus one float32 step; for the FFT,
`tests/test_rust_core/fft_bound.py`), and the measured differences are reported against the bound.
Risk: the reference itself varies by platform (Accelerate on macOS arm64, OpenBLAS on Linux x86_64), so
a tolerance measured on one platform can fail on the other. Mitigation: CI runs the comparison on
Linux x86_64 and the stage 2 PRs report both platforms.
Risk: the live sibilant detector uses the frame decisions of `engine/sibilants.py`, which saved
analysis also uses. Porting the live path copies them into Rust
(`rust/crates/vocal-core/src/sibilant_frames.rs`) while the engine keeps the Python for saved
analysis: a lasting duplicate, held to the Python on every frame of the replay streams
(`tests/test_rust_core/test_sibilant_frames_parity.py`), until saved analysis moves to the core. This needs Sophie's decision.
Risk: the maintainer reviews through numbers more than Rust code. Mitigation: every port PR leads with its
comparison table: fields, tolerances, differing counts, ties.
Non-risk: module size. The stage 1 module is 37,128 bytes, 14,484 gzipped (measured once, release
build with fat LTO).

## Assumptions

maturin keeps setting `PYO3_BUILD_EXTENSION_MODULE` for extension builds (PyO3 0.30 deprecates the
`extension-module` feature). The Linux fleet host keeps `flock`, `curl` and `sha256sum`, and the Mac
runners keep `curl` and `sha256sum`.

## Falsifiable prediction

On every PR that selects job "Rust core", native and WebAssembly output agree bit for bit on every
replay stream (stage 1: 40 of 40), and every ported field stays within its stated tolerance. Stage 1
measured 200 of 916,160 decimated samples differing from the Python reference, all within the bound,
the largest by 6.8e-18 beyond one float32 step. After stage 3 the browser's per-packet compute time
falls below the Pyodide path's, measured with run count and spread in stage 3, and no estimator ID or
method version changes.

## Revisit trigger

A module whose tolerance cannot hold without changing an estimator; saved analysis moving to the core
(it settles the sibilant duplicate); a need for SIMD or threads in the core; a third host.

## Evidence

`rust/crates/vocal-core/src/resampling.rs`; `tests/fixtures/rust_core/`;
`rust/crates/vocal-core/src/numeric.rs` (NumPy's pairwise sum, `np.sinc`, `np.blackman`);
`src/vocal_analyzer/web/realtime_sessions.py:33, 105`; `web/app/worker/live-worker.ts:34–36`;
`rust/crates/vocal-core/src/sibilant_frames.rs`; `tests/test_rust_core/`; `scripts/ci_rust_toolchain.sh`; ADR 0005 point 4; ADR 0007
Decision point 3.

Exercise list: `src/vocal_analyzer/web/api.py:121`, `src/vocal_analyzer/exercises/library.py:353`,
`web/app/application/browser.ts:247`, `web/browser-runtime/browser_entry.py:145`,
and `tests/test_web/test_target_resolver.py:89`.
