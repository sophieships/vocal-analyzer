"""Run the same committed and generated inputs in native Python and Pyodide."""

import json
import math
from pathlib import Path

from report import run_report

from vocal_analyzer.engine.audio import AudioTooShortError, UnusableAudioError


def run_suite(directory, progress=None):
    directory = Path(directory)
    results = {}
    for case in json.loads((directory / "fixtures.json").read_text()):
        filename = case["file"]
        case_id = case["id"]
        if progress is not None:
            progress(case_id)
        try:
            report = run_report(directory / filename, case["config"])
        except (AudioTooShortError, UnusableAudioError) as error:
            if case["expected"] != "rejected" or type(error).__name__ != case["error_type"]:
                raise
            results[case_id] = {
                "status": "rejected",
                "error": str(error),
                "error_type": type(error).__name__,
            }
            continue
        if case["expected"] == "rejected":
            raise AssertionError(f"{case_id}: expected input rejection")
        analysis = report["analysis"]
        required = {
            "pitch": analysis["pitch"]["median"],
            "hnr": analysis["harmonicity"]["mean_hnr_db"],
            "cpps": analysis["voice_quality"]["cpps_db"],
            "jitter": analysis["voice_quality"]["jitter_local_percent"],
            "shimmer": analysis["voice_quality"]["shimmer_local_percent"],
        }
        for name, value in required.items():
            if value is None or not math.isfinite(value):
                raise AssertionError(f"{filename}: {name} is missing or nonfinite")
        for name in ["pitch_contour", "formant_tracks", "intensity_contour"]:
            if not report["timeline"][name]:
                raise AssertionError(f"{filename}: {name} is empty")
        results[case_id] = {"status": "complete", "config": case["config"], "report": report}
    if progress is not None:
        progress("speech_repeat.wav")
    repeated = run_report(directory / "cmu-slt-a0001.wav")
    original = results["cmu-slt-a0001.wav"]["report"]
    if repeated["timeline"] != original["timeline"]:
        raise AssertionError("Repeated speech changed its timeline in the same interpreter")
    results["speech_repeat.wav"] = {"status": "complete", "config": {}, "report": repeated}
    return results


if __name__ == "__main__":
    import sys

    print(json.dumps(run_suite(sys.argv[1]), allow_nan=False))
