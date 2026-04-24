"""Strictly permissive public benchmark suite."""

from __future__ import annotations

from benchmarks.manifest_public import ARCHIVES as PUBLIC_ARCHIVES
from benchmarks.manifest_public import ENTRIES as PUBLIC_ENTRIES
from benchmarks.models import SuiteManifest

PUBLIC_OPEN_ARCHIVE_KEYS = frozenset(
    key
    for key, spec in PUBLIC_ARCHIVES.items()
    if spec.commercial_use is True and spec.redistribution in {"free", "attribution"}
)

ARCHIVES = {
    key: spec for key, spec in PUBLIC_ARCHIVES.items() if key in PUBLIC_OPEN_ARCHIVE_KEYS
}
ENTRIES = tuple(
    entry for entry in PUBLIC_ENTRIES if entry.archive_key in PUBLIC_OPEN_ARCHIVE_KEYS
)

PUBLIC_OPEN_MANIFEST = SuiteManifest(
    name="public-open",
    version="v1",
    archives=ARCHIVES,
    entries=ENTRIES,
)
