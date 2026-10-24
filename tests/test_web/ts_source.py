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


def extract_function_source(source: str, signature: str) -> str:
    start = source.index(signature.split("(")[0] + "(")
    brace_start = source.index("{", start)
    depth = 0

    for idx in range(brace_start, len(source)):
        char = source[idx]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return source[start : idx + 1]

    raise ValueError(f"Could not extract function body for: {signature}")
