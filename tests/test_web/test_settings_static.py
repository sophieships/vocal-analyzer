"""Behaviour coverage for the Settings surface (web/app/settings.ts) outside the profile and bands.

These tests boot settings.ts under jsdom with a stubbed application, run each scenario's steps
(change a select, a segment or a field, reset the layouts, load again after a
failure) and read what the page shows: the head, each control's save status, the analysis
defaults, the transcription and reference sections, and what the stub stores received. The
profile and band editors are in test_settings_profile_bands_dom.py.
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

_TRANSCRIPTION_NONE = {"transcription": {"faster_whisper": False, "mlx": False}}
_MLX = TRANSCRIPTION_MLX_MISSING

_SAVED_ANALYSIS = {
    "pitch_floor": 90.0,
    "pitch_ceiling": 450.0,
    "formant_mode": "whole",
    "sibilant_method": "off",
}

_DOM_SCENARIOS = {
    "loaded": {"capabilities": _MLX, "last": LAST_HEADLINES},
    "browser": {"environment": "browser", "capabilities": _TRANSCRIPTION_NONE},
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
    # Two saves on one control both fail; the first is slow, so the second fails before it.
    "formant_mode_two_failed_saves": {
        "capabilities": _MLX,
        "steps": [
            {"faults": {"config": True, "slow_config_ms": 300}},
            {"change": "Formant mode", "value": "whole"},
            {"faults": {"slow_config_ms": 0}},
            {"change": "Formant mode", "value": "both"},
            {"waitMs": 600},
        ],
    },
    "resonance_unit_two_failed_saves": {
        "capabilities": _MLX,
        "steps": [
            {"faults": {"prefs": True, "slow_first_prefs_patch_ms": 300}},
            {"segment": "cm", "of": "Resonance unit"},
            {"segment": "Hz", "of": "Resonance unit"},
            {"waitMs": 600},
        ],
    },
    "goal_profile_two_failed_saves": {
        "capabilities": _MLX,
        "steps": [
            {"faults": {"config": True, "slow_config_ms": 300}},
            {"radio": "Masculine reference"},
            {"faults": {"slow_config_ms": 0}},
            {"radio": "Feminine reference"},
            {"waitMs": 600},
        ],
    },
    # Settings loads again, by returning to #settings, while a save is in flight.
    "reload_during_save": {
        "capabilities": _MLX,
        "steps": [
            {"faults": {"slow_config_ms": 400}},
            {"change": "Formant mode", "value": "whole"},
            {"route": "practice"},
            {"route": "settings", "snap": "reloaded"},
            {"untilSaved": True},
        ],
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
    # The same in the browser version.
    "browser_references": {
        "environment": "browser",
        "capabilities": _TRANSCRIPTION_NONE,
        "references": ["voice"],
        "drive_references": True,
    },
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


# ── analysis defaults, layouts ─────────────────────────────────────────────────────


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
    assert rendered["saves"]["Pitch range"] == SAVED_STATUS
    assert rendered["saves"]["Formant mode"] == SAVED_STATUS
    assert rendered["saves"]["Sibilant analysis"] == SAVED_STATUS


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
    assert rendered["saves"]["Formant mode"] == failed_status("Still Both.")


def test_a_second_failed_save_goes_back_to_the_saved_value(
    settings_page: dict[str, dict],
) -> None:
    """Formant mode is saved as Both; Whole recording and then Both fail, so Both is in effect."""
    rendered = settings_page["formant_mode_two_failed_saves"]
    assert rendered["configUpdates"] == [{"formant_mode": "whole"}, {"formant_mode": "both"}]
    assert rendered["analysis"]["Formant mode"] == "both"
    assert rendered["saves"]["Formant mode"] == failed_status("Still Both.")


def test_a_second_failed_resonance_unit_save_goes_back_to_the_saved_unit(
    settings_page: dict[str, dict],
) -> None:
    rendered = settings_page["resonance_unit_two_failed_saves"]
    assert rendered["storedPreferences"]["display"]["resonance_unit"] == "dispersion_hz"
    assert rendered["display"]["resonance_unit"] == "Hz"
    assert rendered["saves"]["Resonance unit"] == failed_status("Resonance still shows in Hz.")


def test_a_second_failed_profile_save_goes_back_to_the_saved_profile(
    settings_page: dict[str, dict],
) -> None:
    rendered = settings_page["goal_profile_two_failed_saves"]
    assert rendered["goalProfile"] == "feminine_reference"
    assert rendered["profile"]["checked"] == ["Feminine reference"]
    assert rendered["saves"]["profile"] == failed_status(
        "Your profile is still Feminine reference."
    )


def test_a_reload_keeps_a_control_on_the_value_it_is_saving(
    settings_page: dict[str, dict],
) -> None:
    rendered = settings_page["reload_during_save"]
    reloaded = rendered["snaps"]["reloaded"]
    assert reloaded["analysis"]["Formant mode"] == "whole"
    assert reloaded["saves"]["Formant mode"]["state"] == "saving"
    assert rendered["analysis"]["Formant mode"] == "whole"
    assert rendered["saves"]["Formant mode"] == SAVED_STATUS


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
    assert rendered["saves"]["Per-surface panel layout"] == SAVED_STATUS
    assert {"layout": {"practice": []}} in rendered["deviceLog"][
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
    assert rendered["saves"]["Whisper backend"] == SAVED_STATUS
    assert rendered["backendWarning"] is None
    mlx = _option(rendered, "mlx")
    assert mlx["disabled"] is True and "not installed" in mlx["text"]


def test_browser_settings_hides_native_controls(settings_page: dict[str, dict]) -> None:
    assert settings_page["browser"]["nativeSectionsHidden"] is True
    assert settings_page["mlx_missing_saved_auto"]["nativeSectionsHidden"] is False


@pytest.mark.parametrize("scenario", ["references", "browser_references"])
def test_settings_enrolls_and_deletes_speaker_references(
    settings_page: dict[str, dict], scenario: str
) -> None:
    rendered = settings_page[scenario]["references"]
    assert rendered["listed"] == ["voice"]
    # "Choose audio file" opens the labelled input's picker; the file's name then sits beside it.
    assert rendered["beforeChoice"] == {"pickerOpened": 0, "chosenName": ""}
    assert rendered["afterChoice"] == {
        "pickerOpened": 1,
        "chosenName": "alto.wav",
        "nameBesideButton": "alto.wav",
    }
    assert rendered["enrolled"] == {"names": ["voice", "alto"], "status": "Reference enrolled."}
    assert rendered["deleted"] == {"names": ["alto"], "status": "Reference deleted."}
    assert rendered["calls"] == [
        ["list"],
        ["create", "alto", "alto.wav"],
        ["list"],
        ["delete", "voice"],
        ["list"],
    ]


def test_word_gated_is_offered_only_with_a_transcription_backend(
    settings_page: dict[str, dict],
) -> None:
    assert "word_gated" not in settings_page["no_backends_saved_auto"]["sibilantOptions"]
    assert "word_gated" in settings_page["mlx_missing_saved_auto"]["sibilantOptions"]
