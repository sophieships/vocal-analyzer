"""The signals behind every committed Rust core replay input, and the writer of that file.

``replay.py`` reads the replay set from ``tests/fixtures/rust_core/replay_inputs.npz.xz``
instead of computing it, because these signals come from platform-dependent arithmetic:
NumPy's ``sin`` and ``exp`` and the random generator's transforms differ in last bits
between macOS arm64 and Linux x86_64, and so does ``scipy.signal.resample_poly`` (its
filter taps and its multiply-adds), which brings the 16 kHz recordings to each
microphone rate. A last-bit difference survives the cast to float32 often enough to
change a stream, and the committed packets are only valid on the inputs that made them.

``write_inputs`` computes every signal below, cast to float32, and stores them under
their input names in one uncompressed ``.npz`` inside an xz stream;
``generate_packet_fixtures.py`` calls it before it computes the packets.

- The replay set (``replay.REPLAY_SIGNALS``): synthetic signals and the first 4 s of two
  16 kHz recordings, upsampled, at each microphone rate; jfk.wav in full at each rate
  (``jfk-full``), which adds 11 s of real speech that never reaches the sibilant
  detector.
- The octave scenarios of ``tests/test_realtime/test_analyzer.py`` at each rate (a
  sustained dominant second harmonic, a genuine octave jump, and that jump under noise
  with seeds 0 and 616).
- The 16 kHz signals of ``test_analyzer_edge_parity.py``: one per pitch limit, the two
  standalone-confidence constructions, and the 80 ms sine of
  ``test_analyzer_tie_rules.py`` whose unrounded F0 lies within its tau of 220.005 Hz.
"""

from __future__ import annotations

import io
import lzma
import wave
from pathlib import Path

import numpy as np
from scipy.signal import resample_poly

from tests.helpers import streaming_audio as audio
from tests.test_realtime.test_analyzer import _breathy_mix
from tests.test_rust_core import replay

RECORDINGS = {
    "cmu-slt-a0001": replay.REPO / "spikes/fixtures/cmu-slt-a0001.wav",
    "jfk": replay.REPO / "web/browser-speech/fixtures/jfk.wav",
}
RECORDING_SECONDS = 4.0
# Polyphase factors from the recordings' 16 kHz to each microphone rate.
POLYPHASE = {48_000: (3, 1), 44_100: (441, 160)}
EDGE_RATE = 16_000


def _synthetic(rate: int) -> dict[str, np.ndarray]:
    return {
        "sine-220": audio.sine_wave(frequency_hz=220.0, sample_rate_hz=rate).samples,
        "clipped-sine": audio.clipped_sine(sample_rate_hz=rate).samples,
        "vowel-180": audio.vowel_like_harmonic(f0_hz=180.0, sample_rate_hz=rate).samples,
        "vowel-260": audio.vowel_like_harmonic(f0_hz=260.0, sample_rate_hz=rate).samples,
        "noise": audio.deterministic_noise(sample_rate_hz=rate).samples,
        "fricative": audio.fricative_like_noise(sample_rate_hz=rate).samples,
        "alternating": audio.alternating_voiced_unvoiced(sample_rate_hz=rate).samples,
        "silence": audio.silence(sample_rate_hz=rate, duration_s=0.5).samples,
    }


def _recording(path: Path, rate: int, seconds: float) -> np.ndarray:
    with wave.open(str(path), "rb") as reader:
        assert reader.getframerate() == 16_000 and reader.getsampwidth() == 2
        frames = reader.readframes(int(16_000 * seconds))
    pcm = np.frombuffer(frames, dtype="<i2").astype(np.float64) / 32768.0
    up, down = POLYPHASE[rate]
    return resample_poly(pcm, up, down)


def _octave_signals(rate: int) -> dict[str, np.ndarray]:
    def complex_tone(amplitudes: tuple[float, float], duration_s: float) -> np.ndarray:
        return audio.harmonic_complex(
            frequency_hz=170.0, sample_rate_hz=rate, duration_s=duration_s, amplitudes=amplitudes
        ).samples

    def sine(frequency_hz: float, duration_s: float, amplitude: float = 0.5) -> np.ndarray:
        return audio.sine_wave(
            frequency_hz=frequency_hz,
            sample_rate_hz=rate,
            duration_s=duration_s,
            amplitude=amplitude,
        ).samples

    upper = sine(340.0, 0.400)
    signals = {
        "dominant-h2": np.concatenate(
            [complex_tone((0.8, 0.15), 0.200), complex_tone((0.05, 0.8), 0.280)]
        ),
        "octave-jump": np.concatenate([sine(170.0, 0.200), upper]),
    }
    for seed in (0, 616):
        noise = np.random.default_rng(seed).normal(0.0, 0.03, len(upper))
        signals[f"noisy-octave-jump-{seed}"] = np.concatenate([sine(170.0, 0.200), upper + noise])
    return signals


def _silence(duration_s: float) -> np.ndarray:
    return np.zeros(round(EDGE_RATE * duration_s), dtype=np.float32)


def _octave_flip(duration_s: float) -> np.ndarray:
    """A 170 Hz voice, then a dominant second harmonic: the prior holds, then releases."""
    return np.concatenate(
        [
            audio.harmonic_complex(duration_s=0.5, amplitudes=(0.8, 0.15)).samples,
            audio.harmonic_complex(duration_s=duration_s, amplitudes=(0.05, 0.8)).samples,
        ]
    )


def _seeded_breath(seed_s: float, breath_hz: float, seed_hz: float = 170.0) -> np.ndarray:
    """A clear ``seed_hz`` voice for ``seed_s``, then 0.3 s of a moderate-confidence breath."""
    seed = audio.harmonic_complex(
        frequency_hz=seed_hz, duration_s=seed_s, amplitudes=(0.8, 0.15)
    ).samples
    return np.concatenate([seed, _breathy_mix(breath_hz, 0.3)])


def _tone(frequency_hz: float, samples: int, amplitudes: tuple[float, ...]) -> np.ndarray:
    t = np.arange(samples) / EDGE_RATE
    harmonics = (
        a * np.sin(2 * np.pi * frequency_hz * (k + 1) * t) for k, a in enumerate(amplitudes)
    )
    return np.asarray(sum(harmonics), dtype=np.float32)


def _octave_bound(free_hz: float) -> np.ndarray:
    """A 169.92 Hz voice whose dominant second harmonic releases its hold at 0.5 s into a
    spectral conflict at 170.0 Hz, then 0.125 s of a ``free_hz`` tone over weak first and
    third harmonics of the voice, which keep its lower-octave support."""
    voice, hop = 169.92, round(EDGE_RATE * 0.125)
    t = np.arange(hop) / EDGE_RATE
    free = 0.65 * np.sin(2 * np.pi * free_hz * t) + 0.025 * np.sin(2 * np.pi * voice * t)
    free += 0.025 * np.sin(6 * np.pi * voice * t)
    return np.concatenate(
        [
            _tone(voice, 8 * EDGE_RATE // 16, (0.8, 0.15)),
            _tone(voice, 6 * EDGE_RATE // 16, (0.05, 0.8)),
            np.asarray(free, dtype=np.float32),
        ]
    )


def _release_bound(
    base_hz: float, harmonics: dict[int, float], detuned: dict[int, float]
) -> np.ndarray:
    """A 170 Hz voice for 0.5 s, then 0.2 s of harmonics of ``base_hz`` (``detuned``
    scales a harmonic's frequency), at a peak of 0.6. The prior holds onto the voice's
    lag for three 0.05 s packets and releases at 0.65 s, where the held F0 and the free
    F0 come out of the same window; the amplitudes come from a search that keeps the
    free lag the global peak and a held peak inside the prior's window."""
    t = np.arange(round(EDGE_RATE * 0.2)) / EDGE_RATE
    mix = sum(
        a * np.sin(2 * np.pi * base_hz * k * detuned.get(k, 1.0) * t) for k, a in harmonics.items()
    )
    peaked = 0.6 * mix / np.abs(mix).max()
    return np.concatenate(
        [_tone(170.0, EDGE_RATE // 2, (0.8, 0.15)), np.asarray(peaked, np.float32)]
    )


# fmt: off
_RELEASE_1_8 = {
    2: 0.2, 3: 0.2, 5: 0.2, 7: 0.1, 9: 1.0, 10: 0.5, 12: 0.3, 13: 0.4, 17: 0.3, 20: 0.7,
    23: 0.2, 25: 0.3, 26: 0.1, 27: 0.2, 28: 0.3, 29: 0.4, 32: 0.1, 33: 0.3, 34: 0.3,
    35: 1.0, 36: 0.2, 38: 0.2, 39: 0.2,
}
_RELEASE_2_2 = {
    1: 0.6, 2: 0.2, 4: 0.2, 10: 1.0, 11: 0.2, 12: 0.5, 13: 0.2, 16: 0.2, 18: 0.3, 19: 0.3,
    20: 0.3, 21: 0.5, 22: 0.8, 23: 0.2, 24: 0.6, 29: 0.3, 30: 0.9, 31: 0.1, 32: 0.1,
    33: 0.4, 35: 1.0, 36: 0.2, 39: 0.2, 40: 0.3, 41: 0.2,
}
# fmt: on


def _limit_signals() -> dict[str, np.ndarray]:
    """One signal per case of ``test_analyzer_edge_parity.LIMITS``, by case name."""
    return {
        "silence at the limit": np.concatenate(
            [
                audio.sine_wave(frequency_hz=170.0, duration_s=0.4).samples,
                _silence(0.35),
                audio.sine_wave(frequency_hz=340.0, duration_s=0.3).samples,
            ]
        ),
        "override at the limit": _octave_flip(0.3),
        "conflict at the limit": _octave_flip(1.8),
        "two anchors": _seeded_breath(0.08, 178.0),
        "three anchors": _seeded_breath(0.12, 178.0),
        "octave ratio of 1.8": _octave_bound(305.94140625),
        "octave ratio of 2.2": _octave_bound(373.765625),
        "release ratio of 1.8": _release_bound(34.0, _RELEASE_1_8, {}),
        "release ratio of 2.2": _release_bound(34.0 * 0.99925, _RELEASE_2_2, {11: 0.9897}),
        "context margin": _seeded_breath(0.3, 236.0),
        "context margin of 1.4": _seeded_breath(0.3, 233.9, seed_hz=170.12),
        "context margin of 1/1.4": _seeded_breath(0.3, 120.0, seed_hz=169.6),
    }


def _standalone(below: bool) -> np.ndarray:
    """An 80 ms float32 220 Hz sine in noise, with samples set where a bisection on the
    reference's confidence left them: 0.7500000000000001, or 0.7499999999389595 below."""
    t = np.arange(1280) / EDGE_RATE
    noise = np.random.default_rng(0).normal(size=1280)
    signal = np.asarray(0.25 * np.sin(2 * np.pi * 220 * t) + 0.10115731835649747 * noise)
    signal = signal.astype(np.float32)
    signal[[507, 1262, 1273]] = [
        -0.0002845404960680753,
        0.001664795563556254,
        3.0653071007691324e-4,
    ]
    if below:
        signal[500] = -0.04599109664559364
    return signal


def _f0_rounding_tie() -> np.ndarray:
    """An 80 ms float32 sine whose unrounded F0 lies 3.4e-10 Hz from 220.005, within its
    tau of 1.25e-9."""
    t = np.arange(1280) / EDGE_RATE
    return np.asarray(0.25 * np.sin(2 * np.pi * 219.76818495307117 * t), dtype=np.float32)


def synthesize() -> dict[str, np.ndarray]:
    """Every committed input, by its name in the file."""
    signals: dict[str, np.ndarray] = {}
    for rate in POLYPHASE:
        found = _synthetic(rate)
        found.update(
            {name: _recording(path, rate, RECORDING_SECONDS) for name, path in RECORDINGS.items()}
        )
        found.update(_octave_signals(rate))
        found["jfk-full"] = _recording(RECORDINGS["jfk"], rate, 60.0)
        signals.update({f"{name}-{rate}": samples for name, samples in found.items()})
    signals.update({f"limit: {name}": samples for name, samples in _limit_signals().items()})
    signals["standalone: at"] = _standalone(below=False)
    signals["standalone: below"] = _standalone(below=True)
    signals["f0 rounding tie"] = _f0_rounding_tie()
    return {name: np.asarray(samples, dtype=np.float32) for name, samples in signals.items()}


def write_inputs(path: Path = replay.INPUTS) -> dict[str, np.ndarray]:
    signals = synthesize()
    buffer = io.BytesIO()
    np.savez(buffer, **signals)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(lzma.compress(buffer.getvalue(), preset=9 | lzma.PRESET_EXTREME))
    return signals
