from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


CLAIM_SURFACES = [
    ROOT / "README.md",
    ROOT / "BENCHMARKS.md",
    ROOT / "docs" / "validation.md",
    ROOT / "docs" / "known-limits.md",
    ROOT / "docs" / "api" / "README.md",
    ROOT / "docs" / "release" / "v0.1-checklist.md",
]


def _combined_claim_copy() -> str:
    return "\n".join(path.read_text() for path in CLAIM_SURFACES).lower()


def test_claim_copy_has_no_stale_external_anchor_language() -> None:
    copy = _combined_claim_copy()

    stale_phrases = [
        "does not yet make externally anchored claims",
        "external-comparator scaffolding with no corpus wired yet",
        "active unblessed manifest version",
        "external anchoring, perceptual correlation",
        "external pitch / formant / voice-quality anchors",
        "warning-invariant sweeps",
    ]

    for phrase in stale_phrases:
        assert phrase not in copy


def test_externally_anchored_copy_stays_acoustic_only() -> None:
    copy = _combined_claim_copy()

    assert "selected acoustic pitch" in copy
    assert "formant" in copy
    assert "ptdb-tug" in copy
    assert "spaa-lab" in copy
    assert "not a perceptual" in copy or "not perceptual" in copy
    assert "not a clinical" in copy or "not clinical" in copy
    assert "speaker-identity" in copy
    assert "outcome-validation" in copy


def test_synthetic_stressor_copy_stays_narrow() -> None:
    copy = _combined_claim_copy()

    assert "warning behavior" in copy
    assert "missing rates" in copy
    assert "confidence downgrades" in copy
    assert "control-minus-clean" in copy
    assert "duration/short-clip" in copy
    assert "not universal device" in copy
    assert "microphone" in copy
    assert "population robustness" in copy
