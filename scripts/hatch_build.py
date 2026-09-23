"""Package the frontend and render documentation for Python installations."""

import runpy
import subprocess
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


class CustomBuildHook(BuildHookInterface):
    def initialize(self, version, build_data):
        if self.target_name != "wheel":
            return
        root = Path(self.root)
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
