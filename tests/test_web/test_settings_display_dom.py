"""Behaviour coverage for Settings' Display section (web/app/settings-display.ts).

These tests boot settings.ts under jsdom with a stubbed application (settings_harness.py) and read
what Display shows: the resonance unit, timeline and appearance, and the loading Skeleton.
"""

from __future__ import annotations

import pytest

from tests.test_web.settings_harness import (
    LAST_HEADLINES,
    SAVED_STATUS,
    TRANSCRIPTION_MLX_MISSING,
    render_settings,
)

pytestmark = pytest.mark.xdist_group(name="settings_dom")

_MLX = TRANSCRIPTION_MLX_MISSING

_DOM_SCENARIOS = {
    "loaded": {"capabilities": _MLX, "last": LAST_HEADLINES},
    "loading": {
        "capabilities": _MLX,
        "slow_capabilities_ms": 300,
        "steps": [{"snap": "loading"}, {"waitMs": 400}],
    },
    "appearance": {
        "capabilities": _MLX,
        "steps": [
            {"segment": "Light", "of": "Appearance", "snap": "light"},
            {"headerToggle": True, "snap": "toggled"},
            {"headerToggle": True, "snap": "toggled_again"},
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


def test_display_shows_the_saved_choices(settings_page: dict[str, dict]) -> None:
    assert settings_page["loaded"]["display"] == {
        "resonance_unit": "Hz",
        "default_timeline_zoom": "Phrase",
        "appearance": "System",
    }


def test_appearance_writes_the_header_toggles_store_and_follows_the_toggle(
    settings_page: dict[str, dict],
) -> None:
    rendered = settings_page["appearance"]
    light = rendered["snaps"]["light"]
    assert light["display"]["appearance"] == "Light"
    assert light["saves"]["Appearance"] == SAVED_STATUS
    assert light["theme"] == {"stored": "light", "shown": "light"}
    # jsdom has no matchMedia, so the device reads dark: switching to dark follows the device.
    toggled = rendered["snaps"]["toggled"]
    assert toggled["display"]["appearance"] == "System"
    assert toggled["theme"] == {"stored": None, "shown": "dark"}
    toggled_again = rendered["snaps"]["toggled_again"]
    assert toggled_again["display"]["appearance"] == "Light"
    assert toggled_again["theme"] == {"stored": "light", "shown": "light"}
    assert rendered["display"]["appearance"] == "System"
    assert rendered["theme"] == {"stored": None, "shown": "dark"}
