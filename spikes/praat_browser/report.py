"""Shared native/browser acoustic report probe, using the production engine."""

import json
import os
import platform
import time

os.environ.setdefault("VOCAL_ANALYZER_DATA_DIR", "/tmp/vocal-praat-spike/data")
os.environ.setdefault("VOCAL_ANALYZER_CONFIG_DIR", "/tmp/vocal-praat-spike/config")

import numpy as np
import parselmouth

from vocal_analyzer.engine.analyzer import AnalysisConfig
from vocal_analyzer.engine.pipeline import (
    PipelineCapabilities,
    analysis_settings_payload,
    run_analysis_pipeline,
)
from vocal_analyzer.models.profiles import get_profile, resolve_effective_profile


def run_report(path, config_overrides=None):
    start = time.perf_counter()
    config = AnalysisConfig(**(config_overrides or {}))
    sound = parselmouth.Sound(str(path))
    profile = resolve_effective_profile(
        get_profile(config.goal_profile), {}, show_classification=True
    )
    report = run_analysis_pipeline(
        sound,
        config=config,
        profile=profile,
        show_classification=True,
        analysis_settings=analysis_settings_payload(config, model="small", backend="auto"),
        capabilities=PipelineCapabilities(),
        transcript_status={
            "state": "unavailable",
            "message": "Transcription unavailable for this recording.",
        },
    ).report
    report["provenance"] = {
        "python": platform.python_version(),
        "numpy": np.__version__,
        "parselmouth": parselmouth.__version__,
        "praat": parselmouth.PRAAT_VERSION,
        "architecture": platform.machine(),
        "elapsed_seconds": time.perf_counter() - start,
    }
    return report


if __name__ == "__main__":
    import sys

    print(json.dumps(run_report(sys.argv[1]), allow_nan=False))
