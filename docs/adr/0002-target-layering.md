# ADR-0002: Enforce layered imports across Python and TypeScript

**Status:** Accepted

## Problem

Without declared import direction, cycles and upward imports creep between UI shells, storage, and acoustic computation—coupling engine tests to FastAPI/SQLite and letting browser views reach directly into worker or storage internals.

## Decision

Both languages enforce strict top-to-bottom import layering via CI contracts (`make fitness`):

**Python (`src/vocal_analyzer/`, `.importlinter`):**

1. `cli` (entrypoints, including `serve`)
2. `web` (FastAPI routers, `analysis_runtime`, `results_view`, `ui_catalog` below `preferences`)
3. Services (siblings): `pipeline`, `storage`, `summaries`, `realtime`, `exercises`, `synthesis`, `visualizations`, `capabilities`, `config`, `goal_settlement`, `enrollment`, `native_inference`, `installed_runtime`, `benchmark_reader`
4. Core computation (siblings): `engine`, `perception`
5. `models` (dataclasses, constants, schemas; leaf layer with no upward imports)

The engine never imports `storage` or `native_inference`; speaker similarity is resolved in the services layer (`pipeline` or `native_inference`) and passed into `analyze_workspace` / `analyze_sound`. Product modules never import `benchmarks/` ([ADR 0009](0009-benchmarks-outside-the-product.md)).

**TypeScript (`web/app/`, `web/.dependency-cruiser.cjs`):**

Bottom to top: `application/` kernel (contracts, validators, targets, catalog) → `shared/` leaf utilities (`dom-helpers`, `web-locks`, `auth-fetch`) → `packages/` → `storage/` → `worker/` → `inference/` → adapters (`application/{bootstrap,browser,browser-bootstrap,device,http}.ts` and `adapters/`) → `components/` (import `shared/` and kernel types only) → views (`studio/`, `practice/`, root `*.ts`). Practice views (`practice/`, `practice.ts`, `practice-logic.ts`) import nothing from platform folders, types included.

Direction rules apply to runtime imports (`dependencyTypesNot: ['type-only']`). `madge` in the metrics ratchet (`web.import_cycles`) also counts type-only cycles, so `storage/` exposes interfaces in `storage/types.ts` rather than circular class imports.

## Rejected options

- **Making `web` and `cli` independent siblings:** Rejected because `vocal-analyzer serve` is a CLI command that launches the FastAPI app; separating them would force a third wrapper package.
- **Placing `perception` above `engine`:** Rejected because `engine/analyzer.py` calls the PVQD CAPE-V predictor directly as part of acoustic computation.
- **A flat "no cycles" rule without layers:** Rejected because acyclic upward imports (such as `engine → storage`) still couple core computation to I/O and shells.
- **Unordered platform folders in TypeScript:** Rejected because `worker/` legitimately reads `packages/manifest` and `storage/interchange` limits; a strict linear order matches the real dependencies cleanly.

## Verification

`make fitness` runs `lint-imports` (`.importlinter`) and `depcruise` (`web/.dependency-cruiser.cjs`). `make metrics-ratchet` tracks import cycles in `scripts/metrics-baseline.json` (`python.import_cycles`, `benchmarks.import_cycles`, `web.import_cycles`).

## Revisit trigger

Adding a third host runtime (such as a native mobile shell) or a UI component layer that requires an intermediate boundary not represented in `.importlinter` or `web/.dependency-cruiser.cjs`.
