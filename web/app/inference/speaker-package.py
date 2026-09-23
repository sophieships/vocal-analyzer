"""Assemble an optional, integrity-pinned offline speaker package from local inputs."""

import argparse
import hashlib
import json
import shutil
from pathlib import Path

from vocal_analyzer.engine.neural.manifest import (
    WESPEAKER_VOXCELEB_RESNET34_MANIFEST,
    verify_sha256,
)

parser = argparse.ArgumentParser()
parser.add_argument("model", type=Path)
parser.add_argument("output", type=Path)
args = parser.parse_args()
root = Path(__file__).resolve().parents[3]
manifest = WESPEAKER_VOXCELEB_RESNET34_MANIFEST
verify_sha256(args.model, manifest)
args.output.mkdir(parents=True, exist_ok=True)
if any(args.output.iterdir()):
    raise ValueError("Speaker package output directory must be empty")
assets = []
files = []
part_size = 24 * 1024 * 1024
for source in (
    args.model,
    root / "node_modules/onnxruntime-web/dist/ort-wasm-simd-threaded.wasm",
    root / "node_modules/onnxruntime-web/dist/ort-wasm-simd-threaded.mjs",
    *sorted((Path(__file__).parent / "speaker-licenses").iterdir()),
):
    content = source.read_bytes()
    if len(content) > part_size:
        parts = []
        for index, offset in enumerate(range(0, len(content), part_size)):
            part = content[offset : offset + part_size]
            name = f"{source.name}.part-{index:03d}"
            (args.output / name).write_bytes(part)
            assets.append(
                {"path": name, "sha256": hashlib.sha256(part).hexdigest(), "size_bytes": len(part)}
            )
            parts.append(name)
        files.append(
            {
                "path": source.name,
                "sha256": hashlib.sha256(content).hexdigest(),
                "size_bytes": len(content),
                "parts": parts,
            }
        )
    else:
        target = args.output / source.name
        shutil.copyfile(source, target)
        assets.append(
            {
                "path": target.name,
                "sha256": hashlib.sha256(content).hexdigest(),
                "size_bytes": len(content),
            }
        )
(args.output / "manifest.json").write_text(
    json.dumps(
        {
            "schema_version": 1,
            "kind": "model",
            "package_id": manifest.name,
            "version": "LM-7bb2f06e9df1-114537c08f23-ort1.24.3",
            "versions": {
                "model": manifest.version,
                "onnxruntime-web": "1.24.3",
                "preprocessing": "114537c08f23d34dbf0df7b208717449af19ed6b9690fc54ff1a998312dce3d5",
            },
            "assets": assets,
            "files": files,
            "required_capabilities": ["webassembly", "worker", "crypto-subtle"],
            "estimated_memory_bytes": 536870912,
            "licenses": [
                {
                    "title": "WeSpeaker VoxCeleb ResNet34-LM model: CC-BY-4.0",
                    "url": "https://creativecommons.org/licenses/by/4.0/legalcode",
                },
                {
                    "title": "WeSpeaker model card and attribution",
                    "url": "https://huggingface.co/Wespeaker/wespeaker-voxceleb-resnet34-LM/tree/f0c48c298fd835726c27956a5d617bad7115627e",
                },
                {
                    "title": "ONNX Runtime MIT",
                    "url": "https://github.com/microsoft/onnxruntime/blob/v1.24.3/LICENSE",
                },
                {
                    "title": "ONNX Runtime third-party notices",
                    "url": "https://github.com/microsoft/onnxruntime/blob/v1.24.3/ThirdPartyNotices.txt",
                },
            ],
        },
        indent=2,
    )
    + "\n"
)
print(args.output / "manifest.json")
