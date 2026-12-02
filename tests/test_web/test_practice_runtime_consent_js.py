"""Behavior tests for the analyzer download consent in Practice, driven through jsdom.

``tests/web_golden/practice_flow_runtime_consent_cases.mjs`` runs inside
``practice_flow.mjs``: on a device without the analysis runtime Start begins the
take without asking, and Save opens the consent sheet before anything is saved;
the download's notice follows it and the take is saved once the download
finishes. A stopped download says where with Try again, a question open in
Practice is the one Recordings waits on, Save asks again after Settings removed
the runtime, and saved recordings that need the runtime for the exercise list
wait for the download that Save or the picker's Download the analyzer asks for.
The take lifecycle is in ``test_practice_flow_js.py``.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.xdist_group(name="practice_flow")

DOWNLOADING = ["progress", "Downloading the analyzer", "0 of 22 MB", []]
OFFER = [
    "Exercises and today's session come from your recordings and need the analyzer.",
    "Download the analyzer",
]


@pytest.mark.parametrize("opener", ["save", "picker"])
def test_delayed_practice_consent_cannot_interrupt_settings(flow, opener) -> None:
    assert flow["leaving_practice_abandons_pending_consent"][opener] == {
        "away": {"sheet": None, "focusKept": True, "downloads": 0, "records": 0, "analyses": 0},
        "askedAgain": "Download the analyzer to this browser?",
    }


def test_a_full_browser_gets_storage_advice_without_saving_the_take(flow) -> None:
    case = flow["full_storage_explains_how_to_retry"]
    assert (case["records"], case["analyses"]) == (0, 0)
    [(kind, title, caption, actions)] = case["notices"]
    assert kind == "error"
    assert title == "The download stopped at 0 of 22 MB"
    assert caption == "This browser has no room for the analyzer. Free some space, then try again."
    assert actions == ["Try again", "Not now"]


def test_exercise_load_failure_retries_the_list_without_downloading_again(flow) -> None:
    assert flow["installed_analyzer_with_failed_exercises_can_retry"] == {
        "failed": {
            "status": "Couldn't load exercises.",
            "downloadOffered": False,
            "retryOffered": True,
        },
        "attempts": 2,
        "downloads": 1,
        "sheet": False,
        "session": "Today's session is ready: Higher pitch",
    }


def test_finishing_the_picker_download_keeps_focus_on_start(flow) -> None:
    assert flow["picker_completion_keeps_focus_elsewhere"] == {
        "focusKept": True,
        "session": "Today's session is ready: Higher pitch",
    }


def test_the_picker_announces_a_failed_download_size_read(flow) -> None:
    assert (
        flow["picker_offers_the_analyzer_download"]["announcement"]
        == "Couldn't get the analyzer's download size. Try again."
    )


def test_start_begins_the_take_without_the_analyzer(flow) -> None:
    """The live gauges need no analyzer: Start begins the take without reading
    the download size or downloading anything."""
    assert flow["start_needs_no_analyzer"] == {
        "sheet": False,
        "clients": 1,
        "checks": 0,
        "downloads": 0,
    }


def test_save_opens_the_consent_sheet_before_the_first_analysis(flow) -> None:
    """With the runtime not installed, Save opens the consent sheet with the
    real download size and saves nothing. Not now leaves the recap as it was,
    with Save focused. After Download and continue the download's notice counts
    the bytes while the recap's decisions wait, and once it finishes the take
    is saved and its analysis submitted, once."""
    case = flow["save_asks_before_the_first_analysis"]
    assert case["asked"] == {
        "label": "Download the analyzer to this browser?",
        "title": "Download the analyzer to this browser?",
        "facts": [
            ["Size", "22 MB; updates download only the parts that change"],
            [
                "Kept",
                "In this browser, for later visits and offline use, until this site's data"
                " is cleared",
            ],
            [
                "Privacy",
                "Vocal Analyzer runs in this browser. It measures and saves your voice on this"
                " device and uploads nothing.",
            ],
            ["For", "Analyzing the takes you save and the files you add"],
        ],
        "buttons": ["Download and continue", "Not now"],
        "focused": "Download and continue",
        "records": 0,
        "analyses": 0,
    }
    assert case["declined"] == {
        "sheet": False,
        "records": 0,
        "analyses": 0,
        "recap": True,
        "saveDisabled": False,
        "discardDisabled": False,
        "saveFocused": True,
    }
    assert case["downloading"] == {
        "notices": [DOWNLOADING],
        "records": 0,
        "analyses": 0,
        "recap": True,
        "saveDisabled": True,
        "discardDisabled": True,
        "downloads": 1,
    }
    assert case["halfway"] == [["progress", "Downloading the analyzer", "11 of 22 MB", []]]
    assert case["finished"] == {
        "notices": [],
        "sheet": False,
        "records": 1,
        "analyses": 1,
        "status": "Saved to your practice log.",
    }
    assert case["checks"] == 2


def test_a_download_that_succeeds_on_try_again_still_saves_the_take(flow) -> None:
    case = flow["runtime_download_retried_then_saves"]
    assert case["stopped"] == {"records": 0, "analyses": 0}
    assert case["finished"] == {"notices": [], "records": 1, "analyses": 1}


def test_a_failed_download_size_read_is_reported_under_save_and_save_can_retry(flow) -> None:
    assert flow["runtime_size_read_rejects_then_save_can_retry"] == {
        "failed": {
            "saveError": "Couldn't get the analyzer's download size. Try again.",
            "saveFocused": True,
            "records": 0,
            "analyses": 0,
            "recap": True,
            "saveDisabled": False,
            "discardDisabled": False,
        },
        "asked": "Download the analyzer to this browser?",
    }


def test_a_download_that_finishes_after_leaving_practice_still_saves_the_take(flow) -> None:
    assert flow["runtime_download_finishes_after_leaving_practice"] == {
        "records": 1,
        "analyses": 1,
    }


def test_a_stopped_download_says_where_and_try_again_resumes_it(flow) -> None:
    """A failed download names the bytes it reached, with Try again and Not
    now. Try again downloads again; Not now leaves the recap unsaved with its
    decisions usable, and the next Save asks again."""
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
    assert case["gaveUp"] == {
        "notices": [],
        "records": 0,
        "analyses": 0,
        "recap": True,
        "saveDisabled": False,
        "discardDisabled": False,
    }
    assert case["askedAgain"] is True
    assert (case["records"], case["analyses"]) == (0, 0)


def test_a_download_save_started_is_the_one_recordings_waits_on(flow) -> None:
    """A second Save while Practice asks opens no second sheet. Leaving Practice
    answers the open question Not now: nothing is saved and the recap's
    decisions are usable again. After a later Save's Download and continue, an
    upload in Recordings opens no sheet and takes the download's notice, and
    once the one download finishes the upload starts and the take is saved."""
    case = flow["runtime_download_asked_on_two_pages"]
    assert case["practiceSheets"] == 1
    assert case["left"] == {
        "sheets": 0,
        "records": 0,
        "analyses": 0,
        "recap": True,
        "saveDisabled": False,
        "discardDisabled": False,
    }
    assert case["uploading"] == {
        "sheets": 0,
        "notices": 1,
        "uploads": 0,
        "records": 0,
        "analyses": 0,
    }
    assert case["after"] == {
        "notices": 0,
        "uploads": 1,
        "records": 1,
        "analyses": 1,
        "downloads": 1,
    }


def test_save_asks_again_after_settings_removed_the_runtime(flow) -> None:
    """After a take saved on the downloaded runtime, Settings' Remove takes the
    agreement with it: the next take's Save opens the consent sheet and saves
    nothing, and nothing downloads until the person answers."""
    case = flow["runtime_removed_asks_again_at_save"]
    assert case["firstTake"] == {"records": 1, "analyses": 1}
    assert case["afterRemove"] == {"sheet": True, "records": 1, "analyses": 1}
    assert case["downloads"] == 1


def test_save_after_an_update_downloads_it_without_asking(flow) -> None:
    """A device that stores an earlier release's runtime agreed to the analyzer
    with that download: Save shows the download's notice without the sheet, and
    the take is saved once the update is installed."""
    case = flow["earlier_runtime_updates_without_asking"]
    assert case["updating"] == {
        "sheet": False,
        "notices": [["progress", "Downloading the analyzer", "0 of 320 KB", []]],
        "records": 0,
        "analyses": 0,
        "downloads": 1,
    }
    assert case["finished"] == {"notices": [], "records": 1, "analyses": 1}


def test_save_with_the_runtime_installed_does_not_ask(flow) -> None:
    assert flow["installed_runtime_saves_without_asking"] == {
        "sheet": False,
        "records": 1,
        "analyses": 1,
    }


def test_saved_recordings_without_the_runtime_wait_for_the_download_save_asks_for(flow) -> None:
    """With recordings on the device (a backup restore) and no runtime, opening
    Practice asks nothing: it offers free practice and, under the picker, the
    download. Start begins the take without asking. Save asks; "Not now" builds
    nothing and saves nothing; agreeing builds the list from the saved
    recording once the download finishes, which takes the offer away, and
    saves the take."""
    case = flow["saved_recordings_wait_for_the_download_save_asks_for"]
    assert case["opened"] == {"sheet": False, "libraries": [], "exercises": 0, "offer": OFFER}
    assert case["started"] == {"sheets": 0, "clients": 1}
    assert case["saveAsked"] == {"sheets": 1, "records": 0, "analyses": 0}
    assert case["declined"] == {
        "sheet": False,
        "libraries": [],
        "exercises": 0,
        "records": 0,
        "analyses": 0,
    }
    assert case["agreed"] == {
        "libraries": [1],
        "exercises": 5,
        "offer": None,
        "records": 1,
        "analyses": 1,
    }


def test_the_picker_offers_the_download_the_exercise_list_waits_for(flow) -> None:
    """The picker's Download the analyzer asks with the consent sheet. A failed
    size read puts the error in the offer's caption and keeps the button
    focused; Not now keeps the offer with its button focused and builds
    nothing. After the download the list loads from the saved recording, the
    offer goes, and today's session entry takes its place and the focus."""
    case = flow["picker_offers_the_analyzer_download"]
    assert case["offered"] == OFFER
    assert case["failed"] == {
        "sheet": False,
        "offer": [
            "Couldn't get the analyzer's download size. Try again.",
            "Download the analyzer",
        ],
        "focused": True,
    }
    assert case["asked"] == {"title": "Download the analyzer to this browser?", "offer": OFFER}
    assert case["declined"] == {"sheet": False, "offer": OFFER, "focused": True, "libraries": []}
    assert case["downloading"] == {"notices": 1, "libraries": []}
    assert case["agreed"] == {
        "offer": None,
        "libraries": [1],
        "exercises": 5,
        "entry": "Today's session is ready: Higher pitch",
        "focused": True,
        "downloads": 1,
    }
