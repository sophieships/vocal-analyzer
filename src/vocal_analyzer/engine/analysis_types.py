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
# The formant modes a saved default may use. Both keep the whole-recording
# formants that history and benchmarks compare; per_vowel alone is a per-run
# choice only.
SavedFormantMode: TypeAlias = Literal["whole", "both"]

DEFAULT_FORMANT_MODE: Final[SavedFormantMode] = "both"
DEFAULT_SIBILANT_METHOD: Final[SibilantAnalysisMethod] = "energy"
