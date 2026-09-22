"""Package the frontend and render documentation for Python installations."""

import runpy
import subprocess
from pathlib import Path

from hatchling.builders.hooks.plugin.interface import BuildHookInterface


class CustomBuildHook(BuildHookInterface):
    def initialize(self, version, build_data):
        if self.target_name != "wheel":
            return
        root = Path(self.root)
        frontend = root / "src/vocal_analyzer/web/build"
        if version != "editable":
            if (root / "package.json").exists():
                subprocess.run(["npm", "ci"], cwd=root, check=True)
                subprocess.run(["npm", "run", "build"], cwd=root, check=True)
            if not (frontend / "index.html").is_file():
                raise RuntimeError("Frontend bundle missing; run make web-build before packaging")
            build_data["force_include"][str(frontend)] = "vocal_analyzer/web/build"
        output = root / "src/vocal_analyzer/web/docs/en"
        builder = runpy.run_path(str(root / "scripts/build_docs.py"))
        builder["build"](build_root=output)
        build_data["force_include"][str(output)] = "vocal_analyzer/web/docs/en"
