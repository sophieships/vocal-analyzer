"""DOM render tests for the Practice recap's ear-first rating.

``tests/web_golden/surface_render.mjs`` drives practice.ts finishSession for each scenario under
``tests/fixtures/web/surfaces`` and serializes ``#practice-view``. These tests assert the
listen-back player, the 1-5 rating and the numbers it keeps out of the page until the rating or
Skip to the numbers shows them.
"""

from __future__ import annotations

import re

import pytest

from tests.test_web.surface_harness import scenario_dom

pytestmark = pytest.mark.xdist_group(name="surface_dom")


def _transport_actions(dom: str) -> list[tuple[str, str]]:
    """Return the (kind, label) of each button in the transport's recap actions."""
    transport = re.search(r'<div class="va-transport"[^>]*data-recap="".*', dom, re.S)
    assert transport is not None, "the transport is not in its recap state"
    actions = re.search(
        r'class="[^"]*va-transport__actions"[^>]*>(.*?)</div>', transport.group(0), re.S
    )
    assert actions is not None, "the recap's actions are not in the transport"
    return re.findall(
        r'<button class="va-btn va-btn--(\w+)" type="button">([^<]*)</button>', actions.group(1)
    )


def test_practice_recap_is_ear_first_with_listen_back_and_no_numbers_in_the_page(
    rendered_scenarios: dict[str, str],
) -> None:
    """The recap leads with the ear: a listen-back player for the held take,
    a 1-5 rating, and none of the take's numbers in the page until the rating
    or "Skip to the numbers" shows them. Discard and Save sit in the transport.

    The scenario seeds a held take (heldJobId) and two prior Pitch Glide records,
    the newer at a 150 Hz median under the 165-255 Hz band; the take's median is
    inside it, so once shown the comparison says it moved into the band."""
    dom = scenario_dom(rendered_scenarios, "practice_recap_earfirst.json")
    recap = re.search(r'<section[^>]*data-block="summary".*?</section>', dom, re.S)
    assert recap is not None, "recap block missing"
    recap_html = recap.group(0)
    assert '<p class="va-recap__take">Pitch Glide take, 0:45</p>' in recap_html
    assert '<audio preload="none" src="/api/v1/jobs/held-abc123/audio"></audio>' in recap_html
    assert 'aria-label="Play the take"' in recap_html
    assert "Your ear goes first. The numbers follow once you've rated." in recap_html
    assert re.search(
        r'<button class="va-btn va-btn--quiet" type="button">Skip to the numbers</button>',
        recap_html,
    )
    # Before the rating the recap holds no number with a unit, no Stat cell and no comparison.
    assert not re.search(r"\d\s*(Hz|%)", recap_html), (
        "a number from the take is in the page before the rating"
    )
    assert "va-stat" not in recap_html and "va-delta" not in recap_html
    # Discard and Save are both Secondary until the rating; Play is the only filled control.
    assert _transport_actions(dom) == [
        ("secondary", "Discard"),
        ("secondary", "Save and analyze"),
    ]
    # Skip to the numbers shows them, with the comparison against the 150 Hz take.
    revealed = scenario_dom(rendered_scenarios, "practice_recap_earfirst_revealed.json")
    assert re.search(
        r'<p class="va-delta va-delta--inside">\s*<span aria-hidden="true" '
        r'class="va-delta__glyph"></span>\s*<span>Into your band since last time</span>',
        revealed,
    )
    assert "Skip to the numbers" not in revealed
    assert _transport_actions(revealed) == [
        ("secondary", "Discard"),
        ("primary", "Save and analyze"),
    ]


def test_practice_rating_is_one_named_radio_group(
    rendered_scenarios: dict[str, str],
) -> None:
    """The five rating options are radios sharing one name inside a radiogroup
    labelled by the question and described by its caption, so assistive
    technology reads one single choice, and each radio is named "<n> of 5", the
    end radios with the scale's end words. None is checked on a fresh recap."""
    dom = scenario_dom(rendered_scenarios, "practice_recap_earfirst.json")
    group = re.search(
        r'<div aria-describedby="([^"]+)" aria-labelledby="([^"]+)" class="va-rating" '
        r'role="radiogroup">(.*?)</div>\s*<p class="va-caption">',
        dom,
        re.S,
    )
    assert group is not None, "rating group missing"
    described, labelled, body = group.groups()
    assert re.search(
        rf'<h3 class="va-rating__question" id="{labelled}">'
        r"How close did that sound to the voice you're building\?</h3>",
        body,
    )
    assert re.search(
        rf'<p class="va-rating__caption" id="{described}">'
        r"Go with your first impression after listening\.</p>",
        body,
    )
    radios = re.findall(r"<input[^>]*>", body)
    assert len(radios) == 5
    names = ["1 of 5, Far from it", "2 of 5", "3 of 5", "4 of 5", "5 of 5, Very close"]
    radio_name = re.search(r'name="([^"]+)"', radios[0]).group(1)
    for name, radio in zip(names, radios, strict=True):
        assert 'type="radio"' in radio and f'name="{radio_name}"' in radio
        assert f'aria-label="{name}"' in radio
        assert "checked" not in radio and "disabled" not in radio
    assert '<div aria-hidden="true" class="va-rating__ends">' in body
