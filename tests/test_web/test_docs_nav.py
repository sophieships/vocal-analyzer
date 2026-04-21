"""Tests for the sidebar navigation manifest under ``docs/user/en/_nav.yml``.

The nav file is the single source of truth for sidebar ordering. Drift
between the nav and the on-disk content tree would surface to users as
either a broken sidebar link (nav entry with no page) or an orphaned
page (on-disk file the sidebar never surfaces). Both states are caught
here.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
EN_ROOT = REPO_ROOT / "docs" / "user" / "en"
NAV_PATH = EN_ROOT / "_nav.yml"


def _load_nav() -> dict:
    return yaml.safe_load(NAV_PATH.read_text(encoding="utf-8"))


def _nav_slugs(nav: dict) -> list[str]:
    slugs: list[str] = []
    for section in nav.get("sections", []):
        for slug in section.get("pages", []):
            slugs.append(slug)
    return slugs


def test_nav_yaml_parses() -> None:
    nav = _load_nav()
    assert isinstance(nav, dict)
    assert "sections" in nav
    assert nav["sections"], "Expected at least one section in the nav."


def test_every_nav_entry_resolves_to_file() -> None:
    nav = _load_nav()
    missing = [
        slug
        for slug in _nav_slugs(nav)
        if not (EN_ROOT / f"{slug}.md").is_file()
    ]
    assert not missing, (
        f"Nav references slugs without matching docs/user/en/*.md files: {missing}"
    )


def test_every_markdown_file_is_referenced_in_nav() -> None:
    nav = _load_nav()
    nav_slugs = set(_nav_slugs(nav))
    orphans = []
    for md_path in EN_ROOT.glob("*.md"):
        if md_path.name.startswith("_"):
            continue
        slug = md_path.stem
        if slug not in nav_slugs:
            orphans.append(slug)
    assert not orphans, (
        f"Found docs pages that no nav section references: {orphans}. "
        "Either add them to _nav.yml or delete the files."
    )


def test_nav_sections_have_labels_and_categories() -> None:
    """Each section needs a label (sidebar heading) and category (for IA)."""
    nav = _load_nav()
    for index, section in enumerate(nav["sections"]):
        assert section.get("label"), f"Section {index} is missing a label."
        assert section.get("category"), (
            f"Section {index} ({section.get('label')!r}) is missing a category."
        )


def test_nav_slugs_are_unique() -> None:
    """A slug appearing in two sections would break the sidebar highlight logic."""
    nav = _load_nav()
    slugs = _nav_slugs(nav)
    duplicates = {slug for slug in slugs if slugs.count(slug) > 1}
    assert not duplicates, f"Duplicate nav slugs: {sorted(duplicates)}"


@pytest.mark.parametrize("category", ["getting-started", "reference", "explanation", "how-to", "further-reading"])
def test_known_categories_allowed(category: str) -> None:
    """The style guide enumerates these five categories — reject typos."""
    nav = _load_nav()
    referenced = {section["category"] for section in nav["sections"]}
    # All referenced categories must be in the known set; the parametrize
    # just asserts the set is spelled consistently across this test.
    allowed = {"getting-started", "reference", "explanation", "how-to", "further-reading"}
    unknown = referenced - allowed
    assert not unknown, f"Unknown categories in _nav.yml: {unknown}"
    _ = category  # silence unused-param warning; the parametrize pins allowed set
