"""The resonance scale block on a saved analysis."""

import logging

import pytest

from vocal_analyzer.models.resonance_scale import ResonanceScaleResult
from vocal_analyzer.models.results import (
    AnalysisResult,
    AudioInfo,
    FormantResult,
    HarmonicityResult,
    PitchResult,
)

BLOCK = {
    "scale": 1.0834,
    "interval_low": 1.0712,
    "interval_high": 1.0951,
    "voiced_s": 41.3,
    "fit_rms_db": 5.21,
    "template_variety": 23.4,
}


def _payload() -> dict:
    return AnalysisResult(
        audio_info=AudioInfo(
            duration_seconds=5.0, sample_rate=16000, num_channels=1, file_path="/tmp/take.wav"
        ),
        pitch=PitchResult(
            mean=180.0,
            median=178.5,
            min=150.0,
            max=220.0,
            std_dev=25.0,
            range=70.0,
            percentage_voiced=0.85,
        ),
        formants=FormantResult(),
        harmonicity=HarmonicityResult(mean_hnr_db=22.5),
        timestamp="2026-11-15T00:00:00+00:00",
    ).to_dict()


def test_block_survives_a_round_trip_through_the_payload() -> None:
    data = _payload() | {"resonance_scale": dict(BLOCK)}

    restored = AnalysisResult.from_dict(data)

    assert restored.resonance_scale == ResonanceScaleResult(
        scale=1.0834,
        interval_low=1.0712,
        interval_high=1.0951,
        voiced_s=41.3,
        fit_rms_db=5.21,
        template_variety=23.4,
    )
    assert restored.to_dict()["resonance_scale"] == BLOCK


def test_payload_without_the_block_reads_as_none_and_writes_no_key() -> None:
    restored = AnalysisResult.from_dict(_payload())

    assert restored.resonance_scale is None
    assert "resonance_scale" not in restored.to_dict()


@pytest.mark.parametrize(
    "block",
    [
        {**BLOCK, "scale": "wide"},
        {**BLOCK, "scale": -1.0},
        {**BLOCK, "interval_low": 1.2, "interval_high": 1.1},
        {key: value for key, value in BLOCK.items() if key != "voiced_s"},
        [1.08],
    ],
)
def test_malformed_block_is_dropped_and_logged(block: object, caplog) -> None:
    with caplog.at_level(logging.WARNING, logger="vocal_analyzer.models"):
        restored = AnalysisResult.from_dict(_payload() | {"resonance_scale": block})

    assert restored.resonance_scale is None
    assert "resonance_scale" in caplog.text or "ResonanceScaleResult" in caplog.text
