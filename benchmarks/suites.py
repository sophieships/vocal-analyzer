"""Suite registry and subset helpers for the benchmark harness."""

from __future__ import annotations

from dataclasses import replace
from typing import assert_never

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
from vocal_analyzer.benchmark_reader import baselines

SUBSET_NAMES: tuple[str, ...] = ("all", "smoke", "robustness")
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


def suite_choices() -> tuple[baselines.Suite, ...]:
    """Return the supported benchmark suite names."""
    return baselines.SUITE_NAMES


def corridor_choices() -> tuple[baselines.CorridorMode, ...]:
    """Return the supported corridor ceiling-search modes."""
    return baselines.CORRIDOR_MODES


def parse_registry_key(key: str) -> tuple[baselines.Suite, baselines.CorridorMode]:
    """Split a baseline-registry key into its suite and corridor mode.

    The inverse of `registry_key`; raises ValueError for an unknown suite or suffix.
    """
    if key.endswith(baselines.CORRIDOR_ON_SUFFIX):
        return baselines.as_suite(key.removesuffix(baselines.CORRIDOR_ON_SUFFIX)), "on"
    return baselines.as_suite(key), "off"


def subset_choices() -> tuple[str, ...]:
    """Return the supported benchmark subset names."""
    return SUBSET_NAMES


def history_suite_name(suite_name: str, subset: str, *, corridor: str = "off") -> str:
    """Encode suite, subset, and corridor mode together for compact history rows."""
    name = suite_name if subset == "all" else f"{suite_name}:{subset}"
    if baselines.as_corridor(corridor) == "on":
        return f"{name}{baselines.CORRIDOR_ON_SUFFIX}"
    return name


def get_suite_manifest(suite_name: str) -> SuiteManifest:
    """Resolve one named benchmark suite."""
    suite = baselines.as_suite(suite_name)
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
    if subset not in SUBSET_NAMES:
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
