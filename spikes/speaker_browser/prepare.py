"""Prepare the public fixture and exact model for an isolated speaker parity run."""

import argparse
import hashlib
import json
import shutil
import subprocess
import zipfile
from pathlib import Path

import numpy as np
import onnxruntime
import parselmouth
import platformdirs
from features import probe_features

from vocal_analyzer.engine.neural.manifest import WESPEAKER_VOXCELEB_RESNET34_MANIFEST
from vocal_analyzer.engine.neural.speaker_embedding import compute_speaker_embedding

parser = argparse.ArgumentParser()
parser.add_argument("output", type=Path)
parser.add_argument("--model", type=Path, required=True)
parser.add_argument("--runtime", type=Path, required=True)
args = parser.parse_args()
root = Path(__file__).resolve().parents[2]
args.output.mkdir(parents=True, exist_ok=True)
subprocess.run(
    [
        str(root / "node_modules/.bin/esbuild"),
        str(root / "web/app/inference/speaker.worker.ts"),
        "--bundle",
        "--format=esm",
        "--platform=browser",
        f"--outfile={args.output / 'speaker.worker.mjs'}",
    ],
    check=True,
)
for name in ("index.html", "worker.js", "features.py"):
    shutil.copyfile(Path(__file__).parent / name, args.output / name)
runtime_manifest = json.loads((args.runtime / "manifest.json").read_text())
shutil.copytree(args.runtime, args.output / "runtime", dirs_exist_ok=True)
model = WESPEAKER_VOXCELEB_RESNET34_MANIFEST
shutil.copyfile(args.model, args.output / model.filename)
ort = root / "node_modules/onnxruntime-web/dist"
for name in ("ort.wasm.min.mjs", "ort-wasm-simd-threaded.mjs", "ort-wasm-simd-threaded.wasm"):
    shutil.copyfile(ort / name, args.output / name)
shutil.copyfile(root / "spikes/fixtures/cmu-slt-a0001.wav", args.output / "cmu-slt-a0001.wav")
fixture = args.output / "cmu-slt-a0001.wav"
# Exercise native Praat stereo conversion/resampling with the same public speech.
sound = parselmouth.Sound(str(fixture)).resample(44100, 50)
parselmouth.Sound(np.vstack([sound.values, sound.values * 0.8]), 44100).save(
    str(args.output / "cmu-slt-a0001-stereo44100.wav"), "WAV"
)
fixtures = ["cmu-slt-a0001.wav", "cmu-slt-a0001-stereo44100.wav"]
(args.output / "fixtures.json").write_text(json.dumps(fixtures))
results = {}
for name in fixtures:
    path = args.output / name
    result = probe_features(path)
    embedding, _, _ = compute_speaker_embedding(parselmouth.Sound(str(path)), model, args.model)
    result["embedding"] = embedding.tolist()
    result["audio_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    results[name] = result
(args.output / "native.json").write_text(
    json.dumps(
        {
            "fixtures": results,
            "onnxruntime": onnxruntime.__version__,
            "parselmouth": parselmouth.__version__,
            "numpy": np.__version__,
            "model_sha256": model.sha256,
            "runtime": runtime_manifest["versions"],
            "runtime_manifest_sha256": hashlib.sha256(
                (args.runtime / "manifest.json").read_bytes()
            ).hexdigest(),
        }
    )
)
with zipfile.ZipFile(args.output / "source.zip", "w", zipfile.ZIP_DEFLATED) as archive:
    for base in (root / "src/vocal_analyzer", Path(platformdirs.__file__).parent):
        for path in base.rglob("*.py"):
            archive.write(path, path.relative_to(base.parent))
print(args.output)
