"""Layout descriptor types shared by the preferences store and the UI catalog.

The preferences store persists layouts and validates them against the UI
catalog, so both modules need these types and the catalog must not import the
store.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, get_args

# Surfaces that keep per-surface display preferences.
DisplaySurface = Literal["home", "studio", "practice"]
DISPLAY_SURFACES: tuple[DisplaySurface, ...] = get_args(DisplaySurface)

# Surfaces that may carry a saved layout. The catalog (ui_catalog.py) is the
# authority on legal block ids per surface; this is only the set of valid keys.
LayoutSurface = Literal["studio", "practice"]
LAYOUT_SURFACES: tuple[LayoutSurface, ...] = get_args(LayoutSurface)


@dataclass(frozen=True)
class LayoutBlock:
    """One ordered block on a surface: ``{id, type, fields?}``.

    ``id`` is the unique slot identity, ``type`` selects the block registry
    render fn, and ``fields`` (optional) holds the metric/field ids shown in the
    block. Catalog-legality is enforced separately (ui_catalog.validate_layout).
    """

    id: str
    type: str
    fields: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not self.id:
            raise ValueError("LayoutBlock.id must be a non-empty string.")
        if not isinstance(self.type, str) or not self.type:
            raise ValueError("LayoutBlock.type must be a non-empty string.")
        if not all(isinstance(f, str) and f for f in self.fields):
            raise ValueError("LayoutBlock.fields must be non-empty strings.")

    def to_dict(self) -> dict[str, object]:
        out: dict[str, object] = {"id": self.id, "type": self.type}
        if self.fields:
            out["fields"] = list(self.fields)
        return out
