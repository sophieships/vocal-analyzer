"""Home tile captions with the served near margins (#905), rendered through
the scenario-driven jsdom harness (``tests/web_golden/home_render.mjs``).
"""

from __future__ import annotations

import pytest

from tests.test_web.home_practice_harness import scenario_dom

pytestmark = pytest.mark.xdist_group(name="home_practice_dom")


def test_home_tiles_word_near_margins_in_the_display_unit(
    rendered_scenarios: dict[str, str],
) -> None:
    """Tile captions classify in Hz and state side and distance in the shown unit.

    home_tile_near_margins.json: pitch 150 Hz is 15 Hz under 165-255 Hz,
    beyond the 1 ST reach, so it reads outside in amber. Resonance 1320 Hz is
    over 1175-1300 Hz but within 0.5 ST (to 1338 Hz), so it reads near, in
    plain text, and under vtl_cm it is 0.2 cm UNDER the 13.5-14.9 cm band.
    """
    dom = scenario_dom(rendered_scenarios, "home_tile_near_margins.json")
    strip_start = dom.index('data-block="standing_strip"')
    pitch = dom[strip_start : dom.index("formant disp.", strip_start)]
    assert '<span class="text-amber">15 Hz under your band</span>' in pitch
    start = dom.index("formant disp.")
    cell = dom[start : dom.index("Expressiveness", start)]
    assert "<span>near your band, 0.2 cm under</span>" in cell
    assert "over" not in cell, "the cm caption must not keep the Hz side"
