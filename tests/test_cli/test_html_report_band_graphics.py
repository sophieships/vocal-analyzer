"""The HTML report's pitch gauge and spectrum bar place the speaker's value.

Pitch reference bands span 90-255 Hz (``PITCH_RANGES``). The gauge is a 200 px
square with center (100, 110), radius 82, and an arc from 210 degrees (90 Hz) to
-30 degrees (255 Hz). The spectrum bar is 480 px wide with its diamond on the
center line y = 12, half-width 6, clamped 6 px inside each end.
"""

import pytest

from tests.test_cli.test_html_report import _make_result
from vocal_analyzer.cli.html_report import render_html
from vocal_analyzer.summaries.interpreter import generate_summary
from vocal_analyzer.summaries.metric_registry import build_metric_displays


def _render_with_pitch(pitch_hz: float) -> str:
    result = _make_result()
    result.pitch.median = pitch_hz
    result.pitch.mean = pitch_hz
    return render_html(result, generate_summary(result), metrics=build_metric_displays(result))


# 200 Hz sits at (200 - 90) / 165 = 2/3 of the span: gauge angle 210 - 240 * 2/3
# = 50 degrees, tip (100 + 82 cos 50, 110 - 82 sin 50) = (152.7, 47.2); bar x =
# 480 * 2/3 = 320. 90 Hz sits at the arc start: tip (100 - 82 cos 30, 110 + 82
# sin 30) = (29.0, 151.0); bar x = 0, clamped to 6.
@pytest.mark.parametrize(
    ("pitch_hz", "band", "tip", "diamond"),
    [
        (200.0, "Feminine", (152.7, 47.2), "320.0,6.0 326.0,12.0 320.0,18.0 314.0,12.0"),
        (90.0, "Masculine", (29.0, 151.0), "6.0,6.0 12.0,12.0 6.0,18.0 0.0,12.0"),
    ],
)
def test_pitch_gauge_and_spectrum_bar_place_the_value(pitch_hz, band, tip, diamond):
    html = _render_with_pitch(pitch_hz)

    gauge_start = html.index(f'aria-label="Fundamental Frequency: {pitch_hz:.1f} Hz"')
    gauge = html[gauge_start : html.index("</div>\n</div>", gauge_start)]
    assert f'<circle cx="{tip[0]:.1f}" cy="{tip[1]:.1f}" r="4"' in gauge
    assert f">{pitch_hz:.1f} Hz</div>" in gauge
    assert gauge.endswith(f">{band}")

    assert f'<polygon points="{diamond}"' in html
    assert f"<title>{pitch_hz:.1f} Hz</title></polygon>" in html
