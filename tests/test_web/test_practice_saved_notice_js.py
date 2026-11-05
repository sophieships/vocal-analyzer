"""Behaviour tests for the saved take's notice in Practice, through jsdom.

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
    then that the reading is ready, and Open goes to that recording's reading. A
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
            "actions": ["Open", "Dismiss"],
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


def test_the_saved_notice_follows_the_analysis_job_events(saved) -> None:
    """The browser build's phases, loading included, read as steps; Start takes the
    notice off the page and a done after it brings nothing back."""
    case = saved["save_follows_analysis"]
    assert case["browser"]["notes"] == [
        QUEUED,
        QUEUED,
        "progress | Analyzing your take | Starting the analyzer, step 1 of 4",
        "progress | Analyzing your take | Analyzing, step 3 of 4",
    ]
    assert case["browser"]["noticeAfterDone"] is None
    assert case["failed"]["notice"] == (
        "error | The full analysis failed | Your practice summary is saved."
    )


def test_start_during_the_analysis_says_the_take_waits_for_it(saved) -> None:
    """In the browser build live capture shares the acoustic worker with the
    analysis, so a Start pressed while it runs waits for it and says so,
    including through the client's own startup hints. Once the analysis
    has ended, or on the native server, Start says nothing about waiting."""
    wait = " The take will start when the running analysis finishes."
    browser = saved["save_follows_analysis"]["browser"]
    assert browser["waiting"] == "Requesting microphone…" + wait
    assert browser["clientHint"] == "Requesting microphone..." + wait
    assert browser["started"] == "The clock starts when you speak."
    assert browser["afterDoneStart"] == "Requesting microphone…"
    assert saved["save_follows_analysis"]["failed"]["startStatus"] == "Requesting microphone…"
    native = saved["save_follows_analysis"]["http"]
    assert native["waiting"] == "Requesting microphone…"
    assert native["clientHint"] == "Requesting microphone..."
