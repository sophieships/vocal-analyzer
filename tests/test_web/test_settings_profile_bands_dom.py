"""Behavior coverage for the Settings profile and band editors (web/app/settings-profile.ts).

These tests boot settings.ts under jsdom with a stubbed application, choose a profile, type, step
or reset a band, switch the resonance unit, and read the profile, the band editors, each save
status and what the stub stores received. The band math is node-tested via settings-logic.ts;
layout and pointer dragging are in tests/e2e/settings-band-editor.spec.mjs.
"""

from __future__ import annotations

import pytest

from tests.test_web.settings_harness import (
    LAST_HEADLINES,
    SAVED_STATUS,
    TRANSCRIPTION_MLX_MISSING,
    failed_status,
    render_settings,
)

pytestmark = pytest.mark.xdist_group(name="settings_dom")

_MLX = TRANSCRIPTION_MLX_MISSING
_CUSTOM_PITCH = {"pitch": {"low": 150, "high": 255}}

_DOM_SCENARIOS = {
    "loaded": {"capabilities": _MLX, "last": LAST_HEADLINES},
    # Saved overrides written by another client: one sets a single bound, one is inverted.
    "partial_band_overrides": {
        "capabilities": _MLX,
        "target_overrides": {"pitch": {"low": 170}, "resonance": {"low": 1400, "high": 1200}},
    },
    "custom_band": {"capabilities": _MLX, "target_overrides": _CUSTOM_PITCH},
    "narrow_band": {"capabilities": _MLX, "target_overrides": {"pitch": {"low": 200, "high": 210}}},
    "tracking_only": {
        "capabilities": _MLX,
        "goal_profile": "custom_tracking_only",
        "last": LAST_HEADLINES,
    },
    "reopen_during_refresh": {
        "capabilities": _MLX,
        "last": LAST_HEADLINES,
        "steps": [
            {"route": "#progress"},
            {"faults": {"hold_sessions": True}},
            {"route": "#settings", "snap": "loading"},
            {"route": "#progress"},
            {"faults": {"hold_sessions": False}},
            {"route": "#settings", "snap": "ready"},
            {"field": "Pitch band, high edge", "value": "200", "typing": True},
            {"release": True, "snap": "typed"},
            {"field": "Pitch band, high edge"},
            {"route": "#progress"},
            {"route": "#settings"},
        ],
    },
    "band_typed": {
        "capabilities": _MLX,
        "steps": [{"field": "Pitch band, low edge", "value": "150"}],
    },
    "band_typed_fails": {
        "capabilities": _MLX,
        "faults": {"prefs": True},
        "steps": [{"field": "Pitch band, low edge", "value": "150"}],
    },
    "band_typed_invalid": {
        "capabilities": _MLX,
        "steps": [{"field": "Pitch band, low edge", "value": "300"}],
    },
    "band_keyboard": {
        "capabilities": _MLX,
        "steps": [
            {"key": "ArrowRight", "on": "Pitch band, low edge", "snap": "one"},
            {"key": "ArrowRight", "shift": True, "on": "Pitch band, low edge", "snap": "ten"},
            {"waitMs": 500, "untilSaved": True},
        ],
    },
    "band_reset_undo_then_commit": {
        "capabilities": _MLX,
        "target_overrides": _CUSTOM_PITCH,
        "steps": [
            {"press": "Reset to profile", "snap": "pending"},
            {"press": "Undo", "snap": "undone"},
            {"press": "Reset to profile"},
            {"route": "#progress"},
        ],
    },
    "band_edit_during_reset_bar": {
        "capabilities": _MLX,
        "target_overrides": _CUSTOM_PITCH,
        "faults": {"slow_first_prefs_patch_ms": 100},
        "steps": [
            {"press": "Reset to profile"},
            {"key": "ArrowRight", "on": "Pitch band, low edge"},
            {"waitMs": 700, "untilSaved": True},
        ],
    },
    "profile_switch_keeps_edits": {
        "capabilities": _MLX,
        "target_overrides": _CUSTOM_PITCH,
        "steps": [{"radio": "Masculine reference"}],
    },
    "profile_switch_fails": {
        "capabilities": _MLX,
        "faults": {"config": True},
        "steps": [{"radio": "Masculine reference"}],
    },
    "unchosen_profile_picked": {
        "capabilities": _MLX,
        "goal_profile": "custom_tracking_only",
        "goal_profile_chosen": False,
        "steps": [{"snap": "unchosen"}, {"radio": "Feminine reference"}],
    },
    # Each value is within a rounding step or the band-edge tolerance of an edge: 1172 Hz is 3 Hz
    # under 1175 Hz, and both read 14.9 cm.
    "last_beside_an_edge": {
        "capabilities": _MLX,
        "last": {"f0": 166.0, "formant_dispersion": 1172.0, "pitch_expressiveness": 3.1},
        "steps": [{"snap": "hz"}, {"segment": "cm", "of": "Resonance unit"}],
    },
    "unit_cm": {"capabilities": _MLX, "steps": [{"segment": "cm", "of": "Resonance unit"}]},
    "unit_fails": {
        "capabilities": _MLX,
        "faults": {"prefs": True},
        "steps": [{"segment": "cm", "of": "Resonance unit"}],
    },
    # Another tab saved a VTL unit and an expressiveness band after this page read the preferences.
    "preferences_conflict": {
        "capabilities": _MLX,
        "newer_preferences": {
            "display": {"resonance_unit": "vtl_cm"},
            "target_overrides": {"expressiveness": {"low": 2, "high": 7}},
        },
        "steps": [{"segment": "Full recording", "of": "Timeline opens at"}],
    },
}


@pytest.fixture(scope="module")
def settings_page() -> dict[str, dict]:
    """Render every scenario in one node process, keyed by name."""
    return render_settings(_DOM_SCENARIOS)


def _target_patches(rendered: dict) -> list[dict]:
    return [
        patch["target_overrides"]
        for patch in rendered["deviceLog"]["preferencePatches"]
        if "target_overrides" in patch
    ]


# ── profile ─────────────────────────────────────────────────────────────────


def test_settings_ignores_a_late_recording_refresh(settings_page: dict[str, dict]) -> None:
    rendered = settings_page["reopen_during_refresh"]
    snaps = rendered["snaps"]
    assert snaps["loading"]["mainHidden"] is True
    assert snaps["ready"]["mainHidden"] is False
    assert snaps["typed"]["editors"]["pitch"]["fields"] == ["165", "200"]
    assert _target_patches(rendered) == [{"pitch": {"low": 165, "high": 200}}]
    assert rendered["editors"]["pitch"]["fields"] == ["165", "200"]


def test_the_profile_is_a_radio_group_of_the_saved_profiles(settings_page: dict[str, dict]) -> None:
    profile = settings_page["loaded"]["profile"]
    assert profile == {
        "options": ["Feminine reference", "Masculine reference", "Tracking only"],
        "checked": ["Feminine reference"],
    }


def test_a_profile_switch_saves_at_once_and_keeps_custom_bands(
    settings_page: dict[str, dict],
) -> None:
    rendered = settings_page["profile_switch_keeps_edits"]
    assert rendered["configUpdates"] == [{"goal_profile": "masculine_reference"}]
    assert rendered["saves"]["profile"] == SAVED_STATUS
    assert rendered["profile"]["checked"] == ["Masculine reference"]
    assert rendered["editors"]["pitch"]["fields"] == ["150", "255"]
    assert rendered["editors"]["pitch"]["caption"] == "Custom, from your reference profile."
    assert rendered["editors"]["resonance"]["fields"] == ["990", "1100"]
    assert rendered["storedPreferences"]["target_overrides"] == {"pitch": {"low": 150, "high": 255}}


def test_a_failed_profile_switch_goes_back_and_names_the_profile_in_effect(
    settings_page: dict[str, dict],
) -> None:
    rendered = settings_page["profile_switch_fails"]
    assert rendered["profile"]["checked"] == ["Feminine reference"]
    assert rendered["saves"]["profile"] == failed_status(
        "Your profile is still Feminine reference."
    )
    assert rendered["editors"]["pitch"]["fields"] == ["165", "255"]


def test_an_unchosen_profile_shows_no_choice_until_one_is_picked(
    settings_page: dict[str, dict],
) -> None:
    rendered = settings_page["unchosen_profile_picked"]
    before = rendered["snaps"]["unchosen"]
    assert before["profile"]["checked"] == []
    assert before["trackingOnly"]["body"] == "Pick a profile above to set your bands."
    assert rendered["configUpdates"] == [{"goal_profile": "feminine_reference"}]
    assert rendered["goalProfileChosen"] is True
    assert rendered["profile"]["checked"] == ["Feminine reference"]
    assert rendered["editors"]["pitch"]["fields"] == ["165", "255"]


# ── band editors ────────────────────────────────────────────────────────────


def test_each_band_editor_shows_its_band_caption_and_the_last_recording(
    settings_page: dict[str, dict],
) -> None:
    editors = settings_page["loaded"]["editors"]
    assert list(editors) == ["pitch", "resonance", "expressiveness"]
    assert editors["pitch"] == {
        "name": "Pitchmedian pitch",
        "handles": ["165 Hz", "255 Hz"],
        "fields": ["165", "255"],
        "fieldError": None,
        "caption": "From your reference profile.",
        "last": "Your last recording, 150 Hz, sits 15 Hz under your band.",
        "fills": False,
        "note": None,
        "profileOutline": False,
        "reset": None,
    }
    assert editors["resonance"]["handles"] == ["1175 Hz", "1300 Hz"]
    assert editors["resonance"]["last"] == "Your last recording, 1250 Hz, sits inside your band."
    assert editors["resonance"]["fills"] is True
    assert editors["expressiveness"]["handles"] == ["3.0 ST", "6.0 ST"]
    assert (
        editors["expressiveness"]["last"] == "Your last recording, 4.2 ST, sits inside your band."
    )


def test_the_last_recording_is_read_against_the_unrounded_band_in_either_unit(
    settings_page: dict[str, dict],
) -> None:
    rendered = settings_page["last_beside_an_edge"]
    in_hz = rendered["snaps"]["hz"]["editors"]["resonance"]["last"]
    assert in_hz == "Your last recording, 1172 Hz, sits near your band, 3 Hz under."
    in_cm = rendered["editors"]["resonance"]["last"]
    assert in_cm == "Your last recording, 14.9 cm, sits near your band, just over."
    assert rendered["editors"]["resonance"]["fills"] is False


def test_the_last_recording_within_the_tolerance_sits_at_the_edge(
    settings_page: dict[str, dict],
) -> None:
    editors = settings_page["last_beside_an_edge"]["editors"]
    assert editors["pitch"]["last"] == "Your last recording, 166 Hz, sits at the edge of your band."
    assert (
        editors["expressiveness"]["last"]
        == "Your last recording, 3.1 ST, sits at the edge of your band."
    )


def test_a_custom_band_shows_its_provenance_the_profile_outline_and_reset(
    settings_page: dict[str, dict],
) -> None:
    pitch = settings_page["custom_band"]["editors"]["pitch"]
    assert pitch["caption"] == "Custom, from your reference profile."
    assert pitch["profileOutline"] is True
    assert pitch["reset"] == "Reset to profile"
    resonance = settings_page["custom_band"]["editors"]["resonance"]
    assert resonance["caption"] == "From your reference profile."


def test_a_saved_bound_replaces_the_profiles_and_an_inverted_override_is_ignored(
    settings_page: dict[str, dict],
) -> None:
    editors = settings_page["partial_band_overrides"]["editors"]
    assert editors["pitch"]["fields"] == ["170", "255"]
    assert editors["resonance"]["fields"] == ["1175", "1300"]


def test_a_band_typed_into_a_field_saves_to_target_overrides(
    settings_page: dict[str, dict],
) -> None:
    rendered = settings_page["band_typed"]
    assert _target_patches(rendered) == [{"pitch": {"low": 150, "high": 255}}]
    assert rendered["storedPreferences"]["target_overrides"] == {"pitch": {"low": 150, "high": 255}}
    assert rendered["saves"]["pitch"] == SAVED_STATUS
    assert rendered["editors"]["pitch"]["caption"] == "Custom, from your reference profile."


def test_a_band_that_fails_to_save_goes_back_and_says_what_is_in_effect(
    settings_page: dict[str, dict],
) -> None:
    rendered = settings_page["band_typed_fails"]
    assert rendered["editors"]["pitch"]["fields"] == ["165", "255"]
    assert rendered["editors"]["pitch"]["handles"] == ["165 Hz", "255 Hz"]
    assert rendered["saves"]["pitch"] == failed_status("Your band is still 165\u2013255 Hz.")
    assert rendered["storedPreferences"]["target_overrides"] == {}


def test_an_invalid_band_says_it_was_not_saved_under_the_field(
    settings_page: dict[str, dict],
) -> None:
    rendered = settings_page["band_typed_invalid"]
    assert (
        rendered["editors"]["pitch"]["fieldError"]
        == "Not saved: your band is still 165\u2013255 Hz"
    )
    assert _target_patches(rendered) == []


def test_arrow_keys_step_a_handle_by_one_and_shift_by_ten_then_save(
    settings_page: dict[str, dict],
) -> None:
    rendered = settings_page["band_keyboard"]
    assert rendered["snaps"]["one"]["editors"]["pitch"]["handles"] == ["166 Hz", "255 Hz"]
    assert rendered["snaps"]["ten"]["editors"]["pitch"]["handles"] == ["176 Hz", "255 Hz"]
    assert rendered["snaps"]["ten"]["editors"]["pitch"]["fields"] == ["176", "255"]
    assert _target_patches(rendered) == [{"pitch": {"low": 176, "high": 255}}]
    assert rendered["saves"]["pitch"] == SAVED_STATUS


def test_a_band_narrower_than_a_semitone_says_most_takes_will_read_near_or_outside(
    settings_page: dict[str, dict],
) -> None:
    assert settings_page["narrow_band"]["editors"]["pitch"]["note"] == (
        "This band is narrower than one semitone, so most takes will read near or outside it."
    )


def test_reset_to_profile_acts_at_once_offers_undo_and_saves_when_the_bar_ends(
    settings_page: dict[str, dict],
) -> None:
    rendered = settings_page["band_reset_undo_then_commit"]
    pending = rendered["snaps"]["pending"]
    assert pending["undoBar"] == "Reset your pitch band; it was 150\u2013255 Hz"
    assert pending["editors"]["pitch"]["fields"] == ["165", "255"]
    assert pending["editors"]["pitch"]["reset"] == "Undo reset"
    undone = rendered["snaps"]["undone"]
    assert undone["undoBar"] is None
    assert undone["editors"]["pitch"]["fields"] == ["150", "255"]
    assert undone["editors"]["pitch"]["reset"] == "Reset to profile"
    assert _target_patches(rendered) == [{"pitch": None}]
    assert rendered["storedPreferences"]["target_overrides"] == {}
    assert rendered["saves"]["pitch"] == SAVED_STATUS


def test_an_edit_during_the_reset_bar_is_sent_after_the_reset_and_is_what_stays(
    settings_page: dict[str, dict],
) -> None:
    rendered = settings_page["band_edit_during_reset_bar"]
    assert _target_patches(rendered) == [{"pitch": None}, {"pitch": {"low": 166, "high": 255}}]
    assert rendered["storedPreferences"]["target_overrides"] == {"pitch": {"low": 166, "high": 255}}
    assert rendered["editors"]["pitch"]["fields"] == ["166", "255"]
    assert rendered["saves"]["pitch"] == SAVED_STATUS
    assert rendered["undoBar"] is None


def test_tracking_only_shows_the_three_measurements_without_a_band(
    settings_page: dict[str, dict],
) -> None:
    rendered = settings_page["tracking_only"]
    assert rendered["editors"] == {}
    assert len(rendered["trackingOnly"]["rails"]) == 3
    assert all("No band" in rail for rail in rendered["trackingOnly"]["rails"])


def test_the_resonance_band_reads_in_centimetres_once_that_unit_is_saved(
    settings_page: dict[str, dict],
) -> None:
    rendered = settings_page["unit_cm"]
    assert rendered["deviceLog"]["preferencePatches"] == [{"display": {"resonance_unit": "vtl_cm"}}]
    assert rendered["saves"]["Resonance unit"] == SAVED_STATUS
    assert rendered["editors"]["resonance"]["handles"] == ["13.5 cm", "14.9 cm"]


def test_a_unit_that_fails_to_save_goes_back(settings_page: dict[str, dict]) -> None:
    rendered = settings_page["unit_fails"]
    assert rendered["display"]["resonance_unit"] == "Hz"
    assert rendered["saves"]["Resonance unit"] == failed_status("Resonance still shows in Hz.")
    assert rendered["editors"]["resonance"]["handles"] == ["1175 Hz", "1300 Hz"]


def test_a_change_refused_after_another_tab_saved_is_sent_again_on_the_newer_preferences(
    settings_page: dict[str, dict],
) -> None:
    rendered = settings_page["preferences_conflict"]
    patches = rendered["deviceLog"]["preferencePatches"]
    assert patches == [
        {"display": {"default_timeline_zoom": "full"}},
        {"display": {"default_timeline_zoom": "full"}},
    ]
    stored = rendered["storedPreferences"]
    assert stored["display"] == {"resonance_unit": "vtl_cm", "default_timeline_zoom": "full"}
    assert stored["target_overrides"] == {"expressiveness": {"low": 2, "high": 7}}
    assert rendered["saves"]["Timeline opens at"] == SAVED_STATUS
