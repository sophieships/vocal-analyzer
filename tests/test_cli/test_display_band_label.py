"""The terminal analyze table names the reference band of each classified metric."""

import pytest

from tests.test_cli.test_display import _make_result
from vocal_analyzer.cli.display import console, render_analysis
from vocal_analyzer.models.profiles import get_profile, resolve_effective_profile
from vocal_analyzer.summaries.interpreter import generate_summary
from vocal_analyzer.summaries.metric_registry import build_metric_displays


def _pitch_row(pitch_hz: float, monkeypatch) -> str:
    # At the default 80 columns Rich truncates the value and band cells.
    monkeypatch.setattr(console, "width", 160)
    result = _make_result(pitch_median=pitch_hz)
    profile = resolve_effective_profile(
        get_profile(result.goal_profile), {}, show_classification=True
    )
    metrics = build_metric_displays(result, goal_profile=profile)
    with console.capture() as capture:
        render_analysis(result, generate_summary(result, profile=profile), metrics=metrics)
    value_cell = f"{pitch_hz:.1f} Hz"
    return next(line for line in capture.get().splitlines() if value_cell in line)


@pytest.mark.parametrize(
    ("pitch_hz", "band"),
    [(120.0, "Masculine"), (200.0, "Feminine")],
)
def test_analyze_table_pitch_row_names_its_band(pitch_hz, band, monkeypatch):
    assert band in _pitch_row(pitch_hz, monkeypatch)
