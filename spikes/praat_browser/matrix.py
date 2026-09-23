"""Run explicit desktop browser engines and existing acoustic parity gates."""

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("site", type=Path)
parser.add_argument("native", type=Path)
parser.add_argument("output", type=Path)
parser.add_argument(
    "--browser",
    action="append",
    required=True,
    help="chromium, firefox, webkit, or chromium=/path/to/chrome; repeat for each engine",
)
args = parser.parse_args()
script_dir = Path(__file__).resolve().parent
args.output.mkdir(parents=True, exist_ok=True)
manifest = json.loads((args.site / "runtime/manifest.json").read_text())
fixtures = json.loads((args.site / "fixtures.json").read_text())
native = json.loads(args.native.read_text())
results = {
    "passed": False,
    "harness": json.loads((args.site / "harness.json").read_text()),
    "runtime_versions": manifest["versions"],
    "wheel_sha256": manifest["parselmouth"]["sha256"],
    "native_oracle": native["environment"],
    "fixture_manifest_sha256": hashlib.sha256(
        (args.site / "fixtures.json").read_bytes()
    ).hexdigest(),
    "fixtures": fixtures,
    "physical_mobile_devices_tested": False,
    "browsers": {},
}
for specification in args.browser:
    engine, separator, executable = specification.partition("=")
    if engine not in {"chromium", "firefox", "webkit"} or (separator and engine != "chromium"):
        parser.error("Browser must be chromium, firefox, webkit, or chromium=/path/to/chrome")
    if engine in results["browsers"]:
        parser.error(f"Repeated browser: {engine}")
    destination = args.output / engine
    destination.mkdir(parents=True, exist_ok=True)
    with (destination / "execution.log").open("w") as log:
        execution = subprocess.run(
            [
                "node",
                str(script_dir / "run.cjs"),
                str(args.site),
                str(destination),
                executable or engine,
            ],
            stdout=log,
            stderr=subprocess.STDOUT,
        )
    evidence = {"execution_exit_code": execution.returncode, "comparison_exit_code": None}
    if execution.returncode == 0:
        with (
            (destination / "comparison.json").open("w") as out,
            (destination / "comparison.log").open("w") as err,
        ):
            comparison = subprocess.run(
                [
                    sys.executable,
                    str(script_dir / "compare.py"),
                    str(args.native),
                    str(destination / "browser.json"),
                ],
                stdout=out,
                stderr=err,
            )
        evidence["comparison_exit_code"] = comparison.returncode
        # compare.py writes nothing when it raises; comparison.log then holds the error.
        written = (destination / "comparison.json").read_text()
        evidence["gate"] = json.loads(written)["gate"] if written else None
        report = json.loads((destination / "browser.json").read_text())
        evidence["browser"] = report["browser"]
        evidence["observations"] = report["observations"]
        evidence["binding_operations"] = {
            name: operation["status"] for name, operation in report["operations"].items()
        }
    evidence["passed_existing_gate"] = (
        evidence["execution_exit_code"] == 0 and evidence["comparison_exit_code"] == 0
    )
    results["browsers"][engine] = evidence
    results["passed"] = all(
        result["passed_existing_gate"] for result in results["browsers"].values()
    )
    (args.output / "matrix.json").write_text(json.dumps(results, indent=2) + "\n")
    print(
        f"{engine}: execution={execution.returncode}, comparison={evidence['comparison_exit_code']}"
    )
if not results["passed"]:
    raise SystemExit(1)
