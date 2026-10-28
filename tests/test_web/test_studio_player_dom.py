"""Studio's Player and the Timeline header's Zoom, rendered in jsdom.

Drives ``tests/web_golden/studio_player.mjs``, which mounts web/app/components/player.ts and
web/app/studio/timeline-head.ts in fresh windows and prints what each case observed.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.test_web.practice_flow_harness import run_harness


@pytest.fixture(scope="module")
def observed() -> dict[str, Any]:
    return run_harness("studio_player.mjs")


def test_player_without_audio_is_disabled_and_says_so(observed: dict[str, Any]) -> None:
    case = observed["noAudio"]
    assert case["playDisabled"] is True
    assert case["speedDisabled"] is True
    assert case["scrubDisabled"] == "true"
    assert case["now"] == "No audio"
    assert case["total"] == ""
    # Re-analyze needs the audio: it stays in place, disabled.
    assert case["reanalyzeDisabled"] is True
    assert case["canReanalyze"] is False
    # Neither Play nor the scrub's keys do anything.
    assert case["calls"] == []


def test_player_shows_time_and_routes_its_controls(observed: dict[str, Any]) -> None:
    case = observed["playing"]
    assert case["playLabel"] == "Pause"
    assert case["now"] == "0:08"
    assert case["total"] == "0:24"
    # 8.4 s of 24 s is 35 % of the scrub.
    assert case["fill"] == "35%"
    assert case["valueText"] == "0:08 of 0:24"
    assert case["speed"] == "1.5\u00d7"  # 1.5 and the multiplication sign
    assert case["title"] == "Harbour reading"
    assert case["caption"] == "15 Oct, 0:24"
    # Shift+ArrowRight moves 5 s from 8.4 s.
    assert case["calls"] == [
        "toggle",
        "speed",
        "seek 13.4",
        "reanalyze",
        "more More for Harbour reading",
    ]


def test_transport_only_player_has_no_reading_controls_or_ids(observed: dict[str, Any]) -> None:
    case = observed["transportOnly"]
    assert case["ids"] == []
    assert case["buttons"] == ["Play", "Playback speed 1\u00d7"]
    assert case["title"] is None
    assert case["calls"] == ["toggle"]


def test_zoom_opens_at_the_timeline_setting(observed: dict[str, Any]) -> None:
    case = observed["zoomFromSetting"]
    assert case["title"] == "Timeline"
    assert case["opened"] == ["Full"]
    assert case["afterPress"] == ["Phrase"]
    assert case["zooms"] == ["full", "phrase"]


def test_zoom_opens_at_phrase_without_a_setting(observed: dict[str, Any]) -> None:
    assert observed["zoomWithoutSetting"]["zooms"] == ["phrase"]
