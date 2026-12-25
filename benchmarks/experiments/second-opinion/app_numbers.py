"""Run the shipped analysis and return the numbers a user sees."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import numpy as np

# The app reads settings on import, so point it away from any personal data first.
_SCRATCH = tempfile.mkdtemp(prefix="second-opinion-")
os.environ.setdefault("VOCAL_ANALYZER_DATA_DIR", _SCRATCH)
os.environ.setdefault("VOCAL_ANALYZER_CONFIG_DIR", _SCRATCH)

import parselmouth  # noqa: E402

from vocal_analyzer.engine.analyzer import analyze_sound  # noqa: E402
from vocal_analyzer.engine.audio import load_audio  # noqa: E402
from vocal_analyzer.models.results import AnalysisResult  # noqa: E402
from vocal_analyzer.summaries.metric_registry import build_metric_displays  # noqa: E402

REPOSITORY = Path(__file__).resolve().parents[3]
CLIPS = {
    "slt_wav": REPOSITORY / "spikes/fixtures/cmu-slt-a0001.wav",
    "slt_mp3": REPOSITORY / "spikes/fixtures/cmu-slt-a0001-mono.mp3",
    "slt_mp3_stereo": REPOSITORY / "spikes/fixtures/cmu-slt-a0001-stereo-44100.mp3",
}


def sound_of(samples: np.ndarray, rate: int) -> parselmouth.Sound:
    return parselmouth.Sound(np.asarray(samples, dtype=float), sampling_frequency=rate)


def analyze(samples: np.ndarray, rate: int) -> AnalysisResult:
    return analyze_sound(sound_of(samples, rate))


def shown(result: AnalysisResult) -> dict[str, float | None]:
    """Return the displayed value of each metric, by registry key."""
    return {row.key: row.value for row in build_metric_displays(result)}


def clip(name: str) -> tuple[np.ndarray, int]:
    """Load a public clip the way the app does, as mono samples."""
    sound = load_audio(CLIPS[name])
    return sound.values.mean(axis=0), round(sound.sampling_frequency)
