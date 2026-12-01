# 0002. Target layering: shells over services over the engine over the models, in both languages

Status: accepted, 2026-10-24 (proposed 2026-10-23; revised after crosscheck rounds 1 and 2). Deciders: Sophie. Scenarios: S5, S6, S11, S4, S7.

## Context

Lane 01 measured 4 Python import cycles (18 modules), 2 TypeScript cycles (6 modules) and 13
wrong-direction Python imports at `42e03a66`; every one still exists on `dd29a89b` (`2026-10-23-architecture-design/c4.md` §4–5). No
layering is declared anywhere in the repo: `docs/ARCHITECTURE.md` §3 lists packages without a direction.
The contracts in `2026-10-23-architecture-design/fitness/` (landing in merge `a4281a580` as `.importlinter` and `web/.dependency-cruiser.cjs`)
encode the layering below and fail on main at 12 direct Python imports plus one indirect chain, and at
11 TypeScript edges (`2026-10-23-architecture-design/fitness/import-linter-main-3218a0d9.txt`, `2026-10-23-architecture-design/fitness/depcruise-main-3218a0d9.txt`;
re-run on `dd29a89b` in crosscheck round 2 with the same violations, 0.82 s and 0.68 s wall, 1 run each).
The metrics ratchet counts the cycles by strongly connected group: `python.import_cycles` 3,
`benchmarks.import_cycles` 1, `web.import_cycles` 2 (madge, which also counts type-only cycles).

## Decision

Python (`src/vocal_analyzer`), top to bottom; a layer imports only layers below it:

1. `cli` (entry points, including `serve`)
2. `web` (FastAPI routers, use cases in `analysis_runtime.py`, `results_view.py`)
3. services, siblings that may import each other: `pipeline`, `storage`, `summaries`, `realtime`,
   `exercises`, `synthesis`, `visualizations`, `capabilities`, plus three modules the moves below create:
   `config` (what `cli/config.py` does today), `native_inference` (today `engine/native_inference.py`)
   and `enrollment` (the enrollment computation in `cli/enrollment_cmd.py`). The PR that creates each
   one adds it to this row of the contract.
4. `engine` and `perception` (siblings; the analyzer calls the PVQD rating at `analyzer.py:97`)
5. `models` (dataclasses, constants, schema; no imports from above)

Two inner contracts: `web.ui_catalog` sits below `web.preferences`; the product reads benchmark
artifacts through `benchmark_reader` and the checkout harness sits outside the product (ADR 0009). The
import-linter `forbidden` contracts count indirect chains, so the edge `engine.analyzer →
engine.native_inference` (`analyzer.py:844`) is reported once more under the benchmarks contract, as a
chain from whichever harness module the run lists first (`benchmarks.run`, `sensitivity`, `perf.measure`
and `f1_bias_survey` have each appeared; six harness modules import the analyzer). The contract
`engine-core-below-native-adapter` in merge `a4281a580` names that edge today and is deleted by the move that
takes `native_inference` out of the engine, where the `layers` contract then covers it.

TypeScript (`web/app`), bottom to top: `application/` kernel (contracts, generated types, validators,
targets, headlines, catalog; the composition roots `application/bootstrap.ts` and
`application/browser-bootstrap.ts` count as adapters) → `shared/` (new: `dom-helpers.ts`, `web-locks.ts`,
`auth-fetch.ts`; it imports the kernel only) → `packages/` → `storage/` → `worker/` → `inference/` →
adapters (`application/{bootstrap,browser,browser-bootstrap,device,http}.ts`, to move to `adapters/`) →
views (`studio/`, `practice/`, root `*.ts`). Each platform folder imports only the folders below it on
that list. Every direction rule applies to runtime imports; a type-only import may point upward (the
dependency-cruiser rules carry `dependencyTypesNot: ['type-only']`). The existing type-only cycle in
`storage/` (`interchange.ts:5`, `models.ts:8`, `practice-records.ts:10` import the `BrowserStore` class
type from `store.ts:39`) is tolerated by `no-circular` but counted by madge, which is what the metrics ratchet's
`web.import_cycles` uses, so an interface with the methods those three files use is extracted to
`storage/types.ts` and the class implements it.

Entry points today, so the moves below name the right functions. The installed server and the browser
worker call `pipeline.run_analysis_pipeline` (`web/analysis_runtime.py:864`, `browser_entry.py:80`),
which resolves the speaker before the engine runs (`pipeline.py:199–209`: the `resolve_speaker`
callback, or `_supplied_speaker_similarity` for the browser) and passes the outcome to
`analyze_workspace` (`analyzer.py:728`). The CLI calls `engine.analyzer.analyze_file`
(`cli/analyze_cmd.py:256`, `cli/history_cmd.py:173`) or, with word-gated sibilants, `analyze_sound`
with transcript segments (`analyze_cmd.py:249`). The harness calls `analyze_file` (`benchmarks/run.py:198`),
`analyze_sound` (`perf/measure.py:139, 144, 505, 562–569`) and `analyze_workspace` (`perf/measure.py:363`).
`analyze_file` loads the audio and calls `analyze_sound` (`:1065`), which prepares the workspace and calls
`analyze_workspace` (`:1047`). The inversion is the fallback at `analyzer.py:841–847`: when no outcome is
passed, `analyze_workspace` imports `engine.native_inference`, which imports `storage.enrollments`
(`native_inference.py:31`). Moving that import between functions of `analyzer.py` would change nothing,
because grimp and import-linter see one module.

The moves the contracts imply, each one PR under the repo-gates size block, each deleting its entries
from the known-violation lists:

| Violation on main | Move |
|---|---|
| `models/results.py:1450` → `engine.voice_quality.HIGH_F0_SUPPRESSION_HZ`; the same constant imported back by `voice_quality_correction.py:186, 216` | constant to `models/acoustics.py` |
| `engine/analyzer.py:844` → `engine.native_inference` → `storage.enrollments` (`native_inference.py:31`); the `analyzer ↔ native_inference` cycle (`native_inference.py:12`) | `engine/native_inference.py` moves to `vocal_analyzer/native_inference.py` (services row; `web/analysis_runtime.py:31` already imports it from above). The engine loses the fallback: `analyze_sound` and `analyze_file` gain the `speaker_similarity_outcome` parameter `analyze_workspace` has, and when none is passed the engine records the outcome `resolve_speaker_similarity` yields with an `embedding_unavailable` gate that returns `native_inference_not_loaded` (`speaker_similarity.py:135–137`; with no reference configured the gate before it returns `no_reference` first). A new `native_inference.analyze_file(path, config, transcript_segments=None)` loads the audio, computes the native outcome and calls the engine; `analyze_cmd.py:249, 256` and `history_cmd.py:173` call it, so the CLI's speaker path is unchanged. The harness keeps calling the engine: no benchmark run configures a reference, and `compare.py:112` drops `speaker_similarity` before comparing |
| `storage/jobs.py:30` → `summaries.evidence_tiers.SESSION_HEADLINE_KEYS` | keys to `models` (they are catalog data: `catalog.json` `session_headline_keys`) |
| `storage/enrollments.py:35`, `session_embeddings.py:22` → `engine.neural.manifest.SpeakerEmbeddingIdentity` | identity dataclass to `models` |
| `web/{api,analysis_runtime,results_view}.py` → `cli.config` | `vocal_analyzer/config.py` |
| `web/references_api.py:14` → `cli.enrollment_cmd` | `enroll_from_audio` and `_compute_source_sha256` (`enrollment_cmd.py:45–100`; they import `engine.audio`, `engine.neural.*`, `engine.install_hints` and `storage.enrollments`, so they are a service, never storage) move to `vocal_analyzer/enrollment.py`; the Typer commands stay in `cli/enrollment_cmd.py` and `references_api.py` imports the new module |
| `web/ui_catalog.py:25` → `web.preferences` (`LAYOUT_SURFACES`, `LayoutBlock`) | both to `web/layout_types.py` |
| engine cycle `voice_quality.py:49, 50, 65` → `voice_quality_{correction,perturbation,spectra}` → back to `voice_quality` (`correction.py:43, 83, 134`, `perturbation.py:97`, `spectra.py:68`) for `_ltas_spectral_slope`, `_correct_harmonic_amplitude`, `_peak_amplitude_db` and shared helpers | those primitives to a new `engine/voice_quality_primitives.py` that the four modules import; no contract names this cycle, `python.import_cycles` does |
| `benchmarks/paths.py:57` → `benchmarks.suites` | `manifest_for_subset` lookup moves to the caller |
| benchmarks cycle `suites.py:11` → `manifest_gold_standard.py:18` → `validation/synthetic_formants.py:14` → `reporting.py:112` → `suites` (`suite_lane`, lazily imported) | `suite_lane` moves to `benchmarks/models.py` beside `SuiteManifest` |
| `home.ts:18` ↔ `studio/app.ts:16` | `studio/app.ts` receives the home callbacks it needs as parameters |
| `worker/live-capture.ts:4` → `practice/take-context.ts` (`practiceRecord`, `submitPracticeAnalysis`, used by interrupted-take recovery at `:288, 297, 300`) | the two functions import only the kernel (`take-context.ts:1–4`) and move to `application/take-records.ts`; `practice/take-context.ts` re-exports nothing and its five `practice/` importers follow the symbols they use |
| `worker/acoustic.worker.ts:7–8` → `inference/speaker-feature-worker.ts` | file moves to `worker/` |
| `storage/{store,takes}.ts`, `packages/installer.ts`, `device.ts` → `web-locks.ts`; `packages/controls.ts` → `dom-helpers.ts`; `http.ts` → `auth-fetch.ts` | files move to `shared/` |
| `packages/controls.ts:3` → `device-logic.ts` | `device-logic.ts` imports `packageAssets` from `packages/manifest` at runtime (`device-logic.ts:2`), so it belongs in `packages/`: it moves to `packages/device-logic.ts`; `settings-device.ts:5`, `runtime-consent.ts:3`, `runtime-download.ts:1` and `packages/controls.ts:3` follow |
| `application/targets.ts:1` → `packages/manifest.ts` (`sha256Hex`, a runtime function, `manifest.ts:180`) | `sha256Hex` moves to `application/sha256.ts` (kernel; it wraps `crypto.subtle` only); `packages/manifest.ts:186`, `packages/installer.ts:4` and `targets.ts` import it from there |
| type-only `storage/` cycle | a `BrowserStore` interface in `storage/types.ts`, implemented by the class in `store.ts` |

Crosscheck round 2 simulated the first version of this table in grimp and dependency-cruiser and found
three moves that created new violations (`sha256Hex` to `shared/` under `application-kernel-is-a-leaf`,
`device-logic.ts` to `shared/` under `shared-is-a-leaf`, the enrollment helper to `storage/` under
`storage-owns-formats`) and two cycles no row covered; the table above replaces those rows.
`2026-10-23-architecture-design/decisions-for-sophie.md` item 17 named `device-logic.ts` among the `shared/` files; it goes to
`packages/` for the reason in its row.

## Alternatives considered

- `web` and `cli` as independent siblings. Rejected: `serve_cmd` launches the FastAPI app, and that is the
  right place for it; making them siblings would force a third package for `serve`.
- `perception` above `engine`. Rejected: `engine/analyzer.py:97` imports it at module level and the PVQD
  rating is a function of the acoustic measures; it is core computation.
- Keeping `native_inference` in the engine and moving its import into `analyze_file`. Rejected in round 2:
  both functions are in `analyzer.py`, so the module edge, the cycle and the benchmarks chain all stay.
- A flat "no cycles" rule only. Rejected: it would not catch the direction edges, which are the ones that
  cost S7 and S11.
- Platform folders as independent siblings (each imports the kernel and `shared/` only). Rejected on
  evidence: `worker/runtime.ts:3` needs `packages/manifest` to verify runtime assets and
  `worker/live-capture.ts:7` needs `storage/interchange` limits; an order among the platform folders costs
  nothing and matches the code.

## Scenario scoring

| S1 | S2 | S3 | S4 | S5 | S6 | S7 | S8 | S9 | S10 | S11 | S12 | S13 | S14 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 0 | 0 | + | + | + | + | 0 | 0 | 0 | + | 0 | 0 | 0 |

## Sensitivity and tradeoff points

Sensitivity: S11 depends on the engine losing its storage import; nothing else in the table affects it as
much. Tradeoff: the harness's speaker outcome reason changes from whatever `native_inference` returned
on the benchmark machine to `no_reference`; `compare.py:112` discards the field, and the benchmark
self-comparison judges the rest (verification plan §3).

## Risks and non-risks

Risk: `shared/` becomes a dumping ground. Mitigation: the `shared-is-a-leaf` rule (shared imports the
kernel only) is in the config.
Risk: 19 small PRs take longer than one. Accepted: each is independently revertible and under the size
block.
Non-risk: runtime behavior. Every move is a relocation of a symbol or a parameter; the parity gate and
the benchmark self-comparison judge it.

## Assumptions

import-linter 2.15 semantics: `:` siblings may import each other; `forbidden` contracts report indirect
chains; an unmatched `ignore_imports` entry fails the contract. The benchmarks package stays importable
from the repo root. The wheel ships the artifact reader (ADR 0009).

## Falsifiable prediction

After the moves land, `make fitness` passes with both known-violation lists empty, and the contract files
differ from those of merge `a4281a580` only by: the deleted known-violation entries, the three new services modules on the
services row, the deleted `engine-core-below-native-adapter` contract, and the benchmark import
boundary described in ADR 0009. The metrics ratchet reads `python.import_cycles` 0,
`benchmarks.import_cycles` 0 and madge's `web.import_cycles` 0 (from 3, 1, 2): round 2's grimp
simulation of the table shows no surviving cycle in either package once the two cycle rows are included.
If any move needs a contract loosened to land, this ADR's layering is wrong for that package.

## Revisit trigger

A third runtime (for example a native mobile shell) or the redesign's component model needing a layer the
TypeScript rules do not name.

## Evidence

`2026-10-23-architecture-design/fitness/import-linter-main-3218a0d9.txt`, `2026-10-23-architecture-design/fitness/depcruise-main-3218a0d9.txt`; lane 01 report tables
(`2026-10-22-architecture-recovery/01-import-graph/report.md` lines 60–75, 325–331, 458–478, 513–544); `2026-10-23-architecture-design/c4.md` §4;
`2026-10-23-architecture-design/crosscheck/README.md` findings A2, A5, U-C2 and round 2 findings R2-1, R2-2, R2-4, R2-6, R2-13, R2-14.
