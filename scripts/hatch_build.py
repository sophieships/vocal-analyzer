"""Render documentation into every wheel, including editable installations."""

import runpy
from pathlib import Path

from hatchling.builders.hooks.plugin.interface import BuildHookInterface


class CustomBuildHook(BuildHookInterface):
    def initialize(self, version, build_data):
        if self.target_name != "wheel":
            return
        root = Path(self.root)
        output = root / "src/vocal_analyzer/web/docs/en"
        builder = runpy.run_path(str(root / "scripts/build_docs.py"))
        builder["build"](build_root=output)
        build_data["force_include"][str(output)] = "vocal_analyzer/web/docs/en"
