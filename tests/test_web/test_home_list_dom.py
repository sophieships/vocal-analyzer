"""Home's Recordings and practice list (#1081 item 6): its head, a List row in every state, practice
days, the eight-entry cap, its loading and error states, and the ⋯ menu's Delete while the server is
out of reach. Rendered by the home_practice harness; rows are read as (state, name, caption)."""

from __future__ import annotations

import re

import pytest

from tests.test_web.home_practice_harness import list_rows, notices, scenario_dom, surface

pytestmark = pytest.mark.xdist_group(name="home_practice_dom")


def _list(dom: str) -> str:
    """The list block onward: the headline names the latest recording too."""
    return dom[dom.index('data-block="recordings"') :]


def _row(dom: str, **attr: str):
    ((key, value),) = attr.items()
    key = "data-" + key.replace("_", "-")
    return next(row for row in surface(dom) if row.kind == "row" and row.attrs.get(key) == value)


def test_home_list_shows_a_row_in_every_state(rendered_scenarios: dict[str, str]) -> None:
    """Running uploads lead, then entries newest first: a practice day, a finished recording, a
    failed analysis and a cancelled one."""
    dom = _list(scenario_dom(rendered_scenarios, "home_list_row_states.json"))
    assert list_rows(dom) == [
        ("analyzing", "running.wav", "Measuring resonance"),
        ("queued", "waiting.wav", "Queued Waits for 1 other"),
        ("uploading", "sending.wav", "Uploading"),
        ("practice-day", "Glide", "Practice: today, 4 takes, 3:10, 83 % inside your band"),
        ("done", "morning-read.wav", "14 Jan, 0:32"),
        ("failed", "kitchen-test.wav", "Couldn't finish The connection to the analyzer dropped."),
        ("cancelled", "stopped-early.wav", "Not analyzed"),
    ]


def test_home_list_rows_carry_their_own_controls(rendered_scenarios: dict[str, str]) -> None:
    """Every saved entry has an always-visible ⋯ named for it; a failed analysis adds Try again, a
    cancelled one Analyze; a running one shows its progress and has no ⋯ (the server build has no
    Cancel); a finished recording opens from its row."""
    dom = _list(scenario_dom(rendered_scenarios, "home_list_row_states.json"))
    running = _row(dom, job_id="job-a")
    assert running.part("pct") == "38 %"
    assert running.controls == []
    assert '<i style="width:38%"></i>' in dom
    assert _row(dom, session_id="s1").controls == [
        "morning-read.wav 14 Jan, 0:32",
        "More actions for morning-read.wav",
    ]
    assert _row(dom, session_id="s1").part("num") == "180 Hz"
    assert _row(dom, errored_id="e-failed").controls == [
        "Try again kitchen-test.wav",
        "More actions for kitchen-test.wav",
    ]
    assert _row(dom, errored_id="e-cancelled").controls == [
        "Analyze stopped-early.wav",
        "More actions for stopped-early.wav",
    ]
    assert _row(dom, job_id="job-b").controls == []


def test_home_list_head_has_the_month_line_and_add_recordings(
    rendered_scenarios: dict[str, str],
) -> None:
    dom = _list(scenario_dom(rendered_scenarios, "home_list_row_states.json"))
    assert '<h2 class="va-section" id="home-list-title">Recordings and practice</h2>' in dom
    assert (
        '<p class="va-caption">This month: 1 recording, and practice on 1 day for 3 minutes.</p>'
        in dom
    )
    assert re.search(r'<button class="va-btn va-btn--secondary" type="button">\s*<svg', dom)
    assert re.search(r"</svg>\s*Add recordings\s*</button>", dom)
    assert '<span class="va-home-list__drop">or drop files anywhere</span>' in dom


def test_home_list_month_line_counts_one_recording_and_one_practice_day(
    rendered_scenarios: dict[str, str],
) -> None:
    dom = _list(scenario_dom(rendered_scenarios, "home_populated.json"))
    assert "This month: 1 recording, and practice on 1 day for 1 minute." in dom
    assert list_rows(dom) == [
        ("practice", "Humming glide", "Practice: 12 Jan, 0:45, 72 % inside your band"),
        ("done", "morning-read.wav", "10 Jan, 0:32"),
    ]


def test_home_list_long_names_stay_whole(rendered_scenarios: dict[str, str]) -> None:
    """Long names are kept in full (the row wraps them), and dates from another year carry it."""
    dom = _list(scenario_dom(rendered_scenarios, "home_long_meta.json"))
    assert list_rows(dom) == [
        (
            "practice",
            "Sustained vowel ladder with descending glides (long form)",
            "Practice: 19 Dec 2025, 73:02, 69 % inside your band",
        ),
        (
            "done",
            "morning-read-through-warmup-and-sustained-vowels-take-3.wav",
            "3 Nov 2025, 62:05",
        ),
    ]


def test_home_list_is_empty_on_a_first_visit(rendered_scenarios: dict[str, str]) -> None:
    dom = _list(scenario_dom(rendered_scenarios, "home_empty.json"))
    assert list_rows(dom) == []
    assert notices(dom) == []
    assert "This month" not in dom
    assert "See all" not in dom


def test_home_list_folds_a_linked_take_into_its_practice_row(
    rendered_scenarios: dict[str, str],
) -> None:
    """A take whose analysis is saved is one row, the practice row, and it opens in Studio."""
    dom = _list(scenario_dom(rendered_scenarios, "home_linked.json"))
    assert list_rows(dom) == [
        ("practice", "Linked humming", "Practice: 12 Jan, 0:45, 80 % inside your band")
    ]
    assert _row(dom, practice_id="prac-linked").controls == [
        "Linked humming Practice: 12 Jan, 0:45, 80 % inside your band",
        "More actions for Linked humming",
    ]


def test_home_list_shows_the_eight_newest_and_links_to_studio(
    rendered_scenarios: dict[str, str],
) -> None:
    """Past eight entries Home shows the newest eight and links to every recording in Studio
    (nine recordings and one failed analysis; practice takes are not Studio's)."""
    dom = _list(scenario_dom(rendered_scenarios, "home_list_see_all.json"))
    assert [name for _, name, _ in list_rows(dom)] == [
        "take-9.wav",
        "take-8.wav",
        "take-7.wav",
        "take-6.wav",
        "Glide",
        "take-5.wav",
        "take-4.wav",
        "take-3.wav",
    ]
    assert '<a class="va-link va-home-list__all" href="#studio">See all 10 in Studio</a>' in dom


def test_home_list_of_exactly_eight_has_no_studio_link(rendered_scenarios: dict[str, str]) -> None:
    dom = _list(scenario_dom(rendered_scenarios, "home_capped.json"))
    assert [name for _, name, _ in list_rows(dom)] == [
        "newest-session.wav",
        "Take 7",
        "newer-session.wav",
        "Take 5",
        "mid-session.wav",
        "Take 3",
        "oldest-session.wav",
        "Take 1",
    ]
    assert "See all" not in dom


def test_home_list_folds_a_days_takes_into_one_practice_day(
    rendered_scenarios: dict[str, str],
) -> None:
    dom = _list(scenario_dom(rendered_scenarios, "home_clustered.json"))
    assert list_rows(dom) == [
        ("practice-day", "Humming glide", "Practice: 12 Jan, 3 takes, 2:00, 70 % inside your band"),
        ("practice", "Humming glide", "Practice: 5 Jan, 0:30, 50 % inside your band"),
    ]
    assert 'aria-expanded="false"' in dom


def test_home_list_keeps_takes_under_different_goals_apart(
    rendered_scenarios: dict[str, str],
) -> None:
    """Same-day takes at 150 Hz fold only with takes under the same goal context (B-10, #954): the
    10:00 and 12:00 takes under 150-170 Hz are one practice day, the 11:00 take under 145-175 Hz
    its own row. 40 % and 60 % have a median of 50 %; two 40 s takes are 1:20."""
    dom = _list(scenario_dom(rendered_scenarios, "home_clustered_goal_contexts.json"))
    assert list_rows(dom) == [
        ("practice-day", "Chant", "Practice: 12 Jan, 2 takes, 1:20, 50 % inside your band"),
        ("practice", "Chant", "Practice: 12 Jan, 0:40, 90 % inside your band"),
    ]


def test_home_list_practice_day_opens_to_its_takes(rendered_scenarios: dict[str, str]) -> None:
    """Opened, a practice day lists its takes under it, newest first, each named by its place in the
    day with its own ⋯."""
    dom = _list(scenario_dom(rendered_scenarios, "home_list_practice_day_open.json"))
    assert list_rows(dom) == [
        ("practice-day", "Glide", "Practice: today, 4 takes, 3:10, 83 % inside your band"),
        ("practice", "Take 4", "0:40, 90 % inside your band"),
        ("practice", "Take 3", "0:40, 85 % inside your band"),
        ("practice", "Take 2", "1:00, 81 % inside your band"),
        ("practice", "Take 1", "0:50, 70 % inside your band"),
        ("done", "morning-read.wav", "14 Jan, 0:32"),
    ]
    assert 'aria-expanded="true"' in dom
    assert '<div aria-label="Glide takes" class="va-rows" role="list">' in dom
    assert _row(dom, practice_id="t2").controls == ["More actions for Glide, take 2"]


def test_home_list_reopens_practice_days_closed(rendered_scenarios: dict[str, str]) -> None:
    dom = _list(scenario_dom(rendered_scenarios, "home_clustered_revisit.json"))
    assert [state for state, _, _ in list_rows(dom)] == ["practice-day", "practice"]
    assert 'aria-expanded="true"' not in dom


def test_home_only_the_newest_overlapping_refresh_paints(
    rendered_scenarios: dict[str, str],
) -> None:
    """Of two overlapping reloads, the older one finishing first does not repaint Home (the harness
    checks the content node is unchanged); the newer one paints once, with the rows both fetched."""
    dom = _list(scenario_dom(rendered_scenarios, "home_overlapping_refreshes.json"))
    assert [name for _, name, _ in list_rows(dom)] == ["new.wav", "New humming", "first.wav"]


def test_home_list_unlinked_take_has_only_its_menu(rendered_scenarios: dict[str, str]) -> None:
    """A take without a saved analysis has nothing to open; its row offers only ⋯."""
    dom = _list(scenario_dom(rendered_scenarios, "home_clustered_expanded.json"))
    assert _row(dom, practice_id="g-b").controls == ["More actions for Humming glide, take 2"]


def test_home_linked_practice_row_opens_studio(rendered_scenarios: dict[str, str]) -> None:
    """Tapping a linked practice row leaves Home for the Studio route, which hides the Home view."""
    dom = scenario_dom(rendered_scenarios, "home_linked_open.json")
    assert dom.startswith('<div class="hidden" id="home-view">')


def test_home_reload_refreshes_sessions_and_practice_together(
    rendered_scenarios: dict[str, str],
) -> None:
    """A reload that brings a practice record's new session link and the session itself shows one
    linked practice row that opens in Studio, so reload refreshes both lists."""
    dom = _list(scenario_dom(rendered_scenarios, "home_reload_links_practice.json"))
    assert list_rows(dom) == [
        ("practice", "Linked humming", "Practice: 12 Jan, 0:45, 80 % inside your band")
    ]
    assert "Linked humming Practice: 12 Jan, 0:45, 80 % inside your band" in (
        _row(dom, practice_id="prac-linked").controls
    )


def test_home_take_without_exercise_reads_free_practice(rendered_scenarios: dict[str, str]) -> None:
    dom = _list(scenario_dom(rendered_scenarios, "home_free_practice.json"))
    assert list_rows(dom) == [
        ("practice", "Free practice", "Practice: 12 Jan, 0:45, 80 % inside your band")
    ]
    assert _row(dom, practice_id="free-1").controls == ["More actions for Free practice"]


_TAKE = "Practice: 12 Jan, 0:45, 80 % inside your band"


@pytest.mark.parametrize(
    ("scenario", "caption"),
    [
        ("home_practice_analyzing.json", _TAKE + " Analyzing"),
        ("home_practice_analysis_reconnect.json", _TAKE + " Analyzing"),
        ("home_practice_analysis_gone.json", _TAKE),
        ("home_practice_analysis_lost_during_reload.json", _TAKE),
    ],
)
def test_home_take_says_analyzing_while_its_analysis_runs(
    rendered_scenarios: dict[str, str], scenario: str, caption: str
) -> None:
    """A take whose analysis runs says Analyzing, also after its job stream dropped and a reload
    probed it again. A job the server no longer knows, or one cleared during a reload, says
    nothing."""
    dom = _list(scenario_dom(rendered_scenarios, scenario))
    assert list_rows(dom) == [("practice", "Pending humming", caption)]


def test_home_take_opens_in_studio_once_its_analysis_finishes(
    rendered_scenarios: dict[str, str],
) -> None:
    dom = _list(scenario_dom(rendered_scenarios, "home_practice_analysis_done.json"))
    assert _row(dom, practice_id="p-run").controls == [
        "Pending humming Practice: 12 Jan, 0:45, 80 % inside your band",
        "More actions for Pending humming",
    ]


def test_home_deleting_an_analyzing_take_closes_its_job_stream(
    rendered_scenarios: dict[str, str],
) -> None:
    """The harness fails the scenario if the take's job stream is still open."""
    dom = _list(scenario_dom(rendered_scenarios, "home_practice_analysis_deleted.json"))
    assert list_rows(dom) == []


def test_home_upload_progress_updates_its_row_in_place(rendered_scenarios: dict[str, str]) -> None:
    """A progress frame moves the row's bar and words; the rest of Home is not rebuilt (the harness
    checks the content node is unchanged)."""
    dom = _list(scenario_dom(rendered_scenarios, "home_upload_progress.json"))
    assert list_rows(dom) == [("analyzing", "take.wav", "extracting formants")]
    assert _row(dom, job_id="job-up").part("pct") == "30 %"
    assert '<i style="width:30%"></i>' in dom


def test_home_similarity_failure_keeps_the_list(rendered_scenarios: dict[str, str]) -> None:
    """The similarity trajectory is optional; a 500 from it is logged (the harness requires the
    warning) and the list still paints."""
    dom = _list(scenario_dom(rendered_scenarios, "home_similarity_failure.json"))
    assert list_rows(dom) == [("done", "still-listed.wav", "12 Jan, 0:45")]


def test_home_practice_refresh_failure_keeps_cached_rows(
    rendered_scenarios: dict[str, str],
) -> None:
    dom = _list(scenario_dom(rendered_scenarios, "home_practice_refresh_failure.json"))
    assert list_rows(dom) == [
        ("practice", "Kept humming", "Practice: 12 Jan, 0:45, 80 % inside your band")
    ]


def test_home_list_shows_skeleton_rows_while_it_loads(rendered_scenarios: dict[str, str]) -> None:
    """Three Skeleton rows announce the load once; no count is announced until the list answers."""
    dom = _list(scenario_dom(rendered_scenarios, "home_list_loading.json"))
    assert '<span class="sr-only">Loading your recordings</span>' in dom
    assert dom.count('<div aria-hidden="true" class="va-skeleton__row"></div>') == 3
    assert list_rows(dom) == []
    assert 'id="recordings-status"' not in dom


def test_home_list_that_failed_to_load_offers_try_again(rendered_scenarios: dict[str, str]) -> None:
    """On a first visit whose list fails, the list is an error Notice with Try again, and the
    headline that would summarize the list is not drawn."""
    full = scenario_dom(rendered_scenarios, "home_list_load_error.json")
    dom = _list(full)
    shown = notices(dom)
    assert [(n.part("title"), n.part("caption"), n.controls) for n in shown] == [
        ("Your recordings didn't load", "Your recordings are still saved.", ["Try again"])
    ]
    assert 'class="va-notice va-notice--error" role="alert"' in dom
    assert list_rows(dom) == []
    assert 'data-block="hero"' not in full


def test_home_list_try_again_loads_the_list(rendered_scenarios: dict[str, str]) -> None:
    dom = _list(scenario_dom(rendered_scenarios, "home_list_load_error_retry.json"))
    assert notices(dom) == []
    assert list_rows(dom) == [("done", "morning-read.wav", "14 Jan, 0:32")]


def test_home_delete_needs_the_server(rendered_scenarios: dict[str, str]) -> None:
    """While the server build is offline, the row's ⋯ menu shows Delete disabled with the reason."""
    dom = scenario_dom(rendered_scenarios, "home_delete_offline.json")
    sheet = dom[dom.index('role="dialog"') :]
    item = re.search(
        r'<button class="va-menu-item"( disabled="")? type="button">(.*?)</button>', sheet, re.S
    )
    assert item is not None
    assert item.group(1) == ' disabled=""'
    assert re.sub(r"<[^>]+>|\s+", " ", item.group(2)).split() == [
        "Delete",
        "recording",
        "needs",
        "the",
        "server",
    ]


@pytest.mark.parametrize("scenario", ["home_standings_all_inside.json", "home_list_coding_on.json"])
def test_home_list_words_are_the_same_with_gender_coding_on_and_off(
    rendered_scenarios: dict[str, str], scenario: str
) -> None:
    """The rows name the user's own band, with gender coding off and on."""
    dom = _list(scenario_dom(rendered_scenarios, scenario))
    assert list_rows(dom) == [
        ("done", "inside-2.wav", "14 Jan, 0:30"),
        ("done", "inside-1.wav", "7 Jan, 0:30"),
    ]
    assert dom.count('<span class="sr-only">, inside your band</span>') == 2
    assert "feminine" not in dom
    assert "masculine" not in dom
