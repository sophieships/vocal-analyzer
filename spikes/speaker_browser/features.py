"""Identical speaker feature probe executed by native Python and Pyodide."""

import parselmouth

from vocal_analyzer.engine.neural.speaker_embedding import compute_speaker_features


def probe_features(path):
    sound = parselmouth.Sound(str(path))
    features = compute_speaker_features(sound)
    return {
        "source_sample_rate": sound.sampling_frequency,
        "source_channels": sound.n_channels,
        "shape": list(features.shape),
        "features": features.ravel().tolist(),
    }
