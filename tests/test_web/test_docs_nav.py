"""The sidebar navigation lists every page once."""

from __future__ import annotations

from pathlib import Path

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


def test_nav_slugs_are_unique() -> None:
    """A slug appearing in two sections would break the sidebar highlight logic."""
    nav = _load_nav()
    slugs = _nav_slugs(nav)
    duplicates = {slug for slug in slugs if slugs.count(slug) > 1}
    assert not duplicates, f"Duplicate nav slugs: {sorted(duplicates)}"
