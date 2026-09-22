"""Compile TypeScript for the existing focused source-extraction harnesses."""

import subprocess
from functools import cache
from pathlib import Path


@cache
def javascript_source(path: Path) -> str:
    result = subprocess.run(
        [
            "node",
            "-e",
            "const ts = require('typescript'); const fs = require('fs');"
            "process.stdout.write(ts.transpileModule(fs.readFileSync(process.argv[1], 'utf8'),"
            " {compilerOptions: {target: ts.ScriptTarget.ES2022, "
            "module: ts.ModuleKind.ESNext}}).outputText);",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    return result.stdout
