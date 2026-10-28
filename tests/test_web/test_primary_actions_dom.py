"""One primary action per screen, read from the Home and Practice render harness.

Each test renders a scenario through ``tests/web_golden/home_render.mjs`` (see
``test_home_practice_dom.py``) and collects every shown control styled as primary
(``btn-amber`` or ``va-btn--primary``), leaving out controls inside a hidden ancestor.
"""

from __future__ import annotations

from html.parser import HTMLParser

import pytest

from tests.test_web.home_practice_harness import scenario_dom

pytestmark = pytest.mark.xdist_group(name="home_practice_dom")


_VOID = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "source",
    "track",
    "wbr",
}


class _PrimaryActions(HTMLParser):
    """Collect the text of every shown primary (``btn-amber``, ``va-btn--primary``) control,
    leaving out controls inside a hidden ancestor."""

    def __init__(self) -> None:
        super().__init__()
        self._open: list[tuple[str, list[str]]] = []
        self._hidden: list[bool] = []
        self.labels: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr = dict(attrs)
        style = (attr.get("style") or "").replace(" ", "")
        shown = "hidden" not in attr and "display:none" not in style and not any(self._hidden)
        primary = {"btn-amber", "va-btn--primary"} & set((attr.get("class") or "").split())
        if tag in ("a", "button") and shown and primary:
            self._open.append((tag, []))
        if tag not in _VOID:
            self._hidden.append(not shown)

    def handle_endtag(self, tag: str) -> None:
        if tag not in _VOID and self._hidden:
            self._hidden.pop()
        if self._open and self._open[-1][0] == tag:
            self.labels.append(" ".join("".join(self._open.pop()[1]).split()))

    def handle_data(self, data: str) -> None:
        if self._open:
            self._open[-1][1].append(data)


def _primary_actions(dom: str) -> list[str]:
    parser = _PrimaryActions()
    parser.feed(dom)
    return parser.labels


@pytest.mark.parametrize(
    "scenario", ["home_populated.json", "home_linked.json", "home_capped.json"]
)
def test_home_offers_one_primary_action(rendered_scenarios: dict[str, str], scenario: str) -> None:
    """The Next card's Start practice is Home's one primary action; recording rows'
    Open in Studio and the practice links beside them are secondary."""
    dom = scenario_dom(rendered_scenarios, scenario)
    assert "Open in Studio" in dom, "the scenario renders a row action"
    assert _primary_actions(dom) == ["Start practice"]


def test_practice_recap_makes_save_the_only_primary_action(
    rendered_scenarios: dict[str, str],
) -> None:
    """While a take's recap waits for Save or Discard, Save is the one primary
    action; the transport's Start drops to secondary."""
    dom = scenario_dom(rendered_scenarios, "practice_summary.json")
    assert _primary_actions(dom) == ["Save and analyze"]


def test_practice_no_voice_leaves_try_again_on_the_circle_as_the_only_action(
    rendered_scenarios: dict[str, str],
) -> None:
    """A take that heard no voice ends in a notice whose Back to exercises is
    quiet and the hidden recap's buttons drop out, so the transport circle,
    reading Try again, is the one primary action."""
    dom = scenario_dom(rendered_scenarios, "practice_no_voice.json")
    assert _primary_actions(dom) == []
    assert '<span class="va-transport__label">Try again</span>' in dom
