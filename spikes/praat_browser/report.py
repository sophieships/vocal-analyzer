"""Run one recording through the browser application's production entry point.

The request matches the one the application's acoustic worker
(``web/app/worker/acoustic.worker.ts``) passes to ``browser_entry.analyze_json``:
the default configuration, preferences and analysis settings from
``web/app/application/catalog.json``, with the fixture's setting overrides, and no
speaker model installed.
"""

import hashlib
import json
import os
import platform
import sys
import time

os.environ.setdefault("VOCAL_ANALYZER_DATA_DIR", "/tmp/vocal-praat-spike/data")
os.environ.setdefault("VOCAL_ANALYZER_CONFIG_DIR", "/tmp/vocal-praat-spike/config")

import numpy as np
import parselmouth
from browser_entry import analyze_json
from vocal_analyzer.engine.audio import load_audio


def environment():
    """Versions and architecture of the interpreter running the analysis."""
    return {
        "python": platform.python_version(),
        "numpy": np.__version__,
        "parselmouth": parselmouth.__version__,
        "praat": parselmouth.PRAAT_VERSION,
        "architecture": platform.machine(),
        "system": platform.system(),
    }


def analysis_request(defaults, settings):
    config = defaults["config"]
    return {
        "settings": config["analysis_settings"] | settings,
        "config": config,
        "preferences": defaults["preferences"],
        "speakerUnavailableReason": "model_not_installed",
    }


def run_report(path, defaults, settings):
    """Return the entry point's outcome, duration and decoded audio identity."""
    start = time.perf_counter()
    if sys.platform == "emscripten":
        from __main__ import browser_audio

        mono = browser_audio(path.name)
        samples, rate = np.asarray(mono.samples.to_py()), mono.sampleRate
    else:
        sound = load_audio(path)
        samples, rate = sound.values[0], sound.sampling_frequency
    audio = {
        "sample_rate": rate,
        "samples": len(samples),
        "sha256": hashlib.sha256(samples.astype("<f4", copy=False)).hexdigest(),
    }
    encoded = analyze_json(
        json.dumps(analysis_request(defaults, settings)),
        samples,
        rate,
        lambda message: None,
        lambda: False,
    )
    return json.loads(encoded), time.perf_counter() - start, audio
