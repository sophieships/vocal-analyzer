"""Fail closed and retain compact native/browser numerical evidence."""

import argparse
import json
from pathlib import Path

import numpy as np

parser = argparse.ArgumentParser()
parser.add_argument("native", type=Path)
parser.add_argument("browser", type=Path)
parser.add_argument("output", type=Path)
args = parser.parse_args()
native = json.loads(args.native.read_text())
browser = json.loads(args.browser.read_text())
assert browser["status"] == "complete", browser
checks = {}
for name, expected in native["fixtures"].items():
    actual = browser["result"]["fixtures"][name]
    assert expected["shape"] == actual["shape"]
    feature_error = float(np.max(np.abs(np.array(expected["features"]) - actual["features"])))
    a = np.array(expected["embedding"])
    b = np.array(actual["embedding"])
    embedding_error = float(np.max(np.abs(a - b)))
    cosine = float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)))
    checks[name] = {
        "audio_sha256": expected["audio_sha256"],
        "shape": actual["shape"],
        "source_sample_rate": actual["source_sample_rate"],
        "source_channels": actual["source_channels"],
        "features_max_abs_error": feature_error,
        "embedding_max_abs_error": embedding_error,
        "embedding_cosine": cosine,
        "inference_ms": actual["inference_ms"],
        "passed": feature_error <= 1e-4 and embedding_error <= 1e-4 and cosine >= 0.999999,
    }
evidence = {
    "schema_version": 1,
    "status": "passed" if all(x["passed"] for x in checks.values()) else "failed",
    "model_sha256": native["model_sha256"],
    "runtime_manifest_sha256": native["runtime_manifest_sha256"],
    "runtime": browser["result"]["runtime"],
    "tolerances": {
        "features_max_abs": 1e-4,
        "embedding_max_abs": 1e-4,
        "embedding_min_cosine": 0.999999,
    },
    "native": {key: native[key] for key in ("onnxruntime", "parselmouth", "numpy")},
    "browser": browser["browser"],
    "browser_runtime": {
        key: browser["result"][key] for key in ("onnxruntime", "provider", "threads", "elapsed_ms")
    },
    "fixtures": checks,
}
args.output.write_text(json.dumps(evidence, indent=2) + "\n")
print(json.dumps(evidence, indent=2))
raise SystemExit(0 if evidence["status"] == "passed" else 1)
