"""Representative acoustic inputs built from the existing deterministic test helpers."""

import re
import shutil
import struct
from pathlib import Path

import numpy as np
import parselmouth

from tests.helpers.streaming_audio import (
    AudioFixture,
    alternating_voiced_unvoiced,
    clipped_sine,
    deterministic_noise,
    silence,
    vowel_like_harmonic,
)

WAVE_FORMAT_IEEE_FLOAT = 3
AUDIO_LENGTH_SOURCE = Path(__file__).resolve().parents[2] / "web/app/application/audio-length.ts"
SPEECH_GAP_SECONDS = 0.5


def analysis_max_seconds() -> int:
    """Return the browser's analysis cap, read from the TypeScript source that sets it."""
    pattern = r"^export const ANALYSIS_MAX_SECONDS = (\d+);$"
    match = re.search(pattern, AUDIO_LENGTH_SOURCE.read_text(), re.MULTILINE)
    if match is None:
        raise ValueError(f"ANALYSIS_MAX_SECONDS is not an integer literal in {AUDIO_LENGTH_SOURCE}")
    return int(match[1])


def repeated_speech(speech: parselmouth.Sound, *, duration_s: float) -> AudioFixture:
    """Return the speech recording repeated with silent gaps, cut to ``duration_s``."""
    rate = int(speech.sampling_frequency)
    gap = np.zeros(round(SPEECH_GAP_SECONDS * rate))
    period = np.concatenate([speech.values[0], gap])
    length = round(duration_s * rate)
    return AudioFixture(np.resize(period, length), rate)


def write_float32_wav(path: Path, sound: parselmouth.Sound) -> None:
    """Write a mono WAVE_FORMAT_IEEE_FLOAT file; Praat saves only integer PCM."""
    data = sound.values[0].astype("<f4").tobytes()
    rate = int(sound.sampling_frequency)
    fmt = struct.pack("<HHIIHHH", WAVE_FORMAT_IEEE_FLOAT, 1, rate, rate * 4, 4, 32, 0)
    fact = struct.pack("<I", sound.n_samples)
    chunks = b"".join(
        name + struct.pack("<I", len(body)) + body
        for name, body in [(b"fmt ", fmt), (b"fact", fact), (b"data", data)]
    )
    path.write_bytes(b"RIFF" + struct.pack("<I", 4 + len(chunks)) + b"WAVE" + chunks)


def write_fixtures(output: Path, fixtures: Path) -> list[dict]:
    """Write the fixture files to ``output`` and return the case manifest.

    Each case's ``settings`` are overrides of the application's default analysis
    settings, limited to fields the application lets a user change.
    """
    speech_path = fixtures / "cmu-slt-a0001.wav"
    committed = [
        speech_path,
        fixtures / "cmu-slt-a0001-mono.mp3",
        fixtures / "cmu-slt-a0001-stereo-44100.mp3",
    ]
    for path in committed:
        shutil.copyfile(path, output / path.name)
    speech = parselmouth.Sound(str(speech_path))
    speech.save(str(output / "cmu-slt-a0001-24bit.wav"), "WAV_24")
    speech.save(str(output / "cmu-slt-a0001.aiff"), "AIFF")
    speech.save(str(output / "cmu-slt-a0001.flac"), "FLAC")
    write_float32_wav(output / "cmu-slt-a0001-float32.wav", speech)
    speech_formats = [
        "cmu-slt-a0001-24bit.wav",
        "cmu-slt-a0001.aiff",
        "cmu-slt-a0001.flac",
        "cmu-slt-a0001-float32.wav",
    ]
    low = vowel_like_harmonic(f0_hz=80, duration_s=1.2)
    noisy = vowel_like_harmonic(f0_hz=180, duration_s=1.2)
    noisy_samples = noisy.samples + deterministic_noise(duration_s=1.2, amplitude=0.03).samples
    audio = {
        "vowel-80.wav": low,
        "vowel-120.wav": vowel_like_harmonic(f0_hz=120, duration_s=1),
        "vowel-250-stereo-44100.wav": vowel_like_harmonic(
            f0_hz=250,
            sample_rate_hz=44100,
            duration_s=1,
        ),
        "vowel-350.wav": vowel_like_harmonic(f0_hz=350, duration_s=1.2),
        "vowel-180-48000.wav": vowel_like_harmonic(
            f0_hz=180,
            sample_rate_hz=48000,
            duration_s=1.2,
        ),
        "noisy-vowel.wav": noisy._replace(samples=noisy_samples),
        "alternating.wav": alternating_voiced_unvoiced(segment_duration_s=0.16),
        "clipped.wav": clipped_sine(duration_s=1.2),
        "short.wav": vowel_like_harmonic(duration_s=0.25),
        "silence.wav": silence(),
        "speech-60s.wav": repeated_speech(speech, duration_s=60),
        "speech-cap.wav": repeated_speech(speech, duration_s=analysis_max_seconds()),
    }
    for name, fixture in audio.items():
        samples = fixture.samples
        if "stereo" in name:
            samples = np.stack([samples, samples * 0.8])
        parselmouth.Sound(samples, sampling_frequency=fixture.sample_rate_hz).save(
            str(output / name),
            "WAV",
        )
    cases = [
        {"id": name, "file": name, "settings": {}, "expected": "complete"}
        for name in [*(path.name for path in committed), *speech_formats, *audio]
    ]
    for case in cases:
        if case["id"] in {"short.wav", "silence.wav"}:
            case.update(expected="rejected", error_code="INVALID_AUDIO")
    for case_id, filename, settings in [
        ("speech-fixed-pitch", speech_path.name, {"adaptive_pitch": False}),
        ("speech-fixed-ceiling", speech_path.name, {"optimize_formant_ceiling": False}),
        (
            "speech-max-formant-no-preprocess",
            speech_path.name,
            {"max_formant_hz": 5000.0, "preprocess": False},
        ),
        ("speech-whole-recording", speech_path.name, {"formant_mode": "whole"}),
        ("speech-per-vowel", speech_path.name, {"formant_mode": "per_vowel"}),
        (
            "48k-narrow-pitch-range",
            "vowel-180-48000.wav",
            {"pitch_floor": 100.0, "pitch_ceiling": 300.0},
        ),
    ]:
        cases.append(
            {"id": case_id, "file": filename, "settings": settings, "expected": "complete"}
        )
    return cases
