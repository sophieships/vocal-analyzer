"""Suite registry and subset helpers for the benchmark harness."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from benchmarks.manifest_gold_standard import GOLD_STANDARD_MANIFEST
from benchmarks.manifest_private_local import load_manifest as load_private_local_manifest
from benchmarks.manifest_public import PUBLIC_SEED_MANIFEST
from benchmarks.manifest_public_open import PUBLIC_OPEN_MANIFEST
from benchmarks.manifest_sustained_vowel import SUSTAINED_VOWEL_MANIFEST
from benchmarks.models import SuiteManifest
from benchmarks.paths import BASELINES_DIR, PRIVATE_LOCAL_DIR, PUBLIC_BASELINES_DIR

Lane = Literal["public-open", "public-extended", "gold-standard", "private-local"]

REGISTRY_PATH = BASELINES_DIR / "registry.json"
SUITE_NAMES: tuple[str, ...] = (
    "public-seed",
    "public-open",
    "sustained-vowel",
    "gold-standard",
    "private-local",
)
SUBSET_NAMES: tuple[str, ...] = ("all", "smoke")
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
)


def suite_choices() -> tuple[str, ...]:
    """Return the supported benchmark suite names."""
    return SUITE_NAMES


def subset_choices() -> tuple[str, ...]:
    """Return the supported benchmark subset names."""
    return SUBSET_NAMES


def history_suite_name(suite_name: str, subset: str) -> str:
    """Encode suite and subset together for compact run history rows."""
    return suite_name if subset == "all" else f"{suite_name}:{subset}"


def latest_blessed_baseline(suite_name: str) -> str | None:
    """Return the registry-pinned blessed baseline for a suite, if present."""
    if suite_name not in SUITE_NAMES:
        raise ValueError(f"Unsupported benchmark suite: {suite_name}")
    if not REGISTRY_PATH.exists():
        return None
    payload = json.loads(REGISTRY_PATH.read_text())
    if not isinstance(payload, dict):
        raise ValueError(f"Baseline registry {REGISTRY_PATH} must contain a JSON object.")
    value = payload.get(suite_name)
    if value is None:
        return None
    if not isinstance(value, str) or not value:
        raise ValueError(
            f"Baseline registry {REGISTRY_PATH} value for {suite_name!r} must be a string."
        )
    return value


def baseline_root(suite_name: str) -> Path:
    """Return the committed or local-only baseline root for one suite."""
    if suite_name in {"public-seed", "public-open", "sustained-vowel", "gold-standard"}:
        return PUBLIC_BASELINES_DIR
    if suite_name == "private-local":
        return PRIVATE_LOCAL_DIR / "baselines"
    raise ValueError(f"Unsupported benchmark suite: {suite_name}")


def get_suite_manifest(suite_name: str) -> SuiteManifest:
    """Resolve one named benchmark suite."""
    if suite_name == "public-seed":
        return PUBLIC_SEED_MANIFEST
    if suite_name == "public-open":
        return PUBLIC_OPEN_MANIFEST
    if suite_name == "sustained-vowel":
        return SUSTAINED_VOWEL_MANIFEST
    if suite_name == "gold-standard":
        return GOLD_STANDARD_MANIFEST
    if suite_name == "private-local":
        return load_private_local_manifest()
    raise ValueError(f"Unsupported benchmark suite: {suite_name}")


def suite_lane(suite_name: str) -> Lane:
    """Classify a suite by the most restrictive archive license it uses."""
    if suite_name == "private-local":
        return "private-local"
    if suite_name == "gold-standard":
        return "gold-standard"
    manifest = get_suite_manifest(suite_name)
    for spec in manifest.archives.values():
        if (
            spec.license_spdx is None
            or spec.commercial_use is not True
            or spec.redistribution not in {"free", "attribution"}
            or spec.license_spdx == "CC-BY-NC-SA-4.0"
        ):
            return "public-extended"
    return "public-open"


def manifest_for_subset(suite_name: str, subset: str) -> SuiteManifest:
    """Resolve one suite manifest, optionally filtered to a named subset."""
    manifest = get_suite_manifest(suite_name)
    if subset == "all":
        return manifest
    if subset != "smoke":
        raise ValueError(f"Unsupported benchmark subset: {subset}")
    if suite_name != "public-seed":
        raise ValueError(
            f"Subset 'smoke' is only defined for the public-seed suite, not '{suite_name}'."
        )

    entry_ids = {entry.entry_id for entry in manifest.entries}
    requested_public_entries = {
        entry_id
        for entry_id in PUBLIC_SMOKE_ENTRY_IDS
        if not entry_id.startswith("control-")
    }
    missing_entries = requested_public_entries - entry_ids
    if missing_entries:
        missing = ", ".join(sorted(missing_entries))
        raise ValueError(f"Smoke subset references missing public-seed entries: {missing}")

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
