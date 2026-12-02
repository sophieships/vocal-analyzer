# 0013. A method version names the estimator, never the branch one recording took through it

Status: accepted, 2026-11-22. Deciders: the maintainer. Scenarios: S1, S2, S4, S5, S6.

## Context

A measurement's method version is the number Compare and the Progress trend read to decide whether two
recordings can be compared: Compare shows "Method changed" when the strings differ
(`web/app/studio/compare-logic.ts:18–19`) and the trend breaks its line on the same test
(`web/app/progress/trend.ts:70`). Neither reads the settings in the provenance block (ADR 0004).

Until this ADR, `analysis_method_versions` took three flags that the analysis computed from the recording:
`ceiling_search_ran`, `reduced_order_search_ran` and `per_vowel_only`. Two analyses of different recordings
under the same settings could therefore carry different stamps for the same estimator. With the default
settings a recording whose coarse corridor winner had a wide F1–F3 bandwidth stamped formant dispersion
`"3"`, and one without stamped `"2"`, although the same code with the same settings measured both. The
learner saw "Method changed" between them and a re-analysis could not remove it. The PVQD training
(`benchmarks/perception/pvqd_voice_quality.py`) had to accept two stamp sets and recover the retry rows
from the stamps, and the packaged model listed the retry stamps as `experimental_method_versions`.

Classification of each flag from the code:

| Flag | What sets it | Evidence | Kind | Decision |
|---|---|---|---|---|
| `ceiling_search_ran`, setting part | `optimize_formant_ceiling` is true and `max_formant` is unset | `engine/formant_analysis.py:359–362` | setting | Keeps distinct stamps, chosen by `ceiling_search` (`engine/analyzer.py:247`). Both settings are also in the provenance `analysis_settings` (`pipeline.py:406, 410`) |
| `ceiling_search_ran`, data part | fewer than 2 voiced times, or no corridor candidate succeeds, so the pitch heuristic chooses the ceiling | `engine/formant_analysis.py:363–382` | data branch | Diagnostic `formants.ceiling_search_ran` |
| `reduced_order_search_ran` | the coarse winner of the original order has an F1–F3 bandwidth above `FORMANT_BANDWIDTH_LIMIT_HZ` | `engine/formant_analysis.py:236–240, 308` | data branch | Diagnostic `formants.reduced_order_search_ran` |
| `per_vowel_only` | whole-recording formants absent and per-vowel present; `extract_formants` builds the whole-recording result in every mode except `per_vowel`, and that result is never None | `engine/formants.py:149–162, 233–239` | setting (`formant_mode`), which changes the quantity the flat `formants.f1_median`–`f3_median` aliases hold | Keeps a distinct flat-alias stamp, now derived from `formant_mode == "per_vowel"` (`engine/analyzer.py:387`). `formant_mode` is also in `analysis_settings` (`pipeline.py:408`) |

ADR 0004 records the settings, but no comparison reads them, so a setting that changes what is computed
needs its own stamp for Compare and the trend to notice it. ADR 0004's own prediction already expects
"the ceiling-search values match the settings used" (`docs/adr/0004-provenance-stamp.md:184–185`).

## Decision

1. A version changes only when code or a setting changes what would be computed for some input. The
   inputs to `analysis_method_versions` are settings: `ceiling_search` (search on and no fixed ceiling)
   and `per_vowel_only` (formant mode `per_vowel`) (`engine/method_versions.py:110–127`). The analyzer
   reads both from `AnalysisConfig` (`engine/analyzer.py:247, 385–388`).
2. With the search, every versioned measurement read from the selected fit stamps one number no
   build on `main` wrote for that field (`engine/method_versions.py:37–74`): whole-recording and flat F1–F3 `"7"`, F4 `"4"`,
   the selected ceiling `"3"`, dispersion and apparent tract length `"5"`, per-vowel aggregate F1–F3 `"8"`, per-vowel
   ceiling, segment and class-summary fields `"3"`, per-vowel evidence `"5"`, corrected H1–H2 and H1–A3
   `"4"`, F0/tilt coherence `"3"`. Without the search, the stamps are those of the corridor-off estimator,
   unchanged. A change to the search estimator raises the numbers of the fields it can change, for
   every recording: the four-formant F4 refit raised F4 from `"3"` to `"4"` and dispersion and
   apparent tract length from `"4"` to `"5"`. In per-vowel mode the flat F1–F3 aliases carry the per-vowel aggregate's stamp (`"8"` with
   the search, `"4"` without), whether or not the recording yields per-vowel formants. The timeline's
   formant tracks and the transcript-segment formants read the same fit and have no field-level
   version, as before; no comparison reads them.
3. The branch a recording took is a diagnostic on its formant result: `ceiling_search_ran`,
   `reduced_order_search_ran` and `f4_refit_adopted` (`models/results.py:516–518`, set at
   `engine/formants.py:167–169`). Results
   stored before this change read them as `None`. The field is additive, so blob `schema_version` stays
   `"2"` (ADR 0003 point 3), and the application schema and validators are regenerated by
   `dump_application_contracts.py` and `contracts:generate` (ADR 0005, ADR 0007).
4. Stored reports keep their stamps. What the learner sees: a recording analyzed before the release and
   one analyzed after it are marked as measured by different methods wherever the stamp differs. With
   the default settings that covers formant dispersion, F1–F4, apparent tract length, per-vowel formants, corrected
   H1–H2, H1–A3 and coherence. The app's Compare and trend read three headlines, pitch, resonance
   and expressiveness (`web/app/studio/compare.ts:35`), so there the change shows on resonance:
   Compare shows "Method changed" and the trend breaks its line between adjacent recordings
   whose versions differ: once, at the release, until an earlier recording is re-analyzed. The
   command-line comparison marks every changed field (`cli/display.py:446–449`). Re-analyze brings
   an old recording to the new stamps (`web/sessions_api.py:285`, `web/app/application/browser.ts:221`,
   `docs/user/en/faq.md:19`).
5. The PVQD perception model keeps an experimental rating for a recording that took the surplus-pole
   retry, now read from the diagnostic (`perception/pvqd_voice_quality.py:227–236`), because only 5
   rated recordings took it. A recording whose F4 came from the four-formant refit is rated
   experimental for the same reason: none of the 296 rated recordings adopted it, and training
   lists any that do in `f4_refit_file_ids`. A result that does
   not record either diagnostic is rated experimental too. Training requires one stamp set across rows and lists the retry
   rows from the diagnostic (`benchmarks/perception/pvqd_voice_quality.py:213, 222–227`). The artifact
   no longer lists other versions it accepts (`experimental_method_versions`): a result measured with
   any method but the pinned ones is refused.

## Alternatives considered

- Keep per-branch stamps and add a comparability table that declares stamp pairs such as `"2"` and
  `"3"` comparable. Rejected: Compare and the trend in both runtimes would need a second lookup, every
  later method change would need a new table row for each branch, and the stamps would still not say
  which estimator measured a value.
- Restamp stored reports with the new numbers. Rejected: the method-version rule forbids relabeling old
  results with today's map (`docs/design/measurement-methods.md:20`), an old `"5"` is the only record that
  the retry ran on a report stored before the diagnostic existed, and the real-data fixtures pin the
  stored digests (`tests/test_storage/test_sidecar_fixtures.py`). Re-analyze already exists for a learner
  who wants an old recording on the new stamps.
- Reuse the retry stamps (`"5"`, `"2"`, `"3"`, `"6"` …) for every search analysis. Rejected: builds
  after 26 Oct 2026 wrote `"3"` for F1–F3 from the same estimator that wrote `"5"`, so no reuse of an old
  number marks every stored report correctly; a fresh number makes the release the one boundary.
- Record the branch only in the provenance block. Rejected: the formant result already carries the
  other per-recording facts of the search (the selected ceilings), and the PVQD runtime and the
  benchmark rows read the `AnalysisResult` without the provenance block.

## Scenario scoring

| S1 | S2 | S3 | S4 | S5 | S6 | S7 | S8 | S9 | S10 | S11 | S12 | S13 | S14 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| + | + | 0 | + | + | + | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

S1 gains because, from the release on, "Method changed" appears exactly when the estimator differs, and
stored values and stamps are untouched; the cost is one break at the release for the fields in point 4.
S2 gains because the branch is now readable on the result instead of being inferred from a number. S4
gains because a branch decided by a floating-point comparison can differ between runtimes on the same
input; the stamp no longer can. S5 and S6 gain from one rule and one map: a method change edits one
table, and the PVQD training loses its second stamp set. S7 is unchanged because the field is additive
and the stored-shape fixtures still read.

## Sensitivity and tradeoff points

Sensitivity: the stamp now depends on two settings, so each new setting that changes what is computed
adds a dimension to `analysis_method_versions`. Tradeoff: a recording where the search fell back to the
heuristic ceiling carries the search stamp, so a comparison with a search-off recording measured with
the same heuristic says "Method changed"; the diagnostic shows the fallback.

## Risks and non-risks

Risk: the packaged PVQD artifact must pin the stamps of point 2, or every default analysis loses its
CAPE-V rating with `incompatible_model`. The change that adopts this ADR retrains it from a
`pvqd-pilot` run with the search on (`benchmarks/perception/pvqd_voice_quality_v3_report.json`).
Risk: open work that adds stamps on top of the old map must move to numbers above the ones in point 2.
Non-risk: stored data. No writer of old reports changes, and the stored-shape fixtures read with their
old stamps (`tests/test_storage/test_sidecar_fixtures.py:174`).
Non-risk: benchmark comparisons. Baselines keep their stamps and the comparison reports the method
mismatch, as it does for every method change.

## Assumptions

Compare and the trend remain the only readers that decide comparability, and both read stamps only. The
search with its retry and fallback is deterministic for a given input and settings.

## Falsifiable prediction

Retraining the PVQD model from a `pvqd-pilot` run with the corridor on succeeds without "rows mix
measurement method versions" and lists the same retry recordings as the v3 report (LA9004, NYU1025,
PT033, PT060, SJ4006) in `reduced_order_retry_file_ids`. Analyses of one recording with the branch flags
forced to every combination under one config give identical stamp maps
(`tests/test_engine/test_analyzer_method_versions.py:17`). If the retrain refuses mixed versions, a data
branch still changes a stamp. Result, 22 Nov 2026: the retrain on 296 recordings succeeded and lists
those five.

## Revisit trigger

A third setting that changes what the formant estimator computes, which would make the settings-keyed
map a product of choices; or the Rust core (ADR 0012) stamping results, which must then take the same
settings and no branch outcome.

## Evidence

`engine/method_versions.py:37–77, 110–127`; `engine/analyzer.py:179, 247, 385–388`;
`engine/formant_analysis.py:236–240, 308, 359–382`; `engine/formants.py:149–168, 233–239`;
`models/results.py:515–516, 608–611, 681–682`; `perception/pvqd_voice_quality.py:227–230`;
`benchmarks/perception/pvqd_voice_quality.py:213, 222–227`; `pipeline.py:352–357, 406–410`;
`web/app/studio/compare.ts:35`; `web/app/studio/compare-logic.ts:18–19`;
`web/app/progress/trend.ts:70`; `cli/display.py:446–449`; `web/sessions_api.py:285`;
`web/app/application/browser.ts:221`; `docs/user/en/faq.md:19`; ADR 0003 point 3; ADR 0004
(`docs/adr/0004-provenance-stamp.md:39–46, 184–185`).
