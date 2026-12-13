"""Temporary production Clippy inventory. Remove it once all three libraries are clean."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
from collections import Counter, defaultdict
from collections.abc import Iterable
from pathlib import Path

BASELINE = Path("rust/clippy-baseline.txt")
LINTS = (
    "indexing_slicing",
    "unwrap_used",
    "expect_used",
    "panic",
    "missing_errors_doc",
    "missing_panics_doc",
    "missing_safety_doc",
    "undocumented_unsafe_blocks",
)
TARGETS = {
    "vocal_core": "vocal-core",
    "vocal_analyzer_core": "vocal-core-py",
    "vocal_core_wasm": "vocal-core-wasm",
}


def check_suppressions(source: Path) -> None:
    """Keep blanket lint exceptions out of production modules during the migration."""
    groups = "all restriction pedantic correctness suspicious complexity perf style nursery cargo"
    blanket = {"warnings", *(f"clippy::{group}" for group in groups.split())}
    tracked = {f"clippy::{lint}" for lint in LINTS}
    for path in source.rglob("*.rs"):
        text = path.read_text()
        for attr in re.finditer(r"(?m)^[ \t]*#(!?)\s*\[\s*(allow|expect)\s*\(([^)]*)", text):
            inner, level, args = attr.groups()
            names = {name.strip() for name in args.split(",")}
            local = not inner and level == "expect" and re.search(r'\breason\s*=\s*"[^"]+', args)
            if names & blanket or (names & tracked and not local):
                line = text.count("\n", 0, attr.start()) + 1
                raise SystemExit(f"{path}:{line} use a narrow, justified lint expectation")


def diagnostics(lines: Iterable[str], targets: set[str]) -> dict[str, list[str]]:
    """Keep multiplicity and actionable locations. Cargo may repeat dependency diagnostics."""
    built = set()
    complete = False
    sites = defaultdict(list)
    for line in lines:
        event = json.loads(line)
        if event["reason"] == "build-finished":
            complete = event["success"]
        target = event.get("target", {}).get("name")
        if target not in targets:
            continue
        if event["reason"] == "compiler-artifact":
            built.add(target)
        if event["reason"] != "compiler-message":
            continue
        message = event["message"]
        code = (message["code"] or {}).get("code", "")
        lint = code.removeprefix("clippy::")
        if lint not in LINTS:
            continue
        (span,) = (s for s in message["spans"] if s["is_primary"])
        path = span["file_name"].removeprefix("crates/")
        # Include the statement, not just the highlighted subscript. Line numbers
        # would turn an unrelated insertion above a finding into a new violation.
        source = "\n".join(row["text"].strip() for row in span["text"])
        fingerprint = hashlib.sha256(source.encode()).hexdigest()[:12]
        key = f"{path} {lint} {fingerprint}"
        sites[key].append(f"rust/crates/{path}:{span['line_start']} {code}")
    if not complete or built != targets:
        raise SystemExit(f"Incomplete Clippy output for {sorted(targets)}")
    return sites


def audit(targets: set[str], *options: str) -> dict[str, list[str]]:
    packages = [arg for target in sorted(targets) for arg in ("-p", TARGETS[target])]
    # Include sites covered by allow/expect during the migration. A suppression
    # must never count as fixing an expression.
    flags = [f"--force-warn=clippy::{lint}" for lint in LINTS]
    output = subprocess.check_output(
        [
            "cargo",
            "clippy",
            "--locked",
            "--no-deps",
            "--lib",
            "--message-format=json",
            *packages,
            *options,
            "--",
            *flags,
        ],
        cwd="rust",
        text=True,
    )
    return diagnostics(output.splitlines(), targets)


def inventory(text: str) -> Counter[str]:
    counts: Counter[str] = Counter()
    for line in text.splitlines():
        path, lint, *keys = line.split()
        counts.update(f"{path} {lint} {key}" for key in keys)
    return counts


def render(counts: Counter[str]) -> str:
    groups = defaultdict(list)
    for site in sorted(counts.elements()):
        group, key = site.rsplit(" ", 1)
        groups[group].append(key)
    return "".join(f"{group} {' '.join(keys)}\n" for group, keys in groups.items())


def check(sites: dict[str, list[str]], recorded: str, limit: str, update: bool) -> str:
    current = Counter({key: len(locations) for key, locations in sites.items()})
    allowed = inventory(recorded)
    if allowed - inventory(limit):
        raise SystemExit("Production Clippy baseline grew or substituted a new site")
    added = current - allowed
    if added:
        failures = [loc for key in sorted(added) for loc in sites[key]]
        raise SystemExit("New production Clippy findings:\n" + "\n".join(failures))
    expected = render(current)
    if not update and expected != recorded:
        raise SystemExit("Stale production Clippy inventory. Run make rust-lint-update.")
    return expected


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True)
    parser.add_argument("--update", action="store_true")
    args = parser.parse_args()
    base = subprocess.check_output(["git", "merge-base", args.base, "HEAD"], text=True).strip()
    recorded = BASELINE.read_text()
    # The introduction PR has no inherited inventory.
    exists = subprocess.check_output(["git", "ls-tree", base, "--", str(BASELINE)])
    limit = (
        subprocess.check_output(["git", "show", f"{base}:{BASELINE}"], text=True)
        if exists
        else recorded
    )
    for package in TARGETS.values():
        check_suppressions(Path("rust/crates") / package / "src")
    sites = audit({"vocal_core", "vocal_analyzer_core"})
    sites.update(audit({"vocal_core_wasm"}, "--target", "wasm32-unknown-unknown"))
    expected = check(sites, recorded, limit, args.update)
    if args.update:
        BASELINE.write_text(expected)
    for line in expected.splitlines():
        path, lint, *keys = line.split()
        print(f"{path} {lint} {len(keys)}")
    print("Outstanding production Clippy findings:", sum(map(len, sites.values())))


if __name__ == "__main__":
    main()
