"""Assemble an optional, integrity-pinned offline speaker package from local inputs."""

import argparse
import hashlib
import json
from pathlib import Path

from vocal_analyzer.engine.neural.manifest import (
    WESPEAKER_PREPROCESSING_ID,
    WESPEAKER_VOXCELEB_RESNET34_MANIFEST,
    verify_sha256,
)

parser = argparse.ArgumentParser()
parser.add_argument("model", type=Path)
parser.add_argument("output", type=Path)
args = parser.parse_args()
root = Path(__file__).resolve().parents[3]
runtime = json.loads(Path(__file__).with_name("speaker-runtime.json").read_text())
ort = root / "node_modules/onnxruntime-web"
ort_version = runtime["version"]
installed_version = json.loads((ort / "package.json").read_text())["version"]
if installed_version != ort_version:
    raise ValueError(f"Expected onnxruntime-web {ort_version}, found {installed_version}")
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
    *(ort / "dist" / name for name in runtime["sha256"]),
    *sorted((Path(__file__).parent / "speaker-licenses").iterdir()),
):
    content = source.read_bytes()
    sha256 = hashlib.sha256(content).hexdigest()
    if source.parent == ort / "dist" and sha256 != runtime["sha256"][source.name]:
        raise ValueError(f"ONNX Runtime {ort_version} SHA-256 mismatch: {source.name}")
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
                "sha256": sha256,
                "size_bytes": len(content),
                "parts": parts,
            }
        )
    else:
        (args.output / source.name).write_bytes(content)
        assets.append({"path": source.name, "sha256": sha256, "size_bytes": len(content)})
(args.output / "manifest.json").write_text(
    json.dumps(
        {
            "schema_version": 1,
            "kind": "model",
            "package_id": manifest.name,
            "version": (
                f"{manifest.version}-{manifest.sha256[:12]}-"
                f"{WESPEAKER_PREPROCESSING_ID[:12]}-ort{ort_version}"
            ),
            "versions": {
                "model": manifest.version,
                "onnxruntime-web": ort_version,
                "preprocessing": WESPEAKER_PREPROCESSING_ID,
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
                    "title": "ONNX Runtime MIT license and third-party notices",
                    "url": f"https://pypi.org/project/onnxruntime/{ort_version}/#files",
                },
            ],
        },
        indent=2,
    )
    + "\n"
)
print(args.output / "manifest.json")
