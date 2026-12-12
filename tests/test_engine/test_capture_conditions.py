"""Capture evidence on public speech and comparison of stored recordings."""

from dataclasses import replace
from pathlib import Path

import numpy as np
import parselmouth
import pytest

from benchmarks.resonance_scale.checks import lowpass
from vocal_analyzer.engine.analyzer import AnalysisConfig, analyze_sound
from vocal_analyzer.engine.capture_conditions import compare_capture_conditions
from vocal_analyzer.models.results import AnalysisResult, AudioInfo

SPEECH = Path(__file__).resolve().parents[2] / "spikes/fixtures/cmu-slt-a0001.wav"


def test_lowpass_flags_formants_and_measured_scale_on_the_same_speech() -> None:
    # Repeat the public sentence to clear the scale estimator's voiced-duration minimum.
    samples = np.tile(parselmouth.Sound(str(SPEECH)).values[0], 3)
    original = analyze_sound(parselmouth.Sound(samples, 16000))
    filtered = analyze_sound(parselmouth.Sound(lowpass(samples, 16000, 3400), 16000))

    assert original.audio_info.effective_bandwidth_hz >= 6000
    assert 3000 <= filtered.audio_info.effective_bandwidth_hz < 3800
    assert filtered.resonance_scale is not None
    assert filtered.formants.formant_dispersion_hz is not None
    for key in ("resonance", "resonance_scale"):
        clean = original.metric_evidence.get(key)
        assert clean is None or "low_effective_bandwidth" not in clean.reasons
        assert "low_effective_bandwidth" in filtered.metric_evidence[key].reasons
        assert filtered.metric_evidence[key].confidence == "low"
    assert compare_capture_conditions(original.audio_info, filtered.audio_info).reasons == (
        "effective_bandwidth_mismatch",
    )


def test_capture_metadata_survives_storage_and_defaults_to_unknown_for_old_reports() -> None:
    result = analyze_sound(
        parselmouth.Sound(str(SPEECH)), AnalysisConfig(setup_fingerprint="a" * 32)
    )
    payload = result.to_dict()
    saved = AnalysisResult.from_dict(payload).audio_info
    assert saved.noise_floor_dbfs == pytest.approx(-56, abs=1)
    assert saved.estimated_snr_db == pytest.approx(39, abs=1)
    assert saved.spl_stability_db == pytest.approx(8, abs=1)
    assert saved.effective_bandwidth_hz >= 6000
    assert saved.setup_fingerprint == "a" * 32

    payload["audio_info"] = {
        "duration_seconds": 3.35,
        "sample_rate": 16000,
        "num_channels": 1,
        "file_path": "speech.wav",
    }
    old = AnalysisResult.from_dict(payload).audio_info
    assert old.noise_floor_dbfs is old.spl_stability_db is None
    assert old.effective_bandwidth_hz is old.setup_fingerprint is None
    assert compare_capture_conditions(old, saved).comparable


def test_capture_comparison_reports_all_known_mismatches_in_either_order() -> None:
    a = AudioInfo(
        5, 48000, 1, "a.wav", setup_fingerprint="a" * 32, noise_floor_dbfs=-58, estimated_snr_db=41
    )
    b = replace(
        a, sample_rate=8000, setup_fingerprint="b" * 32, noise_floor_dbfs=-35, estimated_snr_db=19
    )
    for left, right in ((a, b), (b, a)):
        comparison = compare_capture_conditions(left, right)
        assert not comparison.comparable
        assert comparison.reasons == (
            "setup_fingerprint_mismatch",
            "sample_rate_mismatch",
            "noise_floor_mismatch",
            "snr_mismatch",
        )
    assert compare_capture_conditions(
        a, replace(a, sample_rate=44100, noise_floor_dbfs=-55)
    ).comparable
