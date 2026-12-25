"""Behavior tests for what interrupts a Practice take, through jsdom.

``tests/web_golden/practice_interruption_flow.mjs`` boots the real Practice surface in a
browser that can capture and drives the microphone's states (the notice while the
browser's prompt is open, a blocked or missing microphone, Take settings' Microphone and
the idle level),
a take that ended without Stop and kept its audio, and a take that heard no voice. Each
case reports what shows, which action is primary, where focus is, and what happened to
the take.

Sibling: ``test_practice_flow_js.py`` covers the rest of the take lifecycle.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.test_web.practice_flow_harness import run_harness

pytestmark = pytest.mark.xdist_group(name="practice_interruption_flow")


@pytest.fixture(scope="module")
def flow() -> dict[str, Any]:
    """Run every harness case once and return {case: observations}."""
    return run_harness("practice_interruption_flow.mjs")


# ── the microphone ─────────────────────────────────────────────────────────


MICROPHONE_ON = (
    "After you allow it, Practice turns the microphone on to show your level whenever Practice is"
    " on screen between takes. It records from Start until you press Stop, the take reaches its"
    " length limit or you leave the tab."
)


def test_the_first_start_asks_the_browser_and_says_where_the_voice_goes(flow) -> None:
    """While the browser has not decided, Start asks it at once with no sheet of
    its own. A progress notice holds focus while the browser's prompt is open and
    says when the microphone is on and that, on this computer, the voice goes
    nowhere else. Once allowed, the take starts on the default microphone, the
    stream opened to ask is released, focus goes back to Start and Take settings'
    Microphone field names the microphones."""
    case = flow["microphone_start_asks_the_browser"]
    assert case["before"] == {
        "name": "Default microphone",
        "choices": ["Default microphone"],
        "chooses": False,
        "level": None,
        "transport": None,
        "transportLevel": None,
    }
    assert case["waiting"] == {
        "notices": [
            {
                "kind": "progress",
                "title": "Waiting for your browser",
                "caption": "Choose Allow in its prompt to start. "
                + MICROPHONE_ON
                + " Vocal Analyzer runs on this computer. It measures and saves your voice here"
                " and sends it nowhere else.",
                "actions": [],
                "focused": True,
            }
        ],
        "requests": 1,
        "clients": 0,
        "sheets": 0,
    }
    started = case["started"]
    assert started["notices"] == []
    assert started["clients"] == 1
    assert started["focusBack"] is True
    assert started["released"][0] is True
    assert started["deviceId"] == "default"
    assert started["picker"]["name"] == "Built-in Microphone"
    assert started["picker"]["choices"] == ["Built-in Microphone", "USB Microphone"]


def test_the_waiting_notice_names_the_computer_a_remote_page_sends_to(flow) -> None:
    """On a page opened from another device, the waiting notice names the host
    that measures the voice and says this browser keeps a copy until Save or
    Discard."""
    case = flow["microphone_waiting_on_another_host"]
    [waiting] = case["waiting"]
    # The host and its full stop are one unit, so the name never breaks at its hyphen.
    assert case["hosts"] == ["studio-mac.tail1234.ts.net."]
    assert waiting["caption"] == (
        "Choose Allow in its prompt to start. "
        + MICROPHONE_ON
        + " Vocal Analyzer runs on studio-mac.tail1234.ts.net. This browser sends your voice to"
        " that computer, which measures and saves it. Until you save or discard a take, this"
        " browser also keeps a copy."
    )


def test_a_blocked_microphone_shows_this_browsers_steps_and_try_again(flow) -> None:
    """A refusal named NotAllowedError is a warning, not an error: the recovery
    page takes the gauge's place with the steps for this browser (jsdom reads as
    Chrome), a Quiet button that gives way to a Select of the browsers, a link to
    Recordings, and Try again on the circle. Once the browser allows it, Try again
    starts the take and focus goes back to the circle."""
    case = flow["microphone_blocked_shows_the_steps"]
    blocked = case["blocked"]
    assert blocked == {
        "problem": "denied",
        "title": "Your browser blocked the microphone",
        "focused": True,
        "heading": "Allow the microphone in Chrome or Edge",
        "steps": [
            "Click the site settings icon at the left end of the address bar.",
            "Set Microphone to Allow.",
            "Come back here and press Try again.",
        ],
        "other": [],
        "reveal": [["Steps for another browser", "quiet"]],
        "links": [["Add a recording instead", "#recordings", "upload"]],
        "circle": "Try again",
        "transport": ["Microphone blocked", "Allow it in your browser, then try again."],
        "clients": 0,
    }
    revealed = case["revealed"]
    assert revealed["other"] == ["Chrome or Edge", "Firefox", "Safari"]
    assert revealed["reveal"] == []
    assert revealed["selectFocused"] is True
    firefox = case["firefox"]
    assert firefox["heading"] == "Allow the microphone in Firefox"
    assert firefox["steps"] == [
        "Select the crossed-out microphone icon to the left of the web address.",
        "Clear Blocked next to Use the microphone.",
        "Come back here and press Try again.",
    ]
    safari = case["safari"]
    assert safari["heading"] == "Allow the microphone in Safari"
    assert safari["steps"] == [
        "Tap aA at the left of the address bar.",
        "Tap Website Settings, then set Microphone to Allow.",
        "Come back here and tap Try again.",
    ]
    assert case["retried"] == {
        "focusOnStart": True,
        "problem": None,
        "recoveryEmpty": True,
        "clients": 1,
    }


def test_no_microphone_says_so_without_steps(flow) -> None:
    """A refusal named NotFoundError shows the same page with no steps, the
    Microphone field reads No microphone, and the circle reads Try again."""
    case = flow["microphone_missing_says_so"]
    assert case["missing"] == {
        "problem": "missing",
        "title": "No microphone was found.",
        "focused": True,
        "heading": None,
        "steps": [],
        "other": [],
        "reveal": [],
        "links": [["Add a recording instead", "#recordings", "upload"]],
        "circle": "Try again",
        "transport": ["No microphone", "Connect one, then try again."],
        "clients": 0,
        "notices": [],
    }
    assert case["picker"] == {
        "name": "No microphone",
        "choices": ["No microphone"],
        "chooses": False,
        "level": None,
        "transport": None,
        "transportLevel": None,
    }


def test_take_settings_chooses_the_microphone_and_both_bars_show_its_idle_level(flow) -> None:
    """With permission, the idle level follows the default microphone (an RMS
    of 0.1 is -20 dBFS, halfway up the -40 to 0 dBFS scale) in Take settings and
    in the transport, which names the microphone. Choosing the USB
    microphone releases the first stream and opens the USB one; the take starts
    on it, and the level lets go of its stream while the take runs and when
    Practice is left."""
    case = flow["microphone_choice_and_idle_level"]
    assert case["idle"] == {
        "picker": {
            "name": "Built-in Microphone",
            "choices": ["Built-in Microphone", "USB Microphone"],
            "chooses": True,
            "level": "50%",
            "transport": "Built-in Microphone",
            "transportLevel": "50%",
        },
        "requests": 1,
    }
    chosen = case["chosen"]
    assert chosen["picker"]["name"] == "USB Microphone"
    assert chosen["picker"]["transport"] == "USB Microphone"
    assert chosen["firstReleased"] is True
    assert chosen["request"] == {"ideal": "usb"}
    taking = case["taking"]
    assert taking["deviceId"] == "usb"
    assert taking["picker"]["level"] is None
    assert taking["picker"]["chooses"] is False
    assert taking["released"] == [True, True]
    assert case["afterTake"]["open"] == 1
    assert case["away"] == {"level": None, "open": 0}


def test_a_stale_idle_level_open_lets_go_of_its_microphone(flow) -> None:
    """Practice left and came back while the level's first open was pending, so the level
    opened the microphone again; the first open settling first is let go and the level
    follows the second."""
    case = flow["microphone_level_keeps_the_newest_open"]
    assert (case["first"], case["opens"]) == (1, 2)
    assert case["tracks"] == [{"request": 0, "stopped": True}, {"request": 1, "stopped": False}]
    assert case["level"] == "50%"


# ── a take that ended early ────────────────────────────────────────────────


def test_a_take_that_heard_no_voice_is_discarded_and_ends_in_a_notice(flow) -> None:
    """A take with no voiced frames is deleted and ends in a warning notice in
    place of the recap, with Try again on the circle; Back to exercises, quiet,
    closes it, puts Start back and focuses the exercise picker."""
    case = flow["no_voice_take_ends_without_a_recap"]
    empty = case["empty"]
    assert empty["recapShown"] is False
    assert empty["deleted"][-1] == ["job-4"]
    assert empty["circle"] == "Try again"
    assert empty["notices"] == [
        {
            "kind": "warning",
            "title": "No pitch could be read in this take",
            "caption": "Nothing was kept. The voice may have been too low, breathy or quiet to"
            " read, or Take settings may name the wrong microphone. Press Try again for another"
            " take.",
            "actions": [["Back to exercises", "quiet"]],
            "focused": True,
        }
    ]
    assert empty["actionBar"] == []
    back = case["back"]
    assert back["notices"] == []
    assert back["circle"] == "Start"
    assert back["focused"] is True


def test_a_connection_drop_after_voice_keeps_the_take(flow) -> None:
    """A mid-take disconnect keeps the logged audio: an error notice says what
    happened with Review the take as its primary action, and the recap it opens
    saves the recovered analysis."""
    case = flow["connection_drop_after_voice_keeps_the_take"]
    interrupted = case["interrupted"]
    assert interrupted["recapShown"] is False
    assert interrupted["notices"] == [
        {
            "kind": "error",
            "title": "Connection lost.",
            "caption": "The take up to that point was kept. Review it, then save or discard it.",
            "actions": [["Review the take", "primary"], ["Discard", "secondary"]],
            "focused": True,
        }
    ]
    recap = case["recap"]
    assert recap["recapShown"] is True
    assert recap["notices"] == []
    assert recap["focused"] is True
    assert recap["saveShown"] is True
    assert case["submitted"] == [["recovered-job"]]


def test_an_interrupted_take_keeps_its_audio_and_says_why(flow) -> None:
    """A capture that ended early (here the duration limit) still saved the audio
    recorded so far as the held take: an error notice gives the reason, the
    action bar holds Discard and Review the take, and the recap that opens
    submits that held job on Save."""
    case = flow["interrupted_take_is_kept_with_its_notice"]
    interrupted = case["interrupted"]
    assert interrupted["recapShown"] is False
    assert [notice["kind"] for notice in interrupted["notices"]] == ["error"]
    assert interrupted["notices"][0]["title"] == "Recording reached the 10-minute limit."
    assert interrupted["notices"][0]["focused"] is True
    assert interrupted["actionBar"] == [["Discard", "secondary"], ["Review the take", "primary"]]
    recap = case["recap"]
    assert recap["recapShown"] is True
    assert recap["actionBar"] == []
    assert recap["focused"] is True
    assert recap["saveShown"] is True
    assert case["submitted"] == [["job-7"]]


def test_a_take_stopped_by_a_hidden_tab_is_a_warning_and_discard_deletes_it(flow) -> None:
    """The tab going inactive is not a failure, so its notice is a warning; its
    Discard deletes the held take, closes the notice and returns focus to the
    exercise picker."""
    case = flow["hidden_tab_take_is_discarded_from_its_notice"]
    notices = case["interrupted"]["notices"]
    assert [(notice["kind"], notice["title"]) for notice in notices] == [
        ("warning", "Recording stopped when the tab became inactive.")
    ]
    assert notices[0]["actions"] == [["Review the take", "primary"], ["Discard", "secondary"]]
    after = case["after"]
    assert after["notices"] == []
    assert after["actionBar"] == []
    assert after["recapShown"] is False
    assert after["focused"] is True
    assert case["deleted"] == [["job-8"]]
    assert case["submitted"] == []


def test_a_take_that_could_not_be_saved_is_offered_for_download(flow) -> None:
    """When the audio could not be stored, onError hands the take back with a
    download button that saves exactly that file, and nothing claims the take
    was kept. After voice the interruption notice holds the message and the
    button; before any voice the transport resets and the status line holds
    them."""
    message = (
        "The recording could not be saved. Browser storage is full. Download the take to keep it."
    )
    case = flow["unsaved_take_is_offered_for_download"]
    after_voice = case["afterVoice"]["after"]
    assert [
        (notice["kind"], notice["title"], notice["caption"]) for notice in after_voice["notices"]
    ] == [("error", message, None)]
    assert after_voice["recapShown"] is False
    before_voice = case["beforeVoice"]["after"]
    assert before_voice["notices"] == []
    assert before_voice["startDisabled"] is False
    assert before_voice["status"] == message + " Download the take"
    for name in ("afterVoice", "beforeVoice"):
        branch = case[name]
        assert branch["buttons"] == ["Download the take"], name
        assert branch["downloads"] == [
            {
                "size": 44 + 32000 * 2,
                "type": "audio/wav",
                "href": "blob:take",
                "filename": "realtime-session.wav",
            }
        ], name
        assert branch["submitted"] == [], name


def test_a_save_refused_after_stop_shows_the_recap_and_no_notice(flow) -> None:
    """Stopping a take under one second makes the save refuse it; the user asked
    to stop, so the recap shows with the refusal in the status line and no
    interruption notice."""
    after = flow["refused_save_after_stop_shows_the_recap"]["after"]
    assert after["notices"] == []
    assert after["actionBar"] == []
    assert after["recapShown"] is True
    assert after["status"] == "Record at least one second before saving."


def test_an_error_before_any_voice_resets_the_transport(flow) -> None:
    """An error before any voice resets the transport with the message in the
    status line and no notice."""
    after = flow["error_before_voice_resets"]["after"]
    assert after["notices"] == []
    assert after["recapShown"] is False
    assert after["status"] == "Microphone disconnected."
    assert after["startDisabled"] is False
    assert after["stopDisabled"] is True
    assert after["transportRunning"] is False
