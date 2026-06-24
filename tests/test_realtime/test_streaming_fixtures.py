"""Tests for deterministic streaming audio fixtures."""

import numpy as np
import pytest

from tests.helpers.streaming_audio import (
    alternating_voiced_unvoiced,
    awkward_chunks,
    chunk_20ms,
    chunk_samples,
    clipped_sine,
    deterministic_noise,
    fricative_like_noise,
    silence,
    sine_wave,
    timestamped_chunks,
    vowel_like_harmonic,
)


def test_sine_fixture_is_deterministic() -> None:
    first = sine_wave(frequency_hz=180.0, sample_rate_hz=16_000, duration_s=0.25)
    second = sine_wave(frequency_hz=180.0, sample_rate_hz=16_000, duration_s=0.25)

    assert first.sample_rate_hz == 16_000
    assert first.duration_s == pytest.approx(0.25)
    np.testing.assert_array_equal(first.samples, second.samples)


def test_silence_fixture_is_zero() -> None:
    fixture = silence(sample_rate_hz=48_000, duration_s=0.1)

    assert len(fixture.samples) == 4_800
    assert np.count_nonzero(fixture.samples) == 0


def test_clipped_fixture_contains_full_scale_samples() -> None:
    fixture = clipped_sine(sample_rate_hz=16_000, duration_s=0.2)

    assert np.max(fixture.samples) == pytest.approx(1.0)
    assert np.min(fixture.samples) == pytest.approx(-1.0)
    assert np.mean(np.abs(fixture.samples) >= 0.999) > 0.0


def test_noise_fixture_is_seeded() -> None:
    first = deterministic_noise(seed=99)
    second = deterministic_noise(seed=99)
    different = deterministic_noise(seed=100)

    np.testing.assert_array_equal(first.samples, second.samples)
    assert not np.array_equal(first.samples, different.samples)


@pytest.mark.parametrize(
    ("factory", "kwargs"),
    [
        (sine_wave, {"duration_s": 0.25}),
        (deterministic_noise, {"duration_s": 0.25}),
        (fricative_like_noise, {"duration_s": 0.25}),
        (vowel_like_harmonic, {"duration_s": 0.25}),
        (alternating_voiced_unvoiced, {"segment_duration_s": 0.05, "repetitions": 2}),
    ],
)
def test_fixture_bytes_are_deterministic(factory, kwargs: dict) -> None:
    first = factory(sample_rate_hz=16_000, **kwargs)
    second = factory(sample_rate_hz=16_000, **kwargs)

    assert first.samples.tobytes() == second.samples.tobytes()


def test_vowel_like_fixture_has_harmonic_energy() -> None:
    fixture = vowel_like_harmonic(f0_hz=200.0, sample_rate_hz=16_000, duration_s=0.5)
    spectrum = np.abs(np.fft.rfft(fixture.samples))
    freqs = np.fft.rfftfreq(len(fixture.samples), d=1.0 / fixture.sample_rate_hz)

    peak_hz = freqs[int(np.argmax(spectrum))]
    assert peak_hz == pytest.approx(400.0, abs=50.0)
    assert np.max(np.abs(fixture.samples)) == pytest.approx(0.5)


@pytest.mark.parametrize("f0_hz", [0.0, -120.0])
def test_vowel_like_fixture_rejects_non_positive_f0(f0_hz: float) -> None:
    with pytest.raises(ValueError, match="f0_hz"):
        vowel_like_harmonic(f0_hz=f0_hz)


def test_vowel_like_fixture_rejects_f0_at_or_above_nyquist() -> None:
    with pytest.raises(ValueError, match="f0_hz"):
        vowel_like_harmonic(f0_hz=8_000.0, sample_rate_hz=16_000)


def test_vowel_like_fixture_rejects_empty_formants() -> None:
    with pytest.raises(ValueError, match="formants_hz"):
        vowel_like_harmonic(formants_hz=())


def test_fricative_fixture_emphasizes_high_band() -> None:
    fixture = fricative_like_noise(sample_rate_hz=16_000, duration_s=0.3)
    spectrum = np.square(np.abs(np.fft.rfft(fixture.samples)))
    freqs = np.fft.rfftfreq(len(fixture.samples), d=1.0 / fixture.sample_rate_hz)
    high = np.sum(spectrum[(freqs >= 4_000.0) & (freqs <= 7_800.0)])
    low = np.sum(spectrum[(freqs >= 100.0) & (freqs < 3_000.0)])

    assert high > 100 * low


@pytest.mark.parametrize(
    ("sample_rate_hz", "expected_size"),
    [(16_000, 320), (48_000, 960)],
)
def test_chunk_20ms_uses_exact_sample_counts(
    sample_rate_hz: int,
    expected_size: int,
) -> None:
    fixture = sine_wave(sample_rate_hz=sample_rate_hz, duration_s=0.1)
    chunks = chunk_20ms(fixture.samples, fixture.sample_rate_hz)

    assert [len(chunk) for chunk in chunks] == [expected_size] * 5
    np.testing.assert_array_equal(np.concatenate(chunks), fixture.samples)


def test_chunk_20ms_emits_partial_final_chunk_for_non_multiple_duration() -> None:
    # 0.05 s at 16 kHz is 800 samples — two full 320-sample chunks plus a
    # 160-sample remainder, the partial-frame case the live path must tolerate.
    fixture = sine_wave(sample_rate_hz=16_000, duration_s=0.05)
    chunks = chunk_20ms(fixture.samples, fixture.sample_rate_hz)

    assert [len(chunk) for chunk in chunks] == [320, 320, 160]
    np.testing.assert_array_equal(np.concatenate(chunks), fixture.samples)


@pytest.mark.parametrize("sample_count", [801, 999, 1001])
def test_fricative_fixture_preserves_odd_sample_counts(sample_count: int) -> None:
    sample_rate_hz = 16_000
    fixture = fricative_like_noise(
        sample_rate_hz=sample_rate_hz,
        duration_s=sample_count / sample_rate_hz,
    )

    assert len(fixture.samples) == sample_count
    assert len(fixture.samples) % 2 == 1
    assert np.all(np.isfinite(fixture.samples))
    assert fixture.samples.dtype == np.float32


def test_fricative_fixture_with_odd_samples_still_emphasizes_high_band() -> None:
    fixture = fricative_like_noise(sample_rate_hz=16_000, duration_s=4_801 / 16_000)
    spectrum = np.square(np.abs(np.fft.rfft(fixture.samples)))
    freqs = np.fft.rfftfreq(len(fixture.samples), d=1.0 / fixture.sample_rate_hz)
    high = np.sum(spectrum[(freqs >= 4_000.0) & (freqs <= 7_800.0)])
    low = np.sum(spectrum[(freqs >= 100.0) & (freqs < 3_000.0)])

    assert len(fixture.samples) % 2 == 1
    assert high > 100 * low


def test_awkward_chunks_split_non_20ms_boundaries() -> None:
    fixture = sine_wave(sample_rate_hz=16_000, duration_s=0.13)
    chunks = awkward_chunks(fixture.samples, fixture.sample_rate_hz)

    assert len({len(chunk) for chunk in chunks[:4]}) > 1
    assert not all(len(chunk) == 320 for chunk in chunks)
    np.testing.assert_array_equal(np.concatenate(chunks), fixture.samples)


def test_chunk_samples_rejects_empty_and_non_positive_patterns() -> None:
    fixture = sine_wave(sample_rate_hz=16_000, duration_s=0.06)
    with pytest.raises(ValueError, match="chunk_sizes"):
        chunk_samples(fixture.samples, ())
    with pytest.raises(ValueError, match="chunk sizes"):
        chunk_samples(fixture.samples, (320, 0))


def test_timestamped_chunks_are_monotonic() -> None:
    fixture = sine_wave(sample_rate_hz=16_000, duration_s=0.06)
    chunks = chunk_20ms(fixture.samples, fixture.sample_rate_hz)
    timestamped = timestamped_chunks(fixture.samples, fixture.sample_rate_hz, chunks)

    assert [chunk.sample_index for chunk in timestamped] == [0, 320, 640]
    assert [chunk.timestamp_s for chunk in timestamped] == [0.0, 0.02, 0.04]


def test_timestamped_chunks_reject_incomplete_coverage() -> None:
    fixture = sine_wave(sample_rate_hz=16_000, duration_s=0.06)

    with pytest.raises(ValueError, match="cover"):
        timestamped_chunks(fixture.samples, fixture.sample_rate_hz, [fixture.samples[:100]])
