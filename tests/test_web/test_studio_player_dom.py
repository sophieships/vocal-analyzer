"""Studio's Player and the Timeline section's header and readout, rendered in jsdom.

Drives ``tests/web_golden/studio_player.mjs``, which mounts web/app/components/player.ts and
web/app/studio/timeline-section.ts (over a timeline stub) in fresh windows and prints what each
case observed.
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
    # Neither Play nor the scrub's keys do anything.
    assert case["calls"] == []


def test_player_shows_time_and_routes_its_controls(observed: dict[str, Any]) -> None:
    case = observed["playing"]
    assert case["playLabel"] == "Pause"
    assert case["now"] == "0:08"
    assert case["total"] == "0:24"
    # 8.4 s of 24 s is 35% of the scrub.
    assert case["fill"] == "35%"
    assert case["valueText"] == "0:08 of 0:24"
    assert case["speed"] == "1.5\u00d7"  # 1.5 and the multiplication sign
    # The reading's player is the transport alone: Re-analyze and the name live in the reading.
    assert case["buttons"] == ["Pause", "Playback speed 1.5\u00d7"]
    # Shift+ArrowRight moves 5 s from 8.4 s.
    assert case["calls"] == ["toggle", "speed", "seek 13.4"]


def test_player_scrub_draws_the_peak_envelope_and_marks_the_played_bars(
    observed: dict[str, Any],
) -> None:
    case = observed["waveformScrub"]
    assert case["bars"] == 160
    # 6 s of 24 s: a quarter of 160 bars.
    assert case["played"] == 40
    # Levels are scaled to the loudest peak: the 0.5 peak fills the 40-unit height, 0.25 half of it.
    assert case["tallest"] == 40
    assert case["quiet"] == 20
    assert case["wave"] is True
    # Without peaks the scrub is the plain rail again.
    assert case["afterClear"] == {"bars": 0, "wave": False}


def test_player_of_label_joins_the_times_only_with_audio(observed: dict[str, Any]) -> None:
    case = observed["ofLabel"]
    assert case["before"] is True
    assert case["withAudio"] is False
    assert case["text"] == "of"
    assert case["order"] == ["play", "now", "of", "scrub", "total", "speed"]


def test_transport_only_player_has_no_page_ids(observed: dict[str, Any]) -> None:
    case = observed["transportOnly"]
    assert case["ids"] == []
    assert case["buttons"] == ["Play", "Playback speed 1\u00d7"]
    assert case["calls"] == ["toggle"]


def test_loop_phrase_works_with_audio_and_rows_and_shows_when_it_is_on(
    observed: dict[str, Any],
) -> None:
    case = observed["loop"]
    assert case["noAudio"] == {"disabled": True, "pressed": "false", "calls": []}
    assert case["noRows"] == {"disabled": True, "pressed": "false", "calls": []}
    assert case["on"] == {"disabled": False, "pressed": "true", "calls": ["loop"]}
    assert case["label"] == "Loop phrase"
    # Loop phrase sits between the scrub's total and the speed.
    assert case["buttons"] == ["Play", "Loop phrase", "Playback speed 1\u00d7"]


def test_zoom_opens_at_the_timeline_setting(observed: dict[str, Any]) -> None:
    case = observed["zoomFromSetting"]
    assert case["title"] == "Timeline"
    assert case["opened"] == ["Full"]
    # The pressed shortcut follows the renderer's view, so Zoom out and Zoom in keep it honest.
    assert case["afterView"] == ["Phrase"]
    assert case["afterPress"] == ["Full"]
    assert case["calls"] == ["zoom full", "zoom full", "zoomBy 1", "zoomBy -1"]
    assert case["controls"] == ["Zoom out", "Zoom in", "Phrase", "Full"]


def test_the_caption_sits_in_the_title_row(observed: dict[str, Any]) -> None:
    case = observed["zoomFromSetting"]
    assert case["caption"] == "Phrase 35, 3:47 to 3:52"
    assert case["captionInTitleRow"] is True


def test_the_readout_shows_at_the_pointer_and_hides_on_leave(observed: dict[str, Any]) -> None:
    case = observed["zoomFromSetting"]
    assert case["shown"]["hidden"] is False
    assert case["shown"]["text"] == [
        "3:47.4\u201cWhy\u201d",
        "Pitch172 Hzinside your band",
        "Resonance (F1\u2013F3)1319 Hz",
    ]
    assert case["shown"]["state"] == "in"
    # jsdom lays nothing out (the plot is 0 px wide), so the card flips to the left of the pointer.
    assert case["shown"]["left"] == "88px"
    assert case["hiddenAfterLeave"] is True


def test_zoom_opens_at_phrase_without_a_setting(observed: dict[str, Any]) -> None:
    assert observed["zoomWithoutSetting"]["calls"] == ["zoom phrase"]


def test_the_timeline_explain_sheet_says_why_its_resonance_differs(
    observed: dict[str, Any],
) -> None:
    assert observed["explainSheet"]["sections"] == [
        "What it is not"
        "Resonance (F1\u2013F3) is not the Resonance number at the top of the report. The lane is "
        "half the distance from F1 to F3 at each moment; Resonance fits a line through F1 to F4 "
        "over the whole recording, so the two can differ."
    ]
