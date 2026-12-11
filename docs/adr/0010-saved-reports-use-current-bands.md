# ADR-0010: Present saved reports under the current goal profile and bands

**Status:** Accepted (supersedes [ADR 0007](0007-runtime-parity.md) saved-report profile rule)

## Problem

Presenting a saved reading against its analysis-time profile snapshot while Recordings list rows, Progress trends, Compare, and Practice evaluate against the current goal profile caused the same recording to show conflicting band statuses across surfaces. Editing bands from a reading's provenance line ("Edit bands") also failed to update the open reading without an extra re-present control.

## Decision

1. **Current-profile presentation everywhere:** Both the installed server (`src/vocal_analyzer/web/results_view.py`) and the browser worker (`web/browser-runtime/browser_entry.py:present_json`) present every saved report under the user's current goal profile and band overrides. Session reads take no profile-basis parameter.
2. **Explicit presented profile:** Responses include `presented_profile` (`{key, display_name}` from `summaries/presentation.py:presented_profile`) so the provenance line (`"Bands from <profile>. Edit bands"`) names the active profile consistently across both runtimes.
3. **Preserve analysis-time snapshot in storage:** Stored reports still write and retain `provenance.profile` from analysis time ([ADR 0004](0004-provenance-stamp.md)); only read-time presentation uses the current bands. Measured acoustic values and method versions are never re-derived on read.

## Rejected options

- **Showing stored analysis-time bands with a "Re-present" button:** Rejected because bands represent a learner's current goal rather than an acoustic measurement, and special-casing individual readings broke consistency with Recordings, Progress, and Compare.
- **Presenting under the current profile while adding a "bands differ from analysis" warning line:** Rejected as screen clutter for historical metadata already preserved in `provenance.profile` and `.vab` backups.

## Verification

`tests/test_web/test_saved_report_profile_api.py` and `tests/test_web/test_browser_entry_presentation.py` verify that changing the active goal or band overrides updates a saved report's band statuses and `presented_profile` identically in both runtimes while leaving stored `provenance.profile` untouched.

## Revisit trigger

A learner-facing requirement to audit historical takes strictly against the goal bands active when each take was recorded, which should be implemented as an explicit view over `provenance.profile`.
