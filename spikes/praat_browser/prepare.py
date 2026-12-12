"""Build an isolated static fixture/source bundle for the browser probe."""

import argparse
import hashlib
import json
import shutil
import subprocess
import zipfile
from pathlib import Path

from fixtures import write_fixtures

parser = argparse.ArgumentParser()
parser.add_argument("output", type=Path)
parser.add_argument("--runtime-dir", type=Path, required=True)
args = parser.parse_args()
root = Path(__file__).resolve().parents[2]

manifest_bytes = (args.runtime_dir / "manifest.json").read_bytes()
manifest = json.loads(manifest_bytes)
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
core = root / "web/vocal-core"
shutil.copyfile(core / "vocal_core_wasm.wasm", args.output / "vocal_core_wasm.wasm")
for source_ts in sorted(core.glob("*.ts")):
    if source_ts.name == "module-pin.ts":
        continue
    subprocess.run(
        [
            "node",
            "--input-type=module",
            "-e",
            "import { stripTypeScriptTypes } from 'node:module';"
            "import { readFileSync, writeFileSync } from 'node:fs';"
            "const js = stripTypeScriptTypes(readFileSync(process.argv[1], 'utf8'))"
            ".replace(/(from\\s+['\"]\\.\\/[^'\"]+)\\.ts(['\"])/g, '$1.js$2');"
            "writeFileSync(process.argv[2], js);",
            source_ts,
            args.output / f"{source_ts.stem}.js",
        ],
        check=True,
    )
fixtures = write_fixtures(args.output, root / "spikes/fixtures")
(args.output / "fixtures.json").write_text(json.dumps(fixtures))
catalog = json.loads((root / "web/app/application/catalog.json").read_text())
(args.output / "request-defaults.json").write_text(
    json.dumps({"config": catalog["config"], "preferences": catalog["preferences"]})
)


def git(*command):
    return subprocess.check_output(["git", *command], cwd=root, text=True).strip()


# The Pages release names a runtime by the SHA-256 of its manifest.json
# (web/deploy/assemble.mjs); runtime_id additionally names the runtime recipe.
(args.output / "harness.json").write_text(
    json.dumps(
        {
            "commit": git("rev-parse", "HEAD"),
            "uncommitted_changes": bool(git("status", "--porcelain", "--untracked-files=no")),
            "runtime_id": manifest["runtime_id"],
            "runtime_manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
            "application_sha256": manifest["application"]["sha256"],
            "application_source_revision": manifest["application"]["source_revision"],
        }
    )
)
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
