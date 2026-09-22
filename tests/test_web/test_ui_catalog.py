"""Tests for the UI catalog and layout validation."""

from __future__ import annotations

import re
from pathlib import Path

from vocal_analyzer.web.preferences import LayoutBlock
from vocal_analyzer.web.ui_catalog import (
    build_ui_catalog,
    get_surface_catalog,
    validate_layout,
)

STATIC_DIR = Path("src/vocal_analyzer/web/static")
PRACTICE_TS = Path("web/app/practice.ts")


def _catalog_block_types(surface: str) -> set[str]:
    catalog = get_surface_catalog(surface)
    assert catalog is not None, f"unknown surface {surface!r}"
    return {bt.type for bt in catalog.block_types}


def test_catalog_enumerates_all_surfaces() -> None:
    catalog = build_ui_catalog()
    surfaces = {s["surface"] for s in catalog["surfaces"]}
    assert surfaces == {"home", "studio", "practice"}
    # Fields carry the family taxonomy for add/swap menus.
    keys = {f["key"] for f in catalog["fields"]}
    assert "formant_dispersion" in keys
    dispersion = next(f for f in catalog["fields"] if f["key"] == "formant_dispersion")
    assert dispersion["family"] == "Resonance"
    assert dispersion["is_family_default"] is True


def test_catalog_marks_addable_and_singleton_blocks() -> None:
    studio = next(s for s in build_ui_catalog()["surfaces"] if s["surface"] == "studio")
    by_type = {b["type"]: b for b in studio["block_types"]}
    assert by_type["patch_bay"]["addable"] is True
    assert by_type["patch_bay"]["singleton"] is False
    assert by_type["verdict"]["singleton"] is True
    assert by_type["verdict"]["addable"] is False


def test_valid_layout_has_no_errors() -> None:
    blocks = [
        LayoutBlock(id="verdict", type="verdict"),
        LayoutBlock(id="bay-pitch", type="patch_bay", fields=("f0", "pitch_expressiveness")),
        LayoutBlock(id="bay-res", type="patch_bay", fields=("formant_dispersion", "vtl_cm")),
    ]
    assert validate_layout("studio", blocks) == []


def test_unknown_surface_is_rejected() -> None:
    errors = validate_layout("bogus", [LayoutBlock(id="x", type="verdict")])
    assert any("Unknown surface" in e for e in errors)


def test_unknown_block_type_is_rejected() -> None:
    errors = validate_layout("studio", [LayoutBlock(id="x", type="not_a_block")])
    assert any("is not legal" in e for e in errors)


def test_duplicate_block_id_is_rejected() -> None:
    blocks = [
        LayoutBlock(id="dup", type="patch_bay", fields=("f0",)),
        LayoutBlock(id="dup", type="patch_bay", fields=("hnr_db",)),
    ]
    errors = validate_layout("studio", blocks)
    assert any("Duplicate block id" in e for e in errors)


def test_singleton_block_cannot_repeat() -> None:
    blocks = [
        LayoutBlock(id="v1", type="verdict"),
        LayoutBlock(id="v2", type="verdict"),
    ]
    errors = validate_layout("studio", blocks)
    assert any("at most once" in e for e in errors)


def test_addable_non_singleton_block_can_repeat() -> None:
    blocks = [
        LayoutBlock(id="bay-a", type="patch_bay", fields=("f0",)),
        LayoutBlock(id="bay-b", type="patch_bay", fields=("hnr_db",)),
    ]
    assert validate_layout("studio", blocks) == []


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


def test_illegal_field_is_rejected() -> None:
    blocks = [LayoutBlock(id="bay", type="patch_bay", fields=("not_a_metric",))]
    errors = validate_layout("studio", blocks)
    assert any("is not legal in" in e for e in errors)


def test_fields_on_non_field_block_are_rejected() -> None:
    blocks = [LayoutBlock(id="t", type="transport", fields=("f0",))]
    errors = validate_layout("studio", blocks)
    assert any("does not accept fields" in e for e in errors)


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
    practice_ts = PRACTICE_TS.read_text()
    layout = re.search(r"DEFAULT_PRACTICE_LAYOUT\s*=\s*\[(.*?)\];", practice_ts, re.S)
    assert layout is not None, "could not find DEFAULT_PRACTICE_LAYOUT in practice.ts"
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


def test_default_home_layout_blocks_are_in_catalog() -> None:
    """Every block type in home.js's DEFAULT_HOME_LAYOUT must be catalog-known,
    so the default layout always validates against the catalog contract."""
    home_js = Path("web/app/home.ts").read_text()
    layout = re.search(
        r"DEFAULT_HOME_LAYOUT(?:\s*:\s*D\.Block\[\])?\s*=\s*\[(.*?)\];", home_js, re.S
    )
    assert layout is not None, "could not find DEFAULT_HOME_LAYOUT in home.js"
    types = set(re.findall(r'type:\s*"(\w+)"', layout.group(1)))
    # The Home catalog offers exactly these block types — adding or removing
    # one is a contract change and must be made here deliberately.
    assert _catalog_block_types("home") == {
        "hero",
        "metric_channel",
        "progress_chart",
        "recordings",
        "standing_strip",
        "suggested_focus",
        "this_month",
        "upload",
    }
    missing = types - _catalog_block_types("home")
    assert not missing, f"home layout blocks missing from catalog: {sorted(missing)}"


def test_every_home_catalog_block_has_a_renderer() -> None:
    """Every home catalog block type must have a registered renderer in home.js,
    so the catalog can't offer (or reconcile can't keep) an unrenderable block."""
    home_js = Path("web/app/home.ts").read_text()
    registered = set(re.findall(r'registerBlock\("(\w+)"', home_js))
    assert registered, "expected home.js to register block renderers"
    orphans = _catalog_block_types("home") - registered
    assert not orphans, f"home catalog blocks with no renderer: {sorted(orphans)}"


def test_default_home_layout_validates_against_the_catalog() -> None:
    """Mirror of the practice-layout test: validate home.js's
    DEFAULT_HOME_LAYOUT literal as a whole layout — ids, fields, cap,
    singletons — not just types-in-catalog, so a drifted default can't make
    reconcile/PATCH paths fail for users with no saved layout."""
    home_js = Path("web/app/home.ts").read_text()
    layout = re.search(
        r"DEFAULT_HOME_LAYOUT(?:\s*:\s*D\.Block\[\])?\s*=\s*\[(.*?)\];", home_js, re.S
    )
    assert layout is not None, "could not find DEFAULT_HOME_LAYOUT in home.js"
    entries = re.findall(
        r'\{\s*id:\s*"(\w+)",\s*type:\s*"(\w+)"(?:,\s*fields:\s*\[([^\]]*)\])?\s*\}',
        layout.group(1),
    )
    assert len(entries) >= 6, "could not parse the DEFAULT_HOME_LAYOUT entries"
    blocks = [
        LayoutBlock(id=bid, type=btype, fields=tuple(re.findall(r'"(\w+)"', fields or "")))
        for bid, btype, fields in entries
    ]
    assert validate_layout("home", blocks) == []
