"""Home's row deletes: the undo bar, a refused or partial delete, and deletes
that race a reload (#347, #623, #906). Rendered by the home_practice harness."""

from __future__ import annotations

from tests.test_web.home_practice_harness import scenario_dom


def test_home_confirmed_recording_delete_removes_the_row_despite_failed_refresh(
    rendered_scenarios: dict[str, str],
) -> None:
    """A server-confirmed delete drops the row before the reconciling refresh,
    so a refresh that fails cannot leave the deleted row on screen (#347)."""
    dom = scenario_dom(rendered_scenarios, "home_delete_session.json")
    assert "gone.wav" not in dom
    assert "keep.wav" in dom
    assert "Couldn't delete" not in dom


def test_home_recording_delete_of_an_already_gone_session_succeeds(
    rendered_scenarios: dict[str, str],
) -> None:
    """A 404 on the recording delete means the session is already gone: the
    row leaves and no failure is shown."""
    dom = scenario_dom(rendered_scenarios, "home_delete_session_404.json")
    assert "gone.wav" not in dom
    assert "keep.wav" in dom
    assert "Couldn't delete" not in dom


def test_home_failed_recording_delete_keeps_the_row_and_shows_the_error(
    rendered_scenarios: dict[str, str],
) -> None:
    """A refused delete leaves the row in place and says so on the page, not
    only in the console."""
    dom = scenario_dom(rendered_scenarios, "home_delete_session_failure.json")
    assert "gone.wav" in dom
    assert "Couldn't delete the recording" in dom


def test_home_recording_delete_hides_the_row_before_it_is_sent(
    rendered_scenarios: dict[str, str],
) -> None:
    """While the undo bar is up the row is gone from the list and the delete
    has not been sent, so the refusing server shows no failure (#906)."""
    dom = scenario_dom(rendered_scenarios, "home_delete_session_pending.json")
    assert "gone.wav" not in dom
    assert "keep.wav" in dom
    assert "Couldn't delete" not in dom


def test_home_undo_restores_the_deleted_recording(
    rendered_scenarios: dict[str, str],
) -> None:
    """Undo puts the row back without sending the delete, and a reload after
    it still lists the recording (#906)."""
    dom = scenario_dom(rendered_scenarios, "home_delete_session_undo.json")
    assert "gone.wav" in dom
    assert "keep.wav" in dom
    assert "Couldn't delete" not in dom


def test_home_delete_during_a_reload_removes_the_row_at_once(
    rendered_scenarios: dict[str, str],
) -> None:
    """A delete confirmed while a reload is still waiting on the session list
    takes the row off the page straight away; no later repaint is needed
    (#623)."""
    dom = scenario_dom(rendered_scenarios, "home_delete_during_refresh.json")
    assert "gone.wav" not in dom
    assert "keep.wav" in dom


def test_home_delete_failure_during_a_reload_shows_the_error(
    rendered_scenarios: dict[str, str],
) -> None:
    """A delete refused while a reload is in flight shows its error on the
    page, and the reload finishing with unchanged lists keeps it there."""
    dom = scenario_dom(rendered_scenarios, "home_delete_failure_during_refresh.json")
    assert "gone.wav" in dom
    assert "Couldn't delete the recording" in dom


def test_home_linked_practice_delete_removes_record_and_session(
    rendered_scenarios: dict[str, str],
) -> None:
    """Deleting a linked practice row deletes the record, then its session
    (the harness answers both DELETEs), and neither the practice row nor the
    bare session row remains, even though the reconciling refresh fails."""
    dom = scenario_dom(rendered_scenarios, "home_delete_practice_linked.json")
    assert "Linked humming" not in dom
    assert "linked-take.wav" not in dom
    assert dom.count('class="row-rec') == 1


def test_home_practice_delete_hides_internal_errors_behind_its_own_copy(
    rendered_scenarios: dict[str, str],
) -> None:
    """When something after a confirmed practice delete throws, Home shows
    its own delete copy and never the internal error text."""
    dom = scenario_dom(rendered_scenarios, "home_delete_practice_internal_error.json")
    assert "Couldn't delete the practice entry — try again." in dom
    assert "internal rail detail" not in dom
    assert "Linked humming" not in dom


def test_home_partial_practice_delete_resurfaces_the_session_row(
    rendered_scenarios: dict[str, str],
) -> None:
    """When the record delete succeeds but its session delete fails, the
    practice row leaves, the surviving session comes back as its own
    recording row (with its own delete), and the partial failure is shown."""
    dom = scenario_dom(rendered_scenarios, "home_delete_practice_partial.json")
    assert "Linked humming" not in dom
    assert "linked-take.wav" in dom
    assert 'aria-label="Delete linked-take.wav"' in dom
    assert "Removed the practice entry, but its full analysis" in dom


def test_home_stale_session_load_cannot_restore_a_deleted_row(
    rendered_scenarios: dict[str, str],
) -> None:
    """A session-list load that was in flight during a delete answers with the
    pre-delete list; the deleted row stays gone, including after a later
    click repaints Home."""
    dom = scenario_dom(rendered_scenarios, "home_delete_during_stale_load.json")
    assert "gone.wav" not in dom
    assert "keep.wav" in dom


def test_home_deleting_the_similarity_reference_drops_the_similarity_chart(
    rendered_scenarios: dict[str, str],
) -> None:
    """Deleting the recording the similarity series is measured against
    removes the series, so the trend stops offering the Similarity metric (the
    unpruned fixture, home_similarity.json, shows it)."""
    dom = scenario_dom(rendered_scenarios, "home_delete_similarity_reference.json")
    assert "baseline.wav" not in dom
    assert ">Similarity</button>" not in dom
    shown = scenario_dom(rendered_scenarios, "home_similarity.json")
    assert (
        '<button aria-pressed="true" class="va-seg__btn" type="button">Similarity</button>' in shown
    )


def test_home_failed_analysis_delete_hides_the_row_before_it_is_sent(
    rendered_scenarios: dict[str, str],
) -> None:
    """A failed analysis's row leaves while the undo bar is up, as a recording's
    does, and the refusing server shows no failure because nothing was sent."""
    dom = scenario_dom(rendered_scenarios, "home_delete_failed_pending.json")
    assert 'data-failed-id="e1"' not in dom
    assert "Couldn't delete" not in dom


def test_home_undo_restores_the_deleted_failed_analysis(
    rendered_scenarios: dict[str, str],
) -> None:
    """Undo puts the failed analysis back with its Try again, and a reload after
    it still lists it."""
    dom = scenario_dom(rendered_scenarios, "home_delete_failed_undo.json")
    start = dom.index('data-failed-id="e1"')
    row = dom[start : start + 4000]
    assert "The connection to the analyzer dropped." in row
    assert 'aria-label="Delete kitchen-test.wav"' in row
    assert "Couldn't delete" not in dom
