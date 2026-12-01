# 0007. The installed app and the browser version share one analysis entry, one presentation and one parity gate

Status: accepted; point 4 superseded by 0010. Accepted 2026-10-24 (proposed 2026-10-23; revised after crosscheck rounds 1 and 2). Deciders: Sophie. Scenarios: S4, S1, S2.

## Context

Both runtimes already run the same Python analysis: the browser's `application.zip` (261,948 bytes on main)
is the product package minus the installed shells, and `browser_entry.py:80` and `analysis_runtime.py:864`
both call `pipeline.run_analysis_pipeline` (the CLI and the benchmark harness call the engine's `analyze_file`
and `analyze_sound` directly; ADR 0002 lists every entry). the browser-runtime parity gate (`spikes/praat_browser/compare.py`, run by the release step of `browser-runtime.yml`: 24 cases over 18 files, 31 aggregate metrics with the benchmark tolerances, and exact comparison of metric displays, evidence, summary, analysis settings and method versions) runs `browser_entry` on both sides, so it judges
everything inside `browser_entry` and nothing outside it. The divergences left are outside it
(`2026-10-23-architecture-design/data-model.md` §3.3, `2026-10-23-architecture-design/c4.md` §4): the installed app's `results_view.py` shows a saved report under the
stored profile while the browser re-presents under the current profile; `analysis_runtime.py` can
finish a job whose speaker-vector save failed while the browser's `inference/` path differs; the
installed result lacks the input hash and runtime identity (ADR 0004).

## Decision

1. One body, stamped by the services layer: `run_analysis_pipeline` (server, browser worker) and the
   CLI's services entry `native_inference.analyze_file` (ADR 0002) both end in the engine's
   `analyze_workspace` and both write the provenance block through `pipeline`'s helper (ADR 0004); the
   speaker fallback leaves the engine with `native_inference` (ADR 0002), so the engine never reaches
   storage. The harness calls the engine directly and gets no block. No analysis code path exists in one
   runtime only.
2. One presentation: `present_json` (what the worker calls today) becomes what the installed server returns
   for a saved session too, so the HTTP payload and the browser's stored session are the same document.
3. The parity gate's scope grows to what the shells add around `browser_entry`: the saved-report payload
   (`sessions_api.py` versus the browser's `StoredSession` presentation) and the provenance block minus
   `runtime`, so the saved-report profile difference and the failed speaker-vector save become cases in it.
4. Saved-report profile recommendation: show a saved report under the profile stored with it, with a visible line when
   the current profile differs and a control to re-present under the current one. Both runtimes implement
   it in `present_json` from the resolved profile snapshot in `provenance.profile` (bands, directions,
   overrides; ADR 0004), since a key alone re-resolves against current overrides in both shells today
   (`results_view.py:31–35`, `browser_entry.py:32–37`).
   Superseded by [ADR 0010](0010-saved-reports-use-current-bands.md): a saved report uses the current bands.
5. Speaker-vector save recommendation: a failed speaker-vector save completes the job without the vector, records the
   failure in the job's `message`/`error_code`, and the vector is recomputed on the next enrollment-based
   request. Both runtimes do this.

## Alternatives considered

- Accept and document the differences (the option "keep the difference" for both). Rejected: S4's measure is
  the count of surfaces whose numbers differ for the same input; each documented difference is a permanent
  entry.
- Make the browser the reference and the installed app follow. Rejected: the installed app owns the
  benchmark baselines (S1) and is the continuity reference.

## Scenario scoring

| S1 | S2 | S3 | S4 | S5 | S6 | S7 | S8 | S9 | S10 | S11 | S12 | S13 | S14 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| + | + | 0 | + | 0 | + | 0 | 0 | 0 | 0 | + | 0 | 0 | 0 |

## Sensitivity and tradeoff points

Sensitivity: S4 depends on the browser's runtime being built from the same revision as the installed
package the user has; the runtime id and `source_revision` in the manifest make the mismatch visible but do
not prevent it. The gate runs only on the release step of `browser-runtime.yml` and on PRs whose paths
match `scripts/ci_changes.py:73–96`; that list omits `src/vocal_analyzer/web/**` and `storage/**`, so the
files this ADR brings under the gate must be added to it or the gate never runs for them. Tradeoff: moving presentation into `present_json` for the installed server changes route
payloads only where they differ from the browser document today; the catalog schema is the contract.

## Risks and non-risks

Risk: the presented-document comparison is brittle on floating-point formatting. Mitigation: compare parsed
JSON with the existing tolerance table from the parity gate.
Non-risk: performance. Presentation is a function of the result document; both runtimes already compute it.

## Assumptions

`present_json` is in `browser_entry.py` and uses `summaries.presentation`; the installed `sessions_api.py`
can call the same function (it imports `summaries` already).

## Falsifiable prediction

After this lands, the parity gate gains two cases that no current case covers: (a) analyze, change a
target override, re-present, with the expected bands fixed by hand in the fixture (the stored bands, not
the current ones); (b) analyze with the speaker-vector save forced to fail, expecting a completed job
with the failure recorded. Both pass in both runtimes with 0 differing keys, the existing 24 cases stay
green, and `ci_changes.py` lists `src/vocal_analyzer/web/**` so the gate runs for shell changes. If
case (a) passes before the change lands, the case does not test the saved-report profile and must be rewritten. Both
differences close with one implementation each (no runtime-specific branch in `present_json`,
`analysis_runtime.py` or `browser.ts`).

## Revisit trigger

A feature that exists in one runtime by product decision (for example a server-only Whisper model); then
the gate gains an explicit allowlist, reviewed by Sophie.

## Evidence

`web/browser-runtime/browser_entry.py:32–37, 80`; `web/analysis_runtime.py:864`; `web/results_view.py:31–35`;
`scripts/ci_changes.py:73–96`; `build.py:277–328`; `spikes/praat_browser/compare.py:76–122` and `browser-runtime.yml:104`;
`2026-10-23-architecture-design/data-model.md` §3.3; `2026-10-23-architecture-design/crosscheck/README.md` A3, A8, U-C2, U-C4.
