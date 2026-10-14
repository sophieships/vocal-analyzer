"""Build the docs corpus and check navigation, structure and templating."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from pathlib import Path
from types import MappingProxyType

import pytest

# build_docs raises SystemExit at import time when its optional rendering deps
# are missing (the docs dependency group: `uv sync --group docs`). Skip this
# module cleanly in that case instead of aborting the whole pytest session with
# a collection-time INTERNALERROR.
pytest.importorskip("mistune")
pytest.importorskip("yaml")

from scripts import build_docs
from vocal_analyzer.web.docs_registry import METRIC_DOCS, docs_href

REPO_ROOT = Path(__file__).resolve().parents[2]
EN_ROOT = REPO_ROOT / "docs" / "user" / "en"
CATALOG_PATH = REPO_ROOT / "web" / "app" / "application" / "catalog.json"

# One worker builds the module-scoped corpus once instead of once per worker.
pytestmark = pytest.mark.xdist_group(name="docs_corpus")


@pytest.fixture(scope="module")
def built_site(tmp_path_factory: pytest.TempPathFactory) -> Mapping[str, str]:
    """Build the real docs corpus once per module and return the pages by slug.

    Using the real sources (rather than a stub tree) surfaces regressions
    that only show up against the live content — missing frontmatter keys,
    unreferenced template vars, duplicate slugs, etc. The mapping is read-only
    because every test in the module shares it.
    """
    out = tmp_path_factory.mktemp("docs") / "build" / "en"
    manifest = build_docs.build(
        source_root=EN_ROOT,
        build_root=out,
        layout_path=build_docs.LAYOUT_PATH,
        nav_path=build_docs.NAV_PATH,
    )
    return MappingProxyType({slug: (out / f"{slug}.html").read_text() for slug in manifest})


@pytest.fixture(scope="module")
def browser_site(tmp_path_factory: pytest.TempPathFactory) -> Mapping[str, str]:
    """The real docs corpus as the browser release builds it, once per module."""
    out = tmp_path_factory.mktemp("docs-browser") / "browser" / "en"
    manifest = build_docs.build(source_root=EN_ROOT, build_root=out, version="browser")
    return MappingProxyType({slug: (out / f"{slug}.html").read_text() for slug in manifest})


def test_sidebar_reflects_nav_order(built_site: Mapping[str, str]) -> None:
    """Sidebar links appear in the order declared in ``_nav.yml``."""
    import yaml

    nav = yaml.safe_load((EN_ROOT / "_nav.yml").read_text())
    slug_order: list[str] = []
    for section in nav["sections"]:
        slug_order.extend(section["pages"])

    html = built_site["index"]
    positions = [html.find(f'href="/docs/{slug}"') for slug in slug_order]
    for slug, pos in zip(slug_order, positions, strict=True):
        assert pos > 0, f"Sidebar is missing a link for {slug!r}"
    # Strictly increasing positions mean no section was reordered.
    assert positions == sorted(positions), (
        "Sidebar order does not match _nav.yml — check section / page order."
    )


# A docs URL as the app, the server and the pages write it: ``/docs/<slug>`` with an
# optional ``#<heading id>``. The lookbehind skips ``/api/docs`` and file paths that
# contain ``/docs/``; the lookahead skips files such as ``/docs/manifest.json``.
_DOCS_URL = re.compile(r"(?<![\w.-])/docs/([a-z0-9-]*)(?:#([\w-]+))?(?![\w./#-])")
_ELEMENT_ID = re.compile(r'\bid="([^"]+)"')


def _site_ids(built: Mapping[str, str]) -> dict[str, set[str]]:
    return {slug: set(_ELEMENT_ID.findall(html)) for slug, html in built.items()}


def _source_urls(paths: list[Path]) -> list[tuple[str, str]]:
    found = []
    for path in paths:
        text = path.read_text(encoding="utf-8")
        for match in _DOCS_URL.finditer(text):
            found.append((str(path.relative_to(REPO_ROOT)), match.group(0)))
    return found


def _broken_links(links: list[tuple[str, str]], site: dict[str, set[str]]) -> list[str]:
    broken = []
    for origin, url in links:
        match = _DOCS_URL.fullmatch(url)
        assert match, f"{origin}: {url!r} is not a /docs/<slug>[#<id>] URL"
        slug = match.group(1) or "index"
        fragment = match.group(2)
        if slug not in site:
            broken.append(f"{origin}: {url} (no page {slug!r})")
        elif fragment and fragment not in site[slug]:
            broken.append(f"{origin}: {url} (no id {fragment!r} on {slug!r})")
    return broken


def test_every_docs_link_lands_on_a_page_and_heading(
    built_site: Mapping[str, str], browser_site: Mapping[str, str]
) -> None:
    """Every docs URL the pages, the app, the server and the CLI write opens a built page and,
    when it has a fragment, scrolls to an element on that page.

    The browser app reads its metric links from catalog.json and ships web/app and
    index.html, so those links must land in the browser docs, which leave out
    installed-only pages. The server and CLI serve the installed docs.
    """
    installed_links: list[tuple[str, str]] = []
    for slug, html in built_site.items():
        installed_links.extend(
            (f"docs page {slug!r}", match.group(0)) for match in _DOCS_URL.finditer(html)
        )
    installed_links.extend(
        (f"docs_registry {key!r}", href) for key in METRIC_DOCS if (href := docs_href(key))
    )
    installed_links.extend(_source_urls(sorted((REPO_ROOT / "src").rglob("*.py"))))

    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    browser_links = [
        (f"catalog.json docs_links {key!r}", href) for key, href in catalog["docs_links"].items()
    ]
    app_sources = [
        path
        for pattern in ("*.ts", "*.mjs", "*.js")
        for path in (REPO_ROOT / "web" / "app").rglob(pattern)
        if ".test." not in path.name
    ]
    app_sources.extend((REPO_ROOT / "src" / "vocal_analyzer" / "web" / "static").glob("*.html"))
    browser_links.extend(_source_urls(sorted(app_sources)))

    broken = _broken_links(installed_links, _site_ids(built_site))
    broken += [
        f"browser docs: {line}" for line in _broken_links(browser_links, _site_ids(browser_site))
    ]
    assert not broken, "Docs links that do not land:\n" + "\n".join(broken)


def _write_page(root: Path, slug: str, body: str, versions: str | None = None) -> None:
    versions_line = f"versions: {versions}\n" if versions else ""
    (root / f"{slug}.md").write_text(
        f"---\ntitle: {slug.title()}\nslug: {slug}\ncategory: reference\n{versions_line}---\n\n"
        f"# {slug.title()}\n\n{body}\n",
        encoding="utf-8",
    )


@pytest.fixture
def versioned_tree(tmp_path: Path) -> tuple[Path, Path]:
    """A source tree with one page for both versions and one for the installed app only."""
    src = tmp_path / "en"
    src.mkdir()
    _write_page(src, "index", "Start here.")
    _write_page(src, "install", "Run the server.", versions="installed")
    nav = tmp_path / "_nav.yml"
    nav.write_text(
        "sections:\n"
        "  - label: Guide\n    pages: [index]\n"
        "  - label: Installed app\n    pages: [install]\n",
        encoding="utf-8",
    )
    return src, nav


def test_installed_build_includes_installed_only_pages(
    tmp_path: Path, versioned_tree: tuple[Path, Path]
) -> None:
    src, nav = versioned_tree
    out = tmp_path / "installed"
    manifest = build_docs.build(source_root=src, build_root=out, nav_path=nav)

    assert set(manifest) == {"index", "install"}
    assert 'href="/docs/install"' in (out / "index.html").read_text()


def test_browser_build_leaves_out_installed_only_pages(
    tmp_path: Path, versioned_tree: tuple[Path, Path]
) -> None:
    src, nav = versioned_tree
    out = tmp_path / "browser"
    manifest = build_docs.build(source_root=src, build_root=out, nav_path=nav, version="browser")

    assert set(manifest) == {"index"}
    assert json.loads((out / "manifest.json").read_text()) == manifest
    assert not (out / "install.html").exists()
    index = (out / "index.html").read_text()
    assert "/docs/install" not in index
    assert "Installed app" not in index


def test_browser_build_fails_when_a_page_links_to_an_installed_only_page(
    tmp_path: Path, versioned_tree: tuple[Path, Path]
) -> None:
    src, nav = versioned_tree
    _write_page(src, "index", "See [installing](/docs/install#docker).")

    with pytest.raises(SystemExit) as excinfo:
        build_docs.build(
            source_root=src, build_root=tmp_path / "browser", nav_path=nav, version="browser"
        )
    assert "index -> /docs/install" in str(excinfo.value)


def test_missing_frontmatter_fails_the_build(tmp_path: Path) -> None:
    src = tmp_path / "en"
    dst = tmp_path / "build"
    src.mkdir(parents=True)
    (src / "orphan.md").write_text("# No frontmatter here\n", encoding="utf-8")
    with pytest.raises(SystemExit) as excinfo:
        build_docs.build(source_root=src, build_root=dst)
    message = str(excinfo.value)
    assert "frontmatter" in message


def test_band_variable_substitution(tmp_path: Path) -> None:
    """Bands from models/ranges.py land in rendered pages verbatim."""
    src = tmp_path / "en"
    dst = tmp_path / "build"
    src.mkdir(parents=True)
    (src / "index.md").write_text(
        "---\n"
        "title: Bands Probe\n"
        "slug: index\n"
        "category: reference\n"
        "---\n"
        "\n"
        "Masculine pitch floor: {{ pitch_masculine_low }} {{ pitch_unit }}.\n",
        encoding="utf-8",
    )

    build_docs.build(source_root=src, build_root=dst, nav_path=tmp_path / "missing.yml")

    rendered = (dst / "index.html").read_text()
    from vocal_analyzer.models.ranges import PITCH_RANGES

    assert f"{PITCH_RANGES.masculine.low:g}" in rendered
    assert PITCH_RANGES.unit in rendered


def test_tooltip_variable_renders_the_app_tooltip(tmp_path: Path) -> None:
    """A glossary entry shows the same text as the app's info button."""
    from vocal_analyzer.summaries.tooltips import TOOLTIPS

    src = tmp_path / "en"
    dst = tmp_path / "build"
    src.mkdir(parents=True)
    (src / "index.md").write_text(
        "---\ntitle: Tooltip Probe\nslug: index\ncategory: reference\n---\n\n"
        "{{ tooltip_f0 }}\n",
        encoding="utf-8",
    )

    build_docs.build(source_root=src, build_root=dst, nav_path=tmp_path / "missing.yml")

    assert TOOLTIPS["f0"] in (dst / "index.html").read_text()


@pytest.mark.parametrize("name", ["not_a_real_var", "tooltip_not_a_metric"])
def test_unknown_template_variable_fails_the_build(tmp_path: Path, name: str) -> None:
    src = tmp_path / "en"
    dst = tmp_path / "build"
    src.mkdir(parents=True)
    (src / "index.md").write_text(
        "---\n"
        "title: Broken\n"
        "slug: index\n"
        "category: reference\n"
        "---\n\n"
        f"Unknown var {{{{ {name} }}}}\n",
        encoding="utf-8",
    )
    with pytest.raises(SystemExit) as excinfo:
        build_docs.build(source_root=src, build_root=dst, nav_path=tmp_path / "missing.yml")
    assert name in str(excinfo.value)


def test_every_built_page_has_single_h1(built_site: Mapping[str, str]) -> None:
    """Style guide rule: exactly one ``<h1>`` per page.

    The header chrome uses the same ``<h1>`` tag for the site title, so
    the total count is 2 per page (chrome + content). The invariant we
    really care about is that the *content area* does not double up,
    which we check by slicing to the main section.
    """
    for slug, html in built_site.items():
        main_start = html.find('<main class="docs-content">')
        main_end = html.find("</main>")
        assert main_start != -1 and main_end != -1, (
            f"Page {slug!r} is missing the docs-content main region."
        )
        content = html[main_start:main_end]
        content_h1 = content.lower().count("<h1")
        assert content_h1 == 1, (
            f"Page {slug!r} content region has {content_h1} <h1> elements — "
            "every page must have exactly one content H1."
        )


def test_repeated_headings_get_distinct_ids(tmp_path: Path) -> None:
    """Two headings with the same text on one page are both linkable."""
    import re

    src = tmp_path / "en"
    dst = tmp_path / "build"
    src.mkdir(parents=True)
    (src / "index.md").write_text(
        "---\ntitle: Ids\nslug: index\ncategory: reference\n---\n\n"
        "# Ids\n\n## Caveats\n\nFirst.\n\n## Caveats\n\nSecond.\n",
        encoding="utf-8",
    )
    build_docs.build(source_root=src, build_root=dst, nav_path=tmp_path / "missing.yml")

    ids = re.findall(r'<h2 id="([^"]+)">Caveats</h2>', (dst / "index.html").read_text())
    assert len(ids) == 2
    assert len(set(ids)) == 2
