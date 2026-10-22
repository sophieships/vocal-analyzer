"""Field parsers shared by the exercise contracts: each names the field it rejects."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import fields
from math import isfinite
from typing import Any


def finite(name: str, value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be numeric")
    numeric = float(value)
    if not isfinite(numeric):
        raise ValueError(f"{name} must be finite")
    return numeric


def positive(name: str, value: object) -> float:
    numeric = finite(name, value)
    if numeric <= 0:
        raise ValueError(f"{name} must be positive")
    return numeric


def non_negative(name: str, value: object) -> float:
    numeric = finite(name, value)
    if numeric < 0:
        raise ValueError(f"{name} must be non-negative")
    return numeric


def probability(name: str, value: object) -> float:
    numeric = finite(name, value)
    if not 0.0 <= numeric <= 1.0:
        raise ValueError(f"{name} must be between 0 and 1")
    return numeric


def string(data: Mapping[str, Any], key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value:
        raise ValueError(f"{key} must be a non-empty string")
    return value


def boolean(name: str, value: object) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{name} must be a boolean")
    return value


def integer(name: str, value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer")
    return value


def mapping(data: object, cls: type, name: str) -> None:
    if not isinstance(data, Mapping):
        raise ValueError(f"{name} must be an object")
    extra = set(data) - {field.name for field in fields(cls)}
    if extra:
        raise ValueError(f"{name} has unknown field {sorted(extra)[0]}")


def array(data: Mapping[str, Any], key: str) -> list[Any]:
    value = data.get(key, [])
    if not isinstance(value, list):
        raise ValueError(f"{key} must be an array")
    return value
