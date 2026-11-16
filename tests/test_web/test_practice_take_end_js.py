"""A take's end is one outcome (#1414), driven through jsdom.

``tests/web_golden/practice_flow_take_end_cases.mjs`` boots the real Practice surface. Two cases
run the real realtime client (``practice_live_client.mjs``): a save that finishes after the
finalization limit or after a reported failure gives its held job to the recap already open. The
third starts a take in a hidden tab.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.xdist_group(name="practice_flow")


def test_a_save_finishing_after_the_limit_gives_its_job_to_the_open_recap(flow) -> None:
    case = flow["save_after_the_limit_reaches_the_open_recap"]
    assert case["limit"] == {
        "status": "Final analysis did not finish. Check Recordings before recording again.",
        "recap": True,
        "player": False,
    }
    assert case["late"] == {"status": "Not saved yet.", "recap": True, "player": True}
    assert case["ends"] == 1
    assert case["submitted"] == [["job-late"]]


def test_a_save_finishing_after_a_reported_failure_gives_its_job_to_the_open_recap(flow) -> None:
    case = flow["save_after_a_failure_reaches_the_open_recap"]
    assert case["failed"] == {"status": "Live analysis stopped.", "recap": True, "player": False}
    assert case["late"] == {"status": "Not saved yet.", "recap": True, "player": True}
    assert case["ends"] == 1
    assert case["submitted"] == [["job-after"]]


def test_a_start_in_a_hidden_tab_cancels_before_the_microphone_opens(flow) -> None:
    case = flow["start_in_a_hidden_tab_cancels_the_startup"]
    assert case == {
        "starts": [0],
        "status": "Practice take cancelled.",
        "startDisabled": False,
        "recapShown": False,
    }
