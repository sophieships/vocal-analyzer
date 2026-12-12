"""Start and Save work on a fresh device with no analyzer package."""

import pytest

pytestmark = pytest.mark.xdist_group(name="practice_flow")


def test_start_begins_the_take_without_the_analyzer(flow) -> None:
    """The live gauges need no analyzer: Start begins the take without reading
    the download size or downloading anything."""
    assert flow["start_needs_no_analyzer"] == {
        "sheet": False,
        "clients": 1,
        "checks": 0,
        "downloads": 0,
    }


def test_bundled_save_runs_once_without_asking_or_downloading(flow) -> None:
    assert flow["bundled_save"] == {
        "sheet": False,
        "checks": 0,
        "downloads": 0,
        "records": 1,
        "analyses": 1,
    }


def test_failed_exercise_list_offers_try_again_and_recovers_focus(flow) -> None:
    assert flow["failed_exercises_can_retry"] == {
        "failed": {
            "retryHidden": False,
            "retryLabel": "Try again",
            "sessionHidden": True,
        },
        "attempts": 2,
        "retryHiddenAfter": True,
        "sessionHiddenAfter": False,
        "focusedSessionEntry": True,
    }
