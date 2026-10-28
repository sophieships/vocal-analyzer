"""Behaviour coverage for Settings' Display section (web/app/settings-display.ts) and its previews.

These tests boot settings.ts under jsdom with a stubbed application (settings_harness.py) and read
what Display shows: the gender-coding switch and its preview, the page switches and how each
resolves, the resonance unit, timeline and appearance, "How it reads on Home", and the loading
Skeleton. The stub stores each page's surface_display the way the server merges it.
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

_DOM_SCENARIOS = {
    "loaded": {"capabilities": _MLX, "last": LAST_HEADLINES},
    "gender_off": {"capabilities": _MLX, "last": LAST_HEADLINES, "steps": [{"gender": True}]},
    "loading": {
        "capabilities": _MLX,
        "slow_capabilities_ms": 300,
        "steps": [{"snap": "loading"}, {"waitMs": 400}],
    },
    "studio_follows": {"capabilities": _MLX, "steps": [{"press": "Follow the setting above"}]},
    "home_off": {"capabilities": _MLX, "last": LAST_HEADLINES, "steps": [{"page": "Home"}]},
    "studio_fails": {
        "capabilities": _MLX,
        "faults": {"surface": True},
        "steps": [{"page": "Studio"}],
    },
    "pitch_band_edited": {
        "capabilities": _MLX,
        "last": LAST_HEADLINES,
        "steps": [
            {"key": "ArrowRight", "shift": True, "on": "Pitch band, low edge", "waitMs": 500}
        ],
    },
    "appearance": {
        "capabilities": _MLX,
        "steps": [
            {"segment": "Light", "of": "Appearance", "snap": "light"},
            {"headerToggle": True, "snap": "toggled"},
            {"segment": "System", "of": "Appearance"},
        ],
    },
}


@pytest.fixture(scope="module")
def settings_page() -> dict[str, dict]:
    """Render every scenario in one node process, keyed by name."""
    return render_settings(_DOM_SCENARIOS)


def test_settings_shows_the_skeleton_until_the_first_load_finishes(
    settings_page: dict[str, dict],
) -> None:
    rendered = settings_page["loading"]
    assert rendered["snaps"]["loading"]["loadingShown"] is True
    assert rendered["snaps"]["loading"]["mainHidden"] is True
    assert rendered["loadingShown"] is False
    assert rendered["mainHidden"] is False


def test_display_shows_the_saved_choices_and_which_pages_follow_gender_coding(
    settings_page: dict[str, dict],
) -> None:
    loaded = settings_page["loaded"]
    assert loaded["display"] == {
        "resonance_unit": "Hz",
        "default_timeline_zoom": "Phrase",
        "appearance": "System",
    }
    assert loaded["genderChecked"] == "true"
    assert loaded["pages"] == {
        "Home": {"checked": "true", "caption": "Follows the setting above.", "follow": False},
        "Studio": {"checked": "false", "caption": "Off, set for this page.", "follow": True},
        "Practice": {"checked": "true", "caption": "Follows the setting above.", "follow": False},
    }


def test_the_gender_coding_preview_draws_the_reference_ranges_and_their_words_while_on(
    settings_page: dict[str, dict],
) -> None:
    assert settings_page["loaded"]["codingPreview"] == {
        "scales": ["pitch", "resonance"],
        "underlays": 2,
        "words": [["masculine", "feminine"], ["masculine", "feminine"]],
        "captions": [
            "Preview, with your last recording",
            "Reference ranges \u2014 an overlay you turned on, not a verdict.",
        ],
    }


def test_follow_the_setting_above_puts_a_page_back_on_the_default(
    settings_page: dict[str, dict],
) -> None:
    rendered = settings_page["studio_follows"]
    assert rendered["surfaceDisplay"] == {"studio": {"gender_coding": "inherit"}}
    assert rendered["pages"]["Studio"] == {
        "checked": "true",
        "caption": "Follows the setting above.",
        "follow": False,
    }
    assert rendered["saves"]["Studio"] == SAVED_STATUS


def test_a_page_switch_sets_that_page_and_how_it_reads_on_home_follows_it(
    settings_page: dict[str, dict],
) -> None:
    rendered = settings_page["home_off"]
    assert rendered["surfaceDisplay"] == {
        "studio": {"gender_coding": "off"},
        "home": {"gender_coding": "off"},
    }
    assert rendered["pages"]["Home"] == {
        "checked": "false",
        "caption": "Off, set for this page.",
        "follow": True,
    }
    assert rendered["saves"]["Home"] == SAVED_STATUS
    assert rendered["codingPreview"]["underlays"] == 2
    assert [s["underlay"] for s in rendered["homePreview"]["standings"]] == [False, False, False]


def test_a_page_switch_that_fails_to_save_goes_back_and_says_what_is_in_effect(
    settings_page: dict[str, dict],
) -> None:
    rendered = settings_page["studio_fails"]
    assert rendered["pages"]["Studio"]["checked"] == "false"
    assert rendered["saves"]["Studio"] == failed_status("Studio is still off for this page.")
    assert rendered["surfaceDisplay"] == {"studio": {"gender_coding": "off"}}


def test_how_it_reads_on_home_shows_three_standings_for_the_last_recording(
    settings_page: dict[str, dict],
) -> None:
    assert settings_page["gender_off"]["homePreview"]["caption"] == (
        "With your last recording, 15 Oct 2025."
    )
    standings = settings_page["home_off"]["homePreview"]["standings"]
    assert [(s["metric"], s["value"], s["edges"]) for s in standings] == [
        ("pitch", "150 Hz", ["165 Hz", "255 Hz"]),
        ("resonance", "1250 Hz", ["1175 Hz", "1300 Hz"]),
        ("expressiveness", "4.2 ST", ["3.0 ST", "6.0 ST"]),
    ]
    with_coding = settings_page["pitch_band_edited"]["homePreview"]["standings"]
    assert [s["underlay"] for s in with_coding] == [True, True, False]


def test_how_it_reads_on_home_follows_a_band_edit(settings_page: dict[str, dict]) -> None:
    standings = settings_page["pitch_band_edited"]["homePreview"]["standings"]
    assert standings[0]["edges"] == ["175 Hz", "255 Hz"]


def test_appearance_writes_the_header_toggles_store_and_follows_the_toggle(
    settings_page: dict[str, dict],
) -> None:
    rendered = settings_page["appearance"]
    light = rendered["snaps"]["light"]
    assert light["display"]["appearance"] == "Light"
    assert light["saves"]["Appearance"] == SAVED_STATUS
    assert light["theme"] == {"stored": "light", "shown": "light"}
    toggled = rendered["snaps"]["toggled"]
    assert toggled["display"]["appearance"] == "Dark"
    assert toggled["theme"] == {"stored": "dark", "shown": "dark"}
    assert rendered["display"]["appearance"] == "System"
    assert rendered["theme"] == {"stored": None, "shown": "dark"}


def test_gender_coding_off_saves_on_click_keeps_page_settings_and_clears_the_preview(
    settings_page: dict[str, dict],
) -> None:
    rendered = settings_page["gender_off"]
    assert rendered["globalCalls"] == [False]
    assert rendered["configUpdates"] == [{"show_classification": False}]
    assert rendered["genderChecked"] == "false"
    assert rendered["saves"]["Gender coding"] == SAVED_STATUS
    assert rendered["surfaceDisplay"] == {"studio": {"gender_coding": "off"}}
    assert rendered["pages"] == {
        "Home": {"checked": "false", "caption": "Follows the setting above.", "follow": False},
        "Studio": {"checked": "false", "caption": "Off, set for this page.", "follow": False},
        "Practice": {"checked": "false", "caption": "Follows the setting above.", "follow": False},
    }
    assert rendered["codingPreview"] == {
        "scales": ["pitch", "resonance"],
        "underlays": 0,
        "words": [],
        "captions": ["Preview, with your last recording", "Off: your bands and your numbers only."],
    }
    assert [s["underlay"] for s in rendered["homePreview"]["standings"]] == [False, False, False]
