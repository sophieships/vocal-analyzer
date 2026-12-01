# Utility tree: quality-attribute scenarios for vocal-analyzer

This is the utility tree that the scenario-scoring rows (S1–S14) of the ADRs in this folder refer to. A change to it goes through a new ADR.

Main revision `3218a0d9` (2026-10-23). Lane evidence is from `16d30336`; `2026-10-23-architecture-design/inputs/main-delta-since-16d30336.txt`
lists the 109 commits between them, and none of them touch the files cited below unless a line says so.

Each scenario has a stimulus, an environment, a response and a measure. The measure names the instrument that
judges it; `2026-10-23-architecture-design/verification-plan.md` says how each instrument runs. Rank = business value × architectural
difficulty, both H/M/L, with the user needs in the prompt (continuity, traceability, durability, parity,
navigability) as the H-value set. Every ADR in `docs/adr/` carries a scoring row against S1–S14.

| Rank | Id | Attribute | Scenario (stimulus → environment → response) | Measure, with today's value | Value / Difficulty |
|---:|---|---|---|---|---|
| 1 | S1 | Measurement continuity | A measurement method changes (as the formant ceiling search did, `engine/analyzer.py:910–935` stamps f1–f3 "3"/"4") → a learner opens a session analyzed in 2026-04 → the stored numbers display unchanged, labeled with the method version they were made with, and a comparison across versions says so | Stored values changed by a release: 0 (judge: real-data round trip of the 43-row snapshot, `2026-10-23-architecture-design/verification-plan.md` §4). Headline numbers whose method version resolves: today 3 of 3 headline keys via `presentation.headline_method_versions` (`summaries/presentation.py:68–95`); all 43 snapshot rows resolve to "1" because the column is NULL (`storage/jobs.py:789–833`). Parity gate (24 cases, 31 aggregate metrics) unchanged. | H / M |
| 2 | S2 | Traceability | A learner or an agent asks where an on-screen number came from → any surface, either runtime → the number resolves to method version + settings + input hash + runtime identity in one lookup | Provenance fields present per runtime (measured on the captures): browser result carries `runtime_sha256`, `analysis_settings`, `method_versions`, the per-metric map and the artifact sha256 (`2026-10-23-architecture-design/inputs/browser-backup-substitute-v2-main-3218a0d9.vab`, `2026-10-23-architecture-design/capture/browser-traffic-main-3218a0d9.json`); installed result carries `analysis_settings`, `method_versions`, the per-metric map, no input hash and no app revision (`scratchpad va-data/jobs/*/result.json`, 18 keys). Target: 5 of 5 fields in both. | H / M |
| 3 | S3 | Durability on one device | The process dies, or the OS crashes, mid-write → installed app on APFS, browser on IndexedDB/OPFS → no saved session is lost or half-written; a delete never reclaims a directory without positive evidence | Process death: covered by `atomic_write_text` (tmp + fsync + rename, `storage/atomic.py:46–126`) and row-after-blob commit (`storage/jobs.py:445–503`). OS crash/power loss: not durable, undecided. Delete evidence: markers + receipts. Judge: round trips and the crash-injection tests named in §4. | H / M |
| 4 | S4 | Installed/browser parity | The same WAV with the same settings is analyzed in both runtimes → any surface → the 31 gated metrics and every displayed derivation (bands, units, profile) match | Metrics: 31/31 by the parity gate. Displayed derivations: VTL differs today in 9,207 of 10,040 reference inputs (1-dp rounding, no 25 cm cap: `web/app/settings-logic.ts:66–69` vs `engine/formants.py:95–113`; measured `2026-10-23-architecture-design/spikes/vtl/bench-main-baseline.json`); saved-report profile differs; failed vector save differs. Target: 0 differences. | H / M |
| 5 | S5 | Cold-agent navigability | A cold agent with the repo's own CLAUDE.md/AGENTS.md answers lane 09's ten fixed questions → read-only tools, no memory → correct answers in few turns | Lane 09 baseline, measured 3 runs at `16d30336`: score 19/20 every run; 183.3 turns per round of ten (range 168–208; Q10 alone 38/40/74). Target after the restructure: median turns per question down with score unchanged (judge: `2026-10-22-architecture-recovery/09-navigation-benchmark/run_cold.sh` reruns, §2). | H / H |
| 6 | S7 | Schema evolution | A result gains a field (the sidecar has gained four key sets under one version number, `2026-10-23-architecture-design/data-model.md` §3) → old and new readers → old files read, new files read by old readers of the same major, nothing silently coerced | Round trip of every stored shape: 31 snapshot sidecars (4 key sets) + 12 job.json-only rows + main's 5th key set + `.vab` version 1 and 2 substitutes. Today the installed reader round-trips all 43 (lane 11); `.vab` v1 and v2 both import (`web/app/storage/interchange.ts:110`). Target: a fixture per shape in CI. | H / L |
| 7 | S6 | Change locality | A metric is added or its method revised → both runtimes → the files touched are the ones the metric-change checklist names, and no hand copy is missed | Files touched per metric PR (judge: git). Hand-maintained Python↔TypeScript pairs: VTL math is one (`2026-10-23-architecture-design/convergence.md`). Target: 0 hand pairs for constants and closed forms. | M / M |
| 8 | S12 | Delete safety | A delete runs with a full disk or crashes between the row commit and the directory removal → installed app → no unrelated directory is reclaimed, and the deleted one eventually is | `test_sweep_never_touches_unmarked_rowless_dirs` passes; the delete-marker reproduction fails today (audio survives when the marker cannot be written). | H / L |
| 9 | S9 | Realtime responsiveness | A learner speaks during a practice take → installed app over WebSocket, browser in-process → feedback updates within a perceptual window | HTTP capture: 750 binary frames of 3,840 bytes (960 samples × float32, 20 ms) sent and 750 JSON `packet_batch` frames received over an 18.6 s take (`2026-10-23-architecture-design/capture/http-traffic-main-8731.json`), i.e. one reply per packet. Per-metric dwell as the stabilized resonance gauge defined it. Judge: the realtime perf tests (flaky under parallel load; run serially). | M / M |
| 10 | S11 | Testability of the core | A developer tests an acoustic change → without a browser, a server or the user's data directory → the engine and models import and run with no I/O | Mutation score (lane 20, one run each): Python core 0.7352 (12,678/17,245), web 0.4495 (1,389/3,090). Import-level: `engine.analyzer:844` lazily imports `native_inference`, which imports `storage.enrollments:31`, so the analyzer module reaches the filesystem layer today. Target: 0 engine→storage imports (contract). | M / M |
| 11 | S8 | Backup portability | A learner exports a `.vab` from one browser and imports it elsewhere, or later → browser runtime → sessions, recordings, preferences and practice records come back; tombstones win over re-import | v1 substitute: 1 session, 1 artifact, 1 practice record; v2 substitute: 1 session, 1 job, 2 artifacts, `app-config`. Judge: import of both substitutes into a fresh profile, counts equal to the manifest. The learner's real backup was not available; both files are substitutes made by `2026-10-23-architecture-design/capture/capture-browser.mjs`. | M / L |
| 12 | S14 | Privacy by construction | The app runs → either runtime → no request leaves the app's own origin except an explicit model download | Browser capture: 156 requests, all to the preview origin or `blob:`; installed capture: 88 requests, all to 127.0.0.1:8731 (`2026-10-23-architecture-design/capture/*.json`). CSP `connect-src 'self'` served (`web/deploy/preview.mjs`). Judge: `tests/e2e/network-audit.spec.mjs`. | H / L |
| 13 | S10 | Offline start | The runtime is already installed → browser goes offline → analysis and practice still work | Runtime bytes fetched on first use: 22,462,791 over 8 files, then served from the `vocal-package-v1:<runtime id>` cache (10 entries) and the `vocal-shell-v2:<sha>` cache (55 entries), measured once on the main capture. Judge: `tests/e2e/offline-practice.spec.mjs`. | M / L |
| 14 | S13 | Release reproducibility | A runtime distribution is rebuilt → CI on the fleet runner → the same inputs give the same manifest hash and a corresponding-source archive | `runtime_id` ends in the manifest hash; repackaging the public compiled parts with main's application bundle gave `…-1bd3adfbc35e40c3` (`2026-10-23-architecture-design/capture/repackage-runtime.py`). Judge: `browser-runtime.yml` build record. | L / M |

## How the ranking was made

- S1–S5 are the prompt's five user needs; they take the top five places in the order the prompt lists them, with
  S4 and S5 swapped because parity has a measured defect today (VTL, the saved-report profile, the failed speaker-vector save) and navigability already
  scores 19/20.
- S7 and S12 are H-value because each defends S1 and S3 directly; they rank below the five because the
  instruments already exist and only need to run on real data.
- S9–S14 are the attributes the lanes measured but no user need names; they rank by how much a wrong
  architectural choice would cost to undo (S9 and S11 are shaped by the layering ADR; S8, S14, S10, S13 are
  already satisfied and only need guarding).

## Scenario-to-instrument map

| Scenario | Instrument | Where it runs |
|---|---|---|
| S1, S4 | browser-runtime parity gate (`spikes/praat_browser/compare.py`, 24 cases, 31 aggregate metrics); benchmark baseline self-comparison; snapshot round trip | `browser-runtime.yml` release step and PRs matching `scripts/ci_changes.py:73–96`; Benchmark Smoke (ready PRs only); `2026-10-23-architecture-design/verification-plan.md` §3–§4 |
| S2 | provenance-field presence test per runtime | new tests named in ADR 0004 |
| S3, S12 | crash-injection and sweep tests | `tests/test_storage/test_jobs.py` |
| S5 | lane 09 cold-agent benchmark | `2026-10-22-architecture-recovery/09-navigation-benchmark/run_cold.sh`, three rounds |
| S6, S11 | import-linter and dependency-cruiser contracts; metrics ratchet; mutation baseline | `make gates` via repo-gates (ADR 0006) |
| S7, S8 | stored-shape fixtures: 9 sidecars and 2 json-only rows written by the app versions that stored each shape, `.vab` v1 and v2 | pytest + node test fixtures |
| S9 | realtime perf tests, serial | `make test-serial` |
| S10, S14 | Playwright specs | `make web-e2e`, `make web-e2e-runtime` |
| S13 | build record and manifest hash | `browser-runtime.yml` |
