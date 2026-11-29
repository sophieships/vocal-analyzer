"""Every stamped method version must name a measurement a result serializes."""

from __future__ import annotations

import dataclasses
import typing
from collections.abc import Iterator

from vocal_analyzer.engine.method_versions import (
    ANALYSIS_METHOD_VERSIONS,
    CONDITIONAL_METHOD_FIELDS,
)
from vocal_analyzer.models.results import AnalysisResult


def _field_paths(cls: type, prefix: str = "") -> Iterator[str]:
    """Yield the dotted path of every field and property under a result dataclass."""
    hints = typing.get_type_hints(cls)
    properties = [name for name in dir(cls) if isinstance(getattr(cls, name), property)]
    for name in [field.name for field in dataclasses.fields(cls)] + properties:
        path = prefix + name
        yield path
        pending = [hints.get(name)]
        while pending:
            hint = pending.pop()
            if isinstance(hint, type) and dataclasses.is_dataclass(hint):
                yield from _field_paths(hint, path + ".")
            else:
                pending.extend(typing.get_args(hint))


def test_every_method_version_key_names_a_result_field() -> None:
    """A mistyped key would version nothing, so each must match a dotted path or a leaf."""
    paths = set(_field_paths(AnalysisResult))
    leaves = {path.rsplit(".", 1)[-1] for path in paths}

    unknown = [
        key
        for key in (*ANALYSIS_METHOD_VERSIONS, *CONDITIONAL_METHOD_FIELDS)
        if key not in paths | leaves
    ]

    assert unknown == []
