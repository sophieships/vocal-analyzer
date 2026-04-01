"""Suite registry and subset helpers for the benchmark harness."""

from __future__ import annotations

from pathlib import Path

from benchmarks.manifest_private_local import load_manifest as load_private_local_manifest
from benchmarks.manifest_public import PUBLIC_SEED_MANIFEST
from benchmarks.manifest_sustained_vowel import SUSTAINED_VOWEL_MANIFEST
from benchmarks.models import SuiteManifest
from benchmarks.paths import PRIVATE_LOCAL_DIR, PUBLIC_BASELINES_DIR

SUITE_NAMES: tuple[str, ...] = ("public-seed", "sustained-vowel", "private-local")
SUBSET_NAMES: tuple[str, ...] = ("all", "smoke")
PUBLIC_SMOKE_ENTRY_IDS: tuple[str, ...] = (
    "cmu-bdl-a0001",
    "ravdess-actor01-neutral",
    "emov-sam-neutral-0001",
    "thorsten-4dd341",
    "control-mp3-cmu-slt-a0001",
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


def baseline_root(suite_name: str) -> Path:
    """Return the committed or local-only baseline root for one suite."""
    if suite_name in {"public-seed", "sustained-vowel"}:
        return PUBLIC_BASELINES_DIR
    if suite_name == "private-local":
        return PRIVATE_LOCAL_DIR / "baselines"
    raise ValueError(f"Unsupported benchmark suite: {suite_name}")


def get_suite_manifest(suite_name: str) -> SuiteManifest:
    """Resolve one named benchmark suite."""
    if suite_name == "public-seed":
        return PUBLIC_SEED_MANIFEST
    if suite_name == "sustained-vowel":
        return SUSTAINED_VOWEL_MANIFEST
    if suite_name == "private-local":
        return load_private_local_manifest()
    raise ValueError(f"Unsupported benchmark suite: {suite_name}")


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
    requested_public_entries = set(PUBLIC_SMOKE_ENTRY_IDS) - {"control-mp3-cmu-slt-a0001"}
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
    )
