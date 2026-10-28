"""Behaviour coverage for the Settings surface (web/app/settings.ts and settings-profile.ts).

The band math is node-tested via settings-logic.ts. These tests boot settings.ts under jsdom with
a stubbed application, run each scenario's steps (choose a profile, edit or step a band, flip
gender coding, change a select or a field, reset a band) and read what the page shows: the head,
each control's save status, the profile, the band editors, and what the stub stores received.
Layout and pointer dragging are in tests/e2e/settings-band-editor.spec.mjs.
"""

from __future__ import annotations

import pytest

from tests.test_web.settings_harness import render_settings

pytestmark = pytest.mark.xdist_group(name="settings_dom")

_TRANSCRIPTION_MLX_MISSING = {"transcription": {"faster_whisper": True, "mlx": False}}
_TRANSCRIPTION_NONE = {"transcription": {"faster_whisper": False, "mlx": False}}
_MLX = _TRANSCRIPTION_MLX_MISSING

_SAVED_ANALYSIS = {
    "pitch_floor": 90.0,
    "pitch_ceiling": 450.0,
    "formant_mode": "whole",
    "sibilant_method": "off",
}
_CUSTOM_PITCH = {"pitch": {"low": 150, "high": 255}}
_LAST = {"f0": 150.0, "formant_dispersion": 1250.0, "pitch_expressiveness": 4.2}

_DOM_SCENARIOS = {
    "loaded": {"capabilities": _MLX, "last": _LAST},
    "browser": {"environment": "browser", "capabilities": _TRANSCRIPTION_NONE},
    # Saved overrides written by another client: one sets a single bound, one is inverted.
    "partial_band_overrides": {
        "capabilities": _MLX,
        "target_overrides": {"pitch": {"low": 170}, "resonance": {"low": 1400, "high": 1200}},
    },
    "custom_band": {"capabilities": _MLX, "target_overrides": _CUSTOM_PITCH},
    "coding_off_custom": {
        "capabilities": _MLX,
        "show_classification": False,
        "target_overrides": _CUSTOM_PITCH,
    },
    "narrow_band": {"capabilities": _MLX, "target_overrides": {"pitch": {"low": 200, "high": 210}}},
    "tracking_only": {"capabilities": _MLX, "goal_profile": "custom_tracking_only", "last": _LAST},
    "gender_off": {"capabilities": _MLX, "steps": [{"gender": True}]},
    "gender_fails_then_retry": {
        "capabilities": _MLX,
        "faults": {"gender": True},
        "steps": [
            {"gender": True, "snap": "failed"},
            {"faults": {"gender": False}},
            {"press": "Retry"},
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
            {"waitMs": 500},
        ],
    },
    "band_reset_undo_then_commit": {
        "capabilities": _MLX,
        "target_overrides": _CUSTOM_PITCH,
        "steps": [
            {"press": "Reset to profile", "snap": "pending"},
            {"press": "Undo", "snap": "undone"},
            {"press": "Reset to profile"},
            {"route": "#home"},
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
    "unit_cm": {"capabilities": _MLX, "steps": [{"segment": "vtl_cm"}]},
    "unit_fails": {
        "capabilities": _MLX,
        "faults": {"prefs": True},
        "steps": [{"segment": "vtl_cm"}],
    },
    # Another tab saved a VTL unit and an expressiveness band after this page read the preferences.
    "preferences_conflict": {
        "capabilities": _MLX,
        "newer_preferences": {
            "display": {"resonance_unit": "vtl_cm"},
            "target_overrides": {"expressiveness": {"low": 2, "high": 7}},
        },
        "steps": [{"segment": "full"}],
    },
    "analysis_saved": {"capabilities": _MLX, "analysis_settings": _SAVED_ANALYSIS},
    "analysis_edited": {
        "capabilities": _MLX,
        "steps": [
            {"change": "Pitch floor", "value": "60"},
            {"change": "Formant mode", "value": "whole"},
            {"change": "Sibilant analysis", "value": "word_gated"},
        ],
    },
    "analysis_pitch_inverted": {
        "capabilities": _MLX,
        "steps": [
            {"change": "Pitch ceiling", "value": "150"},
            {"change": "Pitch floor", "value": "200"},
        ],
    },
    "analysis_fails": {
        "capabilities": _MLX,
        "faults": {"config": True},
        "steps": [{"change": "Formant mode", "value": "whole"}],
    },
    "unchosen_analysis_edited": {
        "capabilities": _MLX,
        "goal_profile_chosen": False,
        "steps": [{"change": "Pitch floor", "value": "65"}],
    },
    "browser_analysis_edited": {
        "environment": "browser",
        "capabilities": _TRANSCRIPTION_NONE,
        "steps": [{"change": "Pitch floor", "value": "90"}],
    },
    "layouts_reset": {"capabilities": _MLX, "steps": [{"press": "Reset all layouts"}]},
    "load_fails_then_retry": {
        "capabilities": _MLX,
        "fail_first_capabilities": True,
        "steps": [{"snap": "failed"}, {"press": "Try again"}],
    },
    # The installed app lists one enrolled reference; the user enrolls another
    # and deletes the first.
    "references": {"capabilities": _MLX, "references": ["voice"], "drive_references": True},
    # mlx not installed, but the saved backend (auto) still resolves.
    "mlx_missing_saved_auto": {"capabilities": _MLX},
    # the saved backend itself is the unavailable one.
    "saved_mlx_unavailable": {"capabilities": _MLX, "whisper_backend": "mlx"},
    # neither transcription backend installed: even "auto" is unavailable.
    "no_backends_saved_auto": {"capabilities": _TRANSCRIPTION_NONE},
    "no_backends_saved_mlx": {"capabilities": _TRANSCRIPTION_NONE, "whisper_backend": "mlx"},
    # an old server that omits the capabilities field entirely.
    "old_server_no_capabilities": {"capabilities": None, "whisper_backend": "mlx"},
    # the saved backend is unavailable, then the user picks an available one.
    "remediate_pick_available": {
        "capabilities": _MLX,
        "whisper_backend": "mlx",
        "steps": [{"change": "Whisper backend", "value": "auto"}],
    },
}


@pytest.fixture(scope="module")
def settings_page() -> dict[str, dict]:
    """Render every scenario in one node process, keyed by name."""
    return render_settings(_DOM_SCENARIOS)


def _option(rendered: dict, value: str) -> dict:
    for opt in rendered["options"]:
        if opt["value"] == value:
            return opt
    raise AssertionError(f"no backend option with value {value!r} in {rendered['options']}")


def _target_patches(rendered: dict) -> list[dict]:
    return [
        patch["target_overrides"]
        for patch in rendered["deviceLog"]["preferencePatches"]
        if "target_overrides" in patch
    ]


_SAVED = {"state": "saved", "text": "Saved", "inEffect": None}


def _failed(in_effect: str) -> dict:
    return {"state": "failed", "text": "Didn't save · Retry", "inEffect": in_effect}


# ── head and save model ─────────────────────────────────────────────────────


def test_the_head_names_the_page_the_save_model_and_the_build(
    settings_page: dict[str, dict],
) -> None:
    loaded = settings_page["loaded"]
    assert loaded["head"] == {
        "title": "Settings",
        "sentence": "Changes save as you make them, and confirm beside what you changed.",
        "build": "Local server",
    }
    assert settings_page["browser"]["head"]["build"] == "Browser version"
    assert loaded["saveButtons"] == 0


def test_a_failed_load_says_so_hides_the_controls_and_loads_again_on_request(
    settings_page: dict[str, dict],
) -> None:
    rendered = settings_page["load_fails_then_retry"]
    failed = rendered["snaps"]["failed"]
    assert failed["loadNotice"] is not None and failed["loadNotice"].startswith(
        "Settings load failed"
    )
    assert failed["bodyHidden"] is True
    assert rendered["loadNotice"] is None
    assert rendered["bodyHidden"] is False
    assert rendered["configUpdates"] == []


# ── profile ─────────────────────────────────────────────────────────────────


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
    assert rendered["saves"]["profile"] == _SAVED
    assert rendered["profile"]["checked"] == ["Masculine reference"]
    assert rendered["editors"]["pitch"]["fields"] == ["150", "255"]
    assert (
        rendered["editors"]["pitch"]["caption"] == "Custom, from your masculine reference profile."
    )
    assert rendered["editors"]["resonance"]["fields"] == ["990", "1100"]
    assert rendered["storedPreferences"]["target_overrides"] == {"pitch": {"low": 150, "high": 255}}


def test_a_failed_profile_switch_goes_back_and_names_the_profile_in_effect(
    settings_page: dict[str, dict],
) -> None:
    rendered = settings_page["profile_switch_fails"]
    assert rendered["profile"]["checked"] == ["Feminine reference"]
    assert rendered["saves"]["profile"] == _failed("Your profile is still Feminine reference.")
    assert rendered["editors"]["pitch"]["fields"] == ["165", "255"]


def test_an_unchosen_profile_shows_no_choice_until_one_is_picked(
    settings_page: dict[str, dict],
) -> None:
    rendered = settings_page["unchosen_profile_picked"]
    before = rendered["snaps"]["unchosen"]
    assert before["profile"]["checked"] == []
    assert before["trackingOnly"]["body"] == (
        "Pick a profile above to set your bands. "
        "Until then your three measurements show without one."
    )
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
        "caption": "From your feminine reference profile.",
        "last": "Your last recording, 150 Hz, sits 15 Hz under your band.",
        "note": None,
        "profileOutline": False,
        "reset": None,
    }
    assert editors["resonance"]["handles"] == ["1175 Hz", "1300 Hz"]
    assert editors["resonance"]["last"] == "Your last recording, 1250 Hz, sits inside your band."
    assert editors["expressiveness"]["handles"] == ["3.0 ST", "6.0 ST"]
    assert (
        editors["expressiveness"]["last"] == "Your last recording, 4.2 ST, sits inside your band."
    )


def test_a_custom_band_shows_its_provenance_the_profile_outline_and_reset(
    settings_page: dict[str, dict],
) -> None:
    pitch = settings_page["custom_band"]["editors"]["pitch"]
    assert pitch["caption"] == "Custom, from your feminine reference profile."
    assert pitch["profileOutline"] is True
    assert pitch["reset"] == "Reset to profile"


def test_with_gender_coding_off_the_caption_names_no_gender(
    settings_page: dict[str, dict],
) -> None:
    assert (
        settings_page["coding_off_custom"]["editors"]["pitch"]["caption"]
        == "Custom, from your reference profile."
    )
    assert (
        settings_page["coding_off_custom"]["editors"]["resonance"]["caption"]
        == "From your reference profile."
    )
    assert (
        settings_page["gender_off"]["editors"]["pitch"]["caption"] == "From your reference profile."
    )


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
    assert rendered["saves"]["pitch"] == _SAVED
    assert (
        rendered["editors"]["pitch"]["caption"] == "Custom, from your feminine reference profile."
    )


def test_a_band_that_fails_to_save_goes_back_and_says_what_is_in_effect(
    settings_page: dict[str, dict],
) -> None:
    rendered = settings_page["band_typed_fails"]
    assert rendered["editors"]["pitch"]["fields"] == ["165", "255"]
    assert rendered["editors"]["pitch"]["handles"] == ["165 Hz", "255 Hz"]
    assert rendered["saves"]["pitch"] == _failed("Your band is still 165\u2013255 Hz.")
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
    assert rendered["saves"]["pitch"] == _SAVED


def test_a_band_narrower_than_a_semitone_says_most_takes_will_read_near_or_outside(
    settings_page: dict[str, dict],
) -> None:
    assert settings_page["narrow_band"]["editors"]["pitch"]["note"] == (
        "This band is narrower than one semitone, so most takes will read near or outside it. "
        "You can still save it."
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
    assert rendered["saves"]["pitch"] == _SAVED


def test_tracking_only_shows_the_three_measurements_without_a_band(
    settings_page: dict[str, dict],
) -> None:
    rendered = settings_page["tracking_only"]
    assert rendered["editors"] == {}
    assert rendered["trackingOnly"]["body"] == (
        "Tracking only has no bands, so there is nothing to edit. "
        "Your three measurements show without one."
    )
    assert len(rendered["trackingOnly"]["rails"]) == 3
    assert all("No band" in rail for rail in rendered["trackingOnly"]["rails"])


def test_the_resonance_band_reads_in_centimetres_once_that_unit_is_saved(
    settings_page: dict[str, dict],
) -> None:
    rendered = settings_page["unit_cm"]
    assert rendered["deviceLog"]["preferencePatches"] == [{"display": {"resonance_unit": "vtl_cm"}}]
    assert rendered["saves"]["Resonance unit"] == _SAVED
    assert rendered["editors"]["resonance"]["handles"] == ["13.5 cm", "14.9 cm"]


def test_a_unit_that_fails_to_save_goes_back(settings_page: dict[str, dict]) -> None:
    rendered = settings_page["unit_fails"]
    assert rendered["display"]["resonance_unit"] == "dispersion_hz"
    assert rendered["saves"]["Resonance unit"] == _failed("Resonance still shows in Hz.")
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
    assert rendered["saves"]["Default timeline zoom"] == _SAVED


# ── display, analysis defaults, layouts ─────────────────────────────────────


def test_gender_coding_saves_on_click_and_clears_page_exceptions(
    settings_page: dict[str, dict],
) -> None:
    rendered = settings_page["gender_off"]
    assert rendered["globalCalls"] == [False]
    assert rendered["configUpdates"] == [{"show_classification": False}]
    assert rendered["genderChecked"] == "false"
    assert rendered["saves"]["Gender coding"] == _SAVED
    assert all(prefs["gender_coding"] == "inherit" for prefs in rendered["surfaceDisplay"].values())


def test_a_failed_gender_write_turns_the_switch_back_and_retry_saves_it(
    settings_page: dict[str, dict],
) -> None:
    rendered = settings_page["gender_fails_then_retry"]
    failed = rendered["snaps"]["failed"]
    assert failed["genderChecked"] == "true"
    assert failed["saves"]["Gender coding"] == _failed("Gender coding is still on.")
    assert rendered["genderChecked"] == "false"
    assert rendered["saves"]["Gender coding"] == _SAVED
    assert rendered["configUpdates"] == [{"show_classification": False}] * 2


def test_settings_shows_the_saved_analysis_defaults(settings_page: dict[str, dict]) -> None:
    assert settings_page["analysis_saved"]["analysis"] == {
        "Pitch floor": "90",
        "Pitch ceiling": "450",
        "Formant mode": "whole",
        "Sibilant analysis": "off",
    }


def test_each_analysis_default_saves_on_its_own(settings_page: dict[str, dict]) -> None:
    rendered = settings_page["analysis_edited"]
    assert rendered["configUpdates"] == [
        {"pitch_floor": 60, "pitch_ceiling": 600},
        {"formant_mode": "whole"},
        {"sibilant_method": "word_gated"},
    ]
    assert rendered["saves"]["Pitch range"] == _SAVED
    assert rendered["saves"]["Formant mode"] == _SAVED
    assert rendered["saves"]["Sibilant analysis"] == _SAVED


def test_an_inverted_pitch_range_is_not_saved_and_says_what_is_in_effect(
    settings_page: dict[str, dict],
) -> None:
    rendered = settings_page["analysis_pitch_inverted"]
    assert rendered["pitchError"] == (
        "The pitch ceiling must be above the floor. Not saved: still 75\u2013150 Hz."
    )
    assert rendered["configUpdates"] == [{"pitch_floor": 75, "pitch_ceiling": 150}]
    assert rendered["analysis"]["Pitch floor"] == "200"


def test_a_failed_analysis_default_goes_back_and_names_the_value_in_effect(
    settings_page: dict[str, dict],
) -> None:
    rendered = settings_page["analysis_fails"]
    assert rendered["analysis"]["Formant mode"] == "both"
    assert rendered["saves"]["Formant mode"] == _failed("Still Both.")


def test_saving_an_analysis_default_does_not_name_the_goal_profile(
    settings_page: dict[str, dict],
) -> None:
    """Naming goal_profile marks the goal as chosen, so an analysis-only save omits it."""
    rendered = settings_page["unchosen_analysis_edited"]
    assert rendered["configUpdates"] == [{"pitch_floor": 65, "pitch_ceiling": 600}]
    assert rendered["goalProfileChosen"] is False


def test_browser_saves_analysis_defaults_and_offers_no_word_gating(
    settings_page: dict[str, dict],
) -> None:
    rendered = settings_page["browser_analysis_edited"]
    assert rendered["configUpdates"] == [{"pitch_floor": 90, "pitch_ceiling": 600}]
    assert "word_gated" not in rendered["sibilantOptions"]
    assert "word_gated" in settings_page["analysis_saved"]["sibilantOptions"]


def test_reset_all_layouts_says_saved_beside_it(settings_page: dict[str, dict]) -> None:
    rendered = settings_page["layouts_reset"]
    assert rendered["saves"]["Per-surface panel layout"] == _SAVED
    assert {"layout": {"home": [], "studio": [], "practice": []}} in rendered["deviceLog"][
        "preferencePatches"
    ]


# ── whisper backend and the environment's sections ─────────────────────────


def test_unavailable_backend_option_is_disabled_and_annotated(
    settings_page: dict[str, dict],
) -> None:
    """A false transcription capability disables its <option> and appends the
    'not installed' annotation to the option label (via textContent — options
    hold only text). The installed backends stay enabled and un-annotated."""
    rendered = settings_page["mlx_missing_saved_auto"]
    mlx = _option(rendered, "mlx")
    assert mlx["disabled"] is True, "mlx option should be disabled when not installed"
    assert "not installed" in mlx["text"], "the missing annotation should be appended"
    assert "MLX (Apple Silicon)" in mlx["text"], "the human label is kept alongside the annotation"

    for value in ("auto", "faster-whisper"):
        opt = _option(rendered, value)
        assert opt["disabled"] is False, f"{value} is installed and must stay enabled"
        assert "not installed" not in opt["text"], f"{value} must not be annotated"
    # The saved backend (auto) is available here, so no warning is surfaced.
    assert rendered["backendWarning"] is None


def test_auto_disabled_only_when_no_backend_installed(
    settings_page: dict[str, dict],
) -> None:
    """'auto' resolves to whichever transcription backend is present, so it is
    disabled only when every backend is explicitly reported missing. With
    everything disabled, the warning must not say "pick another" — there is
    nothing to pick — regardless of whether the saved backend is auto or a
    concrete one."""
    nothing_installed = (
        "No Whisper backend is installed on this machine — transcription is unavailable."
    )
    rendered = settings_page["no_backends_saved_auto"]
    for value in ("auto", "faster-whisper", "mlx"):
        assert _option(rendered, value)["disabled"] is True, f"{value} should be disabled"
    assert rendered["backendWarning"] == nothing_installed, (
        "the nothing-installed case gets its own copy (auto is a resolver, not a package)"
    )
    # Same copy when the saved backend is concrete: "install it or pick
    # another" would point at an all-disabled list.
    concrete = settings_page["no_backends_saved_mlx"]
    assert concrete["value"] == "mlx", "the concrete saved backend is still not rewritten"
    assert concrete["backendWarning"] == nothing_installed, (
        "a concrete saved backend with nothing installed gets the nothing-installed copy too"
    )


def test_persisted_unavailable_backend_warns_without_rewriting(
    settings_page: dict[str, dict],
) -> None:
    """A saved backend that is no longer installed must be surfaced (disabled
    option + a warning) but NEVER silently rewritten: the select keeps the saved
    value selected and nothing is written."""
    rendered = settings_page["saved_mlx_unavailable"]
    assert rendered["value"] == "mlx", "the saved backend must not be rewritten"
    mlx = _option(rendered, "mlx")
    assert mlx["disabled"] is True and mlx["selected"] is True, (
        "the unavailable saved backend stays selected even while disabled"
    )
    assert rendered["backendWarning"] == (
        "Your saved Whisper backend (MLX (Apple Silicon)) isn't installed on this machine "
        "— install it or pick another."
    )
    assert rendered["configUpdates"] == []


def test_absent_capabilities_leaves_every_backend_enabled(
    settings_page: dict[str, dict],
) -> None:
    """An old server that omits the capabilities field must not brick the
    selector: every backend stays enabled and no warning is raised, even for a
    saved backend that a newer server might have flagged."""
    rendered = settings_page["old_server_no_capabilities"]
    for value in ("auto", "faster-whisper", "mlx"):
        opt = _option(rendered, value)
        assert opt["disabled"] is False, f"{value} must stay enabled without a capabilities report"
        assert "not installed" not in opt["text"]
    assert rendered["value"] == "mlx"
    assert rendered["backendWarning"] is None


def test_picking_an_available_backend_saves_it_and_clears_the_warning(
    settings_page: dict[str, dict],
) -> None:
    """The recovery the warning points at ("pick another"): picking an available backend saves
    it and the warning goes, while the unavailable option stays disabled and annotated."""
    rendered = settings_page["remediate_pick_available"]
    assert rendered["value"] == "auto"
    assert rendered["configUpdates"] == [{"whisper_backend": "auto"}]
    assert rendered["saves"]["Whisper backend"] == _SAVED
    assert rendered["backendWarning"] is None
    mlx = _option(rendered, "mlx")
    assert mlx["disabled"] is True and "not installed" in mlx["text"]


def test_browser_settings_hides_native_controls(settings_page: dict[str, dict]) -> None:
    assert settings_page["browser"]["nativeSectionsHidden"] is True
    assert settings_page["mlx_missing_saved_auto"]["nativeSectionsHidden"] is False


def test_settings_enrolls_and_deletes_speaker_references(
    settings_page: dict[str, dict],
) -> None:
    rendered = settings_page["references"]["references"]
    assert rendered["listed"] == ["voice"]
    assert rendered["enrolled"] == {"names": ["voice", "alto"], "status": "Reference enrolled."}
    assert rendered["deleted"] == {"names": ["alto"], "status": "Reference deleted."}
    assert rendered["calls"] == [
        ["list"],
        ["create", "alto", "alto.wav"],
        ["list"],
        ["delete", "voice"],
        ["list"],
    ]


def test_browser_settings_does_not_ask_for_speaker_references(
    settings_page: dict[str, dict],
) -> None:
    assert settings_page["browser"]["deviceLog"]["referenceCalls"] == []


def test_word_gated_is_offered_only_with_a_transcription_backend(
    settings_page: dict[str, dict],
) -> None:
    assert "word_gated" not in settings_page["no_backends_saved_auto"]["sibilantOptions"]
    assert "word_gated" in settings_page["mlx_missing_saved_auto"]["sibilantOptions"]
