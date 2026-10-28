"""Home's failed rows and its Notices (#907, #913): failed uploads, failed analyses the server
keeps, Try again, the batch summary and a failure out of view. Rendered by the home_practice
harness."""

from __future__ import annotations

import re

from tests.test_web.home_practice_harness import list_rows, notices, scenario_dom, surface


def _list(dom: str) -> str:
    return dom[dom.index('data-block="recordings"') :]


def _status(dom: str) -> str:
    found = re.search(r'id="recordings-status"[^>]*>([^<]*)</p>', dom)
    assert found is not None
    return found.group(1)


def _controls(dom: str, attr: str, value: str) -> list[str]:
    return next(r.controls for r in surface(dom) if r.attrs.get(attr) == value)


def test_home_counts_a_failed_upload_as_a_row_not_as_a_recording(
    rendered_scenarios: dict[str, str],
) -> None:
    """One upload's analysis failed and one waits: the failed row keeps its reason and Try again
    (the server kept the recording, so there is nothing to dismiss), and the live region counts
    only the waiting upload."""
    dom = _list(scenario_dom(rendered_scenarios, "home_upload_failed_beside_running.json"))
    assert list_rows(dom) == [
        ("queued", "good.wav", "Queued"),
        ("failed", "bad.wav", "Couldn't finish Could not decode audio."),
    ]
    assert _controls(dom, "data-errored-id", "job-bad") == [
        "Try again bad.wav",
        "More actions for bad.wav",
    ]
    assert _status(dom) == "1 recording, updated 04:00"


def test_home_dismissing_a_failed_upload_removes_its_row(
    rendered_scenarios: dict[str, str],
) -> None:
    """An upload that failed before the server stored it has no job to try again; Dismiss
    removes its row."""
    dom = _list(scenario_dom(rendered_scenarios, "home_upload_failed_dismissed.json"))
    assert list_rows(dom) == [("queued", "good.wav", "Queued")]


def test_home_shows_an_upload_that_failed_during_a_reload(
    rendered_scenarios: dict[str, str],
) -> None:
    """The analysis fails while a reload holds back repaints and the reload finds the same lists;
    the failed row still reaches the screen and the live region names it."""
    dom = _list(scenario_dom(rendered_scenarios, "home_upload_failed_during_refresh.json"))
    assert list_rows(dom) == [
        ("queued", "good.wav", "Queued"),
        ("failed", "bad.wav", "Couldn't finish Could not decode audio."),
    ]
    assert _status(dom) == "bad.wav couldn't be analyzed. 1 recording, updated 04:00"


def test_home_dismisses_a_failed_upload_while_a_reload_is_in_flight(
    rendered_scenarios: dict[str, str],
) -> None:
    dom = _list(scenario_dom(rendered_scenarios, "home_upload_dismissed_during_refresh.json"))
    assert list_rows(dom) == [("queued", "good.wav", "Queued")]


def test_home_shows_a_failed_analysis_from_the_server_with_try_again(
    rendered_scenarios: dict[str, str],
) -> None:
    """A failure the server kept is a row with its state, its reason and Try again; no Notice
    repeats it, and the live region counts no recording."""
    dom = _list(scenario_dom(rendered_scenarios, "home_failed_from_server.json"))
    assert list_rows(dom) == [
        ("failed", "kitchen-test.wav", "Couldn't finish The connection to the analyzer dropped.")
    ]
    assert _controls(dom, "data-errored-id", "e1") == [
        "Try again kitchen-test.wav",
        "More actions for kitchen-test.wav",
    ]
    assert re.search(
        r'<button aria-label="Try again kitchen-test.wav" class="va-btn va-btn--secondary', dom
    )
    assert notices(dom) == []
    assert _status(dom) == "0 recordings, updated 04:00"


def test_home_try_again_reanalyzes_the_job_and_shows_it_queued(
    rendered_scenarios: dict[str, str],
) -> None:
    """Try again POSTs /jobs/e1/analyze (the scenario route answers it; an unrouted POST fails the
    harness) and the failed row becomes a Queued row followed like an upload."""
    dom = _list(scenario_dom(rendered_scenarios, "home_failed_try_again.json"))
    assert list_rows(dom) == [("queued", "kitchen-test.wav", "Queued")]
    assert 'data-errored-id="e1"' not in dom


def test_home_batch_summary_counts_the_failures_once_all_files_end(
    rendered_scenarios: dict[str, str],
) -> None:
    """When the last of three files ends, one Notice sums up the batch with Try again for the
    failed file and Dismiss; the failed file keeps its row and the finished ones leave."""
    dom = _list(scenario_dom(rendered_scenarios, "home_batch_summary.json"))
    assert [(n.part("title"), n.controls) for n in notices(dom)] == [
        ("2 of 3 analyzed. 1 couldn't finish.", ["Try again", "Dismiss"])
    ]
    assert '<section class="va-notice va-notice--warning" role="status">' in dom
    assert list_rows(dom) == [("failed", "c.wav", "Couldn't finish Could not decode audio.")]


def test_home_notice_names_a_failure_whose_row_the_list_does_not_show(
    rendered_scenarios: dict[str, str],
) -> None:
    """A failure that appears on a reload, older than the eight entries Home shows, gets one error
    Notice with its reason, Try again and Delete, and no row."""
    dom = _list(scenario_dom(rendered_scenarios, "home_failure_offscreen.json"))
    assert [(n.part("title"), n.part("caption"), n.controls) for n in notices(dom)] == [
        (
            "old-take.wav couldn't be analyzed",
            "The connection to the analyzer dropped.",
            ["Try again", "Delete"],
        )
    ]
    assert '<section class="va-notice va-notice--error" role="alert">' in dom
    assert re.search(
        r'<button class="va-btn va-btn--secondary va-btn--dense" type="button">'
        r"Delete</button>",
        dom,
    )
    assert 'data-errored-id="e-old"' not in dom
    assert len(list_rows(dom)) == 8
