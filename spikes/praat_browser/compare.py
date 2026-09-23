"""Compare native and browser reports and write the browser release gate result.

Aggregate metrics use the repository's existing tolerances. Displayed metrics,
missingness, evidence, summaries, warnings, settings and method versions must match
exactly, and the native oracle must run on the reference architecture declared in
``web/browser-runtime/runtime.lock.json``.
"""

import json
import sys
from pathlib import Path

from benchmarks.metric_lookup import numeric_metric
from benchmarks.tolerances import METRIC_TOLERANCES

LOCK = Path(__file__).resolve().parents[2] / "web/browser-runtime/runtime.lock.json"
VERSION_COMPONENTS = ("python", "numpy", "parselmouth", "praat")
EXACT_FIELDS = (
    "metric_displays_equal",
    "evidence_equal",
    "summary_equal",
    "warnings_equal",
    "settings_equal",
    "method_versions_equal",
)


def compare_tracks(a, b):
    tracks = {}
    for key in ["pitch_contour", "formant_tracks", "intensity_contour", "waveform_samples"]:
        x, y = a["timeline"][key], b["timeline"][key]
        differences, time_differences, value_differences, missingness = [], [], [], 0
        for left, right in zip(x, y, strict=True) if len(x) == len(y) else ():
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
    return tracks


def compare_report(a, b):
    metrics = {}
    for name, tolerance in METRIC_TOLERANCES.items():
        x, y = numeric_metric(a["analysis"], name), numeric_metric(b["analysis"], name)
        missingness_equal = (x is None) == (y is None)
        metrics[name] = {
            "native": x,
            "browser": y,
            "absolute_delta": abs(x - y) if x is not None and y is not None else None,
            "missingness_equal": missingness_equal,
            "within_existing_tolerance": (
                abs(x - y) <= tolerance.allowed_delta(x)
                if x is not None and y is not None
                else missingness_equal
            ),
        }
    return {
        "provenance": {"native": a["provenance"], "browser": b["provenance"]},
        "metrics": metrics,
        "tracks": compare_tracks(a, b),
        "metric_displays_equal": a["metrics"] == b["metrics"],
        "evidence_equal": a["metric_evidence"] == b["metric_evidence"],
        "summary_equal": a["summary"] == b["summary"],
        "warnings_equal": a["analysis"].get("measurement_warnings")
        == b["analysis"].get("measurement_warnings"),
        "settings_equal": a["analysis_settings"] == b["analysis_settings"],
        "method_versions_equal": a["method_versions"] == b["method_versions"],
    }


def report_failures(fixture, result):
    failures = []
    for metric, comparison in result["metrics"].items():
        if not comparison["missingness_equal"]:
            failures.append(f"{fixture}: {metric} missingness differs")
        elif not comparison["within_existing_tolerance"]:
            failures.append(f"{fixture}: {metric} exceeds the existing aggregate tolerance")
    for track, comparison in result["tracks"].items():
        if comparison["native_count"] != comparison["browser_count"]:
            failures.append(f"{fixture}: {track} frame counts differ")
        elif comparison["missingness_mismatches"]:
            failures.append(f"{fixture}: {track} missingness differs")
    failures.extend(f"{fixture}: {field} failed" for field in EXACT_FIELDS if not result[field])
    return failures


def compare(native, browser, reference_architecture):
    """Return the comparison and gate result for a native suite and a browser run."""
    results = browser["result"]
    fixtures, failures, oracles = {}, [], {}
    if native.keys() != results.keys():
        failures.append("Native/browser fixture identities differ")
    for fixture in sorted(native.keys() & results.keys()):
        expected, actual = native[fixture], results[fixture]
        if expected["status"] == "rejected":
            equal = expected == actual
            fixtures[fixture] = {"native": expected, "browser": actual, "equal": equal}
            if not equal:
                failures.append(f"{fixture}: expected rejection differs")
            continue
        if actual["status"] != "complete":
            failures.append(f"{fixture}: browser did not complete")
            continue
        if expected["config"] != actual["config"]:
            failures.append(f"{fixture}: native/browser input settings differ")
            continue
        a, b = expected["report"], actual["report"]
        failures.extend(
            f"{fixture}: native/browser {component} versions differ"
            for component in VERSION_COMPONENTS
            if a["provenance"][component] != b["provenance"][component]
        )
        oracle = {key: a["provenance"][key] for key in ("architecture", *VERSION_COMPONENTS)}
        oracles[json.dumps(oracle, sort_keys=True)] = oracle
        fixtures[fixture] = {"input_settings": expected["config"]} | compare_report(a, b)
        failures.extend(report_failures(fixture, fixtures[fixture]))
    if len(oracles) != 1:
        failures.append("Native oracle provenance differs between fixtures")
    native_oracle = next(iter(oracles.values())) if len(oracles) == 1 else None
    if native_oracle is not None and native_oracle["architecture"] != reference_architecture:
        failures.append(
            f"Native oracle architecture {native_oracle['architecture']} is not the "
            f"declared reference architecture {reference_architecture}"
        )
    gate = {
        "passed": not failures,
        "reference_architecture": reference_architecture,
        "native_oracle": native_oracle,
        "browser": browser.get("browser"),
        "failures": failures,
    }
    return {"gate": gate, "fixtures": fixtures}


def main(argv):
    native = json.loads(Path(argv[1]).read_text())
    browser = json.loads(Path(argv[2]).read_text())
    reference = json.loads(LOCK.read_text())["parity"]["reference_architecture"]
    comparison = compare(native, browser, reference)
    print(json.dumps(comparison, indent=2))
    for failure in comparison["gate"]["failures"]:
        print(failure, file=sys.stderr)
    return 0 if comparison["gate"]["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
