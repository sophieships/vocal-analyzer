"""Key validation for realtime wire objects."""

from collections.abc import Iterable, Mapping
from typing import Any


def reject_unknown_keys(
    dto_name: str,
    data: Mapping[str, Any],
    allowed_keys: set[str],
) -> None:
    unknown = sorted(set(data) - allowed_keys)
    if unknown:
        raise ValueError(f"{dto_name} contains unsupported keys: " + ", ".join(unknown))


def require_wire_key(dto_name: str, data: Mapping[str, Any], key: str) -> None:
    if key not in data:
        raise ValueError(f"{dto_name} requires {key!r}")


def require_wire_keys(
    dto_name: str,
    data: Mapping[str, Any],
    keys: Iterable[str],
) -> None:
    for key in keys:
        require_wire_key(dto_name, data, key)
