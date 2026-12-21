"""Capture evidence on public speech and comparison of stored recordings."""

from dataclasses import replace
from pathlib import Path

import numpy as np
import parselmouth
import pytest

from benchmarks.resonance_scale.checks import add_noise, lowpass
from tests.helpers.streaming_audio import vowel_like_harmonic
from vocal_analyzer.engine.analyzer import AnalysisConfig, analyze_sound
from vocal_analyzer.engine.capture_conditions import compare_capture_conditions
from vocal_analyzer.models.results import AnalysisResult, AudioInfo
from vocal_analyzer.summaries.metric_registry import build_metric_displays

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
    assert any(
        row.extras.get("reason") == "low_effective_bandwidth"
        for row in build_metric_displays(filtered)
    )
    assert compare_capture_conditions(original.audio_info, filtered.audio_info).reasons == (
        "effective_bandwidth_mismatch",
    )


def test_sustained_vowel_with_quiet_upper_formants_is_wideband() -> None:
    vowel, rate = vowel_like_harmonic()
    upper, _ = vowel_like_harmonic(formants_hz=(4500, 6000), amplitude=0.01)
    result = analyze_sound(parselmouth.Sound(vowel + upper, rate))
    assert result.audio_info.effective_bandwidth_hz >= 6000
    assert "low_effective_bandwidth" not in result.metric_evidence["resonance"].reasons


def test_speech_resampled_to_8khz_is_narrowband_even_at_nyquist() -> None:
    speech = parselmouth.Sound(str(SPEECH)).resample(8000)
    result = analyze_sound(speech)
    assert result.audio_info.effective_bandwidth_hz == 4000
    evidence = result.metric_evidence["resonance"]
    assert "sample_rate_below_16khz" in evidence.reasons
    assert "low_effective_bandwidth" not in evidence.reasons
    assert evidence.confidence == "unavailable"


def test_upsampling_telephone_speech_does_not_restore_upper_frequencies() -> None:
    speech = parselmouth.Sound(str(SPEECH)).resample(8000).resample(16000)
    result = analyze_sound(speech)
    assert "low_effective_bandwidth" in result.metric_evidence["resonance"].reasons


def test_lowpass_above_the_narrowband_cutoff_preserves_resonance_confidence() -> None:
    samples = lowpass(parselmouth.Sound(str(SPEECH)).values[0], 16000, 4500)
    result = analyze_sound(parselmouth.Sound(samples, 16000))
    assert "low_effective_bandwidth" not in result.metric_evidence["resonance"].reasons


def test_noise_after_lowpass_does_not_restore_resonance_confidence() -> None:
    samples = lowpass(parselmouth.Sound(str(SPEECH)).values[0], 16000, 3400)
    noisy = add_noise(samples, 40, np.random.default_rng(42))
    result = analyze_sound(parselmouth.Sound(noisy, 16000))
    assert "low_effective_bandwidth" in result.metric_evidence["resonance"].reasons


def test_bandwidth_mismatch_only_across_narrowband_boundary() -> None:
    wide = AudioInfo(5, 16000, 1, "a.wav", effective_bandwidth_hz=4100, setup_fingerprint="a" * 32)
    narrow = replace(wide, effective_bandwidth_hz=4000)
    assert compare_capture_conditions(wide, replace(wide, effective_bandwidth_hz=7900)).comparable
    assert compare_capture_conditions(
        narrow, replace(narrow, effective_bandwidth_hz=1800)
    ).comparable
    for a, b in ((wide, narrow), (narrow, wide)):
        assert compare_capture_conditions(a, b).reasons == ("effective_bandwidth_mismatch",)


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
    untagged = replace(saved, setup_fingerprint=None)
    for a, b in ((old, saved), (saved, untagged), (untagged, untagged)):
        comparison = compare_capture_conditions(a, b)
        assert not comparison.comparable
        assert comparison.reasons == ("setup_unknown",)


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
    untagged = replace(a, setup_fingerprint=None, noise_floor_dbfs=-43)
    assert compare_capture_conditions(a, untagged).reasons == ("noise_floor_mismatch",)
