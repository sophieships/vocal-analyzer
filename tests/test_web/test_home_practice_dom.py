"""DOM render tests for the Home and Practice surfaces.

Sibling to ``test_dom_golden.py`` (the analyzer dashboard golden). Where
that test pins one fixed renderer's whole-DOM snapshot, this one drives a
scenario-driven jsdom harness (``tests/web_golden/home_render.mjs``) that
boots the same shell, seeds the boot-time fetch bodies from a JSON
scenario, and serializes a target surface (``#home-view`` or
``#practice-view``).

Each test seeds a scenario that forces one branch and asserts what that
branch renders. The Home list has its own tests in test_home_list_dom.py,
deletes in test_home_delete_dom.py and failed analyses in
test_home_failed_rows_dom.py; the headline, standings and Next card are in
test_home_standings_dom.py, and the trend in test_home_trend_dom.py.
"""

from __future__ import annotations

import re
from html.parser import HTMLParser
from typing import ClassVar

import pytest

from tests.test_web.home_practice_harness import scenario_dom

pytestmark = pytest.mark.xdist_group(name="home_practice_dom")


def test_home_revisit_with_unchanged_data_keeps_the_painted_content(
    rendered_scenarios: dict[str, str],
) -> None:
    """Leaving Home and coming back with nothing changed does not rebuild the
    surface (the harness checks the content node is the same one)."""
    dom = scenario_dom(rendered_scenarios, "home_revisit_unchanged.json")
    assert "Linked humming" in dom


def test_home_revisit_repaints_after_a_resonance_unit_change(
    rendered_scenarios: dict[str, str],
) -> None:
    """Switching the resonance unit to cm in Settings while away makes the
    returning Home repaint (the harness checks it did) with cm values."""
    dom = scenario_dom(rendered_scenarios, "home_revisit_after_unit_change.json")
    start = dom.index('<div class="va-standing" data-metric="resonance">')
    cell = dom[start : dom.index('data-metric="expressiveness"', start)]
    assert '<span class="bs-value">14.0 cm</span>' in cell


def test_home_shows_only_a_loading_state_until_preferences_answer(
    rendered_scenarios: dict[str, str],
) -> None:
    """Until the preferences read answers, Home shows a skeleton of its
    standings, chart and rows, announced once as loading, and none of its content."""
    dom = scenario_dom(rendered_scenarios, "home_loading.json")
    assert '<div class="va-skeleton" role="status">' in dom
    assert '<span class="sr-only">Loading your progress</span>' in dom
    assert dom.count('class="va-skeleton__standing"') == 3
    assert dom.count('class="va-skeleton__chart"') == 1
    assert "data-block=" not in dom


def test_home_view_is_marked_settled_after_the_first_paint(
    rendered_scenarios: dict[str, str],
) -> None:
    """Once the entrance animation has had time to play, Home marks its view
    settled (the stylesheet then skips the entrance on later repaints); right
    after the first paint it is not yet settled."""
    assert scenario_dom(rendered_scenarios, "home_settled.json").startswith(
        '<div class="settled" id="home-view">'
    )
    assert scenario_dom(rendered_scenarios, "home_linked.json").startswith(
        '<div class="" id="home-view">'
    )


class _ShownAlerts(HTMLParser):
    """Collect the text of every ``role="alert"`` element no ancestor hides."""

    _VOID: ClassVar[frozenset[str]] = frozenset(
        {"area", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "wbr"}
    )

    def __init__(self) -> None:
        super().__init__()
        self._stack: list[tuple[str, bool, list[str] | None]] = []
        self.texts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self._VOID:
            return
        attr = dict(attrs)
        hidden = (
            bool(self._stack and self._stack[-1][1])
            or "hidden" in attr
            or "hidden" in (attr.get("class") or "").split()
        )
        collect = [] if attr.get("role") == "alert" and not hidden else None
        self._stack.append((tag, hidden, collect))

    def handle_endtag(self, tag: str) -> None:
        if not self._stack or self._stack[-1][0] != tag:
            return
        _, _, collect = self._stack.pop()
        if collect is not None:
            self.texts.append(" ".join("".join(collect).split()))

    def handle_data(self, data: str) -> None:
        for _, _, collect in self._stack:
            if collect is not None:
                collect.append(data)


def _shown_alerts(dom: str) -> list[str]:
    parser = _ShownAlerts()
    parser.feed(dom)
    return parser.texts


def test_home_failed_layout_save_shows_the_server_reason(
    rendered_scenarios: dict[str, str],
) -> None:
    """A refused Customize save tells the user why, in a part of the page they
    can see, and keeps the edit open so they can retry or cancel."""
    dom = scenario_dom(rendered_scenarios, "home_layout_save_failure.json")
    assert _shown_alerts(dom) == ["Couldn't save the layout: Layout names an unknown block."]
    assert re.search(r"<button[^>]*>\s*Cancel\s*</button>", dom)


def test_exercise_recap_uses_exercise_band_and_adherence(rendered_scenarios):
    html = rendered_scenarios["practice_exercise_saved.json"]
    assert re.search(
        r'<p class="va-stat__label">On the contour</p>\s*'
        r'<p class="va-stat__value va-num">100 %</p>\s*'
        r'<p class="va-stat__caption">within 18 Hz of the path</p>',
        html,
    )
    assert '<p class="va-caption">This exercise\'s target, about 132\u2013238 Hz</p>' in html


def test_uncalibrated_resonance_recap_has_no_band_score(rendered_scenarios):
    """The take runs with a profile resonance band loaded, so this also pins
    that arming the unscored resonance exercise drops it: the take carries no
    resonance band, no in-band % and no adherence."""
    html = rendered_scenarios["practice_uncalibrated.json"]
    assert "This exercise is not scored" in html
    assert ">On the contour<" not in html
    assert ">Time in your band<" not in html
    assert "% live resonance in the target band" not in html
