"""Build an isolated static fixture/source bundle for the browser probe."""

import argparse
import hashlib
import json
import shutil
import zipfile
from pathlib import Path

import numpy as np
import parselmouth

from tests.helpers.streaming_audio import silence, vowel_like_harmonic

parser = argparse.ArgumentParser()
parser.add_argument("output", type=Path)
parser.add_argument("--runtime-dir", type=Path, required=True)
args = parser.parse_args()
root = Path(__file__).resolve().parents[2]

manifest = json.loads((args.runtime_dir / "manifest.json").read_text())
if manifest["schema_version"] != 1:
    raise ValueError("Unsupported runtime manifest version")
for artifact in [
    *manifest["pyodide"]["files"],
    manifest["parselmouth"],
    manifest["application"],
    manifest["source"],
    manifest["build_record"],
]:
    path = args.runtime_dir / artifact["path"]
    with path.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    if digest != artifact["sha256"] or path.stat().st_size != artifact["size_bytes"]:
        raise ValueError(f"Runtime artifact does not match its manifest: {path}")
args.output.mkdir(parents=True, exist_ok=True)
for name in ["index.html", "worker.js", "report.py", "suite.py"]:
    shutil.copyfile(Path(__file__).parent / name, args.output / name)
shutil.copyfile(root / "web/browser-runtime/operations.py", args.output / "operations.py")
shutil.copytree(args.runtime_dir, args.output / "runtime", dirs_exist_ok=True)
shutil.copyfile(root / "spikes/fixtures/cmu-slt-a0001.wav", args.output / "cmu-slt-a0001.wav")
fixtures = ["cmu-slt-a0001.wav"]
for name, audio in [
    ("vowel-120.wav", vowel_like_harmonic(f0_hz=120, duration_s=1)),
    (
        "vowel-250-stereo-44100.wav",
        vowel_like_harmonic(
            f0_hz=250,
            sample_rate_hz=44100,
            duration_s=1,
        ),
    ),
    ("silence.wav", silence()),
]:
    samples = audio.samples
    if "stereo" in name:
        samples = np.stack([samples, samples * 0.8])
    parselmouth.Sound(samples, sampling_frequency=audio.sample_rate_hz).save(
        str(args.output / name),
        "WAV",
    )
    fixtures.append(name)
(args.output / "fixtures.json").write_text(json.dumps(fixtures))
with zipfile.ZipFile(args.runtime_dir / manifest["parselmouth"]["path"]) as wheel:
    (args.output / "package-sizes.json").write_text(
        json.dumps(
            {
                "wheel_compressed_bytes": manifest["parselmouth"]["size_bytes"],
                "wheel_expanded_bytes": sum(entry.file_size for entry in wheel.infolist()),
                "application_compressed_bytes": manifest["application"]["size_bytes"],
            }
        )
    )
print(args.output)
