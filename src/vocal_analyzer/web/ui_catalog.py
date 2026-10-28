"""UI catalog — the contract that makes drag-and-drop layout editing safe.

``GET /api/v1/ui/catalog`` enumerates, per surface: the legal block types, which
are user-**addable**, which are **singletons** (at most one), which accept
**fields** and the legal field ids for them, and the per-surface **cap**. The
frontend never invents ids; the backend validates every layout PATCH against
this catalog (``validate_layout``), so a draggable UI can never persist garbage.

Block types are derived from a small per-surface declaration here; the legal
field ids come from the metric registry's family taxonomy, so "what can sit in a
metric block" stays in one place (the registry) rather than being re-listed.

Both ``build_ui_catalog`` and ``validate_layout`` are pure and unit-testable.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from vocal_analyzer.summaries.metric_registry import (
    catalog_metric_fields,
    known_metric_keys,
)
from vocal_analyzer.web.layout_types import LAYOUT_SURFACES, LayoutBlock


@dataclass(frozen=True)
class BlockType:
    """A legal block type on a surface.

    - ``addable``: the user may add (another) one via "+ Add block".
    - ``singleton``: at most one instance may appear on the surface.
    - ``accepts_fields``: the block holds field ids (a metric channel / patch
      bay). ``allowed_fields`` lists the legal ids; empty means "any known
      metric field".
    """

    type: str
    label: str
    addable: bool = False
    singleton: bool = True
    accepts_fields: bool = False
    allowed_fields: tuple[str, ...] = ()

    def legal_fields(self) -> frozenset[str]:
        return (
            frozenset(self.allowed_fields)
            if self.allowed_fields
            else frozenset(known_metric_keys())
        )


@dataclass(frozen=True)
class SurfaceCatalog:
    surface: str
    max_blocks: int
    block_types: tuple[BlockType, ...]

    def block_type(self, type_id: str) -> BlockType | None:
        return next((b for b in self.block_types if b.type == type_id), None)


# Metric-bearing blocks accept any known field by default (empty allowed_fields).
# These per-surface declarations are the block vocabulary the surface renderers
# implement; surface PRs extend them as blocks are built.
_HOME_BLOCKS = (
    BlockType("hero", "Headline and standings"),
    BlockType("progress_chart", "Progress over time", accepts_fields=True),
    BlockType("suggested_focus", "What to do next"),
    BlockType("recordings", "Recordings library"),
    # Saved layouts may carry block types this catalog no longer offers; sanitation drops them.
    # The headline carries the standings now, so Home leaves a saved standing strip out.
    BlockType("standing_strip", "Standing strip (channels)", accepts_fields=True),
    BlockType("upload", "Upload dropzone"),
    BlockType("this_month", "This month (sessions · days in a row · practiced)"),
    BlockType(
        "metric_channel",
        "Extra metric",
        addable=True,
        singleton=False,
        accepts_fields=True,
    ),
)

_STUDIO_BLOCKS = (
    BlockType("transport", "Transport"),
    BlockType("verdict", "Verdict + key numbers"),
    BlockType("spectrum", "Perception spectrum"),
    BlockType("timeline", "Timeline"),
    BlockType("transcript", "Transcript"),
    BlockType(
        "patch_bay",
        "Metric patch bay",
        addable=True,
        singleton=False,
        accepts_fields=True,
    ),
    BlockType("vowel_charts", "Vowel space / per-vowel"),
    BlockType("evidence_legend", "Evidence legend"),
)

# Listed in render order; these mirror the data-block sections practice.ts emits.
# The ring is the surface's gauge bay: its fields choose which live gauges
# render (pitch, resonance-as-dispersion, or both), restricted to the metric
# families with a realtime stream. Default (no saved layout) is pitch only.
_PRACTICE_BLOCKS = (
    BlockType("exercise_select", "Exercise selector"),
    # Guided session ladder (warmup → drill → phrase → carryover). Render-only,
    # driven by the server session_plan — not user-addable/removable.
    BlockType("session_plan", "Guided session ladder"),
    BlockType(
        "ring",
        "Feedback ring",
        accepts_fields=True,
        allowed_fields=("f0", "formant_dispersion"),
    ),
    # Live exercise-contour score strip (drill/phrase), from packet.exercise.
    BlockType("exercise_contour", "Exercise contour score"),
    # External-focus cue card under the gauges.
    BlockType("cue", "External-focus cue"),
    BlockType("target_band", "Target band"),
    BlockType("trace", "Live trace"),
    BlockType("summary", "Session summary"),
)

_SURFACES: dict[str, SurfaceCatalog] = {
    "home": SurfaceCatalog("home", max_blocks=10, block_types=_HOME_BLOCKS),
    "studio": SurfaceCatalog("studio", max_blocks=14, block_types=_STUDIO_BLOCKS),
    "practice": SurfaceCatalog("practice", max_blocks=8, block_types=_PRACTICE_BLOCKS),
}

# Guards: every catalog surface is a known preferences layout surface, and any
# explicit allowed_fields restriction names only real registry keys (so a typo
# can't silently make a field un-addable). Caught at import, like the rest.
assert set(_SURFACES) == set(LAYOUT_SURFACES)
_KNOWN_FIELD_KEYS = frozenset(known_metric_keys())
for _surface in _SURFACES.values():
    for _block in _surface.block_types:
        assert set(_block.allowed_fields) <= _KNOWN_FIELD_KEYS, (
            f"{_block.type} declares unknown allowed_fields"
        )


def get_surface_catalog(surface: str) -> SurfaceCatalog | None:
    return _SURFACES.get(surface)


def build_ui_catalog() -> dict[str, object]:
    """Serialize the full catalog for ``GET /api/v1/ui/catalog``."""
    return {
        "fields": catalog_metric_fields(),
        "surfaces": [
            {
                "surface": cat.surface,
                "max_blocks": cat.max_blocks,
                "block_types": [
                    {
                        "type": bt.type,
                        "label": bt.label,
                        "addable": bt.addable,
                        "singleton": bt.singleton,
                        "accepts_fields": bt.accepts_fields,
                        # Only list explicit restrictions; empty = any known field.
                        "allowed_fields": list(bt.allowed_fields),
                    }
                    for bt in cat.block_types
                ],
            }
            for cat in _SURFACES.values()
        ],
    }


def sanitize_layout(
    surface: str, blocks: Sequence[LayoutBlock]
) -> tuple[tuple[LayoutBlock, ...], list[str]]:
    """Return a catalog-safe layout and descriptions of each correction.

    Unknown/duplicate/over-cap blocks are dropped; illegal fields are stripped
    from otherwise valid blocks. The result is therefore safe for tolerant
    saved-preference loading, while the returned errors let the PATCH boundary
    fail loudly on the same catalog rules.
    """
    catalog = _SURFACES.get(surface)
    if catalog is None:
        return (), [f"Unknown surface {surface!r}."]

    errors: list[str] = []
    if len(blocks) > catalog.max_blocks:
        errors.append(
            f"Surface {surface!r} allows at most {catalog.max_blocks} blocks, got {len(blocks)}."
        )

    sanitized: list[LayoutBlock] = []
    seen_ids: set[str] = set()
    type_counts: dict[str, int] = {}
    for block in blocks:
        block_type = catalog.block_type(block.type)
        if block_type is None:
            errors.append(f"Block type {block.type!r} is not legal on {surface!r}.")
            continue

        if block.id in seen_ids:
            errors.append(f"Duplicate block id {block.id!r} on {surface!r}.")
            continue

        prior_count = type_counts.get(block.type, 0)
        if block_type.singleton and prior_count:
            errors.append(f"Block type {block.type!r} may appear at most once on {surface!r}.")
            continue

        if len(sanitized) >= catalog.max_blocks:
            continue

        fields = block.fields
        if fields and not block_type.accepts_fields:
            errors.append(f"Block type {block.type!r} on {surface!r} does not accept fields.")
            fields = ()
        elif fields:
            legal = block_type.legal_fields()
            fields = tuple(field for field in fields if field in legal)
            for field in block.fields:
                if field not in legal:
                    errors.append(
                        f"Field {field!r} is not legal in {block.type!r} on {surface!r}."
                    )

        sanitized.append(LayoutBlock(id=block.id, type=block.type, fields=fields))
        seen_ids.add(block.id)
        type_counts[block.type] = prior_count + 1

    return tuple(sanitized), errors


def validate_layout(surface: str, blocks: Sequence[LayoutBlock]) -> list[str]:
    """Return a list of catalog-violation messages for a surface's layout.

    An empty list means the layout is legal. Checks: known surface, per-surface
    cap, unique block ids, legal block types, singleton limits, and that any
    fields are accepted and legal for their block type. Pure function.
    """
    return sanitize_layout(surface, blocks)[1]


def validate_layouts(layout: Iterable[tuple[str, Sequence[LayoutBlock]]]) -> list[str]:
    """Validate several (surface, blocks) pairs, concatenating their errors."""
    errors: list[str] = []
    for surface, blocks in layout:
        errors.extend(validate_layout(surface, blocks))
    return errors


__all__ = [
    "BlockType",
    "SurfaceCatalog",
    "build_ui_catalog",
    "get_surface_catalog",
    "sanitize_layout",
    "validate_layout",
    "validate_layouts",
]
