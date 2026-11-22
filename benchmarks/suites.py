"""Suite registry and subset helpers for the benchmark harness."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from typing import Literal, assert_never

from benchmarks.manifest_gold_standard import GOLD_STANDARD_MANIFEST
from benchmarks.manifest_munson_dolquist import load_manifest as load_munson_dolquist_manifest
from benchmarks.manifest_private_local import load_manifest as load_private_local_manifest
from benchmarks.manifest_public import PUBLIC_SEED_MANIFEST
from benchmarks.manifest_public_open import PUBLIC_OPEN_MANIFEST
from benchmarks.manifest_pvqd_pilot import PVQD_PILOT_MANIFEST
from benchmarks.manifest_sustained_vowel import SUSTAINED_VOWEL_MANIFEST
from benchmarks.manifest_vocadito import VOCADITO_MANIFEST
from benchmarks.manifest_world_resynth import WORLD_RESYNTH_MANIFEST
from benchmarks.models import SuiteManifest
from benchmarks.paths import BASELINES_DIR, PRIVATE_LOCAL_DIR, PUBLIC_BASELINES_DIR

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
SUBSET_NAMES: tuple[str, ...] = ("all", "smoke", "robustness")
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
PUBLIC_SMOKE_ENTRY_IDS: tuple[str, ...] = (
    "cmu-bdl-a0001",
    "ravdess-actor01-neutral",
    "emov-sam-neutral-0001",
    "thorsten-4dd341",
    "control-mp3-cmu-slt-a0001",
    "control-low-sr-cmu-clb-a0010",
    "control-noise-cmu-rms-a0010",
    "control-clipped-ravdess-actor01-neutral",
    "control-short-cmu-slt-a0030",
    "control-boundary-cmu-bdl-a0001-165hz",
    "control-high-f0-cmu-bdl-a0001-220hz",
)
PUBLIC_ROBUSTNESS_ENTRY_IDS: tuple[str, ...] = (
    "cmu-slt-a0001",
    "cmu-clb-a0010",
    "cmu-rms-a0010",
    "ravdess-actor01-neutral",
    "cmu-slt-a0030",
    "cmu-bdl-a0001",
    "cmu-bdl-a0010",
)


def suite_choices() -> tuple[Suite, ...]:
    """Return the supported benchmark suite names."""
    return SUITE_NAMES


def subset_choices() -> tuple[str, ...]:
    """Return the supported benchmark subset names."""
    return SUBSET_NAMES


def corridor_choices() -> tuple[CorridorMode, ...]:
    """Return the supported corridor ceiling-search modes."""
    return CORRIDOR_MODES


def history_suite_name(suite_name: str, subset: str, *, corridor: str = "off") -> str:
    """Encode suite, subset, and corridor mode together for compact history rows."""
    name = suite_name if subset == "all" else f"{suite_name}:{subset}"
    return name if as_corridor(corridor) == "off" else f"{name}{CORRIDOR_ON_SUFFIX}"


def _as_suite(suite_name: str) -> Suite:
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
    suite = _as_suite(suite_name)
    return suite if as_corridor(corridor) == "off" else f"{suite}{CORRIDOR_ON_SUFFIX}"


def parse_registry_key(key: str) -> tuple[Suite, CorridorMode]:
    """Split a baseline-registry key into its suite and corridor mode.

    The inverse of `registry_key`; raises ValueError for an unknown suite or suffix.
    """
    if key.endswith(CORRIDOR_ON_SUFFIX):
        return _as_suite(key.removesuffix(CORRIDOR_ON_SUFFIX)), "on"
    return _as_suite(key), "off"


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
    suite = _as_suite(suite_name)
    if suite in {
        "public-seed",
        "public-open",
        "sustained-vowel",
        "gold-standard",
        "klattwerk-anchors",
        "pvqd-pilot",
        "munson-dolquist",
        "world-resynth",
        "vocadito",
        "svd-egg",
        "vctk-continuity",
    }:
        return PUBLIC_BASELINES_DIR
    if suite == "private-local":
        return PRIVATE_LOCAL_DIR / "baselines"
    if suite == "palette":
        return PRIVATE_LOCAL_DIR / "palette" / "baselines"
    assert_never(suite)


def get_suite_manifest(suite_name: str) -> SuiteManifest:
    """Resolve one named benchmark suite."""
    suite = _as_suite(suite_name)
    if suite == "public-seed":
        return PUBLIC_SEED_MANIFEST
    if suite == "public-open":
        return PUBLIC_OPEN_MANIFEST
    if suite == "sustained-vowel":
        return SUSTAINED_VOWEL_MANIFEST
    if suite == "klattwerk-anchors":
        from benchmarks.manifest_klattwerk_anchors import build_manifest

        return build_manifest()
    if suite == "gold-standard":
        return GOLD_STANDARD_MANIFEST
    if suite == "pvqd-pilot":
        return PVQD_PILOT_MANIFEST
    if suite == "munson-dolquist":
        return load_munson_dolquist_manifest()
    if suite == "palette":
        from benchmarks.manifest_palette import load_manifest as load_palette_manifest

        return load_palette_manifest()
    if suite == "world-resynth":
        return WORLD_RESYNTH_MANIFEST
    if suite == "vocadito":
        return VOCADITO_MANIFEST
    if suite == "svd-egg":
        from benchmarks.manifest_svd_egg import build_manifest as build_svd_manifest

        return build_svd_manifest()
    if suite == "vctk-continuity":
        from benchmarks.validation.vctk import build_manifest as build_vctk_manifest

        return build_vctk_manifest()
    if suite == "private-local":
        return load_private_local_manifest()
    assert_never(suite)


def suite_metric_tolerances(suite_name: str) -> Mapping[str, object]:
    """Read suite criteria without constructing optional generated fixtures."""
    suite = _as_suite(suite_name)
    if suite == "klattwerk-anchors":
        from benchmarks.manifest_klattwerk_anchors import ANCHOR_METRIC_TOLERANCES

        return ANCHOR_METRIC_TOLERANCES
    if suite == "vctk-continuity":
        return {}
    return get_suite_manifest(suite_name).metric_tolerances


def corpus_provenance(manifest: SuiteManifest) -> list[dict[str, object]]:
    """List each archive of ``manifest`` with its source URL and license terms."""
    rows: list[dict[str, object]] = []
    for key, archive in sorted(manifest.archives.items()):
        rows.append(
            {
                "archive_key": key,
                "url": archive.url,
                "format": archive.format,
                "license_spdx": archive.license_spdx,
                "commercial_use": archive.commercial_use,
                "redistribution": archive.redistribution,
                "note": archive.note,
            }
        )
    return rows


def manifest_for_subset(suite_name: str, subset: str) -> SuiteManifest:
    """Resolve one suite manifest, optionally filtered to a named subset."""
    manifest = get_suite_manifest(suite_name)
    if subset == "all":
        return manifest
    if subset not in {"smoke", "robustness"}:
        raise ValueError(f"Unsupported benchmark subset: {subset}")
    if suite_name == "klattwerk-anchors" and subset == "smoke":
        return replace(
            manifest,
            entries=tuple(
                entry
                for entry in manifest.entries
                if entry.entry_id
                in {
                    f"klattwerk-{tract}-{f0}-u"
                    for tract in ("masc", "andro", "fem")
                    for f0 in (120, 300)
                }
            ),
        )
    if suite_name != "public-seed":
        raise ValueError(
            f"Subset '{subset}' is only defined for the public-seed suite, not '{suite_name}'."
        )

    entry_ids = {entry.entry_id for entry in manifest.entries}
    requested_public_entries = (
        {entry_id for entry_id in PUBLIC_SMOKE_ENTRY_IDS if not entry_id.startswith("control-")}
        if subset == "smoke"
        else set(PUBLIC_ROBUSTNESS_ENTRY_IDS)
    )
    missing_entries = requested_public_entries - entry_ids
    if missing_entries:
        missing = ", ".join(sorted(missing_entries))
        raise ValueError(f"Subset '{subset}' references missing public-seed entries: {missing}")

    filtered_entries = tuple(
        entry for entry in manifest.entries if entry.entry_id in requested_public_entries
    )
    return SuiteManifest(
        name=manifest.name,
        version=manifest.version,
        archives=manifest.archives,
        entries=filtered_entries,
        metric_tolerances=manifest.metric_tolerances,
    )
