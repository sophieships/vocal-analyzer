"""Home's row deletes: the Undo bar in the row's place, a refused or partial delete, and deletes
that race a reload (#347, #623, #906, #1081). Rendered by the home_practice harness."""

from __future__ import annotations

import re

from tests.test_web.home_practice_harness import list_rows, notices, scenario_dom, surface


def _names(dom: str) -> list[str]:
    return [name for _, name, _ in list_rows(dom[dom.index('data-block="recordings"') :])]


def _notice_titles(dom: str) -> list[str]:
    return [n.part("title") for n in notices(dom)]


def _focused(dom: str) -> str:
    found = re.search(r"<p data-harness-focus=\"\">([^<]*)</p>", dom)
    assert found is not None
    return found.group(1)


def test_home_delete_turns_the_row_into_the_undo_bar_in_its_place(
    rendered_scenarios: dict[str, str],
) -> None:
    """Delete from ⋯ puts the Undo bar where the row was, between its neighbours, and moves focus
    to Undo."""
    dom = scenario_dom(rendered_scenarios, "home_delete_in_row.json")
    blocks = surface(dom[dom.index('data-block="recordings"') :])
    assert [(b.kind, b.part("name")) for b in blocks if not b.hidden] == [
        ("row", "first.wav"),
        ("undo", ""),
        ("row", "last.wav"),
    ]
    assert re.search(
        r'<div class="va-undo-slot" role="listitem">\s*<div class="va-undo va-undo--row"', dom
    )
    assert _focused(dom) == "Undo"


def test_home_undo_puts_the_row_back_in_its_place_and_focus_on_it(
    rendered_scenarios: dict[str, str],
) -> None:
    dom = scenario_dom(rendered_scenarios, "home_delete_in_row_undo.json")
    assert _names(dom) == ["first.wav", "gone.wav", "last.wav"]
    assert _focused(dom) == "gone.wav13 Jan, 0:32"


def test_home_undo_bar_closing_moves_focus_to_the_next_row(
    rendered_scenarios: dict[str, str],
) -> None:
    """When the 8 s run out the delete is sent (the route answers 204) and focus moves to the row
    now in the deleted row's place."""
    dom = scenario_dom(rendered_scenarios, "home_delete_in_row_expire.json")
    assert _names(dom) == ["first.wav", "last.wav"]
    assert _focused(dom) == "last.wav12 Jan, 0:32"


def test_home_confirmed_recording_delete_removes_the_row_despite_failed_refresh(
    rendered_scenarios: dict[str, str],
) -> None:
    """A server-confirmed delete drops the row before the reconciling refresh,
    so a refresh that fails cannot leave the deleted row on screen (#347)."""
    dom = scenario_dom(rendered_scenarios, "home_delete_session.json")
    assert _names(dom) == ["keep.wav"]
    assert _notice_titles(dom) == []


def test_home_recording_delete_of_an_already_gone_session_succeeds(
    rendered_scenarios: dict[str, str],
) -> None:
    """A 404 on the recording delete means the session is already gone: the
    row leaves and no failure is shown."""
    dom = scenario_dom(rendered_scenarios, "home_delete_session_404.json")
    assert _names(dom) == ["keep.wav"]
    assert _notice_titles(dom) == []


def test_home_failed_recording_delete_keeps_the_row_and_shows_the_error(
    rendered_scenarios: dict[str, str],
) -> None:
    """A refused delete leaves the row in place and says so on the page, not
    only in the console."""
    dom = scenario_dom(rendered_scenarios, "home_delete_session_failure.json")
    assert _names(dom) == ["keep.wav", "gone.wav"]
    assert _notice_titles(dom) == ["Couldn't delete the recording — try again."]
    assert '<section class="va-notice va-notice--error" role="alert">' in dom


def test_home_recording_delete_hides_the_row_before_it_is_sent(
    rendered_scenarios: dict[str, str],
) -> None:
    """While the undo bar is up the row is gone from the list and the delete
    has not been sent, so the refusing server shows no failure (#906)."""
    dom = scenario_dom(rendered_scenarios, "home_delete_session_pending.json")
    assert _names(dom) == ["keep.wav"]
    assert _notice_titles(dom) == []


def test_home_undo_restores_the_deleted_recording(
    rendered_scenarios: dict[str, str],
) -> None:
    """Undo puts the row back without sending the delete, and a reload after
    it still lists the recording (#906)."""
    dom = scenario_dom(rendered_scenarios, "home_delete_session_undo.json")
    assert _names(dom) == ["keep.wav", "gone.wav"]
    assert _notice_titles(dom) == []


def test_home_delete_during_a_reload_removes_the_row_at_once(
    rendered_scenarios: dict[str, str],
) -> None:
    """A delete confirmed while a reload is still waiting on the session list
    takes the row off the page straight away; no later repaint is needed
    (#623)."""
    dom = scenario_dom(rendered_scenarios, "home_delete_during_refresh.json")
    assert _names(dom) == ["keep.wav"]


def test_home_delete_failure_during_a_reload_shows_the_error(
    rendered_scenarios: dict[str, str],
) -> None:
    """A delete refused while a reload is in flight shows its error on the
    page, and the reload finishing with unchanged lists keeps it there."""
    dom = scenario_dom(rendered_scenarios, "home_delete_failure_during_refresh.json")
    assert _names(dom) == ["keep.wav", "gone.wav"]
    assert _notice_titles(dom) == ["Couldn't delete the recording — try again."]


def test_home_linked_practice_delete_removes_record_and_session(
    rendered_scenarios: dict[str, str],
) -> None:
    """Deleting a linked practice row deletes the record, then its session
    (the harness answers both DELETEs), and neither the practice row nor the
    bare session row remains, even though the reconciling refresh fails."""
    dom = scenario_dom(rendered_scenarios, "home_delete_practice_linked.json")
    assert _names(dom) == ["keep.wav"]


def test_home_practice_delete_hides_internal_errors_behind_its_own_copy(
    rendered_scenarios: dict[str, str],
) -> None:
    """When something after a confirmed practice delete throws, Home shows
    its own delete copy and never the internal error text."""
    dom = scenario_dom(rendered_scenarios, "home_delete_practice_internal_error.json")
    assert _notice_titles(dom) == ["Couldn't delete the practice entry — try again."]
    assert "internal rail detail" not in dom
    assert _names(dom) == ["keep.wav"]


def test_home_partial_practice_delete_resurfaces_the_session_row(
    rendered_scenarios: dict[str, str],
) -> None:
    """When the record delete succeeds but its session delete fails, the
    practice row leaves, the surviving session comes back as its own
    recording row (with its own delete), and the partial failure is shown."""
    dom = scenario_dom(rendered_scenarios, "home_delete_practice_partial.json")
    assert _names(dom) == ["keep.wav", "linked-take.wav"]
    assert 'aria-label="More actions for linked-take.wav"' in dom
    assert _notice_titles(dom) == [
        "Removed the practice entry, but its full analysis couldn't be deleted — try again from"
        " its own row."
    ]


def test_home_stale_session_load_cannot_restore_a_deleted_row(
    rendered_scenarios: dict[str, str],
) -> None:
    """A session-list load that was in flight during a delete answers with the
    pre-delete list; the deleted row stays gone, including after a later
    click repaints Home."""
    dom = scenario_dom(rendered_scenarios, "home_delete_during_stale_load.json")
    assert _names(dom) == ["keep.wav"]


def test_home_deleting_the_similarity_reference_drops_the_similarity_chart(
    rendered_scenarios: dict[str, str],
) -> None:
    """Deleting the recording the similarity series is measured against
    removes the series, so the trend stops offering the Similarity metric (the
    unpruned fixture, home_similarity.json, shows it)."""
    dom = scenario_dom(rendered_scenarios, "home_delete_similarity_reference.json")
    assert _names(dom) == ["latest.wav", "middle.wav"]
    assert ">Similarity</button>" not in dom
    shown = scenario_dom(rendered_scenarios, "home_similarity.json")
    assert (
        '<button aria-pressed="true" class="va-seg__btn" type="button">Similarity</button>' in shown
    )


def test_home_failed_analysis_delete_puts_the_undo_bar_in_its_row(
    rendered_scenarios: dict[str, str],
) -> None:
    """A failed analysis deletes as a recording does: its row becomes the Undo bar, and the
    refusing server shows no failure because nothing was sent."""
    dom = scenario_dom(rendered_scenarios, "home_delete_failed_pending.json")
    blocks = surface(dom[dom.index('data-block="recordings"') :])
    assert [b.kind for b in blocks if not b.hidden] == ["undo"]
    assert _notice_titles(dom) == []


def test_home_undo_restores_the_failed_analysis_still_failed(
    rendered_scenarios: dict[str, str],
) -> None:
    """Undo puts the failed analysis back with its reason and Try again, and a reload after it
    still lists it."""
    dom = scenario_dom(rendered_scenarios, "home_delete_failed_undo.json")
    assert list_rows(dom[dom.index('data-block="recordings"') :]) == [
        ("failed", "kitchen-test.wav", "Couldn't finish The connection to the analyzer dropped.")
    ]
    assert 'aria-label="Try again kitchen-test.wav"' in dom
    assert _notice_titles(dom) == []


def test_home_deleting_the_headline_recording_moves_the_headline_to_the_next(
    rendered_scenarios: dict[str, str],
) -> None:
    """The headline is about the newest recording left once the one it named is deleted."""
    dom = scenario_dom(rendered_scenarios, "home_delete_latest.json")
    assert re.findall(r"From [^<]*", dom) == ["From gone.wav on 13 Jan."]
    assert _names(dom) == ["gone.wav", "last.wav"]
