# 0010. A saved report is presented under the current goal profile and bands, like every other surface

Status: accepted, 2026-10-28. Deciders: Sophie (#904). Scenarios: S4, S2, S1. Supersedes ADR 0007 point 4 only.

## Context

ADR 0007 point 4 (#1007, PR #1115) showed a saved Studio reading under the resolved profile snapshot stored
in its `provenance.profile` (ADR 0004), with a line saying when the current bands differ and a
"Re-present with current profile" control. The other surfaces that draw a band present it under the
current goal profile and band overrides: Home's standings and rows and the trend read `present_targets`
of `_current_effective_profile()` (`web/sessions_api.py:46, 117`), Studio's library rows come from the same
session list, and Practice's exercises resolve the current profile (`web/api.py:156`). Compare reads both
takes through the session read (`web/app/studio/app.ts:893`), so under point 4 it inherited the later
take's analysis-time bands. One recording could show one band status in its Studio reading and Compare and
another in its Home row, and "Edit bands",
which the redesign puts on the provenance line (`docs/design/redesign/STUDIO.md`, Reading item 2), changed
every surface except the reading it was drawn on.

## Decision

1. A saved report is presented under the current goal profile with the current band overrides, in both
   runtimes: `results_view._result_with_live_metrics` (`web/results_view.py:47–56`) for the installed
   server and `present_json` (`web/browser-runtime/browser_entry.py:59`) for the browser worker. The session
   read takes no profile choice; `ProfileBasis`, the `basis` parameter, `?profile=current`, the worker
   message's `basis` field and `getSession`'s `profile` option are removed.
2. The report carries `presented_profile` with the current profile's `key` and `display_name`, built by one
   helper, `summaries.presentation.presented_profile` (`summaries/presentation.py:121`), so the provenance
   line ("Bands from <profile>, your current profile.") and the redesign's "Bands from … Edit bands" line
   name the profile from the payload. `basis`, `matches_current`, `current_key` and `current_display_name`
   are removed.
3. The stored report keeps its `provenance.profile` snapshot from analysis time (ADR 0004). Nothing that
   writes reports changes; only the presentation does.

Reasons:

- One rule on every surface. A recording shows the same band status in its Studio reading, its Home row,
  the trend, Compare and Practice; Compare follows because it reads takes through the session read.
- A band is a goal, not a measurement. ADR 0004's continuity rule protects the measured numbers, and those
  are not re-derived; the band a learner is working toward today is what a reading is judged against.
- "Edit bands" must change what is on screen. Under point 4 an edit left the open reading on the old bands
  until a second control re-presented it.
- Less on a phone screen: the differ sentence and the re-present button are gone from the line under the
  headline.
- The snapshot stays in the record, so the bands a take was analysed under remain traceable (S2) from the
  stored report and the `.vab` backup.

## Alternatives considered

- Keep point 4 (the snapshot with a differ line and a re-present control). Rejected for the reasons above:
  the Studio reading was the only surface with its own rule.
- Present under the current profile and keep a "these bands differ from the analysis" note. Rejected: it
  keeps the comparison logic and the extra line for a fact the record already holds, and no surface asks
  for it.

## Scenario scoring

| S1 | S2 | S3 | S4 | S5 | S6 | S7 | S8 | S9 | S10 | S11 | S12 | S13 | S14 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 0 | 0 | + | + | + | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

S1 is unchanged because measured values and method versions are not re-derived; S2 is unchanged because the
snapshot stays in the stored report. S4 gains because the saved-report profile no longer differs between a
reading and the other surfaces in either runtime. S5 and S6 gain from one rule and less code
(`profile_from_snapshot`, `same_targets` and `saved_report_profile` are deleted).

## Sensitivity and tradeoff points

Sensitivity: the band status of an old reading moves whenever the learner changes goal or bands; that is the
intended behaviour and is what Home already does. Tradeoff: a learner who wants to see a take against the
bands it was analysed under has no control for it; the bands stay readable in the stored record.

## Risks and non-risks

Risk: a learner reads an old take's status as what it scored at the time. Mitigation: the provenance line
names the current profile ("your current profile").
Non-risk: stored data. No writer changes, and `provenance.profile` is still written and kept.
Non-risk: parity. Both runtimes resolve the current profile from the same config key and overrides through
`resolve_effective_profile`.

## Assumptions

The Home (H1) and Studio (T2) surface PRs draw the "Bands from <profile>. Edit bands" line from
`presented_profile.display_name`.

## Falsifiable prediction

A saved report analysed under the feminine reference profile, read after the goal changes to the androgynous
reference with a 150–170 Hz pitch override, presents pitch 150–170 Hz and resonance 1100–1175 Hz, F0
`target_state` `above`, and `presented_profile` `{key: androgynous_reference, display_name: Androgynous
reference}`, while its stored `provenance.profile` is still the feminine snapshot (pitch 165–255 Hz), in
the installed server (`tests/test_web/test_saved_report_profile_api.py`) and the browser worker
(`tests/test_web/test_browser_entry_presentation.py`). ADR 0007's parity case (a) expects the current
bands instead of the stored ones. If either runtime shows the stored bands after the change, the rule is not
implemented there.

## Revisit trigger

A learner-facing need to judge an old take against the bands it was analysed under (for example a progress
report "as scored at the time"); then that view reads `provenance.profile` explicitly, as its own surface.

## Evidence

`web/results_view.py:47–56`; `web/browser-runtime/browser_entry.py:59`; `summaries/presentation.py:121`;
`web/sessions_api.py:46, 117`; `web/api.py:156`; `web/app/studio/app.ts:893`; `pipeline.py:330, 354` (the snapshot writer, unchanged);
`web/app/studio/report-profile.ts:7`; `docs/design/redesign/STUDIO.md` (Reading item 2); issue #904
(scope comment, 2026-10-28); ADR 0004; ADR 0007 point 4.
