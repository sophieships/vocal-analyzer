"""Behaviour tests for the saved take's card's player in Practice, through jsdom.

``tests/web_golden/practice_saved_card_player.mjs`` boots the real Practice surface with the
media element's play and load stubbed (nothing sounds), saves a take, finishes its analysis and
answers the application's session audio with artifacts that count their releases: playing the
saved recording, "No audio", and the audio's release, once, with the element paused, when the card
is dismissed, at the press of Start (also while Start waits for the analyzer, its download question
or the microphone prompt), when a newer Save replaces it and when Practice is left. Session reads
and artifacts that answer after the card left get no player and are released once; a load left
behind ends with its request and timeout; a change of unit keeps the player playing.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.test_web.practice_flow_harness import run_harness

pytestmark = pytest.mark.xdist_group(name="practice_saved_card_player")

NO_AUDIO = {"now": "No audio", "total": "", "play": "Play", "playDisabled": True, "speed": False}
# The harness's recording lasts 83.4 s, which the player writes as 1:23.
LOADED = {"now": "0:00", "total": "1:23", "play": "Play", "playDisabled": False, "speed": False}
FIRST = "blob:audio-job-7-1"


@pytest.fixture(scope="module")
def players() -> dict[str, Any]:
    """Run every harness case once and return {case: observations}."""
    return run_harness("practice_saved_card_player.mjs")


def _holding(*artifacts: tuple[str, int]) -> dict[str, Any]:
    """Each session audio the page got, with how many times it was released."""
    return {"artifacts": [{"url": url, "releases": releases} for url, releases in artifacts]}


# The element while the recording plays: load() asked one pause before Play.
PLAYING = {"paused": False, "pauses": 1, "src": FIRST}
# The element after the card let it go: one more pause, and it holds no source.
STOPPED = {"paused": True, "pauses": 2, "src": None}


def test_the_card_plays_the_saved_recording(players) -> None:
    """The player reads the take's session audio, shows its length once loaded, has no speed
    button, and Play plays it."""
    case = players["plays_the_saved_recording"]
    assert case["loading"] == NO_AUDIO
    assert case["loaded"] == LOADED
    assert case["playing"] == {**LOADED, "play": "Pause"}
    assert case["plays"] == 1
    assert [args[0] for args in case["reads"]] == ["job-7"]
    assert case["holding"] == _holding((FIRST, 0))


def test_the_cards_clock_is_not_announced_while_the_card_is(players) -> None:
    """The card's title is in a polite live region; the player's clock, which ticks during
    playback, is in one that is off, so playing does not announce the card again."""
    assert players["plays_the_saved_recording"]["announced"] == {"title": "polite", "clock": "off"}


def test_a_take_without_audio_reads_no_audio_and_is_disabled(players) -> None:
    case = players["no_audio"]
    assert case["player"] == NO_AUDIO
    assert case["reads"] == []
    assert case["plays"] == 0


@pytest.mark.parametrize("way", ["dismiss", "start", "replaced"])
def test_the_audio_goes_with_the_card(players, way: str) -> None:
    """Dismiss, Start and a newer Save each pause the element, detach it and release the artifact
    once."""
    case = players["released_with_the_card"][way]
    assert case["before"] == {**_holding((FIRST, 0)), "element": PLAYING}
    assert case["after"] == {**_holding((FIRST, 1)), "element": STOPPED}


def test_the_card_goes_or_is_replaced_with_its_audio(players) -> None:
    case = players["released_with_the_card"]
    assert case["dismiss"]["notice"] is None
    assert case["start"]["notice"] is None
    assert case["replaced"]["notice"] == (
        "progress | Analyzing your take | Waiting for the analyzer, step 1 of 4"
    )


def test_leaving_practice_releases_the_audio_and_coming_back_loads_it_again(players) -> None:
    case = players["released_when_practice_is_left"]
    assert case["away"] == {"holding": _holding((FIRST, 1)), "player": NO_AUDIO, "element": STOPPED}
    assert case["back"] == {
        "holding": _holding((FIRST, 1), ("blob:audio-job-7-2", 0)),
        "player": LOADED,
    }
    assert case["reads"] == 2


def test_a_card_made_while_practice_is_hidden_loads_its_audio_on_return(players) -> None:
    case = players["finished_while_away"]
    assert case["away"] == {"reads": 0, "player": NO_AUDIO}
    assert case["back"] == {"reads": 1, "player": LOADED}


def test_retry_brings_the_player_with_the_resonance(players) -> None:
    case = players["player_after_retry"]
    assert case["failed"] is None
    assert case["filled"] == LOADED
    assert [args[0] for args in case["reads"]] == ["job-7"]


@pytest.mark.parametrize("wait", ["analyzer_check", "download_question", "microphone_prompt"])
def test_start_stops_playback_at_the_press_while_it_waits(players, wait: str) -> None:
    """Start pressed during playback stops and releases it while Start waits for the analyzer
    check, the download question or the microphone prompt; Not now or a blocked microphone does
    not bring the card back."""
    case = players["start_while_start_waits"][wait]
    gone = {**_holding((FIRST, 1)), "element": STOPPED, "player": None, "clients": 0}
    assert case["waiting"] == gone
    assert case["givenUp"] == gone


def test_an_artifact_that_arrives_late_is_released_once_and_never_played(players) -> None:
    case = players["late_artifact"]
    assert case["requested"] == 2
    assert case["canceledOnLeave"] == ["blob:audio-job-7-1"]
    assert case["shown"] == {
        **_holding((FIRST, 1), ("blob:audio-job-7-2", 0)),
        "player": LOADED,
    }
    assert case["played"] == ["blob:audio-job-7-2"]
    assert case["dismissed"] == _holding((FIRST, 1), ("blob:audio-job-7-2", 1))


@pytest.mark.parametrize("way", ["read_dismiss", "read_start", "retry_dismiss", "retry_start"])
def test_a_session_read_answering_after_the_card_left_asks_for_no_audio(players, way: str) -> None:
    """The first read, or Retry's read, answering after Dismiss or Start builds no player."""
    case = players["late_session_read"][way]
    assert case == {
        "reads": 2 if way.startswith("retry") else 1,
        "audioReads": 0,
        "player": None,
        "artifacts": 0,
    }


def test_a_load_left_behind_ends_with_its_request_and_timeout(players) -> None:
    """Practice left while the first load waits for metadata: the element lets go of its source,
    the load's timeout is cleared and nothing is logged; shown again, a second load on a new element
    is the one that plays."""
    case = players["left_while_metadata_loads"]
    assert case["loading"] == {"timers": 1, "src": FIRST}
    assert case["away"] == {"timers": 0, "src": None, **_holding((FIRST, 1))}
    assert case["back"] == {
        **_holding((FIRST, 1), ("blob:audio-job-7-2", 0)),
        "player": {**LOADED, "play": "Pause"},
        "played": ["blob:audio-job-7-2"],
        "newElement": True,
    }
    assert case["warnings"] == []


def test_a_change_of_unit_keeps_the_player_playing(players) -> None:
    case = players["unit_change_keeps_playing"]
    unmeasured = "Resonance (F1\u2013F3)\u2013 \u2013 \u2013 {}Not measured for this take."
    assert case["value"] == [unmeasured.format("Hz"), unmeasured.format("cm")]
    assert case["samePlayer"] is True
    assert case["position"] == 12.5
    assert case["element"] == PLAYING
    assert case["artifacts"] == _holding((FIRST, 0))["artifacts"]
    assert case["audioReads"] == 1
    assert case["player"]["play"] == "Pause"
