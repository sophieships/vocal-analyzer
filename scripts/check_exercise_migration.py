"""Reject new callers of the Python rules that are moving to the shared Rust core."""

import ast
import re
import subprocess
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITES = (
    Path("scripts/exercise_migration_sites.txt"),
    Path("scripts/exercise_migration_test_sites.txt"),
)
RULES = {
    "src/vocal_analyzer/models/profiles.py": (
        "BUILTIN_PROFILES",
        "get_profile",
        "validate_profile_key",
        "resolve_effective_profile",
        "target_state",
    ),
    "src/vocal_analyzer/exercises/targets.py": ("derive_exercise_target_profile",),
    "src/vocal_analyzer/exercises/library.py": (
        "present_exercise_library",
        "build_exercise_library",
        "build_session_plan",
    ),
    "web/browser-runtime/browser_entry.py": ("exercises_json",),
    "scripts/dump_browser_catalog.py": ("_exercises",),
}
# The worker dispatch name and the generated catalog field cross the Python/JS boundary.
BROWSER_USES = re.compile(
    r"['\"]exercises_json(?=['\"(])"
    r"|\b(?:catalog|catalogData|catalogDefaults|catalogs|defaults)"
    r"(?:\.exercises\b|\[['\"]exercises['\"]\])"
    r"|catalog\.json['\"]\)\)\)\.exercises\b"
)


def source_files(root: Path) -> list[Path]:
    paths = (
        subprocess.check_output(
            [
                "git",
                "ls-files",
                "--cached",
                "--others",
                "--exclude-standard",
                "-z",
                "--",
                "*.py",
                "*.pyi",
                "web/**/*.ts",
                "web/**/*.js",
                "web/**/*.mjs",
                "tests/**/*.ts",
                "tests/**/*.js",
                "tests/**/*.mjs",
            ],
            cwd=root,
        )
        .decode()
        .split("\0")
    )
    return sorted({Path(path) for path in paths if path and (root / path).is_file()})


def python_sites(tree: ast.AST, path: Path, offset: int = 0) -> Iterator[tuple[int, str]]:
    filename = path.as_posix()
    names = {name for owner, rules in RULES.items() if filename != owner for name in rules}
    if filename == "scripts/dump_browser_catalog.py":
        names.add("_exercises")
    parents = {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}

    def in_scope(node: ast.AST, site: str) -> str:
        scopes = []
        while node in parents:
            node = parents[node]
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                scopes.append(node.name)
        return f"{'.'.join(reversed(scopes))}: {site}" if scopes else site

    for node in ast.walk(tree):
        if isinstance(node, ast.alias) and node.name.rsplit(".", 1)[-1] in names:
            parent = parents[node]
            origin = (
                f"from {'.' * parent.level}{parent.module or ''} "
                if isinstance(parent, ast.ImportFrom)
                else ""
            )
            yield node.lineno + offset, in_scope(node, f"{origin}import {ast.unparse(node)}")
        elif isinstance(node, (ast.Name, ast.Attribute)) and isinstance(node.ctx, ast.Load):
            name = node.id if isinstance(node, ast.Name) else node.attr
            if name in names:
                parent = parents[node]
                site = parent if isinstance(parent, ast.Call) and parent.func is node else node
                yield node.lineno + offset, in_scope(node, ast.unparse(site))
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            if filename == "tests/test_pipeline.py" and "\nfrom vocal_analyzer." in node.value:
                for line, site in python_sites(ast.parse(node.value), path, node.lineno - 1):
                    yield line, in_scope(node, site)
            if node.value in names and filename == "src/vocal_analyzer/exercises/__init__.py":
                yield node.lineno + offset, f"export {node.value}"
            if node.value == "exercises" and isinstance(parents.get(node), ast.Subscript):
                catalog = parents[node].value
                if isinstance(catalog, ast.Name) and catalog.id == "catalog":
                    yield node.lineno + offset, in_scope(node, "catalog['exercises']")


def sites_in(path: Path, source: str) -> Iterator[tuple[int, str]]:
    if path.suffix in {".py", ".pyi"}:
        yield from sorted(python_sites(ast.parse(source, filename=str(path)), path))
    else:
        for line, text in enumerate(source.splitlines(), 1):
            for _ in BROWSER_USES.finditer(text):
                yield line, text.strip()


def check(root: Path, paths: list[Path]) -> int:
    allowed = Counter(entry for file in SITES for entry in (root / file).read_text().splitlines())
    failed = False
    for path in paths:
        for line, site in sites_in(path, (root / path).read_text()):
            entry = f"{path}\t{site}"
            if allowed[entry]:
                allowed[entry] -= 1
            else:
                print(
                    f"{path}:{line}: Use the shared Rust goal-profile and exercise-list "
                    f"migration path: {site}"
                )
                failed = True
    for entry in sorted(allowed):
        if allowed[entry]:
            print(f"Remove the retired exercise migration site {entry} from the allowlist.")
            failed = True
    return int(failed)


def main() -> int:
    result = check(ROOT, source_files(ROOT))
    if not result:
        print("Exercise migration callers match the allowlist.")
    return result


if __name__ == "__main__":
    raise SystemExit(main())
