"""Tests for the streaming anti-aliasing decimator behind live resonance."""

import numpy as np
import pytest

from tests.helpers.streaming_audio import sine_wave
from vocal_analyzer.realtime.resampling import StreamingDecimator


def _decimate_in_chunks(source_rate_hz: int, samples: np.ndarray, chunk_size: int) -> np.ndarray:
    decimator = StreamingDecimator(source_rate_hz=source_rate_hz)
    parts = [
        decimator.process(samples[start : start + chunk_size])
        for start in range(0, len(samples), chunk_size)
    ]
    return np.concatenate(parts)


@pytest.mark.parametrize("source_rate_hz", [48_000, 44_100])
@pytest.mark.parametrize("chunk_size", [960, 512, 331, 2, 1])
def test_chunked_decimation_equals_whole_stream_decimation(
    source_rate_hz: int,
    chunk_size: int,
) -> None:
    """The core streaming invariant: the carried FIR tail and fractional read
    head make chunk-by-chunk decimation identical to decimating the whole
    signal at once — no discontinuity at chunk seams. Chunks of 2 and 1
    samples are shorter than one output step (3 at 48 kHz, 2.76 at 44.1 kHz),
    so some calls emit nothing and the read head carries across several
    calls."""
    fixture = sine_wave(frequency_hz=1_000.0, sample_rate_hz=source_rate_hz, duration_s=1.0)

    whole = StreamingDecimator(source_rate_hz=source_rate_hz).process(fixture.samples)
    chunked = _decimate_in_chunks(source_rate_hz, fixture.samples, chunk_size)

    assert len(whole) == len(chunked)
    np.testing.assert_allclose(chunked, whole, atol=1e-6)


@pytest.mark.parametrize("source_rate_hz", [48_000, 44_100])
def test_in_band_tone_survives_and_out_of_band_tone_is_suppressed(
    source_rate_hz: int,
) -> None:
    """Anti-aliasing: a 1 kHz tone passes essentially intact, while a 10 kHz
    tone (above the 8 kHz target Nyquist) is attenuated instead of folding
    back into the formant band."""
    in_band = sine_wave(frequency_hz=1_000.0, sample_rate_hz=source_rate_hz, duration_s=1.0)
    out_of_band = sine_wave(frequency_hz=10_000.0, sample_rate_hz=source_rate_hz, duration_s=1.0)

    passed = StreamingDecimator(source_rate_hz=source_rate_hz).process(in_band.samples)
    suppressed = StreamingDecimator(source_rate_hz=source_rate_hz).process(out_of_band.samples)

    # The surviving tone sits at 1 kHz in the 16 kHz output spectrum.
    spectrum = np.abs(np.fft.rfft(passed * np.hanning(len(passed))))
    frequencies = np.fft.rfftfreq(len(passed), d=1.0 / 16_000)
    assert frequencies[int(np.argmax(spectrum))] == pytest.approx(1_000.0, abs=5.0)
    # Amplitude is preserved through the passband (input RMS ~0.354).
    assert float(np.sqrt(np.mean(np.square(passed[1_000:])))) == pytest.approx(0.354, abs=0.02)
    # The aliasing tone is knocked down by > 40 dB, not folded into 0-8 kHz.
    assert float(np.sqrt(np.mean(np.square(suppressed)))) < 0.354 / 100.0


def test_source_at_or_below_target_passes_through_unchanged() -> None:
    """<= 16 kHz input is identity (matching the offline engine, which never
    upsamples): same samples out, float32, no filtering."""
    fixture = sine_wave(frequency_hz=500.0, sample_rate_hz=16_000, duration_s=0.1)
    decimator = StreamingDecimator(source_rate_hz=16_000)

    output = decimator.process(fixture.samples)

    assert decimator.is_identity
    assert decimator.output_rate_hz == 16_000
    assert output.dtype == np.float32
    np.testing.assert_array_equal(output, fixture.samples)

    below = StreamingDecimator(source_rate_hz=8_000)
    assert below.is_identity
    assert below.output_rate_hz == 8_000


def test_output_rate_and_empty_chunks() -> None:
    decimator = StreamingDecimator(source_rate_hz=48_000)

    assert not decimator.is_identity
    assert decimator.output_rate_hz == 16_000
    assert decimator.process(np.zeros(0, dtype=np.float32)).shape == (0,)
    # An empty chunk mid-stream must not disturb the carried state.
    tone = sine_wave(frequency_hz=1_000.0, sample_rate_hz=48_000, duration_s=0.2)
    first = decimator.process(tone.samples[:4_800])
    decimator.process(np.zeros(0, dtype=np.float32))
    second = decimator.process(tone.samples[4_800:])
    whole = StreamingDecimator(source_rate_hz=48_000).process(tone.samples)
    np.testing.assert_allclose(np.concatenate([first, second]), whole, atol=1e-6)


def test_rejects_invalid_construction() -> None:
    with pytest.raises(ValueError, match="source_rate_hz"):
        StreamingDecimator(source_rate_hz=True)
    with pytest.raises(ValueError, match="source_rate_hz"):
        StreamingDecimator(source_rate_hz=48_000.0)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="target_rate_hz"):
        StreamingDecimator(source_rate_hz=48_000, target_rate_hz=True)
    with pytest.raises(ValueError, match="positive"):
        StreamingDecimator(source_rate_hz=0)
    with pytest.raises(ValueError, match="positive"):
        StreamingDecimator(source_rate_hz=48_000, target_rate_hz=-1)
    with pytest.raises(ValueError, match="num_taps"):
        StreamingDecimator(source_rate_hz=48_000, num_taps=2)
