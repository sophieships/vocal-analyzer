"""Run the same committed and generated inputs in native Python and Pyodide."""

import json
import math
from pathlib import Path

from report import environment, run_report

SPEECH = "cmu-slt-a0001.wav"


def run_suite(directory, progress=None):
    directory = Path(directory)
    defaults = json.loads((directory / "request-defaults.json").read_text())
    results = {}
    for case in json.loads((directory / "fixtures.json").read_text()):
        filename = case["file"]
        case_id = case["id"]
        if progress is not None:
            progress(case_id)
        outcome, elapsed, audio = run_report(directory / filename, defaults, case["settings"])
        if "error" in outcome:
            if case["expected"] != "rejected" or outcome["error"]["code"] != case["error_code"]:
                raise AssertionError(f"{case_id}: unexpected error {outcome['error']}")
            results[case_id] = {"status": "rejected", "error": outcome["error"]}
            continue
        if case["expected"] == "rejected":
            raise AssertionError(f"{case_id}: expected input rejection")
        report = outcome["report"]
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
                raise AssertionError(f"{case_id}: {name} is missing or nonfinite")
        for name in ["pitch_contour", "formant_tracks", "intensity_contour"]:
            if not report["timeline"][name]:
                raise AssertionError(f"{case_id}: {name} is empty")
        results[case_id] = {
            "status": "complete",
            "settings": case["settings"],
            "audio": audio,
            "elapsed_seconds": elapsed,
            "report": report,
        }
    if progress is not None:
        progress("speech_repeat.wav")
    outcome, elapsed, audio = run_report(directory / SPEECH, defaults, {})
    if outcome["report"]["timeline"] != results[SPEECH]["report"]["timeline"]:
        raise AssertionError("Repeated speech changed its timeline in the same interpreter")
    results["speech_repeat.wav"] = {
        "status": "complete",
        "settings": {},
        "audio": audio,
        "elapsed_seconds": elapsed,
        "report": outcome["report"],
    }
    return {
        "harness": json.loads((directory / "harness.json").read_text()),
        "environment": environment(),
        "results": results,
    }


if __name__ == "__main__":
    import sys

    print(json.dumps(run_suite(sys.argv[1]), allow_nan=False))
