"""Deterministic synthetic acoustic anchors for formants and voice quality."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import parselmouth
from parselmouth import praat

from benchmarks.models import ArchiveSpec, CorpusEntry
from benchmarks.reporting import write_json

SYNTHETIC_FORMANT_LICENSE = "MIT"
SYNTHETIC_FORMANT_SOURCE_URL = "generated://vocal-analyzer/synthetic-formants-v1"
SYNTHETIC_FORMANT_METHOD = "praat_klattgrid_vowel_v1"
SYNTHETIC_VQ_METHOD = "praat_klattgrid_plus_seeded_noise_v1"


@dataclass(frozen=True)
class SyntheticFormantAnchor:
    """One KlattGrid vowel with known oral formant targets."""

    entry_id: str
    vowel: str
    profile: str
    f0_hz: float
    f1_hz: float
    b1_hz: float
    f2_hz: float
    b2_hz: float
    f3_hz: float
    b3_hz: float
    f4_hz: float
    formant_interval_hz: float
    tags: tuple[str, ...]


@dataclass(frozen=True)
class SyntheticVoiceQualityAnchor:
    """One acoustic voice-quality seeded-noise fixture derived from KlattGrid."""

    entry_id: str
    label: str
    noise_ratio: float
    relation_role: str
    tags: tuple[str, ...]


FORMANT_ANCHORS: tuple[SyntheticFormantAnchor, ...] = tuple(
    SyntheticFormantAnchor(
        entry_id=f"synthetic-formant-{profile}-{f0_label}-{vowel}",
        vowel=vowel,
        profile=profile,
        f0_hz=f0_hz,
        f1_hz=formants[0],
        b1_hz=bandwidths[0],
        f2_hz=formants[1],
        b2_hz=bandwidths[1],
        f3_hz=formants[2],
        b3_hz=bandwidths[2],
        f4_hz=formants[3],
        formant_interval_hz=interval_hz,
        tags=(profile, f0_label, vowel),
    )
    for profile, f0s, vowel_specs, interval_hz in (
        (
            "male_like",
            (("low_f0", 90.0), ("mid_f0", 120.0), ("high_f0", 155.0)),
            {
                "a": ((800.0, 1200.0, 2300.0, 2800.0), (80.0, 80.0, 100.0)),
                "i": ((300.0, 2300.0, 3100.0, 4200.0), (70.0, 110.0, 150.0)),
            },
            1000.0,
        ),
        (
            "female_like",
            (("low_f0", 165.0), ("mid_f0", 210.0), ("high_f0", 255.0)),
            {
                "a": ((800.0, 1200.0, 2300.0, 2800.0), (80.0, 80.0, 100.0)),
                "i": ((300.0, 2300.0, 3100.0, 4200.0), (70.0, 110.0, 150.0)),
            },
            1100.0,
        ),
    )
    for f0_label, f0_hz in f0s
    for vowel, (formants, bandwidths) in vowel_specs.items()
)

VOICE_QUALITY_ANCHORS: tuple[SyntheticVoiceQualityAnchor, ...] = (
    SyntheticVoiceQualityAnchor(
        entry_id="synthetic-vq-clean-a",
        label="clean",
        noise_ratio=0.0,
        relation_role="clean",
        tags=("clean", "periodic"),
    ),
    SyntheticVoiceQualityAnchor(
        entry_id="synthetic-vq-breathy-a",
        label="breathy",
        noise_ratio=0.015,
        relation_role="breathy",
        tags=("breathy", "seeded_noise"),
    ),
    SyntheticVoiceQualityAnchor(
        entry_id="synthetic-vq-rough-a",
        label="rough",
        noise_ratio=0.04,
        relation_role="rough",
        tags=("rough", "seeded_noise"),
    ),
)


def expected_values(anchor: SyntheticFormantAnchor) -> dict[str, object]:
    """Return the known KlattGrid target formants for gold comparison."""
    return {
        "formants": {
            "f1_median": anchor.f1_hz,
            "f2_median": anchor.f2_hz,
            "f3_median": anchor.f3_hz,
        }
    }


def reference_source(anchor: SyntheticFormantAnchor) -> dict[str, object]:
    """Return report metadata for one synthetic formant fixture."""
    return {
        "kind": "project_generated_synthetic_formants",
        "method": SYNTHETIC_FORMANT_METHOD,
        "generator": "benchmarks.validation.synthetic_formants",
        "source_url": SYNTHETIC_FORMANT_SOURCE_URL,
        "f0_hz": anchor.f0_hz,
        "formants_hz": {
            "f1": anchor.f1_hz,
            "f2": anchor.f2_hz,
            "f3": anchor.f3_hz,
            "f4": anchor.f4_hz,
        },
        "bandwidths_hz": {
            "b1": anchor.b1_hz,
            "b2": anchor.b2_hz,
            "b3": anchor.b3_hz,
        },
        "validation_boundary": (
            "Project-generated synthetic acoustic formant fixture only; "
            "not natural-speech validation and not perceptual, listener, gender-classification, "
            "diagnostic, pathology, clinical, speaker-identity, or outcome validation."
        ),
    }


def voice_quality_reference_source(anchor: SyntheticVoiceQualityAnchor) -> dict[str, object]:
    """Return report metadata for one synthetic voice-quality fixture."""
    return {
        "kind": "project_generated_synthetic_voice_quality",
        "method": SYNTHETIC_VQ_METHOD,
        "generator": "benchmarks.validation.synthetic_formants",
        "source_url": SYNTHETIC_FORMANT_SOURCE_URL,
        "noise_ratio": anchor.noise_ratio,
        "validation_boundary": (
            "Project-generated acoustic voice-quality seeded-noise fixture only; "
            "not natural-speech validation and not perceptual, listener, gender-classification, "
            "diagnostic, pathology, clinical, speaker-identity, or outcome validation."
        ),
    }


def materialize_entry(
    spec: ArchiveSpec,
    entry: CorpusEntry,
    destination: Path,
    *,
    force: bool = False,
) -> None:
    """Generate one deterministic synthetic WAV and provenance sidecar."""
    if spec.format != "synthetic_formants":
        raise ValueError(f"Unsupported synthetic format: {spec.format}")
    if is_entry_materialized(destination) and not force:
        return
    destination.parent.mkdir(parents=True, exist_ok=True)
    formant_anchor = _formant_anchor_by_source_name().get(entry.source_name)
    if formant_anchor is not None:
        sound = _klatt_sound(
            name=formant_anchor.vowel,
            duration_s=1.2,
            f0_hz=formant_anchor.f0_hz,
            f1_hz=formant_anchor.f1_hz,
            b1_hz=formant_anchor.b1_hz,
            f2_hz=formant_anchor.f2_hz,
            b2_hz=formant_anchor.b2_hz,
            f3_hz=formant_anchor.f3_hz,
            b3_hz=formant_anchor.b3_hz,
            f4_hz=formant_anchor.f4_hz,
            formant_interval_hz=formant_anchor.formant_interval_hz,
        )
        method = SYNTHETIC_FORMANT_METHOD
        parameters: dict[str, object] = reference_source(formant_anchor)
    else:
        vq_anchor = _voice_quality_anchor_by_source_name().get(entry.source_name)
        if vq_anchor is None:
            raise FileNotFoundError(
                f"Synthetic fixture source_name {entry.source_name!r} is not declared"
            )
        sound = _voice_quality_sound(vq_anchor)
        method = SYNTHETIC_VQ_METHOD
        parameters = voice_quality_reference_source(vq_anchor)

    _validate_sound(sound, entry.entry_id)
    sound.save(str(destination), parselmouth.SoundFileFormat.WAV)
    write_json(
        provenance_path(destination),
        {
            "source_type": "synthetic_formants",
            "archive_key": spec.key,
            "method": method,
            "source_name": entry.source_name,
            "local_filename": destination.name,
            "parameters": parameters,
            "audio": {
                "sha256": _hash_file(destination),
                "size_bytes": destination.stat().st_size,
            },
        },
    )


def is_entry_materialized(path: Path) -> bool:
    """Return True when both the WAV and its provenance sidecar exist."""
    return path.exists() and provenance_path(path).exists()


def provenance_path(audio_path: Path) -> Path:
    """Return the synthetic fixture provenance sidecar path."""
    return audio_path.with_suffix(f"{audio_path.suffix}.provenance.json")


def _klatt_sound(
    *,
    name: str,
    duration_s: float,
    f0_hz: float,
    f1_hz: float,
    b1_hz: float,
    f2_hz: float,
    b2_hz: float,
    f3_hz: float,
    b3_hz: float,
    f4_hz: float,
    formant_interval_hz: float,
) -> parselmouth.Sound:
    klatt_grid = praat.call(
        "Create KlattGrid from vowel",
        name,
        duration_s,
        f0_hz,
        f1_hz,
        b1_hz,
        f2_hz,
        b2_hz,
        f3_hz,
        b3_hz,
        f4_hz,
        0.05,
        formant_interval_hz,
    )
    return praat.call(klatt_grid, "To Sound")


def _voice_quality_sound(anchor: SyntheticVoiceQualityAnchor) -> parselmouth.Sound:
    base = _klatt_sound(
        name="a",
        duration_s=1.2,
        f0_hz=120.0,
        f1_hz=800.0,
        b1_hz=80.0,
        f2_hz=1200.0,
        b2_hz=80.0,
        f3_hz=2300.0,
        b3_hz=100.0,
        f4_hz=2800.0,
        formant_interval_hz=1000.0,
    )
    samples = base.values[0].copy()
    if anchor.noise_ratio > 0.0:
        rng = np.random.default_rng(20260507)
        peak = float(np.max(np.abs(samples)))
        samples = samples + anchor.noise_ratio * peak * rng.standard_normal(samples.shape[0])
    peak_after = float(np.max(np.abs(samples)))
    if peak_after > 0:
        samples = samples / peak_after * 0.8
    return parselmouth.Sound(samples, sampling_frequency=base.sampling_frequency)


def _validate_sound(sound: parselmouth.Sound, entry_id: str) -> None:
    samples = sound.values
    if samples.size == 0:
        raise ValueError(f"Synthetic fixture {entry_id} generated empty audio")
    if sound.sampling_frequency <= 0:
        raise ValueError(
            f"Synthetic fixture {entry_id} generated invalid sample rate "
            f"{sound.sampling_frequency}"
        )
    if not np.all(np.isfinite(samples)):
        raise ValueError(f"Synthetic fixture {entry_id} generated non-finite samples")
    if float(np.max(np.abs(samples))) <= 0.0:
        raise ValueError(f"Synthetic fixture {entry_id} generated silent audio")


def _formant_anchor_by_source_name() -> dict[str, SyntheticFormantAnchor]:
    return {
        f"{anchor.entry_id}.wav": anchor
        for anchor in FORMANT_ANCHORS
    }


def _voice_quality_anchor_by_source_name() -> dict[str, SyntheticVoiceQualityAnchor]:
    return {
        f"{anchor.entry_id}.wav": anchor
        for anchor in VOICE_QUALITY_ANCHORS
    }


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
