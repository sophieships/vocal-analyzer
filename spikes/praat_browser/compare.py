"""Compare native and browser reports and write the browser release gate result.

Aggregate metrics use the repository's existing tolerances, and frame timestamps and
track values use ``TRACK_TOLERANCES``. Displayed metrics, missingness (including the
voicing pattern of the pitch and formant tracks), evidence, summaries, warnings,
settings, method versions and the provenance block without its runtime must match
exactly (ADR 0007 decision 3), and the native oracle must run on
the reference architecture declared in ``web/browser-runtime/runtime.lock.json``.
Both runs must use the same prepared site, and its runtime application must be built
from the harness commit.
"""

import json
import sys
from pathlib import Path

from vocal_analyzer.benchmark_reader.metric_lookup import numeric_metric
from vocal_analyzer.benchmark_reader.tolerances import METRIC_TOLERANCES

LOCK = Path(__file__).resolve().parents[2] / "web/browser-runtime/runtime.lock.json"
VERSION_COMPONENTS = ("python", "numpy", "parselmouth", "praat")
EXACT_FIELDS = (
    "metric_displays_equal",
    "evidence_equal",
    "summary_equal",
    "warnings_equal",
    "settings_equal",
    "method_versions_equal",
    "provenance_equal",
)


# Every native/browser delta in the reference-architecture evidence was 0, so frame
# timestamps must agree within 1e-9 s and every value column (F0 Hz; F1-F3 Hz; dB;
# peak amplitude) within 1e-9 of its magnitude. Waveform samples have no timestamp.
TRACK_TOLERANCES = {
    "pitch_contour": {"timestamp_seconds": 1e-9, "values_relative": 1e-9},
    "formant_tracks": {"timestamp_seconds": 1e-9, "values_relative": 1e-9},
    "intensity_contour": {"timestamp_seconds": 1e-9, "values_relative": 1e-9},
    "waveform_samples": {"timestamp_seconds": None, "values_relative": 1e-9},
}


def compare_tracks(a, b):
    tracks = {}
    for key, tolerance in TRACK_TOLERANCES.items():
        x, y = a["timeline"][key], b["timeline"][key]
        time_differences, value_differences, missingness = [], [], 0
        timestamps_outside, values_outside = 0, 0
        for left, right in zip(x, y, strict=True) if len(x) == len(y) else ():
            if tolerance["timestamp_seconds"] is None:
                values = [(left, right)]
            else:
                delta = abs(left[0] - right[0])
                time_differences.append(delta)
                timestamps_outside += delta > tolerance["timestamp_seconds"]
                values = zip(left[1:], right[1:], strict=True)
            for v1, v2 in values:
                if v1 is None or v2 is None:
                    missingness += v1 != v2
                    continue
                delta = abs(v1 - v2)
                value_differences.append(delta)
                values_outside += delta > tolerance["values_relative"] * max(abs(v1), abs(v2))
        tracks[key] = {
            "native_count": len(x),
            "browser_count": len(y),
            "max_absolute_delta": max(time_differences + value_differences, default=0),
            "max_timestamp_delta_seconds": max(time_differences, default=0),
            "max_measurement_delta": max(value_differences, default=0),
            "missingness_mismatches": missingness,
            "timestamps_outside_tolerance": timestamps_outside,
            "values_outside_tolerance": values_outside,
        }
    return tracks


def stamped(report, field, fallback):
    """``field`` of the report's provenance block, or its older location without one."""
    block = report.get("provenance")
    return block[field] if block is not None else report[fallback]


def provenance_without_runtime(report):
    block = report.get("provenance")
    return None if block is None else {k: v for k, v in block.items() if k != "runtime"}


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
        "metrics": metrics,
        "tracks": compare_tracks(a, b),
        "metric_displays_equal": a["metrics"] == b["metrics"],
        "evidence_equal": a["metric_evidence"] == b["metric_evidence"],
        "summary_equal": a["summary"] == b["summary"],
        "warnings_equal": a["analysis"].get("measurement_warnings")
        == b["analysis"].get("measurement_warnings"),
        "settings_equal": stamped(a, "analysis_settings", "analysis_settings")
        == stamped(b, "analysis_settings", "analysis_settings"),
        "method_versions_equal": stamped(a, "method_versions", "method_versions")
        == stamped(b, "method_versions", "method_versions"),
        "provenance_equal": provenance_without_runtime(a) == provenance_without_runtime(b),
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
            continue
        if comparison["missingness_mismatches"]:
            failures.append(f"{fixture}: {track} missingness differs")
        if comparison["timestamps_outside_tolerance"]:
            failures.append(f"{fixture}: {track} timestamps differ")
        if comparison["values_outside_tolerance"]:
            failures.append(f"{fixture}: {track} values exceed tolerance")
    failures.extend(f"{fixture}: {field} failed" for field in EXACT_FIELDS if not result[field])
    return failures


def compare(native, browser, reference_architecture):
    """Return the comparison and gate result for a native suite and a browser run."""
    run = browser["result"]
    harness, oracle, interpreter = native["harness"], native["environment"], run["environment"]
    expected_results, results = native["results"], run["results"]
    fixtures, failures = {}, []
    if run["harness"] != harness:
        failures.append("Native and browser runs used different prepared sites")
    if browser["runtime"]["id"] != harness["runtime_id"]:
        failures.append(
            f"Browser loaded runtime {browser['runtime']['id']}, "
            f"not the prepared runtime {harness['runtime_id']}"
        )
    if harness["application_source_revision"] != harness["commit"]:
        failures.append(
            f"Runtime application was built from {harness['application_source_revision']}, "
            f"not the harness commit {harness['commit']}"
        )
    if harness["uncommitted_changes"]:
        failures.append(f"The harness ran with uncommitted changes to {harness['commit']}")
    failures.extend(
        f"native/browser {component} versions differ"
        for component in VERSION_COMPONENTS
        if oracle[component] != interpreter[component]
    )
    if oracle["architecture"] != reference_architecture:
        failures.append(
            f"Native oracle architecture {oracle['architecture']} is not the "
            f"declared reference architecture {reference_architecture}"
        )
    if expected_results.keys() != results.keys():
        failures.append("Native/browser fixture identities differ")
    for fixture in sorted(expected_results.keys() & results.keys()):
        expected, actual = expected_results[fixture], results[fixture]
        if expected["status"] == "rejected":
            equal = expected == actual
            fixtures[fixture] = {"native": expected, "browser": actual, "equal": equal}
            if not equal:
                failures.append(f"{fixture}: expected rejection differs")
            continue
        if actual["status"] != "complete":
            failures.append(f"{fixture}: browser did not complete")
            continue
        if expected["audio"] != actual["audio"]:
            failures.append(f"{fixture}: decoded audio differs")
        if expected["settings"] != actual["settings"]:
            failures.append(f"{fixture}: native/browser input settings differ")
            continue
        fixtures[fixture] = {
            "input_settings": expected["settings"],
            "audio": {"native": expected["audio"], "browser": actual["audio"]},
            "elapsed_seconds": {
                "native": expected["elapsed_seconds"],
                "browser": actual["elapsed_seconds"],
            },
        } | compare_report(expected["report"], actual["report"])
        failures.extend(report_failures(fixture, fixtures[fixture]))
    gate = {
        "passed": not failures,
        "commit": harness["commit"],
        "runtime": {
            "id": harness["runtime_id"],
            "manifest_sha256": harness["runtime_manifest_sha256"],
            "application_sha256": harness["application_sha256"],
        },
        "reference_architecture": reference_architecture,
        "native_oracle": oracle,
        "browser": browser.get("browser"),
        "browser_interpreter": interpreter,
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
