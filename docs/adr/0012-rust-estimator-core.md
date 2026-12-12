# ADR-0012: Run live estimators and Practice exercise rules in one bit-identical Rust core

**Status:** Accepted (live estimators, built-in goal profiles, and exercise target profiles shipped, exercise-list migration in progress)

## Problem

Running live 20 ms preview estimators through Python/NumPy on the server and Pyodide in the browser produced platform-dependent rounding differences (BLAS vs. non-BLAS dot products, differing platform `libm`), high browser memory overhead (~190 MB for Pyodide), and ~1.1–1.2 ms/frame latency. In addition, generating the Practice exercise list from saved pitch history required loading the browser's Pyodide analyzer download even when the pitch summaries were already available locally.

## Decision

1. **Cargo workspace (`rust/`):** Three crates pinned by `rust/rust-toolchain.toml` and `rust/Cargo.lock` (CI builds with `--locked`):
   - `rust/crates/vocal-core`: pure scalar `f64` estimators and exercise rules with no I/O, Python, JS, or `unsafe` code.
   - `rust/crates/vocal-core-py`: PyO3 (`abi3` for Python ≥ 3.11) binding built via `maturin` during `uv sync`, imported as `vocal_analyzer_core`.
   - `rust/crates/vocal-core-wasm`: bare `wasm32-unknown-unknown` C ABI instantiated directly via `WebAssembly.instantiate` in `web/vocal-core/vocal-core.ts` (no `wasm-bindgen`). `make rust-wasm-pin` writes the shipped `web/vocal-core/vocal_core_wasm.wasm`, verified byte-for-byte in CI (`make rust-wasm-check`).
2. **Ownership split (supersedes [ADR 0005](0005-python-owns-acoustic-rules.md) point 4 for live preview and Practice rules):**
   - `rust/crates/vocal-core` owns live preview estimators (`realtime-packet-v2`, `live_lpc_f1_f3_v1`), built-in goal profiles, band overrides, band status checks, and exercise target profiles. Each host selects its history and passes pitch summaries and the saved anchor to the core. Practice exercise selection, cues, and guided plans are moving to the core (`make check-exercise-migration` tracks remaining Python callers via `practice.python_migration_sites`).
   - Python orchestrates saved analysis and runs the same Rust pitch decoder via PyO3 or a WASM batch in Pyodide. Python retains other saved estimators, classification ranges, saved-report presentation, and transcript editing (running in Pyodide for the browser version).
3. **Bit-identical cross-target reproducibility:** `vocal-core` uses IEEE scalar `f64`, `libm` with default features disabled (pure Rust transcendentals), and its own FFT and polynomial-root solver. `rust/clippy.toml` forbids platform `std` math methods across the workspace. Multithreading and architecture-specific SIMD (NEON/SSE2) are excluded to avoid `unsafe` code, per-architecture code paths, and summation-order divergence.
4. **Live-path parity gate (extends [ADR 0007](0007-runtime-parity.md)):** Replay tests (`tests/test_rust_core/`) verify bit-for-bit identity between native PyO3 and WebAssembly builds (`test_wasm_bit_identity.py`) and hold every packet field within justified bounds against committed reference fixtures (`tests/fixtures/rust_core/`). Strict threshold decisions must match except at documented rounding ties.
5. **Exercise-list migration discipline:** Migrate one Practice rule set per PR. Before deleting each Python implementation, verify exact agreement across Python, PyO3, and WebAssembly over public inputs (all goal profiles, empty/saved history, anchors, partial/invalid band overrides, edge goals), commit the Python reference fixture, remove migrated sites from `scripts/exercise_migration*_sites.txt`, and lower `practice.python_migration_sites`. Neither binding reads saved reports or the filesystem; hosts pass pitch summaries, profile, overrides, and anchor.
6. **Estimator identity:** Ports preserve estimator IDs and method versions while tolerances hold; any rule that cannot match reference outputs stops for maintainer decision rather than silently changing semantics.

## Rejected options

- **Keeping live preview in Pyodide:** Rejected due to ~190 MB memory footprint, platform BLAS/`libm` drift, and browser duration pressure.
- **C++ with Emscripten:** Rejected in favor of Cargo's lockfile, PyO3/`maturin`, and zero-runtime `wasm32-unknown-unknown`.
- **`wasm-bindgen` / `wasm-pack`:** Rejected as unnecessary generated glue and toolchain surface for a small C ABI.
- **Platform `libm` or architecture-specific SIMD:** Rejected because platform `libm` breaks native/WASM bit identity, and NEON/SSE2 added `unsafe` per-architecture code for modest speedup (~1.21× on M2 Max) where headroom was already ample.
- **Porting batch saved analysis immediately:** Deferred for estimators other than pitch. The [pitch comparison](../../benchmarks/validation/PROB_PITCH.md) covers the shared pitch tracker.

## Verification

CI job `Rust core` (triggered by `RUST_CORE_PATHS` in `scripts/ci_changes.py`) rebuilds and compares `vocal_core_wasm.wasm` byte-for-byte, runs `cargo test` and Clippy math checks, and runs `tests/test_rust_core/` (including `test_analyzer_parity.py`, `test_wasm_bit_identity.py`, and `test_sibilant_frames_parity.py`). `make check-exercise-migration` guards the Python-to-Rust Practice migration.

## Revisit trigger

Batch saved analysis moving into Rust (which would also eliminate the live-vs-batch sibilant frame-decision duplicate in `rust/crates/vocal-core/src/sibilant_frames.rs`), a workload requiring SIMD or multithreading, or a rule that cannot match Python reference outputs within tolerance.
