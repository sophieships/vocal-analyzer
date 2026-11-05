"""Behavioral jsdom test for the Practice saved-analysis watcher.

Sibling to ``test_practice_recap_dom.py`` (which snapshots static surface DOM)
and ``test_job_events_js.py`` (which unit-tests the shared SSE watcher). This
one is *event-driven*: it boots the real Practice surface in jsdom via
``tests/web_golden/practice_watcher.mjs``, forces the saved-analysis SSE
stream to exhaust its reconnects, and drives the upload queue's status probe
after the lost stream to each outcome, asserting the saved take's notice the user
actually sees.

Because the assertions are on the rendered notice (not a string grep of the
source), a logic inversion regresses the suite: swapping ``showReady`` and
``showFailed`` flips the ``ready`` and ``failed`` cases below.

Covered (the #408 follow-up gaps):
    - the direct SSE terminal path (the common case): a live `done`/`error`
      frame drives the notice via the watcher's own onDone/onError wiring.
    - exhaustion -> probe outcomes: ready (done) / failed (error) /
      still running (followed again, then the refresh hint on a second loss) /
      non-404 HTTP error / probe-error (network failure).
    - the status-probe timeout: a hung probe resolves to a terminal notice
      instead of staying on "checking…" forever.
    - a 404 probe: the job is gone/expired -> an accurate terminal notice, not
      the refresh hint.
    - the superseded-watcher guard, for both an exhausted prior take and a
      still-live one (Recordings keeps following the live one on its one
      stream): a superseded take's late "done" cannot overwrite the current
      take's notice.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.xdist_group(name="practice_watcher")

REPO_ROOT = Path(__file__).resolve().parents[2]
HARNESS_DIR = REPO_ROOT / "tests" / "web_golden"
HARNESS_ENTRYPOINT = HARNESS_DIR / "practice_watcher.mjs"
HARNESS_NODE_MODULES = HARNESS_DIR / "node_modules"

# The saved take's notice for each branch, as "kind | title | caption". Kept here so
# the test pins the user-visible copy — a swapped or reworded outcome fails.
READY = "finished | The full reading is ready | "
FAILED = "error | The full analysis failed | Your practice summary is saved."
NEEDS_REFRESH = (
    "warning | Couldn't check the full analysis | "
    "Your practice summary is saved. "
    "After a reload, Recordings lists the take once its analysis ends."
)
GONE = "warning | The full analysis is no longer available | Your practice summary is saved."
CHECKING = "progress | Analyzing your take | Checking how the analysis is going…"
TRANSCRIBING = "progress | Analyzing your take | Transcribing, step 2 of 4"


def _require_runtime() -> None:
    """Require node + jsdom; skip locally, fail loudly under CI.

    Mirrors ``test_practice_recap_dom.py``: locally the test skips cleanly when
    the contributor has not run ``make web-golden-install``; CI sets
    ``VOCAL_REQUIRE_GOLDEN=1`` so a missing runtime fails instead of silently
    passing.
    """
    require_failure = os.environ.get("VOCAL_REQUIRE_GOLDEN") == "1"

    def _skip_or_fail(message: str) -> None:
        if require_failure:
            raise AssertionError(
                f"VOCAL_REQUIRE_GOLDEN=1 but {message}. CI must install "
                "node and run 'make web-golden-install' before pytest."
            )
        pytest.skip(message)

    if shutil.which("node") is None:
        _skip_or_fail("node is required for the Practice watcher DOM test")
    if not HARNESS_NODE_MODULES.exists():
        _skip_or_fail(
            "tests/web_golden/node_modules is missing — "
            "run 'make web-golden-install' to install jsdom"
        )


@pytest.fixture(scope="module")
def outcomes() -> dict[str, object]:
    """Run the watcher harness once and return {case: the resulting notice}."""
    _require_runtime()
    proc = subprocess.run(
        ["node", str(HARNESS_ENTRYPOINT)],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        timeout=120,
        check=False,
    )
    if proc.returncode != 0 or proc.stderr.strip():
        raise AssertionError(
            "practice_watcher harness failed "
            f"(rc={proc.returncode}).\n--- stdout ---\n{proc.stdout}\n"
            f"--- stderr ---\n{proc.stderr}"
        )
    return json.loads(proc.stdout)


def test_direct_sse_done_shows_analysis_ready(outcomes: dict[str, object]) -> None:
    """The common path: a live SSE `done` frame -> the finished notice via onDone.

    Reaches showReady through the watcher's own onDone wiring (not the probe),
    so a regression that dropped or rewired onDone is caught here.
    """
    assert outcomes["sse_done"] == READY


def test_direct_sse_error_shows_failed(outcomes: dict[str, object]) -> None:
    """A terminal SSE error frame -> the error notice via the onError wiring."""
    assert outcomes["sse_error"] == FAILED


def test_probe_ready_shows_analysis_ready(outcomes: dict[str, object]) -> None:
    """Exhaustion -> probe returns done -> the finished notice (showReady)."""
    assert outcomes["ready"] == READY


def test_probe_error_status_shows_failed(outcomes: dict[str, object]) -> None:
    """Exhaustion -> probe returns status=error -> the error notice (showFailed).

    Distinct from the ``ready`` case: swapping showReady/showFailed makes both
    this and test_probe_ready_shows_analysis_ready fail — the behavioral guard.
    """
    assert outcomes["failed"] == FAILED


def test_probe_still_running_follows_the_job_again_then_shows_needs_refresh(
    outcomes: dict[str, object],
) -> None:
    """A still-running job is followed again on a second stream and the notice shows
    its step from the status; a second loss with the job still running is the refresh hint."""
    assert outcomes["still_running"] == {
        "reconnected": {
            "notice": "progress | Analyzing your take | Analyzing, step 3 of 4",
            "streams": 2,
            "firstClosed": True,
        },
        "after": NEEDS_REFRESH,
    }


def test_probe_non_404_http_error_shows_needs_refresh(outcomes: dict[str, object]) -> None:
    """A non-404 error (e.g. 500) is a retryable hiccup -> the refresh hint,
    not the terminal 'gone' notice reserved for a 404."""
    assert outcomes["http_500"] == NEEDS_REFRESH
    assert outcomes["http_500"] != GONE


def test_probe_network_error_shows_needs_refresh(outcomes: dict[str, object]) -> None:
    """A rejected probe fetch degrades to the refresh hint, not a stuck notice."""
    assert outcomes["probe_error"] == NEEDS_REFRESH
    assert outcomes["probe_error"] != CHECKING


def test_probe_404_shows_gone(outcomes: dict[str, object]) -> None:
    """A 404 (job gone/expired) shows an accurate terminal notice, not refresh."""
    assert outcomes["gone_404"] == GONE
    assert outcomes["gone_404"] != NEEDS_REFRESH


def test_hung_probe_times_out_to_terminal_notice(outcomes: dict[str, object]) -> None:
    """While the probe runs the notice says it is checking; a hung probe reaches
    the timeout, and the deadline reports the refresh hint.
    """
    assert outcomes["hung_timeout"] == {"checking": CHECKING, "after": NEEDS_REFRESH}


def test_watchjob_transport_failure_degrades_to_refresh_hint(
    outcomes: dict[str, object],
) -> None:
    """An unavailable watcher transport tells the user to refresh the status."""
    assert outcomes["watchjob_failure"] == NEEDS_REFRESH


def test_ready_notice_survives_a_throwing_list_refresh(outcomes: dict[str, object]) -> None:
    """A post-ready library repaint failure must not replace the finished notice.

    showReady shows the notice, then pings the surfaces that list the take. That
    side-effect is swallowed-and-logged; without the guard its exception would
    bubble into the probe's catch and mislabel a ready analysis as needing a
    refresh.
    """
    assert outcomes["ready_throwing_refresh"] == READY
    assert outcomes["ready_throwing_refresh"] != NEEDS_REFRESH


def test_superseded_watcher_cannot_overwrite_current_notice(outcomes: dict[str, object]) -> None:
    """Take A's late "done" probe must not clobber take B's notice.

    Take A exhausts and its probe is in flight when take B's Save supersedes
    it. When A's probe finally resolves done, the per-take generation guard
    makes showReady a no-op — take B's notice survives, the only one shown.
    """
    assert outcomes["superseded"] == {"notice": TRANSCRIBING, "count": 1}


def test_superseded_live_take_keeps_its_stream_and_cannot_overwrite(
    outcomes: dict[str, object],
) -> None:
    """Take A is still streaming when take B's Save supersedes it. Recordings
    still lists A, so its one stream stays open until A's "done", which closes it;
    that late "done" must not overwrite take B's notice (generation guard).
    """
    result = outcomes["superseded_live"]
    assert result["openWhileRunning"] is True
    assert result["closedAfterDone"] is True
    assert result["notice"] == TRANSCRIBING, "take A's late done clobbered take B's notice"
