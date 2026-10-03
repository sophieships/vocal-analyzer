"""Validate the externally registered intervention plan against pinned preset APIs."""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from pathlib import Path
from typing import Any

from benchmarks.manifest_klattwerk_anchors import build_manifest
from benchmarks.models import SuiteManifest
from benchmarks.validation import klattwerk_anchors

F0_SWEEP = (120, 140, 149, 149.9, 150, 150.1, 151, 160, 170, 179, 179.9, 180, 180.1, 181, 190, 210)
SCALE_F0 = (120, 165, 210)
SCALES = (0.83, 0.90, 1.0, 1.10, 1.17)


def development_manifest() -> tuple[
    SuiteManifest, list[dict[str, Any]], dict[str, klattwerk_anchors.KlattwerkFormantAnchor]
]:
    """Build the registered family-seeded intervention recipe and its render descriptors."""
    from klattwerk.spec.canonical import resolved_document, spec_sha256
    from klattwerk.spec.loader import load_voice_spec

    original = build_manifest()
    rows, entries, descriptors = [], [], {}
    for base in (a for a in klattwerk_anchors.anchors() if a.f0_hz == 120):
        family = f"a1-dev-{base.tract}-{base.vowel}"
        seed = int.from_bytes(hashlib.sha256(family.encode()).digest()[:4])
        recipes = [("f0-sweep", f0, 1.0) for f0 in F0_SWEEP]
        recipes += [("filter-scale", f0, scale) for f0 in SCALE_F0 for scale in SCALES]
        template = next(e for e in original.entries if e.entry_id == base.entry_id)
        for lane, f0, scale in recipes:
            entry_id = f"{family}-{lane}-f0-{f0}-s-{scale}"
            anchor = replace(
                base,
                entry_id=entry_id,
                f0_hz=f0,
                seed=seed,
                formants_hz=tuple(f * scale for f in base.formants_hz),
                bandwidths_hz=tuple(b * scale for b in base.bandwidths_hz),
                safe_domain=klattwerk_anchors.safe_domain(base.formants_hz[0] * scale, f0),
                tags=(base.tract, base.vowel, lane),
            )
            document = klattwerk_anchors.build_spec(anchor)
            load_voice_spec(json.dumps(document))
            row = {
                "id": entry_id,
                "family": family,
                "lane": lane,
                "f0_hz": f0,
                "scale": scale,
                "safe_domain": anchor.safe_domain,
                "repeat_render": lane == "filter-scale" and scale == 1.0,
                "resolved_spec": resolved_document(document),
                "spec_sha256": spec_sha256(document),
            }
            rows.append(row)
            descriptors[entry_id] = anchor
            entries.append(
                replace(
                    template,
                    entry_id=entry_id,
                    source_name=f"{entry_id}.wav",
                    relation_group=family,
                    relation_role=lane,
                    expected_values=None,
                    reference_source=None,
                )
            )
    return (
        replace(original, name="klattwerk-sensitivity", version="v1", entries=tuple(entries)),
        rows,
        descriptors,
    )


def registered_manifest(
    path: Path,
) -> tuple[
    SuiteManifest, list[dict[str, Any]], dict[str, klattwerk_anchors.KlattwerkFormantAnchor]
]:
    """Require every registered row/spec, preserving family seeds and all row links."""
    plan = json.loads(path.read_text())
    if plan["klattwerk_revision"] != klattwerk_anchors.REVISION:
        raise ValueError("Plan requires a different instrument revision")
    manifest, rows, descriptors = development_manifest()
    if rows != plan["rows"] or plan["counts"] != {
        "families": 12,
        "primary": 372,
        "repeated_identity": 36,
    }:
        raise ValueError("Plan differs from registered development recipe")
    return manifest, rows, descriptors
