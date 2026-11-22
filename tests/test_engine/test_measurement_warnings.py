"""Tests for the measurement warnings an analysis attaches to its result."""

from typing import Any

import pytest

from vocal_analyzer.engine.constants import RECORDING_QUALITY_WARNING_OPENINGS
from vocal_analyzer.engine.measurement_warnings import build_measurement_warnings
from vocal_analyzer.engine.quality import CLIPPING_WARNING_FRACTION

HIGH_PITCH_OPENING = RECORDING_QUALITY_WARNING_OPENINGS["high_f0_burg_instability"]


def _warnings(**overrides: Any) -> list[str]:
    kwargs: dict[str, Any] = {
        "pitch_median_hz": 150.0,
        "f1_median_hz": 400.0,
        "has_voice_quality": False,
        "sample_rate_hz": 44_100,
    }
    kwargs.update(overrides)
    return build_measurement_warnings(**kwargs)


@pytest.mark.parametrize(
    ("quiet", "warned", "text"),
    [
        pytest.param(
            {"pitch_median_hz": 200.0},
            {"pitch_median_hz": 200.1},
            HIGH_PITCH_OPENING,
            id="high_f0_above_200_hz",
        ),
        pytest.param(
            {"pitch_median_hz": 175.0, "has_voice_quality": True},
            {"pitch_median_hz": 175.1, "has_voice_quality": True},
            "above 175 Hz",
            id="voice_quality_above_175_hz",
        ),
        # threshold is F0 > 0.8 * F1; with F1=250, boundary is 200.0
        pytest.param(
            {"pitch_median_hz": 200.0, "f1_median_hz": 250.0},
            {"pitch_median_hz": 200.1, "f1_median_hz": 250.0},
            "source-filter coupling",
            id="source_filter_coupling_above_0_8_f1",
        ),
        pytest.param(
            {"sample_rate_hz": 16_000},
            {"sample_rate_hz": 15_999},
            "16 kHz",
            id="sample_rate_below_16_khz",
        ),
        pytest.param(
            {
                "has_voice_quality": True,
                "clipping_fraction": CLIPPING_WARNING_FRACTION - 0.000001,
            },
            {"has_voice_quality": True, "clipping_fraction": CLIPPING_WARNING_FRACTION},
            "appears clipped",
            id="clipping_at_threshold",
        ),
    ],
)
def test_build_measurement_warnings_boundary(
    quiet: dict[str, object],
    warned: dict[str, object],
    text: str,
) -> None:
    assert not any(text in w for w in _warnings(**quiet))
    assert any(text in w for w in _warnings(**warned))


def test_build_measurement_warnings_low_sr_suppresses_burg_high_f0_warning() -> None:
    """At <16 kHz, formants are skipped, so the Burg resonance caveat is noise."""
    warnings = build_measurement_warnings(
        pitch_median_hz=220.0,
        f1_median_hz=None,
        has_voice_quality=False,
        sample_rate_hz=12_000,
    )

    assert any("below 16 kHz" in w for w in warnings)
    assert not any(HIGH_PITCH_OPENING in w for w in warnings)
    assert not any("source-filter coupling" in w for w in warnings)


def test_build_measurement_warnings_low_sr_suppresses_source_filter_even_with_f1() -> None:
    """Low-SR gate must not rely on f1_median_hz being None.

    The analyzer currently nulls f1_median_hz when it skips the formant
    pipeline at low SR, so the implicit ``f1_median_hz is None`` branch
    happens to suppress this warning. Pin the explicit ``not low_sample_rate``
    gate so a future change that back-fills f1_median_hz at low SR cannot
    silently re-activate a warning about resonance that was never measured.
    """
    warnings = build_measurement_warnings(
        pitch_median_hz=500.0,  # normally triggers F0 > 0.8 * F1 at F1=600
        f1_median_hz=600.0,
        has_voice_quality=False,
        sample_rate_hz=12_000,
    )

    assert not any("source-filter coupling" in w for w in warnings)
