"""Settings edits made while a save is in flight (web/app/settings.ts).

The Settings harness boots settings.ts under jsdom with a stubbed application,
presses Save, changes a control before the save's first request resolves, then
reads the status line and Save button and presses Save again. It reads what the
stub stores received; it does not cover a real server.
"""

from __future__ import annotations

import pytest

from tests.test_web.settings_harness import render_settings

pytestmark = pytest.mark.xdist_group(name="settings_dom")

_SCENARIOS = {
    # A display-only save, with Base profile changed while the preferences request is pending.
    "profile_changed_during_display_save": {
        "capabilities": {"transcription": {"faster_whisper": True, "mlx": False}},
        "whisper_backend": "auto",
        "edit_display": "full",
        "save": True,
        "edit_during_save": {"Base profile": "masculine_reference"},
        "save_again": True,
    },
}


@pytest.fixture(scope="module")
def rendered() -> dict[str, dict]:
    return render_settings(_SCENARIOS)


def test_a_profile_changed_during_a_save_stays_unsaved_and_the_next_save_sends_it(
    rendered: dict[str, dict],
) -> None:
    scenario = rendered["profile_changed_during_display_save"]
    first = scenario["afterFirstSave"]
    assert all("goal_profile" not in u for u in first["configUpdates"])
    assert first["status"] == "Unsaved changes — press Save to apply."
    assert first["saveDisabled"] is False
    later = scenario["configUpdates"][len(first["configUpdates"]) :]
    assert [u.get("goal_profile") for u in later if "goal_profile" in u] == ["masculine_reference"]
    assert scenario["goalProfile"] == "masculine_reference"
    assert scenario["storedPreferences"]["display"]["default_timeline_zoom"] == "full"
    assert scenario["status"] == "No unsaved changes."
