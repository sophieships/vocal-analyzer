"""Tests for the UI catalog and layout validation."""

from __future__ import annotations

from vocal_analyzer.web.preferences import LayoutBlock
from vocal_analyzer.web.ui_catalog import (
    build_ui_catalog,
    get_surface_catalog,
    validate_layout,
)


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


def test_illegal_field_is_rejected() -> None:
    blocks = [LayoutBlock(id="bay", type="patch_bay", fields=("not_a_metric",))]
    errors = validate_layout("studio", blocks)
    assert any("is not legal in" in e for e in errors)


def test_fields_on_non_field_block_are_rejected() -> None:
    blocks = [LayoutBlock(id="t", type="transport", fields=("f0",))]
    errors = validate_layout("studio", blocks)
    assert any("does not accept fields" in e for e in errors)
