# ADR-0012: Run live estimators and Practice exercise rules in one bit-identical Rust core

**Status:** Accepted (live estimators, Practice exercise lists and guided session plans shipped)

## Problem

Running live 20 ms preview estimators through Python/NumPy on the server and Pyodide in the browser produced platform-dependent rounding differences (BLAS vs. non-BLAS dot products, differing platform `libm`), high browser memory overhead (~190 MB for Pyodide), and ~1.1–1.2 ms/frame latency. In addition, generating the Practice exercise list from saved pitch history required loading the browser's Pyodide analyzer download even when the pitch summaries were already available locally.

## Decision

1. **Cargo workspace (`rust/`):** Three crates pinned by `rust/rust-toolchain.toml` and `rust/Cargo.lock` (CI builds with `--locked`):
   - `rust/crates/vocal-core`: pure scalar `f64` estimators and exercise rules with no I/O, Python, JS, or `unsafe` code.
   - `rust/crates/vocal-core-py`: PyO3 (`abi3` for Python ≥ 3.11) binding built via `maturin` during `uv sync`, imported as `vocal_analyzer_core`.
   - `rust/crates/vocal-core-wasm`: bare `wasm32-unknown-unknown` C ABI instantiated directly via `WebAssembly.instantiate` in `web/vocal-core/vocal-core.ts` (no `wasm-bindgen`). `make rust-wasm-pin` writes the shipped `web/vocal-core/vocal_core_wasm.wasm`, verified byte-for-byte in CI (`make rust-wasm-check`).
2. **Ownership split (supersedes [ADR 0005](0005-python-owns-acoustic-rules.md) point 4 for saved and live estimators, Practice rules and report presentation):**
   - `rust/crates/vocal-core` owns live preview estimators (`realtime-packet-v2`, `live_lpc_f1_f3_v1`), the shared pitch decoder used for both live preview and saved analysis, built-in goal profiles, band overrides, band status checks, exercise target profiles, exercise definitions, cues, and guided session plans. Each host selects up to 100 recent analyses and sends pitch summaries, the goal, band overrides, and the saved anchor to the core. The browser calls the pinned WebAssembly module directly, even after a backup restore with no analyzer installed.
   - The core also formats metric rows and prose and computes the saved F1–F3 series and summary. Both bindings receive stored measurements, resolved bands and the Python display catalog. The browser passes only display inputs and formant tracks to WebAssembly and retains the original recording metadata and provenance.
   - Python orchestrates saved analysis via PyO3 or a disposable WASM instance in Pyodide. Rust measures pitch, Burg formants, intensity, HNR, CPPS, LTAS, perturbation, harmonics, sibilants and resonance scale. Python owns the ceiling search, aggregation, classification ranges and display catalog. The browser worker times transcript edits in TypeScript with parity tests against the installed Python rule.
3. **Bit-identical cross-target reproducibility:** `vocal-core` uses IEEE scalar `f64`, `libm` with default features disabled (pure Rust transcendentals), and its own FFT and polynomial-root solver. `rust/clippy.toml` forbids platform `std` math methods across the workspace. Multithreading and architecture-specific SIMD (NEON/SSE2) are excluded to avoid `unsafe` code, per-architecture code paths, and summation-order divergence.
4. **Live-path parity gate (extends [ADR 0007](0007-runtime-parity.md)):** Replay tests (`tests/test_rust_core/`) verify bit-for-bit identity between native PyO3 and WebAssembly builds (`test_wasm_bit_identity.py`) and hold every packet field within justified bounds against committed reference fixtures (`tests/fixtures/rust_core/`). Strict threshold decisions must match except at documented rounding ties.
5. **Practice parity gate.** Before retiring a Python rule, capture its outputs and check both bindings against them. The committed fixtures cover all four goals, empty and saved history, saved anchors, partial and invalid overrides, and band edges. Neither binding reads saved reports or the filesystem.
6. **Estimator identity:** Ports preserve estimator IDs and method versions while tolerances hold; any rule that cannot match reference outputs stops for maintainer decision rather than silently changing semantics.

## Rejected options

- **Keeping live preview in Pyodide:** Rejected due to ~190 MB memory footprint, platform BLAS/`libm` drift, and browser duration pressure.
- **C++ with Emscripten:** Rejected in favor of Cargo's lockfile, PyO3/`maturin`, and zero-runtime `wasm32-unknown-unknown`.
- **`wasm-bindgen` / `wasm-pack`:** Rejected as unnecessary generated glue and toolchain surface for a small C ABI.
- **Platform `libm` or architecture-specific SIMD:** Rejected because platform `libm` breaks native/WASM bit identity, and NEON/SSE2 added `unsafe` per-architecture code for modest speedup (~1.21× on M2 Max) where headroom was already ample.
- **Porting batch saved analysis immediately:** The kernels now run in Rust. Python still coordinates saved reports. The [pitch comparison](../../benchmarks/validation/PROB_PITCH.md) covers the shared pitch tracker.

## Verification

CI job `Rust core` (triggered by `RUST_CORE_PATHS` in `scripts/ci_changes.py`) rebuilds and compares `vocal_core_wasm.wasm` byte-for-byte, runs `cargo test` and Clippy math checks, and runs `tests/test_rust_core/` (including `test_analyzer_parity.py`, `test_wasm_bit_identity.py`, and `test_sibilant_frames_parity.py`). `test_exercise_library.py` compares complete serialized libraries and plans with the Python reference and checks WebAssembly allocation counts. `make check-exercise-migration` and the zero baseline for `practice.python_migration_sites` prevent new callers of the retired rules.

## Revisit trigger

Moving saved report orchestration out of Python, a workload requiring SIMD or multithreading, or a rule that cannot match Python reference outputs within tolerance.
