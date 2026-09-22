"""Assemble an optional, integrity-pinned offline speaker package from local inputs."""
import argparse
import hashlib
import json
import shutil
from pathlib import Path

from vocal_analyzer.engine.neural.manifest import WESPEAKER_VOXCELEB_RESNET34_MANIFEST, verify_sha256

parser = argparse.ArgumentParser()
parser.add_argument("model", type=Path)
parser.add_argument("output", type=Path)
args = parser.parse_args()
root = Path(__file__).resolve().parents[3]
manifest = WESPEAKER_VOXCELEB_RESNET34_MANIFEST
verify_sha256(args.model, manifest)
args.output.mkdir(parents=True, exist_ok=True)
assets = []
for source in (
    args.model,
    root / "node_modules/onnxruntime-web/dist/ort-wasm-simd-threaded.wasm",
    root / "node_modules/onnxruntime-web/dist/ort-wasm-simd-threaded.mjs",
):
    target = args.output / source.name
    shutil.copyfile(source, target)
    assets.append({"path": target.name, "sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
                   "size_bytes": target.stat().st_size})
(args.output / "manifest.json").write_text(json.dumps({
    "schema_version": 1, "kind": "model", "package_id": manifest.name,
    "version": "LM-7bb2f06e9df1-114537c08f23-ort1.24.3",
    "versions": {"model": manifest.version, "onnxruntime-web": "1.24.3",
                 "preprocessing": "114537c08f23d34dbf0df7b208717449af19ed6b9690fc54ff1a998312dce3d5"},
    "assets": assets, "required_capabilities": ["wasm", "simd"],
    "estimated_memory_bytes": 536870912,
    "licenses": [{"title": "WeSpeaker Apache-2.0", "url": "https://huggingface.co/Wespeaker/wespeaker-voxceleb-resnet34-LM"},
                 {"title": "ONNX Runtime MIT", "url": "https://github.com/microsoft/onnxruntime/blob/v1.24.3/LICENSE"}],
}, indent=2) + "\n")
print(args.output / "manifest.json")
