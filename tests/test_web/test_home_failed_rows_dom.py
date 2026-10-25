"""Home's failed rows: failed uploads, failed analyses the server keeps, Try
again, and the list Notice (#907). Rendered by the home_practice harness."""

from __future__ import annotations

import re

from tests.test_web.home_practice_harness import scenario_dom


def test_home_counts_a_failed_upload_as_a_row_not_as_analyzing(
    rendered_scenarios: dict[str, str],
) -> None:
    """One upload's analysis failed and one is running: the header says one
    is analyzing, the live region counts only the running upload, and the
    failed row stays with its error and Try again (the server kept the
    recording, so there is nothing to dismiss)."""
    dom = scenario_dom(rendered_scenarios, "home_upload_failed_beside_running.json")
    assert "1 analyzing" in dom
    assert re.search(r'id="recordings-status"[^>]*>1 recording, updated', dom)
    start = dom.index('data-inflight="job-bad"')
    row = dom[start : dom.index('data-inflight="', start + 1)]
    assert "Could not decode audio." in row
    assert "Couldn't finish" in row
    assert 'aria-label="Try again bad.wav"' in row
    assert 'data-inflight="job-ok"' in dom
    assert 'aria-label="Dismiss ' not in dom


def test_home_dismissing_a_failed_upload_removes_its_row(
    rendered_scenarios: dict[str, str],
) -> None:
    """An upload that failed before the server stored it has no job to try
    again; Dismiss removes its row."""
    dom = scenario_dom(rendered_scenarios, "home_upload_failed_dismissed.json")
    assert 'data-inflight="pending-bad.wav' not in dom
    assert "bad.wav" not in dom
    assert 'data-inflight="job-ok"' in dom
    assert "1 analyzing" in dom


def test_home_shows_an_upload_that_failed_during_a_reload(
    rendered_scenarios: dict[str, str],
) -> None:
    """The analysis fails while a reload holds back repaints and the reload
    finds the same lists; the failed row and the count still reach the screen."""
    dom = scenario_dom(rendered_scenarios, "home_upload_failed_during_refresh.json")
    assert "1 analyzing" in dom
    assert "Could not decode audio." in dom
    assert 'aria-label="Try again bad.wav"' in dom


def test_home_dismisses_a_failed_upload_while_a_reload_is_in_flight(
    rendered_scenarios: dict[str, str],
) -> None:
    dom = scenario_dom(rendered_scenarios, "home_upload_dismissed_during_refresh.json")
    assert "bad.wav" not in dom
    assert 'data-inflight="job-ok"' in dom


def _row(dom: str, attr: str) -> str:
    """The serialized row that starts at `attr`, up to the next row."""
    start = dom.index(attr)
    end = dom.find('class="row-rec', start)
    return dom[start : end if end != -1 else len(dom)]


def _notice(dom: str) -> str:
    start = dom.index("data-list-notice")
    return dom[start : dom.index("</aside>", start)]


def test_home_shows_a_failed_analysis_from_the_server_with_try_again(
    rendered_scenarios: dict[str, str],
) -> None:
    """A failure the server kept (from an earlier visit or a reload) is a row
    on Home with its state, its reason and Try again; no Notice repeats it."""
    dom = scenario_dom(rendered_scenarios, "home_failed_from_server.json")
    row = _row(dom, 'data-failed-id="e1"')
    assert "kitchen-test.wav" in row
    assert "Couldn't finish" in row
    assert "The connection to the analyzer dropped." in row
    assert '<button aria-label="Try again kitchen-test.wav"' in row
    assert ">Try again</button>" in row
    assert 'aria-label="Delete kitchen-test.wav"' in row
    assert '<p class="list-notice-text"></p>' in dom
    # A failed analysis is not a recording, so the live region counts none.
    assert re.search(r'id="recordings-status"[^>]*>0 recordings, updated', dom)


def test_home_try_again_reanalyzes_the_job_and_shows_it_queued(
    rendered_scenarios: dict[str, str],
) -> None:
    """Try again POSTs /jobs/e1/analyze (the scenario route answers it; an
    unrouted POST fails the harness) and the failed row becomes a Queued row
    followed like an upload."""
    dom = scenario_dom(rendered_scenarios, "home_failed_try_again.json")
    assert 'data-failed-id="e1"' not in dom
    row = _row(dom, 'data-inflight="e1"')
    assert 'data-row-state="queued"' in row
    assert "kitchen-test.wav" in row
    assert ">Queued<" in row


def test_home_batch_summary_counts_the_failures_once_all_files_end(
    rendered_scenarios: dict[str, str],
) -> None:
    dom = scenario_dom(rendered_scenarios, "home_batch_summary.json")
    notice = _notice(dom)
    assert 'role="status"' in notice
    assert ">2 of 3 analyzed. 1 couldn't finish.</p>" in notice
    assert ">Show</button>" in notice
    assert ">Try again</button>" in notice
    assert 'aria-label="Dismiss this notice"' in notice
    # The failed file keeps its own row; the finished ones left the in-flight list.
    assert "Could not decode audio." in _row(dom, 'data-inflight="job-c"')
    assert 'data-inflight="job-a"' not in dom
    assert 'data-inflight="job-b"' not in dom


def test_home_notice_names_a_failure_whose_row_the_list_does_not_show(
    rendered_scenarios: dict[str, str],
) -> None:
    """A failure that appears on a reload, older than the six rows Home shows,
    gets one Notice with Show it; the live region names it once."""
    dom = scenario_dom(rendered_scenarios, "home_failure_offscreen.json")
    assert 'data-failed-id="e-old"' not in dom
    notice = _notice(dom)
    assert ">old-take.wav couldn't be analyzed.</p>" in notice
    assert ">Show it</button>" in notice
    assert re.search(
        r'id="recordings-status"[^>]*>old-take.wav couldn\'t be analyzed. 7 recordings, updated',
        dom,
    )


def test_home_show_it_reveals_the_failed_row_and_clears_the_notice(
    rendered_scenarios: dict[str, str],
) -> None:
    dom = scenario_dom(rendered_scenarios, "home_failure_offscreen_shown.json")
    row = _row(dom, 'data-failed-id="e-old"')
    assert '<button aria-label="Try again old-take.wav"' in row
    assert '<p class="list-notice-text"></p>' in dom
    assert "Show fewer" in dom
