"""Representative acoustic inputs built from the existing deterministic test helpers."""

import shutil
from pathlib import Path

import numpy as np
import parselmouth

from tests.helpers.streaming_audio import (
    alternating_voiced_unvoiced,
    clipped_sine,
    deterministic_noise,
    silence,
    vowel_like_harmonic,
)


def write_fixtures(output: Path, speech: Path) -> list[dict]:
    shutil.copyfile(speech, output / speech.name)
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
        {"id": name, "file": name, "config": {}, "expected": "complete"}
        for name in [speech.name, *audio]
    ]
    for case in cases:
        if case["id"] == "short.wav":
            case.update(expected="rejected", error_type="AudioTooShortError")
        elif case["id"] == "silence.wav":
            case.update(expected="rejected", error_type="UnusableAudioError")
    for case_id, filename, config in [
        ("speech-fixed-pitch", speech.name, {"adaptive_pitch": False}),
        (
            "speech-fixed-ceiling",
            speech.name,
            {
                "optimize_formant_ceiling": False,
                "max_formant": 5500,
            },
        ),
        ("speech-whole-recording", speech.name, {"formant_mode": "whole"}),
        ("speech-per-vowel", speech.name, {"formant_mode": "per_vowel"}),
        ("48k-without-preprocess", "vowel-180-48000.wav", {"preprocess": False}),
    ]:
        cases.append({"id": case_id, "file": filename, "config": config, "expected": "complete"})
    return cases
