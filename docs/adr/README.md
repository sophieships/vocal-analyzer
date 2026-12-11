# Architecture Decision Records

Architecture Decision Records (ADRs) capture costly-to-reverse design trade-offs and their rejected alternatives—the reasons a competent engineer reading only the source code might otherwise reverse a deliberate constraint. Detailed subsystem specifications live in [`../design/`](../design/).

## Conventions

- **Format:** Each record is `NNNN-<slug>.md` with five sections: *Problem*, *Decision*, *Rejected options*, *Verification*, and *Revisit trigger*.
- **Lifecycle:** A new ADR takes the next unused number. When a choice is superseded, record the replacement and update the earlier ADR's status or retire it. Retire ADRs whose constraints are permanently locked in by the stack or replaced by code and tests alone.
- **Public evidence only:** Cite repository files, tests, and public fixtures—never local folders, session logs, or private recordings.

## Active records

| ADR | Decision | Status |
| --- | --- | --- |
| [0002](0002-target-layering.md) | Shells sit over services, over the engine, over models in both Python and TypeScript | Accepted |
| [0003](0003-durable-formats-and-migrations.md) | Durable formats have one owner, explicit versions, numbered migrations, and public round-trip fixtures | Accepted |
| [0004](0004-provenance-stamp.md) | Every stored report carries a top-level provenance block written by the services layer | Accepted |
| [0005](0005-python-owns-acoustic-rules.md) | Python owns acoustic rules; TypeScript consumes generated constants and parity fixtures | Accepted (live path superseded by 0012) |
| [0007](0007-runtime-parity.md) | Installed and browser runtimes share one analysis pipeline, one presentation layer, and one parity gate | Accepted (profile rule superseded by 0010) |
| [0009](0009-benchmarks-outside-the-product.md) | The benchmark harness stays outside the installed wheel; the wheel ships only `benchmark_reader` and baselines | Accepted |
| [0010](0010-saved-reports-use-current-bands.md) | Saved reports present under the current goal profile and band overrides while preserving analysis-time provenance | Accepted |
| [0011](0011-explicit-lifecycles.md) | Client and durable lifecycles use explicit state machines, `AbortSignal` effect scopes, CAS transitions, and boot reconcilers | Accepted |
| [0012](0012-rust-estimator-core.md) | Live estimators and Practice exercise rules run in one bit-identical Rust core compiled to PyO3 and bare WebAssembly | Accepted (exercise-list migration in progress) |
| [0013](0013-one-method-version-per-estimator.md) | Method versions depend only on code and settings, never data-dependent branches taken by a recording | Accepted |
