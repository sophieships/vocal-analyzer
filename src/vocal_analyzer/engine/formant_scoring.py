"""Burg candidate scoring through the shared saved-analysis core."""

import numpy as np
import parselmouth

from vocal_analyzer.engine.saved import core, pcm


def score_ceiling(
    sound: parselmouth.Sound, order: int, ceiling: int, times: np.ndarray
) -> np.ndarray:
    return core.score_ceiling(*pcm(sound), ceiling, order, times - sound.xmin)
