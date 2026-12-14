#!/usr/bin/env python3
"""Check Markdown documents for broken links, anchor targets, banned slop, and ADR structure.

Usage: check_doc_style.py [--root DIR] [FILE ...]

With FILE arguments, checks those files. Without arguments, checks every tracked
or untracked non-ignored Markdown file except ``NOT_CHECKED``. Exits 1 on any fault.
"""

from __future__ import annotations

import re
import subprocess
import sys
import unicodedata
from fnmatch import fnmatch
from pathlib import Path, PurePosixPath
from urllib.parse import unquote

REPO_ROOT = Path(__file__).resolve().parent.parent

# Adopted legal text, historical changelogs, and immutable benchmark baselines.
NOT_CHECKED = (
    "CODE_OF_CONDUCT.md",
    "CHANGELOG.md",
    "docs/changelog-*.md",
    "benchmarks/baselines/*",
)

# Files whose prose quotes verbatim third-party bibliographic titles (still link-checked).
SKIP_SPELLING = ("docs/science/references.md", "docs/user/en/sources.md")

ADR_HEADINGS = [
    "Problem",
    "Decision",
    "Rejected options",
    "Verification",
    "Revisit trigger",
]

SLOP_WORDS = re.compile(
    r"\b(?:leveraged|leveraging|leverage\s+(?:our|this|these|existing)\b|"
    r"seamless\w*|under the hood|first-class|"
    r"earns? its keep|dial worth turning)\b",
    re.IGNORECASE,
)
VAGUE_PHRASES = re.compile(
    r"\b(?:which is its own|in its own right|as such|in terms of|with respect to|and/or)\b",
    re.IGNORECASE,
)
BRITISH_SPELLING = re.compile(
    r"\b(?:organisation|behaviour|colour|normalis\w+|labell\w+|modell\w+|centre|grey)\b",
    re.IGNORECASE,
)

FENCE = re.compile(r"^(`{3,}|~{3,})(.*)$")
MARKDOWN_LINK = re.compile(r"(?<!!)\[[^\]]+\]\(([^)]+)\)")
CODE_SPAN = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)")


def _heading_slug(title: str) -> str:
    """Match GitHub heading slugger on CommonMark ATX heading text."""
    title = re.sub(r"[ \t]+#+[ \t]*$", "", title.strip())
    if re.fullmatch(r"#+", title):
        return ""
    spans: list[str] = []

    def _save_code_span(match: re.Match[str]) -> str:
        inner = match.group(2)
        if len(inner) >= 2 and inner[0] == " " and inner[-1] == " " and inner.strip(" "):
            inner = inner[1:-1]
        spans.append(inner)
        return f"\x00{len(spans) - 1}\x00"

    plain = CODE_SPAN.sub(_save_code_span, title)
    plain = re.sub(r"!?\[([^\]]*)\]\((?:[^()]|\([^()]*\))*\)", r"\1", plain)
    plain = re.sub(r"!?\[([^\]]*)\]\[[^\]]*\]", r"\1", plain)
    plain = re.sub(r"\\([!\"#$%&'()*+,\-./:;<=>?@\[\\\]^_`{|}~])", r"\1", plain)
    plain = re.sub(r"(?<!\w)(_{1,3})(?=\S)(.+?)(?<=\S)\1(?!\w)", r"\2", plain)
    plain = re.sub(r"(\*{1,3}|~~)(?=\S)(.+?)(?<=\S)\1", r"\2", plain)
    plain = re.sub(r"\x00(\d+)\x00", lambda match: spans[int(match.group(1))], plain)
    out: list[str] = []
    for ch in plain.strip().lower():
        if ch in ("-", "_"):
            out.append(ch)
        elif ch == " ":
            out.append("-")
        elif unicodedata.category(ch)[0] in ("L", "M", "N"):
            out.append(ch)
    return "".join(out)


def _markdown_anchors(text: str) -> set[str]:
    anchors: set[str] = set()
    occurrences: dict[str, int] = {}
    fence = ""
    for raw in text.splitlines():
        stripped = raw.strip()
        marker = FENCE.fullmatch(stripped)
        if fence:
            if marker and marker[1].startswith(fence) and not marker[2]:
                fence = ""
            continue
        if marker:
            fence = marker[1]
            continue
        if re.match(r"^#{1,6}\s+", stripped):
            base = _heading_slug(re.sub(r"^#{1,6}\s+", "", stripped))
            if not base:
                continue
            if base in occurrences:
                count = occurrences[base] + 1
                candidate = f"{base}-{count}"
                while candidate in occurrences:
                    count += 1
                    candidate = f"{base}-{count}"
                occurrences[base] = count
                occurrences[candidate] = 0
                anchors.add(candidate)
            else:
                occurrences[base] = 0
                anchors.add(base)
    return anchors


def _link_faults(
    root: Path,
    name: str,
    text: str,
    anchor_cache: dict[Path, set[str]],
) -> list[tuple[int, str]]:
    """Verify relative Markdown file links and ``#anchor`` targets resolve inside ``root``."""
    source = (root / name).resolve()
    if not source.is_relative_to(root):
        return []
    faults: list[tuple[int, str]] = []
    fence = ""
    for number, raw in enumerate(text.splitlines(), 1):
        stripped = raw.strip()
        marker = FENCE.fullmatch(stripped)
        if fence:
            if marker and marker[1].startswith(fence) and not marker[2]:
                fence = ""
            continue
        if marker:
            fence = marker[1]
            continue
        for match in MARKDOWN_LINK.finditer(CODE_SPAN.sub("CODE", raw)):
            target = match.group(1).strip().split()[0]
            if target.startswith(("http://", "https://", "mailto:", "/docs/")):
                continue
            file_part, fragment = target.split("#", 1) if "#" in target else (target, None)
            dest = (source.parent / file_part).resolve() if file_part else source
            if not dest.exists():
                faults.append((number, f'broken relative link: "{target}"'))
                continue
            if fragment and dest.suffix == ".md":
                anchors = anchor_cache.get(dest)
                if anchors is None:
                    anchors = _markdown_anchors(dest.read_text(encoding="utf-8"))
                    anchor_cache[dest] = anchors
                if fragment not in anchors and unquote(fragment) not in anchors:
                    faults.append((number, f'broken heading anchor: "{target}"'))
    return faults


def _prose_faults(name: str, text: str) -> list[tuple[int, str]]:
    faults: list[tuple[int, str]] = []
    check_spelling = not any(fnmatch(name, pat) for pat in SKIP_SPELLING)
    rules: list[tuple[str, re.Pattern[str]]] = [
        ("slop phrase", SLOP_WORDS),
        ("vague phrase", VAGUE_PHRASES),
    ]
    if check_spelling:
        rules.append(("British spelling", BRITISH_SPELLING))
    fence = ""
    for number, raw in enumerate(text.splitlines(), 1):
        stripped = raw.strip()
        marker = FENCE.fullmatch(stripped)
        if fence:
            if marker and marker[1].startswith(fence) and not marker[2]:
                fence = ""
            continue
        if marker:
            fence = marker[1]
            continue
        clean = CODE_SPAN.sub("CODE", raw)
        clean = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", clean)
        for label, pattern in rules:
            for match in pattern.finditer(clean):
                faults.append((number, f'{label}: "{match.group(0)}"'))
    return faults


def _adr_faults(text: str) -> list[tuple[int, str]]:
    faults: list[tuple[int, str]] = []
    lines = text.splitlines()
    if not lines or not re.match(r"# ADR-\d{4}: \S", lines[0]):
        faults.append((1, "ADR title must match '# ADR-NNNN: <decision>'"))
    headings = [line[3:].strip() for line in lines if line.startswith("## ")]
    if headings != ADR_HEADINGS:
        faults.append((1, f"ADR sections are {headings}, expected {ADR_HEADINGS}"))
    return faults


def check_text(name: str, text: str) -> list[tuple[int, str]]:
    """Return prose and structural faults for one document as ``(line, message)``."""
    path = PurePosixPath(name)
    faults = _prose_faults(name, text)
    if re.fullmatch(r"\d{4}-.*\.md", path.name) and path.parent.name == "adr":
        faults += _adr_faults(text)
    return sorted(faults)


def is_checked(name: str) -> bool:
    """Return whether ``name`` is included in repository-wide Markdown checks."""
    return name.endswith(".md") and not any(fnmatch(name, pattern) for pattern in NOT_CHECKED)


def _git_md_files(root: Path) -> list[str] | None:
    result = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", "*.md"],
        cwd=root,
        capture_output=True,
        check=False,
        text=True,
        encoding="utf-8",
    )
    if result.returncode != 0:
        return None
    return [name for name in result.stdout.split("\0") if name and is_checked(name)]


def check_repo(root: Path, files: list[str] | None = None) -> list[str]:
    """Check named files or every checked Markdown file under ``root``; return error lines."""
    root = root.resolve()
    if files:
        names = []
        for arg in files:
            path = Path(arg).resolve()
            names.append(path.relative_to(root).as_posix() if path.is_relative_to(root) else arg)
    else:
        listed = _git_md_files(root)
        if listed is None:
            return [f"check_doc_style: {root} is not a git work tree"]
        names = listed

    anchor_cache: dict[Path, set[str]] = {}
    errors: list[str] = []
    for name in sorted(names):
        path = root / name
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        faults = sorted(check_text(name, text) + _link_faults(root, name, text, anchor_cache))
        for line, message in faults:
            errors.append(f"{name}:{line}: {message}")
    return errors


def main(argv: list[str]) -> int:
    root = REPO_ROOT
    args = list(argv)
    if args[:1] == ["--root"] and len(args) >= 2:
        root = Path(args[1]).resolve()
        args = args[2:]
    errors = check_repo(root, args or None)
    for err in errors:
        print(err)
    if errors:
        print(f"{len(errors)} doc-style fault(s). See docs/README.md for writing conventions.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
