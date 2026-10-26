"""DOM render tests for the Practice recap's ear-first rating.

``tests/web_golden/home_render.mjs`` drives practice.ts finishSession for each scenario under
``tests/fixtures/web/home_practice`` and serializes ``#practice-view``. These tests assert the
listen-back player, the 1-5 self-rating and the numbers it holds back until the rating or Skip
rating shows them.
"""

from __future__ import annotations

import re

import pytest

from tests.test_web.home_practice_harness import scenario_dom

pytestmark = pytest.mark.xdist_group(name="home_practice_dom")


def test_practice_recap_is_ear_first_with_listen_back_and_gated_numbers(
    rendered_scenarios: dict[str, str],
) -> None:
    """The redesigned recap leads with the ear: a listen-back player for the
    held take, a 1-5 self-rating, and the objective numbers blurred until the
    user shows them with "Show results" or "Skip rating".

    The scenario seeds a held take (heldJobId) and two prior Pitch Glide records
    averaging 70% in band; the take reads 100% in band, so the delta caption
    reports the gain. The numbers block still carries the `blurred` gate class
    and is inert, so assistive technology cannot read it either (unrated in
    the render), proving the ear-first reveal.
    """
    dom = scenario_dom(rendered_scenarios, "practice_recap_earfirst.json")
    assert 'data-block="summary"' in dom, "recap block missing"
    # Listen-back player for the held take.
    assert "Listen back first" in dom, "listen-back player missing for a held take"
    assert "<audio" in dom, "recap audio element missing"
    assert "/jobs/held-abc123/audio" in dom, "audio not pointed at the held take"
    # Ear-first self-rating with the numbers gated behind the `blurred` class.
    assert "by ear — before the numbers" in dom, "self-rating prompt missing"
    assert dom.count('class="rate-dot"') == 5, "self-rating dots missing"
    assert re.search(r'<div class="recap-numbers blurred[^"]*"[^>]* inert=""', dom), (
        "numbers should stay blurred and inert until rated"
    )
    assert re.search(r"<button[^>]*>Skip rating</button>", dom), "Skip rating button missing"
    show = re.search(r"<button[^>]*>Show results</button>", dom)
    assert show is not None and "disabled" in show.group(0), "Show results enabled before a pick"
    # The veiled block carries no number yet: no stat cells and no comparison line.
    numbers = re.search(
        r'<div class="recap-numbers[^>]*>(.*?)</div>\s*<div class="w-full">', dom, re.S
    )
    assert numbers is not None, "numbers block missing"
    assert "%" not in numbers.group(1) and "average" not in numbers.group(1), (
        "the veiled numbers block carries a number before the rating"
    )
    # Skip rating shows the delta vs the recent average (100% take vs a 70% average = +30).
    revealed = scenario_dom(rendered_scenarios, "practice_recap_earfirst_revealed.json")
    assert "Up 30 points from your recent 70% average." in revealed, "recap delta caption wrong"


def test_practice_self_rating_is_one_named_radio_group(
    rendered_scenarios: dict[str, str],
) -> None:
    """The five self-rating dots are radios sharing one name inside a fieldset whose
    legend asks the question, so assistive technology reads one single choice, and
    each radio is named "<n> of 5", the end radios with the scale's end words. None is
    checked on a fresh recap."""
    dom = scenario_dom(rendered_scenarios, "practice_recap_earfirst.json")
    fieldset = re.search(r"<fieldset[^>]*>(.*?)</fieldset>", dom, re.S)
    assert fieldset is not None, "self-rating group missing"
    group = fieldset.group(1)
    legend = re.search(r"<legend[^>]*>(.*?)</legend>", group)
    assert legend is not None
    assert legend.group(1) == "How close did that sound to the voice you're building?"
    radios = re.findall(r"<input[^>]*>", group)
    assert len(radios) == 5
    names = ["1 of 5, not yet", "2 of 5", "3 of 5", "4 of 5", "5 of 5, close"]
    for name, radio in zip(names, radios, strict=True):
        assert 'type="radio"' in radio and 'name="self-rating"' in radio
        assert f'aria-label="{name}"' in radio
        assert "checked" not in radio and "disabled" not in radio
