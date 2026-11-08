"""The undo bars of the speaker reference delete and the layout reset in Settings.

SETTINGS.md "Destructive actions": deleting a speaker reference and resetting the layouts act at
once with the 8 s undo bar, and the change is sent when the bar ends or Settings is left. These
tests boot settings.ts under jsdom with a stubbed application, press Delete or Reset, read the page
and what reached the stub while the bar is up and after Undo, then do it again and leave Settings.
"""

from __future__ import annotations

import pytest

from tests.test_web.settings_harness import (
    SAVED_STATUS,
    TRANSCRIPTION_MLX_MISSING,
    render_settings,
)

pytestmark = pytest.mark.xdist_group(name="settings_dom")

_SCENARIOS = {
    # The installed app lists one enrolled reference; the user enrolls another, deletes the
    # first, undoes it, deletes it again and leaves Settings.
    "references": {
        "capabilities": TRANSCRIPTION_MLX_MISSING,
        "references": ["voice"],
        "drive_references": True,
    },
    # The same in the browser version.
    "browser_references": {
        "environment": "browser",
        "capabilities": {"transcription": {"faster_whisper": False, "mlx": False}},
        "references": ["voice"],
        "drive_references": True,
    },
    # On a phone, where the section's summary line names the layout.
    "layouts_reset": {
        "phone": True,
        "capabilities": TRANSCRIPTION_MLX_MISSING,
        "layout": {"practice": [{"type": "log"}]},
        "steps": [
            {"open": "Layout and setup"},
            {"press": "Reset all layouts", "snap": "pending"},
            {"undo": True, "snap": "undone"},
            {"press": "Reset all layouts"},
            {"route": "#progress"},
        ],
    },
}


@pytest.fixture(scope="module")
def rendered() -> dict[str, dict]:
    return render_settings(_SCENARIOS)


@pytest.mark.parametrize("scenario", ["references", "browser_references"])
def test_enrolling_a_reference_lists_it(rendered: dict[str, dict], scenario: str) -> None:
    references = rendered[scenario]["references"]
    assert references["listed"] == ["voice"]
    # "Choose audio file" opens the labelled input's picker; the file's name then sits beside it.
    assert references["beforeChoice"] == {"pickerOpened": 0, "chosenName": ""}
    assert references["afterChoice"] == {
        "pickerOpened": 1,
        "chosenName": "alto.wav",
        "nameBesideButton": "alto.wav",
    }
    assert references["enrolled"] == {"names": ["voice", "alto"], "status": "Reference enrolled."}


@pytest.mark.parametrize("scenario", ["references", "browser_references"])
def test_deleting_a_reference_shows_the_undo_bar_and_sends_the_delete_once_when_settings_is_left(
    rendered: dict[str, dict], scenario: str
) -> None:
    references = rendered[scenario]["references"]
    enrolled_calls = ["list", "create alto alto.wav", "list"]
    assert references["pending"] == {
        "names": ["alto"],
        "undoBar": "Deleted voice",
        "calls": enrolled_calls,
    }
    assert references["undone"] == {
        "names": ["voice", "alto"],
        "undoBar": None,
        "calls": enrolled_calls,
    }
    assert references["deleted"] == {"names": ["alto"], "status": "Reference deleted."}
    assert references["calls"] == [*enrolled_calls, "delete voice", "list"]


def test_reset_all_layouts_shows_the_undo_bar_and_saves_once_when_settings_is_left(
    rendered: dict[str, dict],
) -> None:
    layouts = rendered["layouts_reset"]
    pending = layouts["snaps"]["pending"]
    assert pending["undoBar"] == "Reset all layouts to the standard gauges"
    assert pending["summaries"]["Layout and setup"] == "Every page uses its standard layout."
    assert pending["preferencePatches"] == []
    undone = layouts["snaps"]["undone"]
    assert undone["undoBar"] is None
    assert undone["summaries"]["Layout and setup"] == "Practice uses your own order."
    assert undone["preferencePatches"] == []
    assert layouts["deviceLog"]["preferencePatches"] == [{"layout": {"practice": []}}]
    assert layouts["storedPreferences"]["layout"] == {"practice": []}
    assert layouts["saves"]["Per-surface panel layout"] == SAVED_STATUS
