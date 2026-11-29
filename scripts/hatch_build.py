"""Package the frontend, render documentation and stamp the source revision."""

import os
import runpy
import subprocess
import tempfile
from pathlib import Path

from hatchling.builders.hooks.plugin.interface import BuildHookInterface


def _node_modules_current(root):
    """Whether ``npm ci`` last ran against the current package-lock.json.

    npm writes ``node_modules/.package-lock.json`` on every install. When it is
    newer than package-lock.json the installed packages already match, and
    running ``npm ci`` again would only delete and re-download them, breaking
    any process using them meanwhile (e.g. a test run in the same checkout).
    """
    installed = root / "node_modules" / ".package-lock.json"
    lock = root / "package-lock.json"
    return installed.is_file() and installed.stat().st_mtime >= lock.stat().st_mtime


def _build_revision(root):
    """The revision to stamp: the Docker build argument, the checkout's HEAD, or
    the stamp an unpacked sdist carries; None when there is none."""
    if os.environ.get("VOCAL_ANALYZER_REVISION"):
        return os.environ["VOCAL_ANALYZER_REVISION"]
    if (root / ".git").exists():
        return subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=True
        ).stdout.strip()
    sdist_stamp = root / "src/vocal_analyzer/_build.py"
    if sdist_stamp.is_file():
        return runpy.run_path(str(sdist_stamp))["REVISION"]
    return None


class CustomBuildHook(BuildHookInterface):
    def initialize(self, version, build_data):
        root = Path(self.root)
        # The stamp is written outside src/, so an editable install of the same
        # checkout never finds a stale one and reads git instead.
        revision = None if version == "editable" else _build_revision(root)
        if revision:
            stamp = Path(tempfile.mkdtemp()) / "_build.py"
            stamp.write_text(f'"""Written by hatch_build.py."""\n\nREVISION = {revision!r}\n')
            packaged = "vocal_analyzer" if self.target_name == "wheel" else "src/vocal_analyzer"
            build_data["force_include"][str(stamp)] = f"{packaged}/_build.py"
        if version != "editable":
            baselines = root / "benchmarks/baselines"
            artifacts = (
                baselines / "registry.json",
                *(baselines / "public").glob("*/metadata.json"),
                *(baselines / "public").glob("*/results.json"),
            )
            destination = (
                "benchmarks/baselines"
                if self.target_name == "sdist"
                else "vocal_analyzer/benchmark_reader/baseline_data"
            )
            for path in artifacts:
                relative = path.relative_to(baselines).as_posix()
                build_data["force_include"][str(path)] = f"{destination}/{relative}"
        if self.target_name != "wheel":
            return
        frontend = root / "src/vocal_analyzer/web/build"
        if version != "editable":
            # A checkout or an unpacked sdist builds the bundle; a Docker
            # builder copies in a prebuilt one and has no package.json.
            if (root / "package.json").exists():
                if not _node_modules_current(root):
                    subprocess.run(["npm", "ci"], cwd=root, check=True)
                subprocess.run(["npm", "run", "build"], cwd=root, check=True)
            if not (frontend / "index.html").is_file():
                raise RuntimeError("Frontend bundle missing; run make web-build before packaging")
            build_data["force_include"][str(frontend)] = "vocal_analyzer/web/build"
        output = root / "src/vocal_analyzer/web/docs/en"
        builder = runpy.run_path(str(root / "scripts/build_docs.py"))
        builder["build"](build_root=output)
        build_data["force_include"][str(output)] = "vocal_analyzer/web/docs/en"
