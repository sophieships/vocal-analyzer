"""Tests for prepared analysis inputs and reusable workspaces."""

import numpy as np
import parselmouth
import pytest

from vocal_analyzer.engine.analyzer import (
    AnalysisConfig,
    analyze_workspace,
    prepare_analysis_workspace,
)


def test_analyze_workspace_results_can_be_mutated_independently(
    sine_200hz: parselmouth.Sound,
) -> None:
    workspace = prepare_analysis_workspace(sine_200hz)
    first = analyze_workspace(workspace)
    first.pitch.median = 9000.0
    first.audio_info.sample_rate = 8000
    assert first.voiced_times is not None
    first.voiced_times[:] = -1.0

    second = analyze_workspace(workspace)

    assert second.pitch.median == pytest.approx(200.0, abs=1.0)
    assert second.audio_info.sample_rate == 44100
    assert second.voiced_times is not None
    assert second.voiced_times.size > 0
    assert np.all((second.voiced_times >= 0.0) & (second.voiced_times <= 3.0))


@pytest.mark.parametrize(
    "ceiling", [float("nan"), float("inf"), float("-inf"), 0.0, -1.0, True, False]
)
def test_analysis_config_rejects_invalid_max_formant(ceiling: float) -> None:
    with pytest.raises(ValueError, match="max_formant must be positive and finite"):
        AnalysisConfig(max_formant=ceiling)
