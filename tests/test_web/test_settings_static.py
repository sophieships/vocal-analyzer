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
    # The write goes through the shared resolver (which also clears the
    # per-page exceptions), with a bare config PUT as the fallback.
    assert "G.setGlobal(next)" in toggle
    assert 'JSON.stringify({ show_classification: next })' in toggle
    assert '"PUT"' in toggle
    # A failed write reconciles against GET /config (not a blind revert —
    # a concurrent Save's config PUT may have persisted a different value),
    # falling back to the pre-toggle value when the GET also fails.
    assert "fetch(api.getConfig())" in toggle
    assert "cfg.show_classification !== false : prevLoaded" in toggle
    assert "rebaselineGender(saved)" in toggle
    # The old local-only toggle body must not come back.
    assert (
        "state.showClassification = !state.showClassification;\n    syncControls();\n  }"
        not in source
    )


def test_save_writes_config_even_when_the_prefs_patch_fails() -> None:
    """config.toml and preferences.json are independent stores — a 422 from
    the target-band PATCH must not silently skip the profile/gender/whisper
    PUT. The PATCH failure is recorded and the chain continues to config."""
    source = (STATIC_DIR / "settings.js").read_text()

    start = source.index("function save()")
    save = source[start : source.index("// ── load + activation")]
    assert "prefsError = err" in save
    assert save.index("prefsError = err") < save.index('"PUT"'), (
        "the PATCH rejection handler must come before the config PUT "
        "so the chain continues instead of short-circuiting"
    )
    assert "Saved your profile and transcription, but not your targets" in save


def test_failed_settings_load_reports_instead_of_bricking_save() -> None:
    """A rejected load() left baseline null: Save stayed disabled forever
    while the status said "No unsaved changes". The catch must flag
    configLoadFailed so the reload prompt shows."""
    source = (STATIC_DIR / "settings.js").read_text()

    start = source.index("function load()")
    load = source[start : source.index("function activate()")]
    catch_block = load[load.index("Settings load failed") :]
    assert "state.configLoadFailed = true" in catch_block
    assert "syncControls()" in catch_block


def test_gender_switch_rebaselines_only_its_own_field() -> None:
    """Persisting the switch must not bless (or dirty) other pending form
    edits: the dirty-check baseline moves surgically, gender field only."""
    source = (STATIC_DIR / "settings.js").read_text()

    start = source.index("function rebaselineGender")
    rebaseline = source[start : source.index("function resetDefaults")]
    assert "base.gender = value" in rebaseline
    assert "JSON.parse(state.baseline)" in rebaseline
    assert "if (state.baseline === null) return" in rebaseline
