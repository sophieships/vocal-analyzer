"""Build the user-facing docs site from Markdown into pre-rendered HTML.

Walks ``docs/user/en/*.md`` and emits ``src/vocal_analyzer/web/docs/en/*.html`` plus a
``manifest.json`` of slug → title. The FastAPI ``/docs`` route serves the
built HTML verbatim so no markdown parser runs in the request hot path.

A page whose front matter sets ``versions: installed`` describes only the installed app.
``--version browser`` leaves those pages out of the output, the manifest and the sidebar,
and fails if a remaining page links to one; ``--output`` writes the site elsewhere, so the
browser release does not overwrite the installed app's docs.

Band constants from :mod:`vocal_analyzer.models.ranges` and the metric tooltips
from :mod:`vocal_analyzer.summaries.tooltips` are injected into pages as template
variables, so reference values and the glossary's metric entries never drift from
Python to Markdown. The sidebar is rendered from ``docs/user/en/_nav.yml``.

Run via ``make docs`` (which invokes ``uv run python scripts/build_docs.py``).
"""

from __future__ import annotations

import argparse
import html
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

try:
    import yaml
except ImportError as exc:  # pragma: no cover
    sys.stderr.write(
        "PyYAML is required to build docs. Install the docs dependency group:\n"
        "    uv sync --group docs\n"
    )
    raise SystemExit(1) from exc

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from vocal_analyzer.models.profiles import (
    ANDROGYNOUS_REFERENCE,
    PITCH_METRIC,
)
from vocal_analyzer.models.ranges import (
    FORMANT_DISPERSION_RANGES,
    PITCH_RANGES,
    SPECTRAL_TILT_RANGES,
)
from vocal_analyzer.summaries.evidence_tiers import EVIDENCE_TIER_DEFINITIONS
from vocal_analyzer.summaries.tooltips import TOOLTIPS

REPO_ROOT = Path(__file__).resolve().parent.parent
SOURCE_ROOT = REPO_ROOT / "docs" / "user" / "en"
BUILD_ROOT = REPO_ROOT / "src" / "vocal_analyzer" / "web" / "docs" / "en"
LAYOUT_PATH = REPO_ROOT / "docs" / "user" / "layout.html"
NAV_PATH = SOURCE_ROOT / "_nav.yml"

_FRONTMATTER_RE = re.compile(r"\A---\n(.*?)\n---\n(.*)", re.DOTALL)
_TEMPLATE_VAR_RE = re.compile(r"\{\{\s*([a-zA-Z0-9_]+)\s*\}\}")
_DOCS_HREF_RE = re.compile(r'href="/docs/([a-z0-9-]+)')
_PAGE_VERSIONS = ("all", "installed")
_TAG_RE = re.compile(r"<[^>]+>")
_SLUG_DROP_RE = re.compile(r"[^\w\s-]")
_SLUG_SEPARATOR_RE = re.compile(r"[\s_-]+")


@dataclass(frozen=True)
class DocPage:
    slug: str
    title: str
    category: str
    versions: str
    body_html: str


def _parse_frontmatter(text: str, source: Path) -> tuple[dict[str, str], str]:
    match = _FRONTMATTER_RE.match(text)
    if not match:
        raise SystemExit(
            f"{source}: missing required frontmatter block "
            "(title, slug, category)."
        )
    header, body = match.group(1), match.group(2)
    metadata: dict[str, str] = {}
    for line in header.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if ":" not in line:
            raise SystemExit(
                f"{source}: malformed frontmatter line: {line!r}"
            )
        key, _, value = line.partition(":")
        metadata[key.strip()] = value.strip()
    required = {"title", "slug", "category"}
    missing = required - metadata.keys()
    if missing:
        raise SystemExit(
            f"{source}: frontmatter is missing required keys: "
            f"{sorted(missing)}"
        )
    return metadata, body


def heading_slug(text_html: str) -> str:
    """Return the fragment id for a heading whose rendered inner HTML is ``text_html``.

    Tags and entities are removed, the text is lowercased, punctuation is dropped and runs
    of spaces or hyphens become one hyphen: ``Pitch range`` gives ``pitch-range``.
    """
    text = html.unescape(_TAG_RE.sub("", text_html)).lower()
    text = _SLUG_DROP_RE.sub("", text)
    return _SLUG_SEPARATOR_RE.sub("-", text).strip("-") or "section"


class _HeadingIdRenderer(mistune.HTMLRenderer):
    """Gives each h2, h3 and h4 an ``id`` so ``/docs/<slug>#<id>`` links land on the heading.

    Ids repeated within one page get ``-2``, ``-3`` and so on, in document order. One
    renderer instance renders one page.
    """

    def __init__(self) -> None:
        super().__init__(escape=False)
        self._seen: dict[str, int] = {}

    def heading(self, text: str, level: int, **attrs) -> str:
        if 2 <= level <= 4:
            base = heading_slug(text)
            count = self._seen.get(base, 0) + 1
            self._seen[base] = count
            attrs["id"] = base if count == 1 else f"{base}-{count}"
        return super().heading(text, level, **attrs)


def _markdown() -> mistune.Markdown:
    return mistune.create_markdown(
        renderer=_HeadingIdRenderer(),
        plugins=["strikethrough", "table", "url", "footnotes"],
    )


def _band_variables() -> dict[str, str]:
    """Flatten the band constants into scalar template variables.

    Docs templates reference values like ``{{ pitch_masculine_low }}`` so
    the literal "90 Hz" appears once, in Python, and never again as a
    hand-maintained number in Markdown.
    """

    def _emit(prefix: str, ranges) -> dict[str, str]:
        return {
            f"{prefix}_masculine_low": f"{ranges.masculine.low:g}",
            f"{prefix}_masculine_high": f"{ranges.masculine.high:g}",
            f"{prefix}_androgynous_low": f"{ranges.androgynous.low:g}",
            f"{prefix}_androgynous_high": f"{ranges.androgynous.high:g}",
            f"{prefix}_feminine_low": f"{ranges.feminine.low:g}",
            f"{prefix}_feminine_high": f"{ranges.feminine.high:g}",
            f"{prefix}_unit": ranges.unit,
        }

    vars_: dict[str, str] = {}
    vars_.update(_emit("pitch", PITCH_RANGES))
    vars_.update(_emit("formant_dispersion", FORMANT_DISPERSION_RANGES))
    vars_.update(_emit("spectral_tilt", SPECTRAL_TILT_RANGES))
    target = ANDROGYNOUS_REFERENCE.target_bands[PITCH_METRIC]
    vars_["pitch_target_androgynous_low"] = f"{target.low:g}"
    vars_["pitch_target_androgynous_high"] = f"{target.high:g}"
    return vars_


def _tooltip_variables() -> dict[str, str]:
    """Expose each metric tooltip as ``{{ tooltip_<metric key> }}``.

    The glossary renders the same text the app shows behind each metric's
    info button.
    """
    return {f"tooltip_{key}": text for key, text in TOOLTIPS.items()}


def _evidence_variables() -> dict[str, str]:
    """Expose each evidence tier's sentence as ``{{ evidence_<tier> }}``.

    ``{{ evidence_continuity_tested }}`` renders the sentence the explain sheet shows
    under the Continuity-tested tier.
    """
    return {
        "evidence_" + tier.replace("-", "_").replace(" ", "_"): definition["description"]
        for tier, definition in EVIDENCE_TIER_DEFINITIONS.items()
    }


def _substitute(text: str, variables: dict[str, str], source: Path) -> str:
    """Replace ``{{ name }}`` placeholders with ``variables[name]``.

    Unknown placeholders fail loudly rather than silently rendering the
    literal braces — that would produce confused-looking published pages
    with raw template syntax on them.
    """
    def repl(match: re.Match[str]) -> str:
        name = match.group(1)
        if name not in variables:
            raise SystemExit(
                f"{source}: template variable {{{{ {name} }}}} has no "
                "defined value. Check the build_docs variable set."
            )
        return variables[name]

    return _TEMPLATE_VAR_RE.sub(repl, text)


def _render_page(source: Path, variables: dict[str, str]) -> DocPage:
    raw = source.read_text(encoding="utf-8")
    metadata, body = _parse_frontmatter(raw, source)
    # Variable substitution happens before Markdown rendering so values can
    # land inside tables and inline text alike without needing the HTML
    # renderer to know about them.
    body = _substitute(body, variables, source)
    body_html = _markdown()(body)
    versions = metadata.get("versions", "all")
    if versions not in _PAGE_VERSIONS:
        raise SystemExit(
            f"{source}: versions must be one of {list(_PAGE_VERSIONS)}, not {versions!r}."
        )
    return DocPage(
        slug=metadata["slug"],
        title=metadata["title"],
        category=metadata["category"],
        versions=versions,
        body_html=body_html,
    )


def _load_nav(nav_path: Path) -> list[dict]:
    data = yaml.safe_load(nav_path.read_text(encoding="utf-8"))
    sections = data.get("sections") if isinstance(data, dict) else None
    if not sections:
        raise SystemExit(f"{nav_path}: no 'sections' list found.")
    return sections


def _render_sidebar(sections: list[dict], manifest: dict[str, str], active_slug: str) -> str:
    """Render the sidebar HTML for one page.

    ``active_slug`` is passed so the current page gets an ``is-active``
    class that the CSS uses for the highlight. Title strings come from
    the manifest (which in turn comes from page frontmatter) so the
    sidebar never duplicates the title source of truth.
    """
    lines: list[str] = []
    for section in sections:
        lines.append(f'      <h2>{_escape(section["label"])}</h2>')
        lines.append("      <ul>")
        for slug in section.get("pages", []):
            title = manifest.get(slug, slug)
            active = ' class="is-active"' if slug == active_slug else ""
            lines.append(
                f'        <li><a href="/docs/{_escape(slug)}"{active}>'
                f"{_escape(title)}</a></li>"
            )
        lines.append("      </ul>")
    return "\n".join(lines)


def _escape(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _iter_sources(root: Path) -> Iterable[Path]:
    for path in sorted(root.glob("*.md")):
        if path.name.startswith("_"):
            continue
        yield path


def build(
    source_root: Path = SOURCE_ROOT,
    build_root: Path = BUILD_ROOT,
    layout_path: Path = LAYOUT_PATH,
    nav_path: Path = NAV_PATH,
    version: str = "installed",
) -> dict[str, str]:
    """Render the ``*.md`` pages under ``source_root`` for ``version`` into ``build_root``.

    The ``installed`` version renders every page. The ``browser`` version leaves out pages
    marked ``versions: installed``.
    """
    if not source_root.exists():
        raise SystemExit(
            f"Docs source directory {source_root} does not exist."
        )

    build_root.mkdir(parents=True, exist_ok=True)

    # Clear previously built files so deletions propagate.
    for stale in build_root.glob("*.html"):
        stale.unlink()

    variables = {**_band_variables(), **_tooltip_variables(), **_evidence_variables()}

    variables["phone_aligner_setup"] = (
        "/docs/install#optional-phone-aligner" if version == "installed"
        else "https://github.com/sophieships/vocal-analyzer/blob/main/docs/user/en/install.md#optional-phone-aligner"
    )

    # Two-pass build: render each page's body + collect titles, then emit
    # the final HTML with the sidebar so the active-page highlight is
    # accurate. A one-pass build would force the sidebar to fall back to
    # slug text for cross-referenced pages.
    pages = [_render_page(source, variables) for source in _iter_sources(source_root)]
    omitted: set[str] = set()
    if version == "browser":
        omitted = {page.slug for page in pages if page.versions == "installed"}
        pages = [page for page in pages if page.slug not in omitted]
        _reject_links_to(omitted, pages)

    manifest: dict[str, str] = {}
    for page in pages:
        if page.slug in manifest:
            raise SystemExit(f"Duplicate slug {page.slug!r}.")
        manifest[page.slug] = page.title

    sections = _load_nav(nav_path) if nav_path.exists() else []
    sections = [
        {**section, "pages": kept}
        for section in sections
        if (kept := [slug for slug in section.get("pages", []) if slug not in omitted])
    ]
    layout = layout_path.read_text(encoding="utf-8") if layout_path.is_file() else None

    for page in pages:
        sidebar_html = _render_sidebar(sections, manifest, page.slug)
        page_html = _render_with_layout(layout, page, sidebar_html)
        (build_root / f"{page.slug}.html").write_text(page_html, encoding="utf-8")

    (build_root / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return manifest


def _reject_links_to(omitted: set[str], pages: list[DocPage]) -> None:
    """Fail when a page in this build links to a page the build leaves out."""
    broken = sorted(
        f"{page.slug} -> /docs/{target}"
        for page in pages
        for target in set(_DOCS_HREF_RE.findall(page.body_html))
        if target in omitted
    )
    if broken:
        raise SystemExit(
            "These pages link to installed-only pages, which the browser docs leave out: "
            + ", ".join(broken)
        )


def _render_with_layout(layout: str | None, page: DocPage, sidebar_html: str) -> str:
    if layout is None:
        # Fallback: keeps builds working if the layout file is removed.
        title = _escape(page.title)
        return (
            "<!DOCTYPE html>\n"
            '<html lang="en"><head><meta charset="UTF-8">'
            f"<title>{title}</title></head>"
            f'<body><main class="docs-content">{page.body_html}</main></body></html>\n'
        )
    variables = {
        "title": page.title,
        "slug": page.slug,
        "category": page.category,
        "body_html": page.body_html,
        "sidebar_html": sidebar_html,
    }

    def repl(match: re.Match[str]) -> str:
        name = match.group(1)
        return variables.get(name, match.group(0))

    return _TEMPLATE_VAR_RE.sub(repl, layout)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--version",
        choices=("installed", "browser"),
        default="installed",
        help="installed renders every page; browser leaves out installed-only pages",
    )
    parser.add_argument(
        "--output", type=Path, default=BUILD_ROOT, help=f"output directory (default {BUILD_ROOT})"
    )
    args = parser.parse_args()
    manifest = build(build_root=args.output, version=args.version)
    print(f"Built {len(manifest)} {args.version} docs page(s) into {args.output}.")


if __name__ == "__main__":
    main()
