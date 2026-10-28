"""Home's headline, standings, provenance and Next card (HOME.md), rendered through the
scenario-driven jsdom harness (``tests/web_golden/home_render.mjs``).

The scenarios use the demo profile, 165-255 Hz, 1175-1300 Hz and 3.0-6.0 ST, with the served
near margins 1 ST, 0.5 ST and 0.5 ST. jsdom applies no stylesheet, so the phone layout (the
compact standing, the Next row, the footer switch) is checked in tests/e2e/phone-layout.spec.mjs.
"""

from __future__ import annotations

import html
import re

import pytest

from tests.test_web.home_practice_harness import scenario_dom

pytestmark = pytest.mark.xdist_group(name="home_practice_dom")


def _text(fragment: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment)).split())


def _hero(dom: str) -> str:
    start = dom.index('data-block="hero"')
    return dom[start : dom.index("data-block=", start + 1)]


def _standing(dom: str, metric: str) -> str:
    start = dom.index(f'<div class="va-standing" data-metric="{metric}">')
    ends = ('<div class="va-standing"', '<p class="va-deltas">', 'class="va-provenance"')
    return dom[start : min(end for end in (dom.find(e, start + 1) for e in ends) if end != -1)]


def _line(dom: str) -> tuple[str, list[tuple[str, bool, str]]]:
    """The phone's "Since last time" line: its text (without the serializer's indentation before
    punctuation), and each clause's kind, whether it has the glyph, and its words."""
    match = re.search(r'<p class="va-deltas">(.*?)</p>', dom, re.DOTALL)
    assert match is not None, "no Since last time line"
    clauses = re.findall(
        r'<span class="va-delta va-delta--(\w+)">\s*(<span [^>]*class="va-delta__glyph"></span>)?'
        r"\s*<span>([^<]*)</span>\s*</span>",
        match.group(1),
    )
    text = re.sub(r"\s+([;.])", r"\1", _text(match.group(1)))
    return text, [(kind, bool(glyph), words) for kind, glyph, words in clauses]


def _headline(dom: str) -> str:
    match = re.search(r'<h1 class="va-headline__title">([^<]*)</h1>', dom)
    assert match is not None, "no headline"
    return html.unescape(match.group(1))


def _next(dom: str) -> str:
    start = dom.index('<section class="va-next" data-block="suggested_focus">')
    return dom[start : dom.index("</section>", start)]


def test_headline_names_every_banded_metric_and_its_source(
    rendered_scenarios: dict[str, str],
) -> None:
    dom = scenario_dom(rendered_scenarios, "home_standings_history.json")
    assert _headline(dom) == (
        "Your pitch sat 21 Hz under your band; your resonance sat 46 Hz under your band; "
        "your expressiveness sat inside your band."
    )
    hero = _hero(dom)
    assert "<p>From reading-week-6.wav on " in hero
    customize = (
        '<button class="va-btn va-btn--quiet va-btn--dense" type="button">Customize</button>'
    )
    assert customize in hero


def test_headline_groups_metrics_that_share_a_status(rendered_scenarios: dict[str, str]) -> None:
    dom = scenario_dom(rendered_scenarios, "home_standings_all_inside.json")
    assert _headline(dom) == "Your pitch, resonance and expressiveness all sat inside your bands."


def test_standings_show_value_status_and_the_delta_since_last_time(
    rendered_scenarios: dict[str, str],
) -> None:
    """Pitch 123 -> 144 Hz is 42 -> 21 Hz under; resonance 1150 -> 1129 Hz is 25 -> 46 Hz
    under; expressiveness 2.5 -> 4.2 ST crosses into the band."""
    dom = scenario_dom(rendered_scenarios, "home_standings_history.json")
    pitch = _standing(dom, "pitch")
    assert '<span class="bs-label">Pitch</span>' in pitch
    assert '<span class="bs-value">144 Hz</span>' in pitch
    assert '<span class="va-status-pill" data-status="out">21 Hz under your band</span>' in pitch
    assert 'class="va-delta va-delta--toward"' in pitch
    assert "<span>21 Hz toward your band since last time</span>" in pitch

    resonance = _standing(dom, "resonance")
    assert '<span class="bs-value">1129 Hz</span>' in resonance
    assert '<span class="va-status-pill" data-status="out">46 Hz under your band</span>' in (
        resonance
    )
    assert 'class="va-delta va-delta--away"' in resonance
    assert "<span>21 Hz further from your band since last time</span>" in resonance

    expressiveness = _standing(dom, "expressiveness")
    assert '<span class="bs-value">4.2 ST</span>' in expressiveness
    assert 'class="va-delta va-delta--inside"' in expressiveness
    assert "<span>moved inside since last time</span>" in expressiveness


def test_a_phone_says_the_deltas_in_one_line_since_last_time(
    rendered_scenarios: dict[str, str],
) -> None:
    """The same deltas as under the standings, one clause each, with its kind's colour and glyph."""
    dom = scenario_dom(rendered_scenarios, "home_standings_history.json")
    assert _line(dom) == (
        "Since last time: pitch 21 Hz toward your band; resonance 21 Hz further from your band; "
        "expressiveness moved inside.",
        [
            ("toward", True, "pitch 21 Hz toward your band"),
            ("away", True, "resonance 21 Hz further from your band"),
            ("inside", True, "expressiveness moved inside"),
        ],
    )


def test_unchanged_distance_reads_steady(rendered_scenarios: dict[str, str]) -> None:
    dom = scenario_dom(rendered_scenarios, "home_standings_all_inside.json")
    for metric in ("pitch", "resonance", "expressiveness"):
        standing = _standing(dom, metric)
        assert 'class="va-delta va-delta--steady"' in standing, metric
        assert "<span>steady since last time</span>" in standing, metric
    assert _line(dom) == (
        "Since last time: pitch, resonance and expressiveness steady.",
        [("steady", True, "pitch, resonance and expressiveness steady")],
    )


def test_one_recording_hides_the_delta_and_says_when_direction_shows(
    rendered_scenarios: dict[str, str],
) -> None:
    hero = _hero(scenario_dom(rendered_scenarios, "home_standings_one.json"))
    assert "va-delta" not in hero
    assert '<p class="va-caption">Direction shows after your next recording.</p>' in hero


def test_tracking_only_states_values_without_bands_or_coloured_deltas(
    rendered_scenarios: dict[str, str],
) -> None:
    dom = scenario_dom(rendered_scenarios, "home_standings_tracking.json")
    assert _headline(dom) == "Your pitch was 223 Hz and your resonance 1129 Hz."
    hero = _hero(dom)
    assert "bs-band" not in hero
    assert "va-provenance" in hero and "Bands from your" not in hero
    pitch = _standing(dom, "pitch")
    assert '<p class="va-delta va-delta--plain">' in pitch
    assert "<span>11 Hz higher than last time</span>" in pitch
    assert "va-delta__glyph" not in pitch
    assert "<span>steady since last time</span>" in _standing(dom, "resonance")
    assert "<span>0.5 ST higher than last time</span>" in _standing(dom, "expressiveness")
    assert _line(dom) == (
        "Since last time: pitch 11 Hz higher; expressiveness 0.5 ST higher; resonance steady.",
        [
            ("plain", False, "pitch 11 Hz higher"),
            ("plain", False, "expressiveness 0.5 ST higher"),
            ("plain", False, "resonance steady"),
        ],
    )
    assert _text(_next(dom)) == (
        "Next Phrase — read a line 2 minutes. Read one line aloud. Start practice"
    )


def test_next_card_is_the_plan_for_the_metric_furthest_from_its_band(
    rendered_scenarios: dict[str, str],
) -> None:
    """Pitch is 21 Hz under 165 Hz (13 % of the edge), resonance 46 Hz under 1175 Hz (4 %),
    so the card is for pitch. The plan's stages sum to 540 s."""
    dom = scenario_dom(rendered_scenarios, "home_standings_history.json")
    card = _next(dom)
    assert _text(card) == (
        "Next Bright & steady 9 minutes, for pitch. For pitch, the one furthest from your band. "
        "Start practice"
    )
    assert 'aria-label="Start Bright &amp; steady"' in card
    assert dom.count('data-block="suggested_focus"') == 1


def test_next_card_with_every_metric_inside(rendered_scenarios: dict[str, str]) -> None:
    card = _next(scenario_dom(rendered_scenarios, "home_standings_all_inside.json"))
    assert _text(card) == (
        "Next Balanced & steady 9 minutes. Your last recording sat inside every band. "
        "Start practice"
    )


def test_start_is_the_only_practice_action_in_homes_content(
    rendered_scenarios: dict[str, str],
) -> None:
    dom = scenario_dom(rendered_scenarios, "home_standings_history.json")
    main = dom[dom.index("<main") : dom.index("</main>")]
    assert 'href="#practice"' not in main
    assert "Practice this" not in main and "Open practice" not in main


def test_provenance_names_the_profile_and_reference_ranges_when_coding_is_on(
    rendered_scenarios: dict[str, str],
) -> None:
    hero = _hero(scenario_dom(rendered_scenarios, "home_standings_history.json"))
    provenance = hero[hero.index('<div class="va-provenance">') :]
    assert _text(provenance).startswith(
        "Bands from your feminine reference profile. Change "
        "The grey steps are reference ranges — an overlay you turned on, not a verdict. "
        "Reference ranges"
    )
    assert '<a class="va-link" href="#settings">Change</a>' in provenance
    assert 'role="switch"' in provenance and 'aria-checked="true"' in provenance
    # Reference steps under pitch and resonance only: masculine, androgynous, feminine.
    assert _standing(hero, "pitch").count('class="bs-ref"') == 3
    assert _standing(hero, "resonance").count('class="bs-ref"') == 3
    assert "bs-underlay" not in _standing(hero, "expressiveness")


def test_provenance_names_no_profile_when_coding_is_off(rendered_scenarios: dict[str, str]) -> None:
    dom = scenario_dom(rendered_scenarios, "home_standings_all_inside.json")
    provenance = _hero(dom)[_hero(dom).index('<div class="va-provenance">') :]
    assert _text(provenance).startswith(
        "Bands from your reference profile. Change Reference ranges"
    )
    assert "verdict" not in provenance
    assert 'aria-checked="false"' in provenance
    assert "bs-underlay" not in dom


def test_the_reference_switch_also_sits_at_the_foot_of_home(
    rendered_scenarios: dict[str, str],
) -> None:
    dom = scenario_dom(rendered_scenarios, "home_standings_history.json")
    foot = dom[dom.index("va-references--foot") :]
    assert ">Reference ranges on Home</label>" in foot


@pytest.mark.parametrize(
    ("scenario", "caption"),
    [
        (
            "home_first_visit.json",
            "The range you're working toward for each, from your feminine reference profile. "
            "Change profile",
        ),
        (
            "home_first_visit_coding_off.json",
            "The range you're working toward for each. Change profile",
        ),
    ],
)
def test_first_visit_previews_your_bands(
    rendered_scenarios: dict[str, str],
    scenario: str,
    caption: str,
) -> None:
    hero = _hero(scenario_dom(rendered_scenarios, scenario))
    assert '<h2 class="va-empty__title">Start with one short recording.</h2>' in hero
    assert '<button class="va-btn va-btn--primary" type="button">Record a reading</button>' in hero
    assert '<h2 class="va-headline__bands">Your bands</h2>' in hero
    assert caption in _text(hero)
    assert hero.count('class="va-standing"') == 3
    assert hero.count('class="bs-band"') == 3
    assert "bs-dot" not in hero and "va-delta" not in hero


def test_first_visit_on_tracking_only_offers_a_profile_instead_of_bands(
    rendered_scenarios: dict[str, str],
) -> None:
    hero = _hero(scenario_dom(rendered_scenarios, "home_first_visit_tracking.json"))
    assert "No bands yet. Choose a profile" in _text(hero)
    assert "va-standing" not in hero


def test_first_visit_shows_no_next_card(rendered_scenarios: dict[str, str]) -> None:
    assert "va-next" not in scenario_dom(rendered_scenarios, "home_first_visit.json")


def test_deleting_the_headlines_recording_moves_it_to_the_previous_one(
    rendered_scenarios: dict[str, str],
) -> None:
    dom = scenario_dom(rendered_scenarios, "home_standings_source_deleted.json")
    assert _headline(dom) == (
        "Your pitch sat 42 Hz under your band; your resonance sat near your band, 25 Hz under; "
        "your expressiveness sat near your band, 0.5 ST under."
    )
    hero = _hero(dom)
    assert "<p>From reading-week-5.wav on " in hero
    assert "reading-week-6.wav" not in dom
    assert "Direction shows after your next recording." in hero


def test_resonance_standing_follows_the_cm_unit(rendered_scenarios: dict[str, str]) -> None:
    """1250 Hz is 14.0 cm; the band 1175-1300 Hz is 14.9-13.5 cm on the Hz axis."""
    resonance = _standing(scenario_dom(rendered_scenarios, "home_vtl_cm.json"), "resonance")
    assert '<span class="bs-value">14.0 cm</span>' in resonance
    assert '<span class="bs-edge bs-edge--low" style="left:33.33%">14.9 cm</span>' in resonance
    assert '<span class="bs-edge" style="left:66.67%">13.5 cm</span>' in resonance


def test_status_classifies_in_hz_and_words_the_cm_side(rendered_scenarios: dict[str, str]) -> None:
    """1320 Hz is over 1175-1300 Hz but within the 0.5 ST reach; in cm it is 0.2 cm under."""
    dom = scenario_dom(rendered_scenarios, "home_tile_near_margins.json")
    assert (
        '<span class="va-status-pill" data-status="out">15 Hz under your band</span>'
        in _standing(dom, "pitch")
    )
    assert (
        '<span class="va-status-pill" data-status="near">near your band, 0.2 cm under</span>'
        in _standing(dom, "resonance")
    )


def test_first_paint_after_delayed_preferences_is_in_cm(rendered_scenarios: dict[str, str]) -> None:
    """The harness fails internally if Home paints content before the delayed preferences
    answer; the first content paint then shows the saved cm unit."""
    dom = scenario_dom(rendered_scenarios, "home_delayed_vtl_prefs.json")
    resonance = _standing(dom, "resonance")
    assert '<span class="bs-value">14.0 cm</span>' in resonance


def test_an_unset_expressiveness_band_draws_no_band(rendered_scenarios: dict[str, str]) -> None:
    dom = scenario_dom(rendered_scenarios, "home_meter_null_band.json")
    assert "bs-band" not in _standing(dom, "expressiveness")
    assert "bs-band" in _standing(dom, "pitch")
    assert "bs-band" in _standing(dom, "resonance")


def test_a_held_plan_does_not_hold_back_the_standings(rendered_scenarios: dict[str, str]) -> None:
    dom = scenario_dom(rendered_scenarios, "home_standings_plan_held.json")
    assert _headline(dom) == (
        "Your pitch sat 21 Hz under your band; your resonance sat 46 Hz under your band; "
        "your expressiveness sat inside your band."
    )
    assert dom.count('<div class="va-standing" data-metric=') == 3
    assert 'class="va-next"' not in dom
