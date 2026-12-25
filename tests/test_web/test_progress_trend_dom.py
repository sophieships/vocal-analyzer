"""Progress's trend (PROGRESS.md), rendered through the scenario-driven jsdom harness
(``tests/web_golden/surface_render.mjs``, frozen now 15 Jan 2026 noon).

The scenarios use the demo profile, 165-255 Hz, 1175-1300 Hz and 3.0-6.0 ST, with near margins of
1, 0.5 and 0.5 ST. jsdom has no layout, so every chart here is drawn 736 px wide and 220 px tall:
the plot runs from y 8 to y 192 (184 px) and x 0 to 692. A value v on the domain min..max sits at
y = 8 + (1 - (v - min) / (max - min)) * 184. The pitch domain is 165-255 plus one band width on
each side, 75-345 Hz; resonance 1050-1425 Hz; expressiveness 0-9 ST (never below 0).
"""

from __future__ import annotations

import html
import re

import pytest

from tests.test_web.surface_harness import scenario_dom

pytestmark = pytest.mark.xdist_group(name="surface_dom")


def _trend(dom: str) -> str:
    start = dom.index('data-block="progress_chart"')
    return dom[start : dom.index("</section>", start)]


def _text(fragment: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment)).split())


def _dots(trend: str, kind: str) -> list[tuple[str, str | None]]:
    """(cy, data-overflow) of each dot of one series, oldest first."""
    found = re.findall(
        rf'<circle class="va-trend-chart__dot va-trend-chart__dot--{kind}[^"]*"([^>]*)>', trend
    )
    result = []
    for attrs in found:
        cy = re.search(r'cy="([^"]+)"', attrs)
        overflow = re.search(r'data-overflow="([^"]+)"', attrs)
        assert cy is not None
        result.append((cy.group(1), overflow.group(1) if overflow else None))
    return result


def _axis_values(trend: str) -> list[str]:
    return re.findall(r'<text class="va-trend-chart__value"[^>]*>([^<]*)</text>', trend)


def _lane_edges(trend: str) -> list[str]:
    return re.findall(r'<line class="va-band-lane__edge"[^>]*y1="([^"]+)"', trend)


def test_trend_header_names_the_metric_and_offers_metric_and_range(
    rendered_scenarios: dict[str, str],
) -> None:
    trend = _trend(scenario_dom(rendered_scenarios, "progress_trend_history.json"))
    assert '<h2 class="va-section" id="progress-trend-title">Pitch over time</h2>' in trend
    metric = trend[trend.index('aria-label="Metric"') : trend.index('aria-label="Range"')]
    assert re.findall(r">([^<>]+)</button>", metric) == ["Pitch", "Resonance", "Expressiveness"]
    assert '<button aria-pressed="true" class="va-seg__btn" type="button">Pitch</button>' in metric
    range_group = trend[trend.index('aria-label="Range"') :]
    assert re.findall(r">([^<>]+)</button>", range_group)[:3] == ["30 days", "90 days", "All"]
    assert (
        '<button aria-pressed="true" class="va-seg__btn" type="button">All</button>' in range_group
    )


def test_pitch_trend_draws_the_band_lane_on_band_plus_one_width_and_clamps_beyond_it(
    rendered_scenarios: dict[str, str],
) -> None:
    """Domain 75-345 Hz. 255 Hz: 8 + (1 - 180/270) * 184 = 69.33; 165 Hz: 8 + (1 - 90/270) * 184
    = 130.67. 150 Hz: 8 + (1 - 75/270) * 184 = 140.9; 190 Hz: 8 + (1 - 115/270) * 184 = 113.6;
    360 Hz is over 345, so its dot clamps to the top edge, y 8, and says so."""
    trend = _trend(scenario_dom(rendered_scenarios, "progress_trend_history.json"))
    assert 'aria-label="Pitch trend, against your band 165\u2013255 Hz"' in trend
    assert [round(float(y), 2) for y in _lane_edges(trend)] == [69.33, 130.67]
    assert _axis_values(trend) == ["165", "255"]
    assert _dots(trend, "recordings") == [("140.9", None), ("113.6", None), ("8.0", "over")]
    assert "va-trend-chart__dot--latest" in trend
    assert '<path class="va-trend-chart__line va-trend-chart__line--practice"' in trend
    assert len(_dots(trend, "practice")) == 2
    assert re.findall(r'<text class="va-trend-chart__date[^"]*"[^>]*>([^<]*)</text>', trend) == [
        "Sep 1, 2025",
        "Jan 14",
    ]


def test_resonance_trend_uses_its_own_domain_and_shows_no_practice(
    rendered_scenarios: dict[str, str],
) -> None:
    """Domain 1050-1425 Hz: 1200 Hz is 8 + (1 - 150/375) * 184 = 118.4, 1250 Hz is
    8 + (1 - 200/375) * 184 = 93.9, and 1000 Hz is under 1050, so it clamps to the bottom, y 192."""
    trend = _trend(scenario_dom(rendered_scenarios, "progress_trend_resonance.json"))
    assert '<h2 class="va-section" id="progress-trend-title">Resonance over time</h2>' in trend
    assert _axis_values(trend) == ["1175", "1300"]
    assert _dots(trend, "recordings") == [("192.0", "under"), ("118.4", None), ("93.9", None)]
    assert "Recording setup unknown" in _text(trend)
    assert "Recording setup changed" not in _text(trend)
    assert re.search(r'line--recordings" d="M[\d.,]+ M[\d.,]+ M[\d.,]+"', trend)
    assert _dots(trend, "practice") == []
    assert (
        '<p class="va-trend__note va-caption">Practice takes show on the pitch view only.</p>'
        in trend
    )
    assert 'class="va-legend"' not in trend


def test_expressiveness_trend_domain_stops_at_zero(rendered_scenarios: dict[str, str]) -> None:
    """3.0-6.0 ST less one width would be 0, plus one width 9: 2.0 ST is 8 + (1 - 2/9) * 184 =
    151.1, 4.0 ST is 110.2 and 5.0 ST is 89.8."""
    trend = _trend(scenario_dom(rendered_scenarios, "progress_trend_expressiveness.json"))
    assert _axis_values(trend) == ["3.0", "6.0"]
    assert _dots(trend, "recordings") == [("151.1", None), ("110.2", None), ("89.8", None)]


def test_legend_and_compare_link_when_both_series_are_drawn(
    rendered_scenarios: dict[str, str],
) -> None:
    trend = _trend(scenario_dom(rendered_scenarios, "progress_trend_history.json"))
    legend = trend[trend.index('<ul aria-label="Legend"') : trend.index("</ul>")]
    assert _text(legend) == "Recordings Practice Your band"
    assert 'href="#recordings/reading-1/vs/reading-3"' in trend
    assert "<span>Hear Sep 1, 2025 against Jan 14</span>" in trend


def test_range_of_30_days_keeps_the_window_and_drops_older_recordings(
    rendered_scenarios: dict[str, str],
) -> None:
    """The window runs from 16 Dec 2025 noon to 15 Jan noon; only the 14 Jan recording is in it,
    so there is no pair to compare."""
    trend = _trend(scenario_dom(rendered_scenarios, "progress_trend_30_days.json"))
    assert '<button aria-pressed="true" class="va-seg__btn" type="button">30 days</button>' in trend
    assert re.findall(r'<text class="va-trend-chart__date[^"]*"[^>]*>([^<]*)</text>', trend) == [
        "Dec 16, 2025",
        "Jan 15",
    ]
    assert _dots(trend, "recordings") == [("8.0", "over")]
    assert len(_dots(trend, "practice")) == 2
    assert "Hear " not in trend
    assert 'class="va-legend"' in trend


def test_tracking_only_draws_no_lane_and_labels_the_lowest_and_highest_value(
    rendered_scenarios: dict[str, str],
) -> None:
    """212 and 223 Hz with no band: the domain is the values plus a tenth of their 11 Hz spread on
    each side, 210.9-224.1, so 223 Hz is 8 + (1 - 12.1/13.2) * 184 = 23.3 and 212 Hz is 176.7."""
    trend = _trend(scenario_dom(rendered_scenarios, "progress_standings_tracking.json"))
    assert 'class="va-band-lane"' not in trend
    assert 'aria-label="Pitch trend"' in trend
    assert _axis_values(trend) == ["212", "223"]
    assert _dots(trend, "recordings") == [("176.7", None), ("23.3", None)]


def test_one_recording_says_when_the_trend_starts(rendered_scenarios: dict[str, str]) -> None:
    trend = _trend(scenario_dom(rendered_scenarios, "progress_standings_one.json"))
    assert "Your trend starts with your next recording." in trend
    assert len(_dots(trend, "recordings")) == 1
    assert "Hear " not in trend


def test_two_recordings_say_nothing_about_the_trend_starting(
    rendered_scenarios: dict[str, str],
) -> None:
    assert "Your trend starts" not in _trend(
        scenario_dom(rendered_scenarios, "progress_trend_history.json")
    )


def test_a_failed_session_list_leaves_the_practice_line_alone(
    rendered_scenarios: dict[str, str],
) -> None:
    """The session list carries the targets, so without it the practice days (180 and 200 Hz)
    are drawn with no band, the axis names their values, and nothing claims a recording."""
    trend = _trend(scenario_dom(rendered_scenarios, "progress_trend_list_error.json"))
    assert _dots(trend, "recordings") == []
    assert len(_dots(trend, "practice")) == 2
    assert _axis_values(trend) == ["180", "200"]
    assert 'class="va-legend"' not in trend
    assert "Hear " not in trend
    assert "Your trend starts" not in trend


def test_a_failed_practice_list_never_says_there_is_nothing_yet(
    rendered_scenarios: dict[str, str],
) -> None:
    empty = _text(scenario_dom(rendered_scenarios, "progress_practice_list_error.json"))
    assert "Your practice days didn't load" in empty
    assert "Practice days may be missing or out of date here." in empty
    assert "Your recordings are still saved." not in empty
    assert "Try again" in empty
    assert "Your trend starts with your first recording" not in empty

    dom = scenario_dom(rendered_scenarios, "progress_practice_list_error_recording.json")
    assert len(_dots(_trend(dom), "recordings")) == 1
    assert "Your practice days didn't load" in _text(dom)
    assert "Your progress didn't load" not in _text(dom)


def test_resonance_in_cm_labels_the_band_in_cm(rendered_scenarios: dict[str, str]) -> None:
    """17500 / 1175 = 14.9 cm at the band's low Hz edge (drawn at the bottom), 17500 / 1300 =
    13.5 cm at the top."""
    trend = _trend(scenario_dom(rendered_scenarios, "progress_trend_vtl_cm.json"))
    assert 'aria-label="Resonance trend, against your band 13.5\u201314.9 cm"' in trend
    assert _axis_values(trend) == ["14.9", "13.5"]


def test_practice_only_draws_the_dashed_line_without_a_legend(
    rendered_scenarios: dict[str, str],
) -> None:
    trend = _trend(scenario_dom(rendered_scenarios, "progress_hero_trend.json"))
    assert len(_dots(trend, "practice")) == 3
    assert _dots(trend, "recordings") == []
    assert 'class="va-legend"' not in trend


def test_first_visit_has_no_trend(rendered_scenarios: dict[str, str]) -> None:
    assert 'data-block="progress_chart"' not in scenario_dom(
        rendered_scenarios, "progress_first_visit.json"
    )


def test_trend_breaks_only_the_line_whose_method_changed(
    rendered_scenarios: dict[str, str],
) -> None:
    """Two recordings before and two after a resonance method bump: the resonance line has two
    segments and says why; the pitch line stays one."""
    path = re.compile(
        r'<path class="va-trend-chart__line va-trend-chart__line--recordings" d="([^"]+)"'
    )
    pitch = _trend(scenario_dom(rendered_scenarios, "progress_method_change.json"))
    resonance = _trend(scenario_dom(rendered_scenarios, "progress_method_change_resonance.json"))
    assert re.findall(path, pitch)[0].count("M") == 1
    assert "measurement corrected" not in pitch
    assert re.findall(path, resonance)[0].count("M") == 2
    assert (
        "Resonance measurement corrected: recordings on either side of the change were measured "
        "differently, so the line is not joined across it."
    ) in _text(resonance)


def test_similarity_is_a_fourth_metric_with_no_band(rendered_scenarios: dict[str, str]) -> None:
    trend = _trend(scenario_dom(rendered_scenarios, "progress_similarity.json"))
    assert (
        '<h2 class="va-section" id="progress-trend-title">Voice similarity over time</h2>' in trend
    )
    assert (
        '<button aria-pressed="true" class="va-seg__btn" type="button">Similarity</button>' in trend
    )
    assert 'class="va-band-lane"' not in trend
    assert (
        "Similarity to your earliest compatible saved voice (“baseline.wav”). Higher means more "
        "alike; it is not a gender score."
    ) in _text(trend)


def test_changed_channel_breaks_the_scale_line_and_keeps_both_readings(
    rendered_scenarios: dict[str, str],
) -> None:
    trend = _trend(scenario_dom(rendered_scenarios, "progress_capture.json"))
    assert _axis_values(trend) == ["0.92\u00d7", "1.00\u00d7"]
    assert len(_dots(trend, "recordings")) == 2
    assert 'class="va-trend-chart__setup"' in trend
    assert re.search(r'line--recordings" d="M[\d.,]+ M[\d.,]+"', trend)
    assert (
        "Recording conditions changed on Jan 4. One recording has fewer high frequencies."
        in _text(trend)
    )
    assert "under about 4.3%" in _text(trend)
    assert "Hear " not in trend


def test_untagged_upload_does_not_hide_a_microphone_change(
    rendered_scenarios: dict[str, str],
) -> None:
    trend = _trend(scenario_dom(rendered_scenarios, "progress_mic_change.json"))
    assert "Pitch over time" in _text(trend)
    assert trend.count('class="va-trend-chart__setup"') == 1
    assert "Recording setup unknown" in _text(trend)
    assert re.search(r'line--recordings" d="M[\d.,]+ M[\d.,]+ M[\d.,]+ L[\d.,]+"', trend)
    assert (
        "Recording setup changed on Jan 3. The microphone, browser or saved site data differed."
        in _text(trend)
    )
