"""Tolerant coercion of optional fields read back from stored JSON records.

One corrupt field costs that field, never the whole record. Pure functions,
importable by the browser port.
"""

from __future__ import annotations

import logging
import math

logger = logging.getLogger(__name__)


def opt_float(value: object) -> float | None:
    """Coerce an optional float field; unparseable AND non-finite values drop
    to None. ``json.loads`` accepts bare ``Infinity``/``NaN``, and without the
    finiteness guard an inf band edge kills a whole record in an ordering check
    while a NaN one sneaks past it (NaN comparisons are False) into frontend
    code that assumes real numbers."""
    if value is None:
        return None
    try:
        numeric = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError, OverflowError):  # an integer too large for a float
        return None
    return numeric if math.isfinite(numeric) else None


def opt_int(value: object) -> int | None:
    """Coerce an optional integer field.

    Bools and unparseable/non-integral values drop to None (a corrupt bool must
    not pass a 1-5 range check as 1, and 4.7 is not a rating anyone gave);
    integer-valued floats and integer strings coerce — both are honest JSON
    round-trip artifacts of an integer. Non-finite floats (``json.loads``
    accepts ``Infinity``/``NaN``) drop to None instead of raising OverflowError
    out of a tolerant loader.
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value) if math.isfinite(value) and value.is_integer() else None
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return None
    return None


def opt_rating(value: object, *, field: str) -> int | None:
    """A load-path 1-5 rating: coerce, then null anything outside the scale so
    one corrupt field costs the field, not the whole record. Write paths still
    reject out-of-range ratings loudly (record ``__post_init__`` + DTO bounds)."""
    rating = opt_int(value)
    if rating is not None and not 1 <= rating <= 5:
        logger.warning("Nulling out-of-range %s %r on load.", field, value)
        return None
    return rating


def opt_bool(value: object) -> bool | None:
    """An optional boolean field: anything but a JSON boolean reads as None."""
    return value if isinstance(value, bool) else None


def opt_str(value: object) -> str | None:
    """An optional string field: None stays None, anything else is stringified."""
    return None if value is None else str(value)


def deserialize_optional_f3(value: float | None) -> float | None:
    """Normalize legacy F3 sentinels to an explicit missing value."""
    if value in (None, 0.0):
        return None
    return value


def deserialize_optional_positive(value: float | None) -> float | None:
    """Normalize optional positive-only metrics to an explicit missing value."""
    if value is None or value <= 0:
        return None
    return value


def deserialize_optional_finite(value: float | None) -> float | None:
    """Normalize optional finite metrics to an explicit missing value."""
    if value is None:
        return None
    if not math.isfinite(value):
        return None
    return value
