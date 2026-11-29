"""Resolve baseline bundles and the benchmark legs they belong to."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Literal

from vocal_analyzer.benchmark_reader.paths import (
    BASELINES_DIR,
    PRIVATE_LOCAL_DIR,
    PUBLIC_BASELINES_DIR,
)

logger = logging.getLogger(__name__)


Suite = Literal[
    "public-seed",
    "public-open",
    "sustained-vowel",
    "gold-standard",
    "klattwerk-anchors",
    "pvqd-pilot",
    "munson-dolquist",
    "palette",
    "world-resynth",
    "vocadito",
    "svd-egg",
    "vctk-continuity",
    "private-local",
]

REGISTRY_PATH = BASELINES_DIR / "registry.json"
SUITE_NAMES: tuple[Suite, ...] = (
    "public-seed",
    "public-open",
    "sustained-vowel",
    "gold-standard",
    "klattwerk-anchors",
    "pvqd-pilot",
    "munson-dolquist",
    "palette",
    "world-resynth",
    "vocadito",
    "svd-egg",
    "vctk-continuity",
    "private-local",
)

# The corridor ceiling search (`AnalysisConfig.optimize_formant_ceiling`) is the
# production default, but the benchmark runner pins it off so baselines stay
# stable across corridor-code changes (the search itself is deterministic; it
# just re-selects whenever the scoring changes). That left the ceiling search
# with zero benchmark coverage (issue #452), so a run now also carries a corridor
# mode and each mode blesses its own baseline. "off" keeps the historical
# continuity baselines; "on" is an additive second leg that exercises the search
# under the pinned benchmark config -- not the full production configuration.
CorridorMode = Literal["off", "on"]
CORRIDOR_MODES: tuple[CorridorMode, ...] = ("off", "on")
# Used by both registry keys and history row names.
CORRIDOR_ON_SUFFIX = ":corridor-on"


def as_suite(suite_name: str) -> Suite:
    if suite_name in SUITE_NAMES:
        return suite_name
    raise ValueError(f"Unsupported benchmark suite: {suite_name}")


def as_corridor(corridor: str) -> CorridorMode:
    """Validate and narrow a corridor ceiling-search mode."""
    if corridor in CORRIDOR_MODES:
        return corridor
    raise ValueError(f"Unsupported corridor mode: {corridor}")


def registry_key(suite_name: str, *, corridor: str = "off") -> str:
    """Return the baseline-registry key for one benchmark leg.

    Corridor-off keeps the bare suite name so every historical registry entry
    and every existing baseline bundle keeps its identity untouched.
    """
    suite = as_suite(suite_name)
    return suite if as_corridor(corridor) == "off" else f"{suite}{CORRIDOR_ON_SUFFIX}"


def latest_blessed_baseline(suite_name: str, *, corridor: str = "off") -> str | None:
    """Return the registry-pinned blessed baseline for one leg, if present."""
    key = registry_key(suite_name, corridor=corridor)
    if not REGISTRY_PATH.exists():
        return None
    payload = json.loads(REGISTRY_PATH.read_text())
    if not isinstance(payload, dict):
        raise ValueError(f"Baseline registry {REGISTRY_PATH} must contain a JSON object.")
    value = payload.get(key)
    if value is None:
        return None
    if not isinstance(value, str) or not value:
        raise ValueError(f"Baseline registry {REGISTRY_PATH} value for {key!r} must be a string.")
    return value


def baseline_root(suite_name: str) -> Path:
    """Return the committed or local-only baseline root for one suite."""
    suite = as_suite(suite_name)
    if suite == "private-local":
        return PRIVATE_LOCAL_DIR / "baselines"
    if suite == "palette":
        return PRIVATE_LOCAL_DIR / "palette" / "baselines"
    return PUBLIC_BASELINES_DIR


def read_json(path: Path) -> object:
    return json.loads(path.read_text())


def suite_from_run_dir(run_dir: Path, suite_name: str | None) -> str:
    metadata_path = run_dir / "metadata.json"
    if suite_name is not None:
        if metadata_path.exists():
            metadata = read_json(metadata_path)
            if not isinstance(metadata, dict):
                raise ValueError(f"Run metadata at {metadata_path} must contain a JSON object.")
            metadata_suite = metadata.get("suite")
            if not isinstance(metadata_suite, str) or not metadata_suite:
                raise ValueError(
                    f"Run metadata at {metadata_path} is missing a valid string 'suite' field."
                )
            if metadata_suite != suite_name:
                raise ValueError(
                    f"Explicit suite {suite_name!r} does not match run metadata "
                    f"suite {metadata_suite!r} at {metadata_path}."
                )
        return suite_name
    if not metadata_path.exists():
        logger.warning(
            "No metadata.json found at %s; falling back to suite 'public-seed'.",
            metadata_path,
        )
        return "public-seed"

    metadata = read_json(metadata_path)
    if not isinstance(metadata, dict):
        raise ValueError(f"Run metadata at {metadata_path} must contain a JSON object.")
    suite = metadata.get("suite")
    if not isinstance(suite, str) or not suite:
        raise ValueError(
            f"Run metadata at {metadata_path} is missing a valid string 'suite' field."
        )
    return suite


def corridor_from_metadata_dir(bundle_dir: Path) -> CorridorMode:
    """Read the corridor mode recorded by a run or baseline bundle.

    Two distinct cases both read as "off", for different reasons:

    * **No `corridor` field.** The benchmark runner pinned the ceiling search off
      in `7dbf156`; every bundle blessed from that commit onward — including all
      four currently registry-pinned baselines — was produced corridor-off.
      Bundles blessed *before* it inherited the production default and were
      really corridor-**on**: `public-seed-v1`/`v2`/`v3` and
      `sustained-vowel-v1`/`v2`/`v3`. Those six are unpinned historical artifacts
      that nothing compares against, and they are indistinguishable here without
      git archaeology, so they are documented rather than detected — do not use
      them as corridor-off comparison targets.
    * **No `metadata.json` at all.** `run_suite` writes metadata inside the
      staging dir before the atomic publish, so a run bundle without one cannot
      come from this harness; the tolerance exists for hand-assembled fixtures.
      Note this makes the fallback symmetric: if the field were ever dropped from
      *both* sides, the corridor guard would degrade to a no-op silently.
    """
    metadata_path = bundle_dir / "metadata.json"
    if not metadata_path.exists():
        return "off"
    metadata = read_json(metadata_path)
    if not isinstance(metadata, dict):
        raise ValueError(f"Metadata at {metadata_path} must contain a JSON object.")
    corridor = metadata.get("corridor", "off")
    if not isinstance(corridor, str):
        raise ValueError(f"Metadata at {metadata_path} has a non-string 'corridor' field.")
    return as_corridor(corridor)


def assert_matching_corridor(run_dir: Path, baseline: Path, baseline_name: str) -> None:
    """Refuse to score a run against a baseline from the other corridor leg.

    Corridor-on and corridor-off produce genuinely different formant numbers, so
    a cross-leg comparison is either a spurious regression or — worse — a silent
    pass that hides one. Each leg compares only against its own blessed baseline.
    """
    run_corridor = corridor_from_metadata_dir(run_dir)
    baseline_corridor = corridor_from_metadata_dir(baseline)
    if run_corridor != baseline_corridor:
        raise ValueError(
            f"Corridor mismatch: run {run_dir} is corridor-{run_corridor} but baseline "
            f"{baseline_name!r} is corridor-{baseline_corridor}. Compare each leg against "
            f"its own blessed baseline (see benchmarks/baselines/registry.json)."
        )


def baseline_dir(name: str, suite_name: str = "public-seed") -> Path:
    """Return the baseline path for one named suite."""
    return baseline_root(suite_name) / name
