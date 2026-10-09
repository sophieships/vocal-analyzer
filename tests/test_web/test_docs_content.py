"""Build the docs corpus and check navigation, structure and templating."""

from __future__ import annotations

from pathlib import Path

import pytest

# build_docs raises SystemExit at import time when its optional rendering deps
# are missing (the docs dependency group: `uv sync --group docs`). Skip this
# module cleanly in that case instead of aborting the whole pytest session with
# a collection-time INTERNALERROR.
pytest.importorskip("mistune")
pytest.importorskip("yaml")

from scripts import build_docs

REPO_ROOT = Path(__file__).resolve().parents[2]
EN_ROOT = REPO_ROOT / "docs" / "user" / "en"


@pytest.fixture
def built_site(tmp_path: Path) -> dict[str, str]:
    """Build the real docs corpus into a temp dir and return the manifest.

    Using the real sources (rather than a stub tree) surfaces regressions
    that only show up against the live content — missing frontmatter keys,
    unreferenced template vars, duplicate slugs, etc.
    """
    out = tmp_path / "build" / "en"
    manifest = build_docs.build(
        source_root=EN_ROOT,
        build_root=out,
        layout_path=build_docs.LAYOUT_PATH,
        nav_path=build_docs.NAV_PATH,
    )
    return {slug: (out / f"{slug}.html").read_text() for slug in manifest}


def test_sidebar_reflects_nav_order(built_site: dict[str, str]) -> None:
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


def test_every_internal_docs_link_targets_a_built_page(
    built_site: dict[str, str],
) -> None:
    """No page anywhere in the corpus links to a slug that would 404."""
    import re

    link = re.compile(r'href="/docs/([^"#?]+)"')
    for page_slug, html in built_site.items():
        for target in link.findall(html):
            assert target in built_site, (
                f"{page_slug!r} links to /docs/{target}, which is not a built "
                "page and would 404 in docs_router."
            )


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


def test_unknown_template_variable_fails_the_build(tmp_path: Path) -> None:
    src = tmp_path / "en"
    dst = tmp_path / "build"
    src.mkdir(parents=True)
    (src / "index.md").write_text(
        "---\n"
        "title: Broken\n"
        "slug: index\n"
        "category: reference\n"
        "---\n\n"
        "Unknown var {{ not_a_real_var }}\n",
        encoding="utf-8",
    )
    with pytest.raises(SystemExit) as excinfo:
        build_docs.build(source_root=src, build_root=dst, nav_path=tmp_path / "missing.yml")
    assert "not_a_real_var" in str(excinfo.value)


def test_every_built_page_has_single_h1(built_site: dict[str, str]) -> None:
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
