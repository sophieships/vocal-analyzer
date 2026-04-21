"""Build the user-facing docs site from Markdown into pre-rendered HTML.

Walks ``docs/user/en/*.md`` and emits ``docs/user/build/en/*.html`` plus a
``manifest.json`` of slug → title. The FastAPI ``/docs`` route serves the
built HTML verbatim so no markdown parser runs in the request hot path.

Run via ``make docs`` (which invokes ``uv run python scripts/build_docs.py``).
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

try:
    import mistune
except ImportError as exc:  # pragma: no cover - surfaced at `make docs` time
    sys.stderr.write(
        "mistune is required to build docs. Install the docs dependency group:\n"
        "    uv sync --group docs\n"
    )
    raise SystemExit(1) from exc


REPO_ROOT = Path(__file__).resolve().parent.parent
SOURCE_ROOT = REPO_ROOT / "docs" / "user" / "en"
BUILD_ROOT = REPO_ROOT / "docs" / "user" / "build" / "en"
LAYOUT_PATH = REPO_ROOT / "docs" / "user" / "layout.html"

_FRONTMATTER_RE = re.compile(r"\A---\n(.*?)\n---\n(.*)", re.DOTALL)


@dataclass(frozen=True)
class DocPage:
    slug: str
    title: str
    category: str
    body_html: str


def _parse_frontmatter(text: str, source: Path) -> tuple[dict[str, str], str]:
    """Extract a minimal key: value frontmatter block.

    The parser is intentionally tiny — no PyYAML dependency needed to read a
    flat title/slug/category triple. If PyYAML is later required for nav
    parsing it is isolated to that module, not the per-page build path.
    """
    match = _FRONTMATTER_RE.match(text)
    if not match:
        return {}, text
    header, body = match.group(1), match.group(2)
    metadata: dict[str, str] = {}
    for line in header.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if ":" not in line:
            raise ValueError(
                f"Malformed frontmatter line in {source}: {line!r}"
            )
        key, _, value = line.partition(":")
        metadata[key.strip()] = value.strip()
    return metadata, body


def _render_page(source: Path, markdown: mistune.Markdown) -> DocPage:
    raw = source.read_text(encoding="utf-8")
    metadata, body = _parse_frontmatter(raw, source)
    slug = metadata.get("slug") or source.stem
    title = metadata.get("title") or slug.replace("-", " ").title()
    category = metadata.get("category", "reference")
    body_html = markdown(body)
    return DocPage(slug=slug, title=title, category=category, body_html=body_html)


def _wrap_minimal(page: DocPage) -> str:
    """Wrap rendered markdown in a minimal stub layout for commit 1.

    Commit 4 replaces this with a shared template that consumes
    ``docs/user/layout.html`` plus sidebar navigation — for now we keep the
    output self-contained so the route and build pipeline can ship first.
    """
    return (
        "<!DOCTYPE html>\n"
        '<html lang="en"><head>'
        '<meta charset="UTF-8">'
        f"<title>{page.title} — Vocal Analyzer Docs</title>"
        "</head><body>"
        f'<main class="docs-content">{page.body_html}</main>'
        "</body></html>\n"
    )


def _iter_sources(root: Path) -> Iterable[Path]:
    for path in sorted(root.glob("*.md")):
        if path.name.startswith("_"):
            continue
        yield path


def build(source_root: Path = SOURCE_ROOT, build_root: Path = BUILD_ROOT) -> dict[str, str]:
    """Render every ``*.md`` under ``source_root`` into ``build_root``.

    Returns the manifest dict mapping slug → title so tests can assert against
    the in-memory shape without re-reading the file.
    """
    if not source_root.exists():
        raise SystemExit(
            f"Docs source directory {source_root} does not exist."
        )

    build_root.mkdir(parents=True, exist_ok=True)

    # Clear previously built files so deletions propagate.
    for stale in build_root.glob("*.html"):
        stale.unlink()

    markdown = mistune.create_markdown(
        plugins=["strikethrough", "table", "url", "footnotes"],
        escape=False,
    )

    manifest: dict[str, str] = {}
    for source in _iter_sources(source_root):
        page = _render_page(source, markdown)
        if page.slug in manifest:
            raise SystemExit(
                f"Duplicate slug {page.slug!r} encountered at {source}."
            )
        manifest[page.slug] = page.title
        (build_root / f"{page.slug}.html").write_text(
            _wrap_minimal(page),
            encoding="utf-8",
        )

    manifest_path = build_root / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return manifest


def main() -> None:
    manifest = build()
    print(f"Built {len(manifest)} docs page(s) into {BUILD_ROOT}.")


if __name__ == "__main__":
    main()
