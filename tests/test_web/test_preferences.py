"""Tests for the web preferences store (preferences.json)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from vocal_analyzer.web.preferences import (
    SCHEMA_VERSION,
    DisplayPrefs,
    LayoutBlock,
    Preferences,
    TargetOverride,
    apply_patch,
    load_preferences,
    persist_preferences_patch,
    preferences_from_dict,
    save_preferences,
)


def test_default_preferences_are_empty_with_phrase_zoom() -> None:
    prefs = Preferences()
    assert prefs.schema_version == SCHEMA_VERSION
    assert dict(prefs.target_overrides) == {}
    assert dict(prefs.layout) == {}
    assert prefs.display.resonance_unit == "dispersion_hz"
    # Decision #11: Phrase is the default timeline zoom.
    assert prefs.display.default_timeline_zoom == "phrase"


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
        {"layout": {"home": [{"id": "x", "type": "t"}], "bogus": [{"id": "y", "type": "t"}]}}
    )
    assert "home" in prefs.layout
    assert "bogus" not in prefs.layout


def test_invalid_display_falls_back_to_defaults() -> None:
    prefs = preferences_from_dict({"display": {"resonance_unit": "furlongs"}})
    assert prefs.display == DisplayPrefs()


def test_migrate_stamps_current_schema_version() -> None:
    prefs = preferences_from_dict({"schema_version": 0})
    assert prefs.schema_version == SCHEMA_VERSION


def test_migrate_missing_version_stamps_current() -> None:
    prefs = preferences_from_dict({})
    assert prefs.schema_version == SCHEMA_VERSION


def test_migrate_v1_home_layout_gains_recent_practice_block() -> None:
    """Saved layouts are honored verbatim, so a Home customized before the
    recent_practice block type existed could never show the practice log —
    sessions saved from Practice looked like they vanished (v1 → v2)."""
    prefs = preferences_from_dict(
        {
            "schema_version": 1,
            "layout": {
                "home": [
                    {"id": "hero", "type": "hero"},
                    {"id": "recordings", "type": "recordings"},
                ]
            },
        }
    )

    home_types = [block.type for block in prefs.layout["home"]]
    assert home_types == ["hero", "recordings", "recent_practice"]
    assert prefs.schema_version == SCHEMA_VERSION


def test_migrate_v1_home_practice_block_id_avoids_collisions() -> None:
    prefs = preferences_from_dict(
        {
            "schema_version": 1,
            "layout": {"home": [{"id": "practice", "type": "hero"}]},
        }
    )

    blocks = prefs.layout["home"]
    assert blocks[-1].type == "recent_practice"
    assert blocks[-1].id == "practice-2"
    assert len({block.id for block in blocks}) == len(blocks)


def test_migrate_v2_home_layout_is_left_alone() -> None:
    """A v2 layout without the block means the user removed it — the
    migration must run exactly once at the version bump, not on every load."""
    prefs = preferences_from_dict(
        {
            "schema_version": 2,
            "layout": {"home": [{"id": "hero", "type": "hero"}]},
        }
    )

    assert [block.type for block in prefs.layout["home"]] == ["hero"]


def test_migrate_v1_without_saved_home_layout_adds_nothing() -> None:
    """No saved Home layout means the default applies — and the default
    already carries the block; inventing a one-block layout would be worse."""
    prefs = preferences_from_dict({"schema_version": 1, "layout": {}})

    assert "home" not in prefs.layout


def test_migrate_v1_home_with_existing_practice_block_is_unchanged() -> None:
    prefs = preferences_from_dict(
        {
            "schema_version": 1,
            "layout": {"home": [{"id": "p", "type": "recent_practice"}]},
        }
    )

    assert [block.type for block in prefs.layout["home"]] == ["recent_practice"]


def test_apply_patch_merges_overrides_per_metric() -> None:
    base = Preferences(
        target_overrides={
            "pitch": TargetOverride(low=145.0, high=175.0),
            "resonance": TargetOverride(low=1175.0, high=1300.0),
        }
    )
    merged = apply_patch(
        base,
        target_overrides={
            "pitch": TargetOverride(low=150.0, high=180.0),  # replace
            "resonance": None,  # clear
        },
    )
    assert merged.target_overrides["pitch"].low == 150.0
    assert "resonance" not in merged.target_overrides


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


def test_persist_patch_is_lock_guarded_read_modify_write(tmp_path: Path) -> None:
    path = tmp_path / "preferences.json"
    save_preferences(
        Preferences(display=DisplayPrefs(resonance_unit="vtl_cm")), path
    )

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
