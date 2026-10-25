"""Tests for the formant-corrected H1*-H2* and H1*-A3* extraction."""

from __future__ import annotations

import logging

import numpy as np
import parselmouth
import pytest

from tests.helpers.resonator import reference_resonator_db
from vocal_analyzer.engine.voice_quality import (
    extract_corrected_voice_quality,
)


def test_extract_corrected_voice_quality_prefers_h1_a3_when_available(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sound = parselmouth.Sound(np.zeros(44_100), sampling_frequency=44_100)

    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality_correction._peak_amplitude_db",
        lambda _spectrum, target_frequency_hz, **_kwargs: {
            200.0: 10.0,
            400.0: 3.0,
            3000.0: 1.0,
        }.get(round(target_frequency_hz, 1)),
    )
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality_correction._extract_median_formants",
        lambda *_args, **_kwargs: (500.0, 1500.0, 3000.0),
    )
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality_correction._extract_median_bandwidths",
        lambda *_args, **_kwargs: (100.0, 120.0, 150.0),
    )

    result = extract_corrected_voice_quality(
        sound,
        pitch_median_hz=200.0,
        formant=object(),
        voiced_times=np.array([0.1, 0.2]),
    )

    assert result is not None
    assert result.raw_h1_h2_db == 7.0

    # Independent conjugate-pole transfer-function reference at the canonical
    # correction rate, which is not this 44.1 kHz Sound's own rate.
    def corrected(raw, harmonic, pairs):
        return round(
            raw - sum(reference_resonator_db(harmonic, f, b, 16000) for f, b in pairs), 2
        )

    pairs = [(500, 100), (1500, 120)]
    h1 = corrected(10, 200, pairs)
    assert result.corrected_h1_h2_db == pytest.approx(round(h1 - corrected(3, 400, pairs), 2))
    assert result.h1_a3_db == pytest.approx(
        round(h1 - corrected(1, 3000, [*pairs, (3000, 150)]), 2)
    )
    assert result.preferred_metric == "h1_a3"
    assert result.preferred_value() == result.h1_a3_db


def test_extract_corrected_voice_quality_is_independent_of_the_input_sample_rate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Same harmonics and same formants, two input rates: the Iseli correction
    # must not move the numbers, or preprocessed and --no-preprocess runs of one
    # recording report different values under the same metric name.
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality_correction._peak_amplitude_db",
        lambda _spectrum, target_frequency_hz, **_kwargs: {
            200.0: 10.0,
            400.0: 3.0,
            3000.0: 1.0,
        }.get(round(target_frequency_hz, 1)),
    )
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality_correction._extract_median_formants",
        lambda *_args, **_kwargs: (500.0, 1500.0, 3000.0),
    )
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality_correction._extract_median_bandwidths",
        lambda *_args, **_kwargs: (100.0, 120.0, 150.0),
    )

    at_16k, at_44k = (
        extract_corrected_voice_quality(
            parselmouth.Sound(np.zeros(sample_rate), sampling_frequency=sample_rate),
            pitch_median_hz=200.0,
            formant=object(),
            voiced_times=np.array([0.1, 0.2]),
        )
        for sample_rate in (16_000, 44_100)
    )

    assert at_16k is not None and at_44k is not None
    assert at_16k.corrected_h1_h2_db == at_44k.corrected_h1_h2_db
    assert at_16k.h1_a3_db == at_44k.h1_a3_db


def test_extract_corrected_voice_quality_returns_none_for_h1_a3_without_f3(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sound = parselmouth.Sound(np.zeros(44_100), sampling_frequency=44_100)

    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality_correction._peak_amplitude_db",
        lambda _spectrum, target_frequency_hz, **_kwargs: {
            200.0: 10.0,
            400.0: 3.0,
        }.get(round(target_frequency_hz, 1)),
    )
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality_correction._extract_median_formants",
        lambda *_args, **_kwargs: (500.0, 1500.0, None),
    )
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality_correction._extract_median_bandwidths",
        lambda *_args, **_kwargs: (100.0, 120.0, None),
    )

    result = extract_corrected_voice_quality(
        sound,
        pitch_median_hz=200.0,
        formant=object(),
        voiced_times=np.array([0.1, 0.2]),
    )

    assert result is not None
    assert result.h1_a3_db is None
    assert result.preferred_metric == "corrected_h1_h2"


def test_extract_corrected_voice_quality_falls_back_to_raw_when_formants_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sound = parselmouth.Sound(np.zeros(44_100), sampling_frequency=44_100)

    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality_correction._peak_amplitude_db",
        lambda _spectrum, target_frequency_hz, **_kwargs: {
            200.0: 10.0,
            400.0: 3.0,
        }.get(round(target_frequency_hz, 1)),
    )

    result = extract_corrected_voice_quality(
        sound,
        pitch_median_hz=200.0,
        formant=None,
        voiced_times=np.array([0.1, 0.2]),
    )

    assert result is not None
    assert result.raw_h1_h2_db == 7.0
    assert result.corrected_h1_h2_db is None
    assert result.h1_a3_db is None
    assert result.raw_h1_h2_suppressed_at_high_f0 is True
    assert result.preferred_metric is None
    assert result.preferred_value() is None


def test_extract_corrected_voice_quality_logs_warning_on_praat_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    class _BoomSound:
        sampling_frequency = 44_100

        def to_spectrum(self):
            raise parselmouth.PraatError("boom")

    with caplog.at_level(logging.WARNING):
        result = extract_corrected_voice_quality(
            _BoomSound(),
            pitch_median_hz=200.0,
            formant=None,
            voiced_times=np.array([0.1, 0.2]),
        )

    assert result is None
    assert "spectrum computation failed" in caplog.text


def test_extract_corrected_voice_quality_propagates_non_praat_errors() -> None:
    class _BadSound:
        sampling_frequency = 44_100

        def to_spectrum(self):
            raise ValueError("unexpected")

    with pytest.raises(ValueError, match="unexpected"):
        extract_corrected_voice_quality(
            _BadSound(),
            pitch_median_hz=200.0,
            formant=None,
            voiced_times=np.array([0.1, 0.2]),
        )


def test_extract_corrected_voice_quality_returns_raw_when_correction_fails(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    sound = parselmouth.Sound(np.zeros(44_100), sampling_frequency=44_100)
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality_correction._peak_amplitude_db",
        lambda _spectrum, target_frequency_hz, **_kwargs: {200.0: 10.0, 400.0: 3.0}.get(
            round(target_frequency_hz, 1)
        ),
    )
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality_correction._extract_median_formants",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            parselmouth.PraatError("formant extraction failed")
        ),
    )

    with caplog.at_level(logging.WARNING):
        result = extract_corrected_voice_quality(
            sound,
            pitch_median_hz=200.0,
            formant=object(),
            voiced_times=np.array([0.1, 0.2]),
        )

    assert result is not None
    assert result.raw_h1_h2_db == 7.0
    assert result.corrected_h1_h2_db is None
    assert result.h1_a3_db is None
    assert result.raw_h1_h2_suppressed_at_high_f0 is True
    assert result.preferred_metric is None
    assert result.correction_failed is True
    assert "returning raw H1-H2 only" in caplog.text


def test_extract_corrected_voice_quality_marks_correction_failed_at_low_f0(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """At low F0 the raw fallback must record correction_failed=True."""
    sound = parselmouth.Sound(np.zeros(44_100), sampling_frequency=44_100)
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality_correction._peak_amplitude_db",
        lambda _spectrum, target_frequency_hz, **_kwargs: {120.0: 10.0, 240.0: 3.0}.get(
            round(target_frequency_hz, 1)
        ),
    )
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality_correction._extract_median_formants",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            parselmouth.PraatError("formant extraction failed")
        ),
    )

    with caplog.at_level(logging.WARNING):
        result = extract_corrected_voice_quality(
            sound,
            pitch_median_hz=120.0,
            formant=object(),
            voiced_times=np.array([0.1, 0.2]),
        )

    assert result is not None
    assert result.raw_h1_h2_db == 7.0
    assert result.preferred_metric == "raw_h1_h2"
    assert result.raw_h1_h2_suppressed_at_high_f0 is False
    assert result.correction_failed is True
    assert "returning raw H1-H2 only" in caplog.text


def test_extract_corrected_voice_quality_with_empty_voiced_times(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sound = parselmouth.Sound(np.zeros(44_100), sampling_frequency=44_100)
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality_correction._peak_amplitude_db",
        lambda _spectrum, target_frequency_hz, **_kwargs: {200.0: 10.0, 400.0: 3.0}.get(
            round(target_frequency_hz, 1)
        ),
    )

    result = extract_corrected_voice_quality(
        sound,
        pitch_median_hz=200.0,
        formant=object(),
        voiced_times=np.array([]),
    )

    assert result is not None
    assert result.raw_h1_h2_db == 7.0
    assert result.corrected_h1_h2_db is None
    assert result.h1_a3_db is None
    assert result.raw_h1_h2_suppressed_at_high_f0 is True
    assert result.preferred_metric is None


def test_extract_corrected_voice_quality_keeps_low_f0_raw_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sound = parselmouth.Sound(np.zeros(44_100), sampling_frequency=44_100)
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality_correction._peak_amplitude_db",
        lambda _spectrum, target_frequency_hz, **_kwargs: {120.0: 10.0, 240.0: 3.0}.get(
            round(target_frequency_hz, 1)
        ),
    )

    result = extract_corrected_voice_quality(
        sound,
        pitch_median_hz=120.0,
        formant=None,
        voiced_times=np.array([0.1, 0.2]),
    )

    assert result is not None
    assert result.preferred_metric == "raw_h1_h2"
    assert result.raw_h1_h2_suppressed_at_high_f0 is False
    assert result.preferred_value() == 7.0


def test_extract_corrected_voice_quality_raw_fallback_at_exactly_175_hz(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """At exactly 175 Hz the raw fallback path must NOT trigger suppression."""
    sound = parselmouth.Sound(np.zeros(44_100), sampling_frequency=44_100)
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality_correction._peak_amplitude_db",
        lambda _spectrum, target_frequency_hz, **_kwargs: {175.0: 10.0, 350.0: 3.0}.get(
            round(target_frequency_hz, 1)
        ),
    )

    result = extract_corrected_voice_quality(
        sound,
        pitch_median_hz=175.0,
        formant=None,
        voiced_times=np.array([0.1, 0.2]),
    )

    assert result is not None
    assert result.raw_h1_h2_suppressed_at_high_f0 is False
    assert result.preferred_metric == "raw_h1_h2"


def test_extract_corrected_voice_quality_raw_fallback_just_above_175_hz(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One step above 175 Hz on the raw fallback path the suppression triggers."""
    sound = parselmouth.Sound(np.zeros(44_100), sampling_frequency=44_100)
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality_correction._peak_amplitude_db",
        lambda _spectrum, target_frequency_hz, **_kwargs: {175.1: 10.0, 350.2: 3.0}.get(
            round(target_frequency_hz, 1)
        ),
    )

    result = extract_corrected_voice_quality(
        sound,
        pitch_median_hz=175.1,
        formant=None,
        voiced_times=np.array([0.1, 0.2]),
    )

    assert result is not None
    assert result.raw_h1_h2_suppressed_at_high_f0 is True
    assert result.preferred_metric is None


def test_extract_corrected_voice_quality_corrected_pipeline_at_exactly_175_hz(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """At exactly 175 Hz, with no corrected metric, fall back to raw without suppression."""
    sound = parselmouth.Sound(np.zeros(44_100), sampling_frequency=44_100)

    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality_correction._peak_amplitude_db",
        lambda _spectrum, target_frequency_hz, **_kwargs: {
            175.0: 10.0,
            350.0: 3.0,
        }.get(round(target_frequency_hz, 1)),
    )
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality_correction._extract_median_formants",
        lambda *_args, **_kwargs: (500.0, 1500.0, None),
    )
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality_correction._extract_median_bandwidths",
        lambda *_args, **_kwargs: (100.0, 120.0, None),
    )
    # Force the corrected calculation to drop out so the pipeline must
    # decide between raw fallback and high-F0 suppression.
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality_correction._correct_harmonic_amplitude",
        lambda *_args, **_kwargs: None,
    )

    result = extract_corrected_voice_quality(
        sound,
        pitch_median_hz=175.0,
        formant=object(),
        voiced_times=np.array([0.1, 0.2]),
    )

    assert result is not None
    assert result.raw_h1_h2_db == 7.0
    assert result.corrected_h1_h2_db is None
    assert result.h1_a3_db is None
    assert result.preferred_metric == "raw_h1_h2"
    assert result.raw_h1_h2_suppressed_at_high_f0 is False


def test_extract_corrected_voice_quality_corrected_pipeline_just_above_175_hz(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Just above 175 Hz with no corrected metric the pipeline must suppress raw H1-H2."""
    sound = parselmouth.Sound(np.zeros(44_100), sampling_frequency=44_100)

    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality_correction._peak_amplitude_db",
        lambda _spectrum, target_frequency_hz, **_kwargs: {
            175.1: 10.0,
            350.2: 3.0,
        }.get(round(target_frequency_hz, 1)),
    )
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality_correction._extract_median_formants",
        lambda *_args, **_kwargs: (500.0, 1500.0, None),
    )
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality_correction._extract_median_bandwidths",
        lambda *_args, **_kwargs: (100.0, 120.0, None),
    )
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality_correction._correct_harmonic_amplitude",
        lambda *_args, **_kwargs: None,
    )

    result = extract_corrected_voice_quality(
        sound,
        pitch_median_hz=175.1,
        formant=object(),
        voiced_times=np.array([0.1, 0.2]),
    )

    assert result is not None
    assert result.raw_h1_h2_db == 7.0
    assert result.corrected_h1_h2_db is None
    assert result.h1_a3_db is None
    assert result.preferred_metric is None
    assert result.raw_h1_h2_suppressed_at_high_f0 is True


@pytest.mark.parametrize("level_shift", [-25, 0, 10])
def test_extract_corrected_voice_quality_retires_residual_for_all_levels(
    monkeypatch: pytest.MonkeyPatch,
    level_shift: float,
) -> None:
    """Retirement is level-invariant: no new residual statistic is emitted."""
    sound = parselmouth.Sound(np.zeros(44_100), sampling_frequency=44_100)

    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality_correction._peak_amplitude_db",
        lambda _spectrum, target_frequency_hz, **_kwargs: {
            200.0: 10.0,
            400.0: 3.0,
            3000.0: 1.0,
        }.get(round(target_frequency_hz, 1)),
    )
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality_correction._extract_median_formants",
        lambda *_args, **_kwargs: (500.0, 1500.0, 3000.0),
    )
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality_correction._extract_median_bandwidths",
        lambda *_args, **_kwargs: (100.0, 120.0, 150.0),
    )
    rng = np.random.default_rng(99)
    n = 20
    fake_h1 = rng.uniform(5, 15, n) + level_shift
    fake_rms = rng.uniform(-40, -20, n)
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality._extract_per_frame_h1_star_and_rms",
        lambda *_args, **_kwargs: (fake_h1, fake_rms),
    )

    result = extract_corrected_voice_quality(
        sound,
        pitch_median_hz=200.0,
        formant=object(),
        voiced_times=np.array([0.1, 0.2]),
    )

    assert result is not None
    assert result.residual_h1_db is None
    assert result.preferred_metric == "h1_a3"
    assert result.preferred_value() == result.h1_a3_db


def test_extract_corrected_voice_quality_falls_back_to_h1_a3_when_residual_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When per-frame extraction yields too few frames, ladder falls through to h1_a3."""
    sound = parselmouth.Sound(np.zeros(44_100), sampling_frequency=44_100)

    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality_correction._peak_amplitude_db",
        lambda _spectrum, target_frequency_hz, **_kwargs: {
            200.0: 10.0,
            400.0: 3.0,
            3000.0: 1.0,
        }.get(round(target_frequency_hz, 1)),
    )
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality_correction._extract_median_formants",
        lambda *_args, **_kwargs: (500.0, 1500.0, 3000.0),
    )
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality_correction._extract_median_bandwidths",
        lambda *_args, **_kwargs: (100.0, 120.0, 150.0),
    )
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality._extract_per_frame_h1_star_and_rms",
        lambda *_args, **_kwargs: (np.array([1.0, 2.0]), np.array([10.0, 20.0])),
    )

    result = extract_corrected_voice_quality(
        sound,
        pitch_median_hz=200.0,
        formant=object(),
        voiced_times=np.array([0.1, 0.2]),
    )

    assert result is not None
    assert result.residual_h1_db is None
    assert result.h1_a3_db is not None
    assert result.preferred_metric == "h1_a3"
