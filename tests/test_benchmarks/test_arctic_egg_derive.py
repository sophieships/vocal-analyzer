from __future__ import annotations

import io
import wave

import numpy as np
import pytest

from benchmarks.validation import arctic_egg_audit, arctic_egg_derive


def test_parse_pitchmarks_reads_times_after_the_est_header() -> None:
    text = (
        "EST_File Track\nDataType ascii\nNumFrames 3\nEST_Header_End\n"
        "0.010571\t1 \t\n0.021143\t1 \t\n0.031714\t1 \t\n"
    )

    assert arctic_egg_derive.parse_pitchmarks(text).tolist() == [0.010571, 0.021143, 0.031714]


def test_read_wav_returns_channels_first_floats() -> None:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(2)
        handle.setsampwidth(2)
        handle.setframerate(32_000)
        handle.writeframes(np.array([16384, -32768, 0, 8192], dtype="<i2").tobytes())

    samples, rate = arctic_egg_derive.read_wav(buffer.getvalue())

    assert rate == 32_000
    assert samples.tolist() == [[0.5, 0.0], [-1.0, 0.25]]


def test_align_finds_the_trimmed_lead_and_an_inverted_polarity() -> None:
    rng = np.random.default_rng(7)
    release = rng.standard_normal(4000)
    original = np.concatenate([np.zeros(240), release, np.zeros(100)])

    assert arctic_egg_derive.align(original, release) == (240, pytest.approx(1.0))
    assert arctic_egg_derive.align(-original, release) == (240, pytest.approx(-1.0))


def test_acoustic_delay_finds_the_residual_peaks_after_the_closures() -> None:
    rate = 32_000
    closures = 0.05 + 0.008 * np.arange(110)
    excitation = np.zeros(rate)
    excitation[np.round(closures * rate).astype(int) + 20] = 1.0
    decay = np.exp(-np.arange(320) / 60.0)
    speech = np.convolve(excitation, decay * np.sin(2 * np.pi * 700 * np.arange(320) / rate))
    speech = speech[:rate] + 1e-4 * np.random.default_rng(3).standard_normal(rate)

    delay = arctic_egg_derive.acoustic_delay(speech, closures, rate)

    assert delay == pytest.approx(20 / rate, abs=1.5 / rate)


def test_pitchmark_agreement_counts_each_error_class() -> None:
    agreement = arctic_egg_audit.pitchmark_agreement(
        np.array([100.0, 0.0, 130.0, 210.0]), np.array([100.0, 100.0, 100.0, 100.0])
    )

    assert agreement == {
        "frames": 4,
        "no_pitchmark_cycle_rate": 0.25,
        "within_20_percent_rate": 0.25,
        "within_50_cents_rate": 0.25,
        "octave_error_rate": 0.25,
        "median_abs_cents": 454.214,
    }


def test_offset_summary_reports_closure_and_median_hit_rates() -> None:
    summary = arctic_egg_audit.offset_summary(np.array([0.0005, 0.0008, 0.003, -0.0002]))

    assert summary["closures"] == 4
    assert summary["median_ms"] == 0.65
    assert summary["within_1ms_of_closure_rate"] == 0.75
    assert summary["within_1ms_of_median_rate"] == 0.75
