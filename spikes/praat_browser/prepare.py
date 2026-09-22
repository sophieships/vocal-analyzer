"""Build an isolated static fixture/source bundle for the browser probe."""

import argparse
import hashlib
import json
import shutil
import zipfile
from pathlib import Path

import numpy as np
import parselmouth
import platformdirs

from tests.helpers.streaming_audio import silence, vowel_like_harmonic

parser = argparse.ArgumentParser()
parser.add_argument("output", type=Path)
parser.add_argument("--wheel", type=Path, required=True)
args = parser.parse_args()
root = Path(__file__).resolve().parents[2]

expected = "641e4607cd2dd7478085a000fc1b1602c026cafee7cac01800450b88ec018471"
if hashlib.sha256(args.wheel.read_bytes()).hexdigest() != expected:
    raise ValueError("Wheel SHA-256 does not match the inspected historical artifact")
args.output.mkdir(parents=True, exist_ok=True)
for name in ["index.html", "worker.js", "report.py", "suite.py"]:
    shutil.copyfile(Path(__file__).parent / name, args.output / name)
shutil.copyfile(args.wheel, args.output / args.wheel.name)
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
with zipfile.ZipFile(args.output / "source.zip", "w", zipfile.ZIP_DEFLATED) as archive:
    for base in [root / "src/vocal_analyzer", Path(platformdirs.__file__).parent]:
        for path in base.rglob("*"):
            if path.is_file() and path.suffix in {".py", ".json"}:
                archive.write(path, path.relative_to(base.parent))
print(args.output)
