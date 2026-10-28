"""Tests for the web preferences store (preferences.json)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from vocal_analyzer.web.layout_types import LayoutBlock
from vocal_analyzer.web.preferences import (
    SCHEMA_VERSION,
    DisplayPrefs,
    Preferences,
    PreferencesConflictError,
    SurfaceDisplayPrefs,
    TargetOverride,
    load_preferences,
    preferences_from_dict,
    save_preferences,
)
from vocal_analyzer.web.preferences_patch import apply_patch, persist_preferences_patch


def test_surface_display_rejects_unknown_mode() -> None:
    with pytest.raises(ValueError, match="gender_coding"):
        SurfaceDisplayPrefs(gender_coding="sometimes")


def test_legacy_surface_display_without_feedback_mode_defaults_to_guide() -> None:
    """A surface_display written before feedback_mode existed still loads, with
    the mode defaulting to guide (today's always-on gauges)."""
    prefs = preferences_from_dict(
        {"surface_display": {"practice": {"gender_coding": "on"}}}
    )
    assert prefs.surface_display["practice"].gender_coding == "on"
    assert prefs.surface_display["practice"].feedback_mode == "guide"


def test_parse_drops_unknown_surface_and_heals_bad_fields_per_field() -> None:
    """An unknown surface is dropped whole; a known surface with one corrupt
    field keeps its valid fields (per-field tolerance) — a hand-edited
    feedback_mode must not silently cost the surface's saved gender_coding."""
    prefs = preferences_from_dict(
        {
            "surface_display": {
                "studio": {"gender_coding": "on"},
                "cockpit": {"gender_coding": "off"},
                "home": {"gender_coding": "upside-down"},
                "practice": {"gender_coding": "on", "feedback_mode": "whisper"},
            }
        }
    )
    assert dict(prefs.surface_display) == {
        "studio": SurfaceDisplayPrefs(gender_coding="on"),
        # The corrupt field healed to its default; the entry survives.
        "home": SurfaceDisplayPrefs(gender_coding="inherit"),
        # The corrupt feedback_mode healed; the valid gender_coding survives.
        "practice": SurfaceDisplayPrefs(gender_coding="on", feedback_mode="guide"),
    }


def test_apply_patch_merges_surface_display_per_surface() -> None:
    current = Preferences(
        surface_display={
            "studio": SurfaceDisplayPrefs(gender_coding="off"),
            "home": SurfaceDisplayPrefs(gender_coding="on"),
        }
    )

    patched = apply_patch(
        current,
        surface_display={
            "studio": SurfaceDisplayPrefs(gender_coding="on"),  # replace
            "home": None,  # clear back to inherit
        },
    )

    assert patched.surface_display["studio"].gender_coding == "on"
    assert "home" not in patched.surface_display
    # Omitting the section leaves it untouched.
    assert apply_patch(current).surface_display == current.surface_display


def test_apply_patch_merges_surface_display_per_field() -> None:
    """A plain-mapping patch sets only the fields it names: a gender-coding
    patch keeps the stored feedback_mode and vice versa — the clobber the
    whole-object PATCH used to allow."""
    current = Preferences(
        surface_display={
            "practice": SurfaceDisplayPrefs(gender_coding="on", feedback_mode="blind"),
        }
    )

    gender_only = apply_patch(
        current, surface_display={"practice": {"gender_coding": "inherit"}}
    )
    assert gender_only.surface_display["practice"].gender_coding == "inherit"
    assert gender_only.surface_display["practice"].feedback_mode == "blind"

    mode_only = apply_patch(
        current, surface_display={"practice": {"feedback_mode": "glance"}}
    )
    assert mode_only.surface_display["practice"].gender_coding == "on"
    assert mode_only.surface_display["practice"].feedback_mode == "glance"

    # A field patch for a surface with no stored entry starts from defaults.
    fresh = apply_patch(Preferences(), surface_display={"home": {"gender_coding": "off"}})
    assert fresh.surface_display["home"].gender_coding == "off"
    assert fresh.surface_display["home"].feedback_mode == "guide"

    # Unknown field names fail loudly (the API's DTO already blocks them).
    with pytest.raises(ValueError, match="Unknown surface_display field"):
        apply_patch(current, surface_display={"practice": {"volume": "loud"}})

    # An invalid value still fails SurfaceDisplayPrefs validation.
    with pytest.raises(ValueError, match="feedback_mode"):
        apply_patch(current, surface_display={"practice": {"feedback_mode": "whisper"}})


def test_load_missing_file_returns_defaults(tmp_path: Path) -> None:
    assert load_preferences(tmp_path / "nope.json") == Preferences()


def test_save_and_load_roundtrip(tmp_path: Path) -> None:
    path = tmp_path / "preferences.json"
    prefs = Preferences(
        target_overrides={"pitch": TargetOverride(low=145.0, high=175.0, anchor=160.0)},
        layout={"home": (LayoutBlock(id="strip", type="standing_strip"),)},
        display=DisplayPrefs(resonance_unit="vtl_cm", default_timeline_zoom="full"),
    )

    save_preferences(prefs, path)
    loaded = load_preferences(path)

    assert loaded.target_overrides["pitch"].low == 145.0
    assert loaded.target_overrides["pitch"].anchor == 160.0
    assert loaded.layout["home"][0].id == "strip"
    assert loaded.display.resonance_unit == "vtl_cm"
    assert loaded.display.default_timeline_zoom == "full"


def test_save_preferences_interrupted_leaves_previous_file_readable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A crash mid-save must not corrupt preferences.json — the previous loads.

    save_preferences now routes through atomic_write_text, so a failure before
    the os.replace leaves the original file intact (the half-written data went
    only to the temp file, which is cleaned up).
    """
    import os

    path = tmp_path / "preferences.json"
    save_preferences(Preferences(display=DisplayPrefs(resonance_unit="vtl_cm")), path)

    def boom_replace(_src: object, _dst: object) -> None:
        raise OSError("simulated crash before rename")

    monkeypatch.setattr(os, "replace", boom_replace)

    with pytest.raises(OSError, match="simulated crash before rename"):
        save_preferences(Preferences(display=DisplayPrefs(resonance_unit="dispersion_hz")), path)

    monkeypatch.undo()  # restore os.replace so load_preferences can read normally
    # The previous preferences are still parseable and carry the pre-crash value.
    assert load_preferences(path).display.resonance_unit == "vtl_cm"
    assert not (tmp_path / "preferences.json.tmp").exists()


def test_layout_block_fields_roundtrip(tmp_path: Path) -> None:
    path = tmp_path / "preferences.json"
    prefs = Preferences(
        layout={"studio": (LayoutBlock(id="bay", type="patch_bay", fields=("f0", "vtl_cm")),)}
    )
    save_preferences(prefs, path)
    loaded = load_preferences(path)
    assert loaded.layout["studio"][0].fields == ("f0", "vtl_cm")


def test_load_malformed_json_returns_defaults(tmp_path: Path) -> None:
    path = tmp_path / "preferences.json"
    path.write_text("{ not valid json", encoding="utf-8")
    assert load_preferences(path) == Preferences()


def test_load_invalid_utf8_returns_defaults(tmp_path: Path) -> None:
    path = tmp_path / "preferences.json"
    path.write_bytes(b'{"display": "\xff"}')
    assert load_preferences(path) == Preferences()


def test_patch_after_a_corrupt_file_moves_it_aside_and_keeps_its_bytes(tmp_path: Path) -> None:
    path = tmp_path / "preferences.json"
    original = b'{"target_overrides": {"pitch": {"low": 145, "high": 175}}}x'
    path.write_bytes(original)

    updated = persist_preferences_patch(
        target_overrides={"resonance": TargetOverride(low=1100.0, high=1300.0)}, path=path
    )

    assert set(updated.target_overrides) == {"resonance"}
    (aside,) = tmp_path.glob("preferences.json.corrupt-*")
    assert aside.read_bytes() == original
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert stored["target_overrides"] == {"resonance": {"low": 1100.0, "high": 1300.0}}


def test_rejected_conditional_patch_leaves_a_corrupt_file_in_place(tmp_path: Path) -> None:
    path = tmp_path / "preferences.json"
    original = b'{"target_overrides": {}}x'
    path.write_bytes(original)

    with pytest.raises(PreferencesConflictError):
        persist_preferences_patch(
            target_overrides={"resonance": TargetOverride(low=1100.0, high=1300.0)},
            if_match='"stale"',
            path=path,
        )

    assert path.read_bytes() == original
    assert list(tmp_path.glob("*.corrupt-*")) == []


def test_patch_on_a_valid_file_moves_nothing_aside(tmp_path: Path) -> None:
    path = tmp_path / "preferences.json"
    stored = Preferences(target_overrides={"pitch": TargetOverride(low=145.0, high=175.0)})
    save_preferences(stored, path)

    updated = persist_preferences_patch(
        target_overrides={"resonance": TargetOverride(low=1100.0, high=1300.0)}, path=path
    )

    assert set(updated.target_overrides) == {"pitch", "resonance"}
    assert list(tmp_path.glob("*.corrupt-*")) == []


def test_load_non_object_returns_defaults(tmp_path: Path) -> None:
    path = tmp_path / "preferences.json"
    path.write_text("[1, 2, 3]", encoding="utf-8")
    assert load_preferences(path) == Preferences()


def test_invalid_target_override_is_dropped_not_fatal() -> None:
    # low >= high is invalid; the bad entry is dropped, the good one kept.
    prefs = preferences_from_dict(
        {
            "target_overrides": {
                "pitch": {"low": 200, "high": 100},  # invalid ordering
                "resonance": {"low": 1175, "high": 1300},  # valid
            }
        }
    )
    assert "pitch" not in prefs.target_overrides
    assert prefs.target_overrides["resonance"].high == 1300.0


def test_unknown_layout_surface_is_dropped() -> None:
    prefs = preferences_from_dict(
        {
            "layout": {
                "home": [{"id": "x", "type": "hero"}],
                "bogus": [{"id": "y", "type": "hero"}],
            }
        }
    )
    assert "home" in prefs.layout
    assert "bogus" not in prefs.layout


def test_invalid_display_falls_back_to_defaults() -> None:
    prefs = preferences_from_dict({"display": {"resonance_unit": "furlongs"}})
    assert prefs.display == DisplayPrefs()


def test_load_strips_retired_recent_practice_block_any_version() -> None:
    """The recent_practice block type briefly existed (a v2 build appended it
    to saved Home layouts) before being retired — practice rows render inside
    the recordings list now. Any document carrying it must shed it on load,
    regardless of stamped version, or future layout saves would 422 against
    the catalog."""
    for version in (1, 2):
        prefs = preferences_from_dict(
            {
                "schema_version": version,
                "layout": {
                    "home": [
                        {"id": "hero", "type": "hero"},
                        {"id": "practice", "type": "recent_practice"},
                        {"id": "recordings", "type": "recordings"},
                    ]
                },
            }
        )

        home_types = [block.type for block in prefs.layout["home"]]
        assert home_types == ["hero", "recordings"], f"v{version}"
        assert prefs.schema_version == SCHEMA_VERSION


def test_load_strip_can_empty_a_home_layout_back_to_defaults() -> None:
    """A saved Home holding only the retired block falls back to the default
    layout (empty parsed layouts are dropped, and reconcile fills defaults)."""
    prefs = preferences_from_dict({"layout": {"home": [{"id": "p", "type": "recent_practice"}]}})

    assert "home" not in prefs.layout


def test_migrate_warns_on_a_newer_schema_version(caplog) -> None:
    """A document written by a future build gets parsed with this build's
    logic and re-saved truncated — that must at least be diagnosable."""
    import logging

    with caplog.at_level(logging.WARNING):
        prefs = preferences_from_dict({"schema_version": SCHEMA_VERSION + 1})

    assert prefs.schema_version == SCHEMA_VERSION
    assert "unknown settings may be dropped" in caplog.text


def test_strip_does_not_mutate_the_callers_document() -> None:
    """preferences_from_dict takes a shallow copy, so the retired-block strip
    must replace the nested layout dict, not write into the caller's."""
    document = {
        "layout": {
            "home": [
                {"id": "hero", "type": "hero"},
                {"id": "practice", "type": "recent_practice"},
            ]
        }
    }

    preferences_from_dict(document)

    assert [b["type"] for b in document["layout"]["home"]] == ["hero", "recent_practice"]
    assert "schema_version" not in document


def test_apply_patch_replaces_layout_per_surface() -> None:
    base = Preferences(
        layout={
            "home": (LayoutBlock(id="a", type="t"),),
            "studio": (LayoutBlock(id="b", type="t"),),
        }
    )
    merged = apply_patch(base, layout={"home": (LayoutBlock(id="c", type="t"),)})
    assert merged.layout["home"][0].id == "c"
    # studio untouched
    assert merged.layout["studio"][0].id == "b"


def test_apply_patch_leaves_omitted_sections_untouched() -> None:
    base = Preferences(
        target_overrides={"pitch": TargetOverride(low=145.0, high=175.0)},
        display=DisplayPrefs(resonance_unit="vtl_cm"),
    )
    merged = apply_patch(base, display=DisplayPrefs(default_timeline_zoom="full"))
    # display replaced, overrides preserved
    assert merged.display.default_timeline_zoom == "full"
    assert merged.target_overrides["pitch"].low == 145.0


@pytest.mark.parametrize(
    ("surface", "field_block", "valid_field", "sibling"),
    [
        (
            "home",
            {"id": "strip", "type": "standing_strip", "fields": ["f0", "retired_field"]},
            "f0",
            {"id": "hero", "type": "hero"},
        ),
        (
            "studio",
            {"id": "bay", "type": "patch_bay", "fields": ["f0", "retired_field"]},
            "f0",
            {"id": "transcript", "type": "transcript"},
        ),
        (
            "practice",
            {"id": "ring", "type": "ring", "fields": ["f0", "retired_field"]},
            "f0",
            {"id": "summary", "type": "summary"},
        ),
    ],
)
def test_load_sanitizes_catalog_drift_per_surface(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    surface: str,
    field_block: dict[str, object],
    valid_field: str,
    sibling: dict[str, object],
) -> None:
    """Unknown blocks disappear, bad fields are stripped, and valid siblings survive."""
    import logging

    path = tmp_path / "preferences.json"
    path.write_text(
        json.dumps(
            {
                "schema_version": SCHEMA_VERSION,
                "layout": {
                    surface: [
                        sibling,
                        {"id": "removed", "type": "removed_block_type"},
                        field_block,
                    ]
                },
            }
        ),
        encoding="utf-8",
    )

    with caplog.at_level(logging.INFO):
        prefs = load_preferences(path)

    assert [block.id for block in prefs.layout[surface]] == [sibling["id"], field_block["id"]]
    assert prefs.layout[surface][1].fields == (valid_field,)
    assert f"Sanitized saved {surface} layout" in caplog.text
    assert "removed_block_type" in caplog.text
    assert "retired_field" in caplog.text


def test_persist_patch_is_lock_guarded_read_modify_write(tmp_path: Path) -> None:
    path = tmp_path / "preferences.json"
    save_preferences(Preferences(display=DisplayPrefs(resonance_unit="vtl_cm")), path)

    updated = persist_preferences_patch(
        target_overrides={"pitch": TargetOverride(low=145.0, high=175.0)}, path=path
    )

    # The new override lands and the prior display pref is preserved on disk.
    assert updated.target_overrides["pitch"].low == 145.0
    on_disk = json.loads(path.read_text())
    assert on_disk["display"]["resonance_unit"] == "vtl_cm"
    assert on_disk["target_overrides"]["pitch"]["low"] == 145.0


def test_target_override_rejects_bool() -> None:
    with pytest.raises(ValueError, match="must be a number"):
        TargetOverride(low=True)  # type: ignore[arg-type]


def test_target_override_anchor_only_is_allowed() -> None:
    override = TargetOverride(anchor=160.0)
    assert override.to_dict() == {"anchor": 160.0}


def test_apply_patch_preserves_overrides_absent_from_patch() -> None:
    """A metric present in current but not in the patch must survive the merge."""
    base = Preferences(
        target_overrides={
            "pitch": TargetOverride(low=145.0, high=175.0),
            "resonance": TargetOverride(low=1175.0, high=1300.0),
        }
    )
    merged = apply_patch(
        base, target_overrides={"spectral_tilt": TargetOverride(low=1.0, high=4.0)}
    )
    assert set(merged.target_overrides) == {"pitch", "resonance", "spectral_tilt"}
    assert merged.target_overrides["pitch"].low == 145.0


def test_target_override_rejects_non_finite() -> None:
    for bad in (float("nan"), float("inf"), float("-inf")):
        with pytest.raises(ValueError, match="finite"):
            TargetOverride(low=bad)


def test_parse_drops_non_object_layout_block_with_log(caplog) -> None:
    import logging

    with caplog.at_level(logging.WARNING):
        prefs = preferences_from_dict(
            {
                "schema_version": SCHEMA_VERSION,  # isolate parsing from migration
                "layout": {"home": [{"id": "ok", "type": "hero"}, "not-an-object", None]},
            }
        )
    # The valid block survives; the malformed entries are dropped and logged.
    assert [b.id for b in prefs.layout["home"]] == ["ok"]
    assert "malformed layout block" in caplog.text.lower()


def test_parse_drops_block_with_empty_id_in_valid_surface() -> None:
    prefs = preferences_from_dict(
        {
            "schema_version": SCHEMA_VERSION,  # isolate parsing from migration
            "layout": {"home": [{"id": "", "type": "hero"}, {"id": "ok", "type": "upload"}]},
        }
    )
    assert [b.id for b in prefs.layout["home"]] == ["ok"]
