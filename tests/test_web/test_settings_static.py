"""Static wiring coverage for the Settings surface (settings.js).

settings.js is DOM- and fetch-heavy, so (like test_practice_static.py) these
tests pin the contract-critical wiring as source assertions; the branchy band
math is node-tested via settings-logic.js instead.
"""

from __future__ import annotations

from pathlib import Path

STATIC_DIR = Path("src/vocal_analyzer/web/static")


def test_gender_switch_persists_on_click() -> None:
    """The gender-coding control is a role="switch" — it must write
    show_classification the moment it flips, not wait for the distant Save
    button (flip-and-navigate used to silently discard the change)."""
    source = (STATIC_DIR / "settings.js").read_text()

    start = source.index("function toggleGender")
    toggle = source[start : source.index("function rebaselineGender")]
    assert 'JSON.stringify({ show_classification: next })' in toggle
    assert '"PUT"' in toggle
    # Optimistic flip reverts (state + baseline) when the PUT fails.
    assert "state.showClassification = !next" in toggle
    assert "rebaselineGender(prevLoaded)" in toggle
    # The old local-only toggle body must not come back.
    assert (
        "state.showClassification = !state.showClassification;\n    syncControls();\n  }"
        not in source
    )


def test_gender_switch_rebaselines_only_its_own_field() -> None:
    """Persisting the switch must not bless (or dirty) other pending form
    edits: the dirty-check baseline moves surgically, gender field only."""
    source = (STATIC_DIR / "settings.js").read_text()

    start = source.index("function rebaselineGender")
    rebaseline = source[start : source.index("function resetDefaults")]
    assert "base.gender = value" in rebaseline
    assert "JSON.parse(state.baseline)" in rebaseline
    assert "if (state.baseline === null) return" in rebaseline
