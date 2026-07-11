"""Behavioral jsdom test for the Practice saved-analysis watcher.

Sibling to ``test_home_practice_dom.py`` (which snapshots static surface DOM)
and ``test_job_events_js.py`` (which unit-tests the shared SSE watcher). This
one is *event-driven*: it boots the real Practice surface in jsdom via
``tests/web_golden/practice_watcher.mjs``, forces the saved-analysis SSE
stream to exhaust its reconnects, and drives the post-exhaustion probe to each
terminal outcome — asserting the saved-note text the user actually sees.

Because the assertions are on the rendered note (not a string grep of the
source), a logic inversion regresses the suite: swapping ``showReady`` and
``showFailed`` flips the ``ready`` and ``failed`` cases below.

Covered (the #408 follow-up gaps):
    - exhaustion -> probe outcomes: ready (done) / failed (error) /
      needs-refresh (still running) / probe-error (network failure).
    - the AbortController timeout: a hung probe resolves to a terminal note
      instead of staying on "checking…" forever.
    - a 404 probe: the job is gone/expired -> an accurate terminal note, not
      the "refresh Home or Studio" hint.
    - the superseded-watcher guard: take A's late "done" probe cannot overwrite
      take B's note after a new Save supersedes it.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
HARNESS_DIR = REPO_ROOT / "tests" / "web_golden"
HARNESS_ENTRYPOINT = HARNESS_DIR / "practice_watcher.mjs"
HARNESS_NODE_MODULES = HARNESS_DIR / "node_modules"

# The exact note strings watchSavedAnalysis writes. Kept here so the test pins
# the user-visible copy for each branch — a swapped or reworded outcome fails.
READY = "Saved — the full analysis is ready. "
FAILED = "Saved the summary — the full analysis failed. "
NEEDS_REFRESH = "Saved — refresh Home or Studio to check the full analysis status. "
GONE = "Saved the summary — the full analysis is no longer available. "
CHECKING = "Saved — checking the full analysis status. "


def _require_runtime() -> None:
    """Require node + jsdom; skip locally, fail loudly under CI.

    Mirrors ``test_home_practice_dom.py``: locally the test skips cleanly when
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
def outcomes() -> dict[str, str]:
    """Run the watcher harness once and return {case: resulting note text}."""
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


def test_probe_ready_shows_analysis_ready(outcomes: dict[str, str]) -> None:
    """Exhaustion -> probe returns done -> the ready note (showReady)."""
    assert outcomes["ready"] == READY


def test_probe_error_status_shows_failed(outcomes: dict[str, str]) -> None:
    """Exhaustion -> probe returns status=error -> the failed note (showFailed).

    Distinct from the ``ready`` case: swapping showReady/showFailed makes both
    this and test_probe_ready_shows_analysis_ready fail — the behavioral guard.
    """
    assert outcomes["failed"] == FAILED


def test_probe_still_running_shows_needs_refresh(outcomes: dict[str, str]) -> None:
    """A still-running job (queued/analyzing) -> the refresh hint."""
    assert outcomes["needs_refresh"] == NEEDS_REFRESH


def test_probe_network_error_shows_needs_refresh(outcomes: dict[str, str]) -> None:
    """A rejected probe fetch degrades to the refresh hint, not a stuck note."""
    assert outcomes["probe_error"] == NEEDS_REFRESH
    assert outcomes["probe_error"] != CHECKING


def test_probe_404_shows_gone(outcomes: dict[str, str]) -> None:
    """A 404 (job gone/expired) shows an accurate terminal note, not refresh."""
    assert outcomes["gone_404"] == GONE
    assert outcomes["gone_404"] != NEEDS_REFRESH


def test_hung_probe_times_out_to_terminal_note(outcomes: dict[str, str]) -> None:
    """A hung probe is aborted by the timeout and lands on a terminal note.

    Without the AbortController the note would stay on "checking…" forever;
    the timeout fires, the fetch rejects (AbortError), and the catch degrades
    to the refresh hint.
    """
    assert outcomes["hung_timeout"] == NEEDS_REFRESH
    assert outcomes["hung_timeout"] != CHECKING


def test_superseded_watcher_cannot_overwrite_current_note(outcomes: dict[str, str]) -> None:
    """Take A's late "done" probe must not clobber take B's note.

    Take A exhausts and its probe is in flight when take B's Save supersedes
    it. When A's probe finally resolves done, the per-take generation guard
    makes showReady a no-op — take B's note survives.
    """
    assert outcomes["superseded"] == "TAKE_B_RUNNING"
    assert outcomes["superseded"] != READY
