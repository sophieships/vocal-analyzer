"""Leaf literal aliases for analysis-config option values.

These CLI-facing ``Literal`` aliases live in a stdlib-only leaf module so the
``analyze`` command can annotate its typer options without importing the
parselmouth-backed engine modules that own the surrounding behaviour. typer
resolves parameter annotations at command-registration time (a missing name
raises ``NameError``), so the option types have to be importable from a light
module. The engine modules that consume these aliases re-export them, so
existing importers keep working.
"""

from __future__ import annotations

from typing import Final, Literal, TypeAlias

FormantAnalysisMode: TypeAlias = Literal["whole", "per_vowel", "both"]
SibilantAnalysisMethod: TypeAlias = Literal["off", "energy", "word_gated"]
SpeakerSimilarityMethod: TypeAlias = Literal["off", "cosine"]

DEFAULT_FORMANT_MODE: Final[FormantAnalysisMode] = "both"
DEFAULT_SIBILANT_METHOD: Final[SibilantAnalysisMethod] = "energy"
