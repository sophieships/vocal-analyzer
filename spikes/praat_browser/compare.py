"""Record empirical deltas using the repository's aggregate metric tolerances."""

import json
import sys
from pathlib import Path

from benchmarks.metric_lookup import numeric_metric
from benchmarks.tolerances import METRIC_TOLERANCES

native = json.loads(Path(sys.argv[1]).read_text())
browser = json.loads(Path(sys.argv[2]).read_text())["result"]
if native.keys() != browser.keys():
    raise SystemExit("Native/browser fixture identities differ")
summary = {}
for fixture, expected in native.items():
    actual = browser[fixture]
    if expected["status"] == "rejected":
        summary[fixture] = {"native": expected, "browser": actual, "equal": expected == actual}
        continue
    if actual["status"] != "complete":
        raise SystemExit(f"{fixture}: browser did not complete")
    if expected["config"] != actual["config"]:
        raise SystemExit(f"{fixture}: native/browser input settings differ")
    a, b = expected["report"], actual["report"]
    for component in ("python", "numpy", "parselmouth", "praat"):
        if a["provenance"][component] != b["provenance"][component]:
            raise SystemExit(f"{fixture}: native/browser {component} versions differ")
    metrics = {}
    for name, tolerance in METRIC_TOLERANCES.items():
        x, y = numeric_metric(a["analysis"], name), numeric_metric(b["analysis"], name)
        metrics[name] = {
            "native": x,
            "browser": y,
            "absolute_delta": abs(x - y) if x is not None and y is not None else None,
            "within_existing_tolerance": (
                abs(x - y) <= tolerance.allowed_delta(x)
                if x is not None and y is not None
                else x == y
            ),
        }
    tracks = {}
    for key in ["pitch_contour", "formant_tracks", "intensity_contour", "waveform_samples"]:
        x, y = a["timeline"][key], b["timeline"][key]
        differences, time_differences, value_differences, missingness = [], [], [], 0
        for left, right in zip(x, y, strict=True):
            pairs = zip(left, right, strict=True) if isinstance(left, list) else [(left, right)]
            for column, (v1, v2) in enumerate(pairs):
                if v1 is None or v2 is None:
                    missingness += v1 != v2
                elif isinstance(v1, (float, int)):
                    delta = abs(v1 - v2)
                    differences.append(delta)
                    target = (
                        time_differences
                        if isinstance(left, list) and column == 0
                        else value_differences
                    )
                    target.append(delta)
        tracks[key] = {
            "native_count": len(x),
            "browser_count": len(y),
            "max_absolute_delta": max(differences, default=0),
            "max_timestamp_delta_seconds": max(time_differences, default=0),
            "max_measurement_delta": max(value_differences, default=0),
            "missingness_mismatches": missingness,
        }
    summary[fixture] = {
        "provenance": {"native": a["provenance"], "browser": b["provenance"]},
        "input_settings": expected["config"],
        "metrics": metrics,
        "tracks": tracks,
        "metric_displays_equal": a["metrics"] == b["metrics"],
        "evidence_equal": a["metric_evidence"] == b["metric_evidence"],
        "summary_equal": a["summary"] == b["summary"],
        "warnings_equal": a["analysis"].get("measurement_warnings")
        == b["analysis"].get("measurement_warnings"),
        "settings_equal": a["analysis_settings"] == b["analysis_settings"],
        "method_versions_equal": a["method_versions"] == b["method_versions"],
    }
print(json.dumps(summary, indent=2))
for fixture, result in summary.items():
    if "metrics" not in result:
        if not result["equal"]:
            raise SystemExit(f"{fixture}: expected rejection differs")
        continue
    for metric, comparison in result["metrics"].items():
        if not comparison["within_existing_tolerance"]:
            raise SystemExit(f"{fixture}: {metric} exceeds the existing aggregate tolerance")
    for track, comparison in result["tracks"].items():
        if comparison["missingness_mismatches"]:
            raise SystemExit(f"{fixture}: {track} missingness differs")
    for field in (
        "evidence_equal",
        "summary_equal",
        "warnings_equal",
        "settings_equal",
        "method_versions_equal",
    ):
        if not result[field]:
            raise SystemExit(f"{fixture}: {field} failed")
