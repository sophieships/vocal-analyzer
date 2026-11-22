"""Render the public benchmark corpus license matrix."""

from __future__ import annotations

from benchmarks.manifest_gold_standard import ARCHIVES as GOLD_STANDARD_ARCHIVES
from benchmarks.manifest_klattwerk_anchors import ARCHIVES as KLATTWERK_ARCHIVES
from benchmarks.manifest_munson_dolquist import ARCHIVES as MUNSON_DOLQUIST_ARCHIVES
from benchmarks.manifest_public import ARCHIVES as PUBLIC_SEED_ARCHIVES
from benchmarks.manifest_pvqd_pilot import ARCHIVES as PVQD_PILOT_ARCHIVES
from benchmarks.manifest_sustained_vowel import ARCHIVES as SUSTAINED_VOWEL_ARCHIVES
from benchmarks.manifest_svd_egg import ARCHIVES as SVD_EGG_ARCHIVES
from benchmarks.manifest_vocadito import ARCHIVES as VOCADITO_ARCHIVES
from benchmarks.manifest_world_resynth import ARCHIVES as WORLD_RESYNTH_ARCHIVES
from benchmarks.phone_aligner.corpus import ARCHIVES as PHONE_ALIGNER_ARCHIVES
from benchmarks.phone_aligner.lexicon import CMUDICT
from benchmarks.resonance_scale.corpus import ARCHIVES as RESONANCE_SCALE_ARCHIVES
from benchmarks.validation.avid import ARCHIVES as AVID_ARCHIVES
from benchmarks.validation.vctk import ARCHIVE as VCTK_ARCHIVE


def render_license_matrix() -> str:
    """Return a Markdown table of public benchmark archive license metadata."""
    rows: list[tuple[str, str, str, bool | None, str | None]] = []
    for suite_name, archives in (
        ("public-seed", PUBLIC_SEED_ARCHIVES),
        ("sustained-vowel", SUSTAINED_VOWEL_ARCHIVES),
        ("gold-standard", GOLD_STANDARD_ARCHIVES),
        ("klattwerk-anchors", KLATTWERK_ARCHIVES),
        ("pvqd-pilot", PVQD_PILOT_ARCHIVES),
        ("munson-dolquist", MUNSON_DOLQUIST_ARCHIVES),
        ("world-resynth", WORLD_RESYNTH_ARCHIVES),
        ("vocadito", VOCADITO_ARCHIVES),
        ("svd-egg", SVD_EGG_ARCHIVES),
        ("avid", AVID_ARCHIVES),
        ("vctk-continuity", {VCTK_ARCHIVE.key: VCTK_ARCHIVE}),
        ("phone-aligner", {**PHONE_ALIGNER_ARCHIVES, CMUDICT.key: CMUDICT}),
        ("resonance-scale", RESONANCE_SCALE_ARCHIVES),
    ):
        for key, spec in sorted(archives.items()):
            rows.append(
                (
                    suite_name,
                    key,
                    spec.license_spdx or "unknown",
                    spec.commercial_use,
                    spec.redistribution,
                )
            )

    lines = [
        "# Corpus License Matrix",
        "",
        "| Suite | Archive | License | Commercial use | Redistribution |",
        "| --- | --- | --- | --- | --- |",
    ]
    for suite_name, key, license_spdx, commercial_use, redistribution in rows:
        commercial = "unknown" if commercial_use is None else str(commercial_use).lower()
        lines.append(
            f"| `{suite_name}` | `{key}` | `{license_spdx}` | "
            f"{commercial} | `{redistribution or 'unknown'}` |"
        )
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    print(render_license_matrix(), end="")


if __name__ == "__main__":
    main()
