"""Behavior tests for the saved take's notice in Practice, through jsdom.

``tests/web_golden/practice_saved_notice.mjs`` boots the real Practice surface, saves a
take and feeds its analysis's job events to the notice at the top of the column: its
kind, title, caption, bar and actions at each step, where its actions go, and what
Start says while the analysis runs. The exhaustion and probe outcomes are in
``test_practice_watcher_js.py``.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.test_web.practice_flow_harness import run_harness

pytestmark = pytest.mark.xdist_group(name="practice_saved_notice")

# The saved take's notice right after Save, as "kind | title | caption".
QUEUED = "progress | Analyzing your take | Waiting for the analyzer, step 1 of 4"


@pytest.fixture(scope="module")
def saved() -> dict[str, Any]:
    """Run every harness case once and return {case: observations}."""
    return run_harness("practice_saved_notice.mjs")


def test_the_saved_notice_walks_the_analysis_to_its_reading(saved) -> None:
    """After Save the notice says the analysis is queued, then its step and bar,
    then that the reading is ready, and Open in Recordings goes to that recording's reading. A
    failure is the error notice. Dismiss and Start take the notice off the page."""
    case = saved["save_notice_walk"]
    actions = ["Open in Recordings", "Dismiss"]
    assert case["steps"] == {
        "queued": {"summary": QUEUED, "bar": 0, "actions": actions},
        "transcribing": {
            "summary": "progress | Analyzing your take | Transcribing, step 2 of 4",
            "bar": 35,
            "actions": actions,
        },
        "analyzing": {
            "summary": "progress | Analyzing your take | Analyzing, step 3 of 4",
            "bar": 70,
            "actions": actions,
        },
        "done": {
            "summary": "finished | The full reading is ready | ",
            "bar": None,
            "actions": actions,
        },
    }
    assert case["progressTarget"] == "#recordings/job-7"
    assert case["doneTarget"] == "#recordings/job-7"
    assert case["sameNode"] is True
    assert case["afterDismiss"] is None
    assert case["failed"] == {
        "summary": "error | The full analysis failed | Your practice summary is saved.",
        "bar": None,
        "actions": actions,
    }
    assert case["failedTarget"] == "#recordings/job-8"
    assert case["afterStart"] is None


def test_start_can_open_the_next_take_while_the_installed_app_analyzes(saved) -> None:
    """Job phases read as steps until Start. The completed reading stays off the active take."""
    case = saved["save_follows_analysis"]
    assert case["notes"] == [
        QUEUED,
        QUEUED,
        "progress | Analyzing your take | Starting the analyzer, step 1 of 4",
        "progress | Analyzing your take | Analyzing, step 3 of 4",
    ]
    assert case["waiting"] == "Requesting microphone…"
    assert case["afterStart"] is None
    assert case["afterDone"] is None
