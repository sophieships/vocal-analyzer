"""Tests for the UI catalog and layout validation."""

from __future__ import annotations

import re
from pathlib import Path

from vocal_analyzer.web.layout_types import LayoutBlock
from vocal_analyzer.web.ui_catalog import (
    get_surface_catalog,
    validate_layout,
)

STATIC_DIR = Path("src/vocal_analyzer/web/static")
PRACTICE_SOURCES = [Path("web/app/practice.ts"), *sorted(Path("web/app/practice").glob("*.ts"))]


def _catalog_block_types(surface: str) -> set[str]:
    catalog = get_surface_catalog(surface)
    assert catalog is not None, f"unknown surface {surface!r}"
    return {bt.type for bt in catalog.block_types}


def test_over_cap_is_rejected() -> None:
    cap = get_surface_catalog("practice").max_blocks
    blocks = [LayoutBlock(id=f"b{i}", type="ring") for i in range(cap + 1)]
    errors = validate_layout("practice", blocks)
    assert any("at most" in e and "blocks" in e for e in errors)


def test_practice_ring_accepts_only_realtime_gauge_fields() -> None:
    """The ring is the practice gauge bay: pitch and resonance-as-dispersion
    are the only metric families with a realtime stream behind a gauge."""
    both = [LayoutBlock(id="ring", type="ring", fields=("f0", "formant_dispersion"))]
    assert validate_layout("practice", both) == []

    resonance_only = [LayoutBlock(id="ring", type="ring", fields=("formant_dispersion",))]
    assert validate_layout("practice", resonance_only) == []

    illegal = [LayoutBlock(id="ring", type="ring", fields=("hnr_db",))]
    errors = validate_layout("practice", illegal)
    assert any("is not legal in 'ring'" in e for e in errors)


def test_practice_render_blocks_are_in_catalog() -> None:
    """Every data-block the Practice surface renders must be a catalog-known block, so
    a saved Practice layout can never reference a block the catalog lacks."""
    rendered = {
        block
        for source in PRACTICE_SOURCES
        for block in re.findall(r'["\']data-block["\']:\s*["\'](\w+)["\']', source.read_text())
    }
    assert rendered, "expected the Practice sources to tag their sections with data-block"
    # The vowel-chain step prompt is tagged but is not a layout block yet (#1719).
    missing = rendered - _catalog_block_types("practice") - {"chain_prompt"}
    assert not missing, f"practice blocks missing from catalog: {sorted(missing)}"
