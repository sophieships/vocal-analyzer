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
PRACTICE_TS = Path("web/app/practice.ts")
PRACTICE_LAYOUT_TS = Path("web/app/practice/layout-choices.ts")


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
    """Every data-block practice.ts renders must be a catalog-known block, so the
    Customize affordance (PR 9) can never reference a block the catalog lacks."""
    rendered = set(re.findall(r'"data-block":\s*"(\w+)"', PRACTICE_TS.read_text()))
    assert rendered, "expected practice.ts to tag its sections with data-block"
    missing = rendered - _catalog_block_types("practice")
    assert not missing, f"practice blocks missing from catalog: {sorted(missing)}"


def test_default_practice_layout_validates_against_the_catalog() -> None:
    """setGauges PATCHes DEFAULT_PRACTICE_LAYOUT verbatim for users with no
    saved practice layout; if it drifts from the catalog (the failure class
    recent_practice exemplified on Home), every gauge toggle 422s and the
    choice silently never persists. Validate the literal as a whole layout,
    fields included."""
    source = PRACTICE_LAYOUT_TS.read_text()
    layout = re.search(r"DEFAULT_PRACTICE_LAYOUT\s*=\s*\[(.*?)\];", source, re.S)
    assert layout is not None, f"could not find DEFAULT_PRACTICE_LAYOUT in {PRACTICE_LAYOUT_TS}"
    entries = re.findall(
        r'\{\s*id:\s*"(\w+)",\s*type:\s*"(\w+)"(?:,\s*fields:\s*\[([^\]]*)\])?\s*\}',
        layout.group(1),
    )
    assert entries, "could not parse any DEFAULT_PRACTICE_LAYOUT entries"
    blocks = [
        LayoutBlock(id=bid, type=btype, fields=tuple(re.findall(r'"(\w+)"', fields or "")))
        for bid, btype, fields in entries
    ]
    assert validate_layout("practice", blocks) == []


def test_every_home_catalog_block_has_a_renderer() -> None:
    """Every home catalog block type must have a registered renderer in home.ts,
    so the catalog can't offer (or reconcile can't keep) an unrenderable block."""
    home_js = Path("web/app/home.ts").read_text()
    registered = set(re.findall(r'registerBlock\("(\w+)"', home_js))
    assert registered, "expected home.ts to register block renderers"
    # Retired types stay in the catalog so saved layouts validate; Home drops them on load.
    retired = re.search(r"RETIRED_HOME_BLOCKS = \[([^\]]*)\]", home_js)
    assert retired is not None, "expected home.ts to list its retired block types"
    retired_types = set(re.findall(r'"(\w+)"', retired.group(1)))
    orphans = _catalog_block_types("home") - registered - retired_types
    assert not orphans, f"home catalog blocks with no renderer: {sorted(orphans)}"


def test_default_home_layout_validates_against_the_catalog() -> None:
    """Mirror of the practice-layout test: validate home.ts's
    DEFAULT_HOME_LAYOUT literal as a whole layout — ids, fields, cap,
    singletons — not just types-in-catalog, so a drifted default can't make
    reconcile/PATCH paths fail for users with no saved layout."""
    home_js = Path("web/app/home.ts").read_text()
    layout = re.search(
        r"DEFAULT_HOME_LAYOUT(?:\s*:\s*D\.Block\[\])?\s*=\s*\[(.*?)\];", home_js, re.S
    )
    assert layout is not None, "could not find DEFAULT_HOME_LAYOUT in home.ts"
    entries = re.findall(
        r'\{\s*id:\s*"(\w+)",\s*type:\s*"(\w+)"(?:,\s*fields:\s*\[([^\]]*)\])?\s*\}',
        layout.group(1),
    )
    assert len(entries) >= 5, "could not parse the DEFAULT_HOME_LAYOUT entries"
    blocks = [
        LayoutBlock(id=bid, type=btype, fields=tuple(re.findall(r'"(\w+)"', fields or "")))
        for bid, btype, fields in entries
    ]
    assert validate_layout("home", blocks) == []
