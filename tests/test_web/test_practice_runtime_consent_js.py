"""Behavior tests for the analyzer download consent in Practice, driven through jsdom.

``tests/web_golden/practice_flow_runtime_consent_cases.mjs`` runs inside
``practice_flow.mjs``: on a device without the analysis runtime Start opens the
consent sheet, the download's notice follows it and the same Start then begins
the take, a stopped download says where with Try again, a question open in Practice is
the one Recordings waits on, Start asks again after Settings removed the
runtime, and saved recordings that need the runtime for the
exercise list wait for Start. The take lifecycle is in
``test_practice_flow_js.py``.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.xdist_group(name="practice_flow")


def test_start_opens_the_consent_sheet_before_the_first_take(flow) -> None:
    """With the runtime not installed, Start opens the consent sheet with the
    real download size and starts no take. Not now leaves Start usable. After
    Download and continue the download's notice counts the bytes, a Start
    meanwhile asks nothing more, and once it finishes the Start that asked
    begins the take, one take, with no second question."""
    case = flow["runtime_download_disclosure"]
    assert case["asked"] == {
        "label": "Download the analyzer once?",
        "title": "Download the analyzer once?",
        "facts": [
            ["Size", "22 MB, once"],
            ["Kept", "In this browser, for later visits and offline use"],
            [
                "Privacy",
                "Vocal Analyzer runs in this browser. It measures and saves your voice on this"
                " device and uploads nothing.",
            ],
            ["For", "Measuring pitch, resonance and expressiveness"],
        ],
        "buttons": ["Download and continue", "Not now"],
        "focused": "Download and continue",
        "clients": 0,
    }
    assert case["declined"] == {"sheet": False, "clients": 0, "startDisabled": False}
    assert case["downloading"] == {
        "notices": [["progress", "Downloading the analyzer", "0 of 22 MB", []]],
        "clients": 0,
        "downloads": 1,
    }
    assert case["halfway"] == [["progress", "Downloading the analyzer", "11 of 22 MB", []]]
    assert case["startDuring"] == {"sheet": False, "clients": 0, "downloads": 1}
    assert case["finished"] == {"notices": [], "sheet": False, "clients": 1}
    assert case["checks"] == 2


def test_a_download_that_succeeds_on_try_again_still_begins_the_take(flow) -> None:
    case = flow["runtime_download_retried_then_starts"]
    assert case["stopped"] == {"clients": 0}
    assert case["finished"] == {"notices": [], "clients": 1}


def test_a_failed_download_size_read_is_reported_and_start_can_retry(flow) -> None:
    assert flow["runtime_size_read_rejects_then_start_can_retry"] == {
        "failed": {"status": "Download size unavailable", "clients": 0},
        "asked": "Download the analyzer once?",
    }


def test_a_download_that_finishes_after_leaving_practice_starts_no_take(flow) -> None:
    assert flow["runtime_download_finishes_after_leaving_practice"] == {"clients": 0}


def test_a_stopped_download_says_where_and_try_again_resumes_it(flow) -> None:
    """A failed download names the bytes it reached, with Try again and Not
    now. Try again downloads again; Not now ends the wait with no take, and
    the next Start asks again."""
    case = flow["runtime_download_fails"]
    assert case["stopped"] == [
        [
            "error",
            "The download stopped at 8.0 of 22 MB",
            "Check the connection, then try again.",
            ["Try again", "Not now"],
        ]
    ]
    assert case["retried"] == {
        "notices": [["progress", "Downloading the analyzer", "8.0 of 22 MB", []]],
        "downloads": 2,
    }
    assert case["gaveUp"] == {"notices": [], "clients": 0}
    assert case["askedAgain"] is True
    assert case["clients"] == 0


def test_a_question_open_in_practice_is_the_one_recordings_waits_on(flow) -> None:
    """A second Start while Practice asks opens no second sheet, nor does an
    upload in Recordings. Agreeing puts the download's notice in Recordings, where the
    question was last asked, starts the upload once the download finishes, and
    leaves Practice Ready."""
    case = flow["runtime_download_asked_on_two_pages"]
    assert case["practiceSheets"] == 1
    assert case["beforeAgree"] == {"sheets": 1, "uploads": 0}
    assert case["downloading"] == {"notices": 1, "uploads": 0}
    assert case["after"] == {"sheets": 0, "notices": 0, "uploads": 1, "clients": 0}


def test_start_asks_again_after_settings_removed_the_runtime(flow) -> None:
    """After a take on the downloaded runtime, Settings' Remove takes the
    agreement with it: the next Start opens the consent sheet and starts no
    take, and nothing downloads until the person answers."""
    case = flow["runtime_removed_asks_again_at_start"]
    assert case["firstTake"] == {"sheet": False, "clients": 1}
    assert case["afterRemove"] == {"sheet": True, "clients": 1}
    assert case["downloads"] == 1


def test_start_after_an_update_downloads_it_without_asking(flow) -> None:
    """A device that stores an earlier release's runtime agreed to the analyzer
    with that download: Start shows the download's notice without the sheet, and
    the take begins once the update is installed."""
    case = flow["earlier_runtime_updates_without_asking"]
    assert case["updating"] == {
        "sheet": False,
        "notices": [["progress", "Downloading the analyzer", "0 of 320 KB", []]],
        "clients": 0,
        "downloads": 1,
    }
    assert case["finished"] == {"notices": [], "clients": 1}


def test_start_with_the_runtime_installed_does_not_ask(flow) -> None:
    assert flow["installed_runtime_starts_without_asking"] == {"sheet": False, "clients": 1}


def test_saved_recordings_without_the_runtime_ask_at_start_before_downloading_it(flow) -> None:
    """With recordings on the device (a backup restore) and no runtime, opening
    Practice asks nothing and offers free practice only; Start asks. "Not now"
    builds nothing; agreeing at Start builds the list from the saved recording
    once the download finishes and begins the take."""
    case = flow["saved_recordings_ask_before_practice_downloads_the_runtime"]
    assert case["opened"] == {"sheet": False, "libraries": [], "exercises": 0}
    assert case["startAsked"] == {"sheets": 1, "clients": 0}
    assert case["declined"] == {"sheet": False, "libraries": [], "exercises": 0, "clients": 0}
    assert case["agreed"] == {"libraries": [1], "exercises": 5, "clients": 1}
