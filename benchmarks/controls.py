"""Deterministic derived controls for benchmark edge-case coverage."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import asdict, dataclass
from functools import partial
from pathlib import Path
from typing import cast

import numpy as np
import parselmouth

from benchmarks.manifest_public import PUBLIC_SEED_MANIFEST
from benchmarks.models import (
    VALID_CONTROL_FORMATS,
    ControlFormat,
    ControlReportRow,
    SuiteManifest,
)
from benchmarks.normalize import normalize_manifest
from benchmarks.paths import CORPUS_DIR, ensure_layout
from benchmarks.suites import PUBLIC_ROBUSTNESS_ENTRY_IDS, PUBLIC_SMOKE_ENTRY_IDS

RNG_SEED = 20260330
CONTROL_GENERATOR_VERSION = "v18-robustness-stressors"


@dataclass(frozen=True)
class DerivedControl:
    """A locally generated benchmark control file."""

    control_id: str
    base_entry_id: str
    output_name: str
    format: ControlFormat
    description: str

    def __post_init__(self) -> None:
        for field_name in ("control_id", "base_entry_id", "output_name", "description"):
            if not getattr(self, field_name):
                raise ValueError(f"DerivedControl.{field_name} must be non-empty")
        if self.format not in VALID_CONTROL_FORMATS:
            raise ValueError(
                f"DerivedControl '{self.control_id}' uses unsupported format '{self.format}'"
            )
        if Path(self.output_name).suffix.lower() != f".{self.format}":
            raise ValueError(
                f"DerivedControl '{self.control_id}' output_name must end with '.{self.format}'"
            )


@dataclass(frozen=True)
class ControlSweep:
    """A deterministic family of related derived controls."""

    sweep_id: str
    parameter_name: str
    controls: tuple[DerivedControl, ...]

    def __post_init__(self) -> None:
        if not self.sweep_id:
            raise ValueError("ControlSweep.sweep_id must be non-empty")
        if not self.parameter_name:
            raise ValueError("ControlSweep.parameter_name must be non-empty")
        if not self.controls:
            raise ValueError(f"ControlSweep '{self.sweep_id}' must define controls")


CONTROL_SWEEPS: tuple[ControlSweep, ...] = (
    ControlSweep(
        sweep_id="mp3-bitrate",
        parameter_name="bitrate_kbps",
        controls=(
            DerivedControl(
                control_id="control-mp3-cmu-slt-a0001",
                base_entry_id="cmu-slt-a0001",
                output_name="control-mp3-cmu-slt-a0001.mp3",
                format="mp3",
                description="Lossy MP3 transcode compatibility check.",
            ),
            DerivedControl(
                control_id="control-mp3-32k-cmu-slt-a0001",
                base_entry_id="cmu-slt-a0001",
                output_name="control-mp3-32k-cmu-slt-a0001.mp3",
                format="mp3",
                description="Low-bitrate 32 kbps MP3 transcode stress test.",
            ),
            DerivedControl(
                control_id="control-mp3-64k-cmu-slt-a0001",
                base_entry_id="cmu-slt-a0001",
                output_name="control-mp3-64k-cmu-slt-a0001.mp3",
                format="mp3",
                description="Mid-bitrate 64 kbps MP3 transcode stress test.",
            ),
            DerivedControl(
                control_id="control-mp3-128k-cmu-slt-a0001",
                base_entry_id="cmu-slt-a0001",
                output_name="control-mp3-128k-cmu-slt-a0001.mp3",
                format="mp3",
                description="Higher-bitrate 128 kbps MP3 transcode stress test.",
            ),
            DerivedControl(
                control_id="control-mulaw-cmu-slt-a0001",
                base_entry_id="cmu-slt-a0001",
                output_name="control-mulaw-cmu-slt-a0001.wav",
                format="wav",
                description="Mu-law WAV transcode stress test.",
            ),
        ),
    ),
    ControlSweep(
        sweep_id="sample-rate",
        parameter_name="sample_rate_hz",
        controls=(
            DerivedControl(
                control_id="control-low-sr-cmu-clb-a0010",
                base_entry_id="cmu-clb-a0010",
                output_name="control-low-sr-cmu-clb-a0010.wav",
                format="wav",
                description="Telephone-quality 8 kHz input.",
            ),
            DerivedControl(
                control_id="control-16khz-cmu-clb-a0010",
                base_entry_id="cmu-clb-a0010",
                output_name="control-16khz-cmu-clb-a0010.wav",
                format="wav",
                description="Narrowband 16 kHz input.",
            ),
            DerivedControl(
                control_id="control-22khz-cmu-clb-a0010",
                base_entry_id="cmu-clb-a0010",
                output_name="control-22khz-cmu-clb-a0010.wav",
                format="wav",
                description="Mid-rate 22.05 kHz input.",
            ),
        ),
    ),
    ControlSweep(
        sweep_id="background-noise",
        parameter_name="noise_sigma",
        controls=(
            DerivedControl(
                control_id="control-noise-cmu-rms-a0010",
                base_entry_id="cmu-rms-a0010",
                output_name="control-noise-cmu-rms-a0010.wav",
                format="wav",
                description="Mild deterministic background noise.",
            ),
            DerivedControl(
                control_id="control-noise-medium-cmu-rms-a0010",
                base_entry_id="cmu-rms-a0010",
                output_name="control-noise-medium-cmu-rms-a0010.wav",
                format="wav",
                description="Medium deterministic background noise.",
            ),
            DerivedControl(
                control_id="control-noise-heavy-cmu-rms-a0010",
                base_entry_id="cmu-rms-a0010",
                output_name="control-noise-heavy-cmu-rms-a0010.wav",
                format="wav",
                description="Heavy deterministic background noise.",
            ),
        ),
    ),
    ControlSweep(
        sweep_id="clipping",
        parameter_name="clip_threshold",
        controls=(
            DerivedControl(
                control_id="control-clipped-ravdess-actor01-neutral",
                base_entry_id="ravdess-actor01-neutral",
                output_name="control-clipped-ravdess-actor01-neutral.wav",
                format="wav",
                description="Mild clipping stress test.",
            ),
            DerivedControl(
                control_id="control-clipped-hard-ravdess-actor01-neutral",
                base_entry_id="ravdess-actor01-neutral",
                output_name="control-clipped-hard-ravdess-actor01-neutral.wav",
                format="wav",
                description="Hard clipping stress test.",
            ),
            DerivedControl(
                control_id="control-clipped-soft-ravdess-actor01-neutral",
                base_entry_id="ravdess-actor01-neutral",
                output_name="control-clipped-soft-ravdess-actor01-neutral.wav",
                format="wav",
                description="Soft clipping stress test.",
            ),
        ),
    ),
    ControlSweep(
        sweep_id="short-clip",
        parameter_name="duration_seconds",
        controls=(
            DerivedControl(
                control_id="control-short-cmu-slt-a0030",
                base_entry_id="cmu-slt-a0030",
                output_name="control-short-cmu-slt-a0030.wav",
                format="wav",
                description="Short-but-valid clip trimmed to up to 1.5 seconds.",
            ),
            DerivedControl(
                control_id="control-short-100s-cmu-slt-a0030",
                base_entry_id="cmu-slt-a0030",
                output_name="control-short-100s-cmu-slt-a0030.wav",
                format="wav",
                description="Very short clip trimmed to up to 1.0 seconds.",
            ),
        ),
    ),
    ControlSweep(
        sweep_id="pitch-boundary",
        parameter_name="pitch_shift_ratio",
        controls=(
            DerivedControl(
                control_id="control-boundary-cmu-bdl-a0001-165hz",
                base_entry_id="cmu-bdl-a0001",
                output_name="control-boundary-cmu-bdl-a0001-165hz.wav",
                format="wav",
                description="Pitch-shifted toward the androgynous range.",
            ),
            DerivedControl(
                control_id="control-boundary-cmu-slt-a0001-170hz",
                base_entry_id="cmu-slt-a0001",
                output_name="control-boundary-cmu-slt-a0001-170hz.wav",
                format="wav",
                description="Pitch-shifted downward toward the androgynous range.",
            ),
            DerivedControl(
                control_id="control-high-f0-cmu-bdl-a0001-220hz",
                base_entry_id="cmu-bdl-a0001",
                output_name="control-high-f0-cmu-bdl-a0001-220hz.wav",
                format="wav",
                description="High-F0 pitch-shifted clip that should trigger Burg caution.",
            ),
        ),
    ),
    ControlSweep(
        sweep_id="channel-layout",
        parameter_name="channels",
        controls=(
            DerivedControl(
                control_id="control-stereo-cmu-bdl-a0010",
                base_entry_id="cmu-bdl-a0010",
                output_name="control-stereo-cmu-bdl-a0010.wav",
                format="wav",
                description="Stereo input compatibility check.",
            ),
            DerivedControl(
                control_id="control-stereo-offset-cmu-bdl-a0010",
                base_entry_id="cmu-bdl-a0010",
                output_name="control-stereo-offset-cmu-bdl-a0010.wav",
                format="wav",
                description="Stereo input with deterministic inter-channel delay.",
            ),
        ),
    ),
    ControlSweep(
        sweep_id="room-response",
        parameter_name="wet_mix",
        controls=(
            DerivedControl(
                control_id="control-room-mild-cmu-rms-a0010",
                base_entry_id="cmu-rms-a0010",
                output_name="control-room-mild-cmu-rms-a0010.wav",
                format="wav",
                description="Mild deterministic room-response stress test.",
            ),
            DerivedControl(
                control_id="control-room-heavy-cmu-rms-a0010",
                base_entry_id="cmu-rms-a0010",
                output_name="control-room-heavy-cmu-rms-a0010.wav",
                format="wav",
                description="Heavy deterministic room-response stress test.",
            ),
        ),
    ),
)

DERIVED_CONTROLS: tuple[DerivedControl, ...] = tuple(
    control for sweep in CONTROL_SWEEPS for control in sweep.controls
)

_CONTROL_SWEEP_BY_ID = {
    control.control_id: sweep for sweep in CONTROL_SWEEPS for control in sweep.controls
}

_STRESSOR_FAMILY_BY_SWEEP: dict[str, str] = {
    "mp3-bitrate": "codec_transcode",
    "sample-rate": "sample_rate",
    "background-noise": "noise",
    "clipping": "clipping",
    "short-clip": "duration",
    "pitch-boundary": "high_f0_source_filter",
    "channel-layout": "channel_layout",
    "room-response": "room_response",
}

_CONTROL_SEVERITY: dict[str, str] = {
    "control-mp3-cmu-slt-a0001": "mild",
    "control-mp3-32k-cmu-slt-a0001": "severe",
    "control-mp3-64k-cmu-slt-a0001": "moderate",
    "control-mp3-128k-cmu-slt-a0001": "mild",
    "control-mulaw-cmu-slt-a0001": "severe",
    "control-low-sr-cmu-clb-a0010": "severe",
    "control-16khz-cmu-clb-a0010": "moderate",
    "control-22khz-cmu-clb-a0010": "mild",
    "control-noise-cmu-rms-a0010": "mild",
    "control-noise-medium-cmu-rms-a0010": "moderate",
    "control-noise-heavy-cmu-rms-a0010": "severe",
    "control-clipped-ravdess-actor01-neutral": "moderate",
    "control-clipped-hard-ravdess-actor01-neutral": "severe",
    "control-clipped-soft-ravdess-actor01-neutral": "mild",
    "control-short-cmu-slt-a0030": "moderate",
    "control-short-100s-cmu-slt-a0030": "severe",
    "control-boundary-cmu-bdl-a0001-165hz": "moderate",
    "control-boundary-cmu-slt-a0001-170hz": "moderate",
    "control-high-f0-cmu-bdl-a0001-220hz": "severe",
    "control-stereo-cmu-bdl-a0010": "mild",
    "control-stereo-offset-cmu-bdl-a0010": "moderate",
    "control-room-mild-cmu-rms-a0010": "mild",
    "control-room-heavy-cmu-rms-a0010": "severe",
}

_CONTROL_PARAMETERS: dict[str, dict[str, object]] = {
    "control-mp3-cmu-slt-a0001": {"codec": "libmp3lame", "quality": "vbr_q4"},
    "control-mp3-32k-cmu-slt-a0001": {
        "codec": "libmp3lame",
        "bitrate_kbps": 32,
    },
    "control-mp3-64k-cmu-slt-a0001": {
        "codec": "libmp3lame",
        "bitrate_kbps": 64,
    },
    "control-mp3-128k-cmu-slt-a0001": {
        "codec": "libmp3lame",
        "bitrate_kbps": 128,
    },
    "control-mulaw-cmu-slt-a0001": {"codec": "pcm_mulaw", "container": "wav"},
    "control-low-sr-cmu-clb-a0010": {"sample_rate_hz": 8_000},
    "control-16khz-cmu-clb-a0010": {"sample_rate_hz": 16_000},
    "control-22khz-cmu-clb-a0010": {"sample_rate_hz": 22_050},
    "control-noise-cmu-rms-a0010": {"noise_sigma": 0.01},
    "control-noise-medium-cmu-rms-a0010": {"noise_sigma": 0.03},
    "control-noise-heavy-cmu-rms-a0010": {"noise_sigma": 0.06},
    "control-clipped-ravdess-actor01-neutral": {"clip_threshold": 0.8},
    "control-clipped-hard-ravdess-actor01-neutral": {"clip_threshold": 0.6},
    "control-clipped-soft-ravdess-actor01-neutral": {"clip_threshold": 0.95},
    "control-short-cmu-slt-a0030": {"duration_seconds": 1.5},
    "control-short-100s-cmu-slt-a0030": {"duration_seconds": 1.0},
    "control-boundary-cmu-bdl-a0001-165hz": {"pitch_shift_ratio": 1.375},
    "control-boundary-cmu-slt-a0001-170hz": {"pitch_shift_ratio": 0.81},
    "control-high-f0-cmu-bdl-a0001-220hz": {"pitch_shift_ratio": 1.83},
    "control-stereo-cmu-bdl-a0010": {"channels": 2},
    "control-stereo-offset-cmu-bdl-a0010": {"channels": 2, "delay_ms": 1.5},
    "control-room-mild-cmu-rms-a0010": {"wet_mix": 0.18, "decay_ms": 90},
    "control-room-heavy-cmu-rms-a0010": {"wet_mix": 0.42, "decay_ms": 220},
}

_DUPLICATE_CONTROL_IDS = {
    control_id
    for control_id in (control.control_id for control in DERIVED_CONTROLS)
    if [control.control_id for control in DERIVED_CONTROLS].count(control_id) > 1
}

if _DUPLICATE_CONTROL_IDS:
    duplicates = ", ".join(sorted(_DUPLICATE_CONTROL_IDS))
    raise ValueError(f"Duplicate derived control ids: {duplicates}")

_CONTROL_ID_SET = frozenset(control.control_id for control in DERIVED_CONTROLS)
_CONTROL_BASE_ENTRY_IDS = frozenset(control.base_entry_id for control in DERIVED_CONTROLS)
_ROBUSTNESS_BASE_ENTRY_IDS = frozenset(PUBLIC_ROBUSTNESS_ENTRY_IDS)
if not _CONTROL_BASE_ENTRY_IDS <= _ROBUSTNESS_BASE_ENTRY_IDS:
    missing = ", ".join(sorted(_CONTROL_BASE_ENTRY_IDS - _ROBUSTNESS_BASE_ENTRY_IDS))
    raise ValueError(f"Robustness controls reference source rows outside the subset: {missing}")

_SWEEP_ID_SET = frozenset(sweep.sweep_id for sweep in CONTROL_SWEEPS)
if frozenset(_STRESSOR_FAMILY_BY_SWEEP) != _SWEEP_ID_SET:
    missing = ", ".join(sorted(_SWEEP_ID_SET - frozenset(_STRESSOR_FAMILY_BY_SWEEP)))
    extra = ", ".join(sorted(frozenset(_STRESSOR_FAMILY_BY_SWEEP) - _SWEEP_ID_SET))
    detail = "; ".join(
        part
        for part in (
            f"missing: {missing}" if missing else "",
            f"extra: {extra}" if extra else "",
        )
        if part
    )
    raise ValueError(f"Control stressor family metadata mismatch ({detail})")

for _metadata_name, _metadata_ids in (
    ("sweep index", frozenset(_CONTROL_SWEEP_BY_ID)),
    ("stressor severity", frozenset(_CONTROL_SEVERITY)),
    ("stressor parameters", frozenset(_CONTROL_PARAMETERS)),
):
    if _metadata_ids != _CONTROL_ID_SET:
        missing = ", ".join(sorted(_CONTROL_ID_SET - _metadata_ids))
        extra = ", ".join(sorted(_metadata_ids - _CONTROL_ID_SET))
        detail = "; ".join(
            part
            for part in (
                f"missing: {missing}" if missing else "",
                f"extra: {extra}" if extra else "",
            )
            if part
        )
        raise ValueError(f"Control {_metadata_name} metadata mismatch ({detail})")

CONTROL_EXPECTED_WARNINGS: dict[str, frozenset[str]] = {
    "control-mp3-cmu-slt-a0001": frozenset(
        {
            "heuristic_detector",
            "high_f0_suppression",
            "incompatible_model",
            "speaker_similarity_disabled",
        }
    ),
    "control-mp3-32k-cmu-slt-a0001": frozenset(
        {
            "heuristic_detector",
            "high_f0_suppression",
            "incompatible_model",
            "speaker_similarity_disabled",
        }
    ),
    "control-mp3-64k-cmu-slt-a0001": frozenset(
        {
            "heuristic_detector",
            "high_f0_suppression",
            "incompatible_model",
            "speaker_similarity_disabled",
        }
    ),
    "control-mp3-128k-cmu-slt-a0001": frozenset(
        {
            "heuristic_detector",
            "high_f0_suppression",
            "incompatible_model",
            "speaker_similarity_disabled",
        }
    ),
    "control-mulaw-cmu-slt-a0001": frozenset(
        {
            "heuristic_detector",
            "high_f0_suppression",
            "incompatible_model",
            "speaker_similarity_disabled",
        }
    ),
    "control-low-sr-cmu-clb-a0010": frozenset(
        {
            "incompatible_model",
            "insufficient_data",
            "sample_rate_below_16khz",
            "speaker_similarity_disabled",
        }
    ),
    "control-16khz-cmu-clb-a0010": frozenset(
        {
            "heuristic_detector",
            "high_f0_suppression",
            "incompatible_model",
            "sibilant_low_coverage",
            "speaker_similarity_disabled",
        }
    ),
    "control-22khz-cmu-clb-a0010": frozenset(
        {
            "heuristic_detector",
            "high_f0_suppression",
            "incompatible_model",
            "sibilant_low_coverage",
            "speaker_similarity_disabled",
        }
    ),
    "control-noise-cmu-rms-a0010": frozenset(
        {
            "heuristic_detector",
            "incompatible_model",
            "low_snr",
            "sibilant_low_coverage",
            "speaker_similarity_disabled",
        }
    ),
    "control-noise-medium-cmu-rms-a0010": frozenset(
        {
            "heuristic_detector",
            "incompatible_model",
            "low_snr",
            "sibilant_low_coverage",
            "speaker_similarity_disabled",
        }
    ),
    # The flatness gate rejects the added noise itself (#565), but at this level
    # the noise masks the utterance's one /s/ and makes a weak stretch near 0.8 s
    # pass as a single sibilant segment instead.
    "control-noise-heavy-cmu-rms-a0010": frozenset(
        {
            "heuristic_detector",
            "incompatible_model",
            "low_snr",
            "sibilant_low_coverage",
            "speaker_similarity_disabled",
        }
    ),
    "control-clipped-ravdess-actor01-neutral": frozenset(
        {
            "clipping_detected",
            "heuristic_detector",
            "incompatible_model",
            "sibilant_low_coverage",
            "speaker_similarity_disabled",
        }
    ),
    "control-clipped-hard-ravdess-actor01-neutral": frozenset(
        {
            "clipping_detected",
            "heuristic_detector",
            "incompatible_model",
            "sibilant_low_coverage",
            "speaker_similarity_disabled",
        }
    ),
    "control-clipped-soft-ravdess-actor01-neutral": frozenset(
        {
            "clipping_detected",
            "heuristic_detector",
            "incompatible_model",
            "sibilant_low_coverage",
            "speaker_similarity_disabled",
        }
    ),
    "control-short-cmu-slt-a0030": frozenset(
        {
            "heuristic_detector",
            "high_f0_suppression",
            "incompatible_model",
            "sibilant_low_coverage",
            "speaker_similarity_disabled",
        }
    ),
    "control-short-100s-cmu-slt-a0030": frozenset(
        {
            "heuristic_detector",
            "high_f0_suppression",
            "incompatible_model",
            "sibilant_low_coverage",
            "speaker_similarity_disabled",
        }
    ),
    "control-boundary-cmu-bdl-a0001-165hz": frozenset(
        {
            "heuristic_detector",
            "high_f0_suppression",
            "incompatible_model",
            "speaker_similarity_disabled",
        }
    ),
    "control-boundary-cmu-slt-a0001-170hz": frozenset(
        {"heuristic_detector", "incompatible_model", "speaker_similarity_disabled"}
    ),
    "control-high-f0-cmu-bdl-a0001-220hz": frozenset(
        {
            "heuristic_detector",
            "high_f0_burg_instability",
            "high_f0_suppression",
            "incompatible_model",
            "speaker_similarity_disabled",
        }
    ),
    "control-stereo-cmu-bdl-a0010": frozenset(
        {
            "heuristic_detector",
            "incompatible_model",
            "sibilant_low_coverage",
            "speaker_similarity_disabled",
        }
    ),
    "control-stereo-offset-cmu-bdl-a0010": frozenset(
        {
            "heuristic_detector",
            "incompatible_model",
            "sibilant_low_coverage",
            "speaker_similarity_disabled",
        }
    ),
    "control-room-mild-cmu-rms-a0010": frozenset(
        {
            "heuristic_detector",
            "incompatible_model",
            "sibilant_low_coverage",
            "speaker_similarity_disabled",
        }
    ),
    "control-room-heavy-cmu-rms-a0010": frozenset(
        {
            "heuristic_detector",
            "incompatible_model",
            "sibilant_low_coverage",
            "speaker_similarity_disabled",
        }
    ),
}


def controls_dir() -> Path:
    """Return the directory that stores derived-control source files."""
    return CORPUS_DIR / PUBLIC_SEED_MANIFEST.name / "derived"


def control_path(control: DerivedControl) -> Path:
    """Return the path for one derived control artifact."""
    return controls_dir() / control.output_name


def control_metadata(control: DerivedControl) -> dict[str, object]:
    """Return benchmark metadata for one derived control."""
    payload: dict[str, object] = asdict(control)
    sweep = _CONTROL_SWEEP_BY_ID[control.control_id]
    payload["stressor_family"] = _STRESSOR_FAMILY_BY_SWEEP[sweep.sweep_id]
    payload["stressor_sweep"] = sweep.sweep_id
    payload["stressor_severity"] = _CONTROL_SEVERITY[control.control_id]
    payload["stressor_parameters"] = _CONTROL_PARAMETERS[control.control_id]
    expected_warnings = CONTROL_EXPECTED_WARNINGS.get(control.control_id)
    if expected_warnings:
        payload["expected_warnings"] = expected_warnings
    return payload


def _control_sidecar_path(control: DerivedControl) -> Path:
    return control_path(control).with_suffix(f"{control_path(control).suffix}.control.json")


def _control_is_current(control: DerivedControl) -> bool:
    output_path = control_path(control)
    sidecar_path = _control_sidecar_path(control)
    if not output_path.exists() or not sidecar_path.exists():
        return False
    try:
        payload = json.loads(sidecar_path.read_text())
    except json.JSONDecodeError:
        return False
    return payload.get("generator_version") == CONTROL_GENERATOR_VERSION


def _write_control_sidecar(control: DerivedControl) -> None:
    sidecar_path = _control_sidecar_path(control)
    sidecar_path.write_text(
        json.dumps(
            {
                "control_id": control.control_id,
                "base_entry_id": control.base_entry_id,
                "generator_version": CONTROL_GENERATOR_VERSION,
            },
            indent=2,
            sort_keys=True,
        )
        + "\n"
    )


def _load_base_audio(base_entry_ids: set[str] | None = None) -> dict[str, Path]:
    manifest = PUBLIC_SEED_MANIFEST
    if base_entry_ids is not None:
        filtered_entries = tuple(
            entry for entry in PUBLIC_SEED_MANIFEST.entries if entry.entry_id in base_entry_ids
        )
        manifest = SuiteManifest(
            name=PUBLIC_SEED_MANIFEST.name,
            version=PUBLIC_SEED_MANIFEST.version,
            archives=PUBLIC_SEED_MANIFEST.archives,
            entries=filtered_entries,
        )
    normalized = normalize_manifest(manifest)
    return {entry_id: Path(path) for entry_id, path in normalized.items()}


def _save_wav(samples: np.ndarray, sample_rate: int, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    sound = parselmouth.Sound(samples, sampling_frequency=sample_rate)
    sound.save(str(destination), parselmouth.SoundFileFormat.WAV)


def _require_ffmpeg() -> str:
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        raise FileNotFoundError("ffmpeg is required to build MP3 and pitch-shift controls.")
    return ffmpeg


def _mp3_transcode(input_path: Path, output_path: Path) -> None:
    _mp3_transcode_with_bitrate(input_path, output_path, bitrate_kbps=None)


def _mp3_transcode_with_bitrate(
    input_path: Path,
    output_path: Path,
    *,
    bitrate_kbps: int | None,
) -> None:
    ffmpeg = _require_ffmpeg()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    codec_options = ["-qscale:a", "4"] if bitrate_kbps is None else ["-b:a", f"{bitrate_kbps}k"]
    result = subprocess.run(
        [
            ffmpeg,
            "-y",
            "-loglevel",
            "error",
            "-i",
            str(input_path),
            "-codec:a",
            "libmp3lame",
            *codec_options,
            str(output_path),
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"ffmpeg mp3 transcode failed (exit {result.returncode}): {result.stderr.strip()}"
        )


def _mulaw_transcode(input_path: Path, output_path: Path) -> None:
    ffmpeg = _require_ffmpeg()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        [
            ffmpeg,
            "-y",
            "-loglevel",
            "error",
            "-i",
            str(input_path),
            "-codec:a",
            "pcm_mulaw",
            str(output_path),
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"ffmpeg mu-law transcode failed (exit {result.returncode}): {result.stderr.strip()}"
        )


def _pitch_shift(input_path: Path, output_path: Path, ratio: float) -> None:
    ffmpeg = _require_ffmpeg()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        [
            ffmpeg,
            "-y",
            "-loglevel",
            "error",
            "-i",
            str(input_path),
            "-af",
            f"asetrate=44100*{ratio},aresample=44100,atempo={1 / ratio}",
            str(output_path),
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"ffmpeg pitch shift failed (exit {result.returncode}): {result.stderr.strip()}"
        )


def _stereo_variant(input_path: Path, output_path: Path) -> None:
    sound = parselmouth.Sound(str(input_path))
    samples = np.vstack([sound.values[0], sound.values[0]])
    _save_wav(samples, int(sound.sampling_frequency), output_path)


def _stereo_offset_variant(
    input_path: Path,
    output_path: Path,
    *,
    delay_ms: float,
) -> None:
    sound = parselmouth.Sound(str(input_path))
    mono = sound.values[0]
    sample_rate = int(sound.sampling_frequency)
    delay_samples = max(1, round(sample_rate * delay_ms / 1000.0))
    right = np.zeros_like(mono)
    right[delay_samples:] = mono[:-delay_samples]
    samples = np.vstack([mono, right])
    _save_wav(samples, sample_rate, output_path)


def _low_sr_variant(input_path: Path, output_path: Path) -> None:
    _sample_rate_variant(input_path, output_path, sample_rate=8_000)


def _sample_rate_variant(input_path: Path, output_path: Path, *, sample_rate: int) -> None:
    sound = parselmouth.Sound(str(input_path)).resample(sample_rate, 50)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    sound.save(str(output_path), parselmouth.SoundFileFormat.WAV)


def _noise_variant(input_path: Path, output_path: Path) -> None:
    _noise_variant_with_sigma(input_path, output_path, sigma=0.01)


def _noise_variant_with_sigma(input_path: Path, output_path: Path, *, sigma: float) -> None:
    sound = parselmouth.Sound(str(input_path))
    samples = sound.values.copy()
    rng = np.random.default_rng(RNG_SEED)
    noise = rng.normal(0.0, sigma, size=samples.shape)
    mixed = np.clip(samples + noise, -1.0, 1.0)
    _save_wav(mixed, int(sound.sampling_frequency), output_path)


def _clipped_variant(input_path: Path, output_path: Path) -> None:
    _clipped_variant_with_threshold(input_path, output_path, threshold=0.8)


def _clipped_variant_with_threshold(
    input_path: Path,
    output_path: Path,
    *,
    threshold: float,
) -> None:
    sound = parselmouth.Sound(str(input_path))
    samples = sound.values.copy()
    peak = float(np.max(np.abs(samples)))
    if peak > 0:
        samples = samples / peak
    clipped = np.clip(samples * 1.35, -threshold, threshold)
    _save_wav(clipped, int(sound.sampling_frequency), output_path)


def _short_variant(input_path: Path, output_path: Path) -> None:
    _short_variant_with_duration(input_path, output_path, duration=1.5)


def _short_variant_with_duration(
    input_path: Path,
    output_path: Path,
    *,
    duration: float,
) -> None:
    sound = parselmouth.Sound(str(input_path))
    duration_seconds = min(duration, sound.get_total_duration())
    clipped = sound.extract_part(
        from_time=0.0,
        to_time=duration_seconds,
        preserve_times=False,
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    clipped.save(str(output_path), parselmouth.SoundFileFormat.WAV)


def _room_response_variant(
    input_path: Path,
    output_path: Path,
    *,
    wet_mix: float,
    decay_ms: int,
) -> None:
    sound = parselmouth.Sound(str(input_path))
    sample_rate = int(sound.sampling_frequency)
    samples = sound.values.copy()
    impulse_length = max(2, int(sample_rate * decay_ms / 1000.0))
    time = np.arange(impulse_length, dtype=float) / sample_rate
    decay_seconds = decay_ms / 1000.0
    tail = np.exp(-time / max(decay_seconds / 3.0, 1e-6))
    tail[0] = 0.0
    for delay_ms_value, gain in ((13.0, 0.8), (37.0, 0.45), (61.0, 0.25)):
        index = round(sample_rate * delay_ms_value / 1000.0)
        if index < impulse_length:
            tail[index] += gain
    tail_sum = float(np.sum(np.abs(tail)))
    if tail_sum > 0:
        tail = tail / tail_sum
    impulse = np.zeros(impulse_length, dtype=float)
    impulse[0] = 1.0 - wet_mix
    impulse += wet_mix * tail
    wet = np.vstack(
        [np.convolve(channel, impulse, mode="full")[: channel.shape[0]] for channel in samples]
    )
    peak = float(np.max(np.abs(wet)))
    if peak > 0.98:
        wet = wet / peak * 0.98
    _save_wav(wet, sample_rate, output_path)


# Keep control generation table-driven so control wiring stays in definitions
# and mapping entries instead of another branch in a long conditional chain.
CONTROL_BUILDERS: dict[str, Callable[[Path, Path], None]] = {
    "control-mp3-cmu-slt-a0001": _mp3_transcode,
    "control-mp3-32k-cmu-slt-a0001": partial(
        _mp3_transcode_with_bitrate,
        bitrate_kbps=32,
    ),
    "control-mp3-64k-cmu-slt-a0001": partial(
        _mp3_transcode_with_bitrate,
        bitrate_kbps=64,
    ),
    "control-mp3-128k-cmu-slt-a0001": partial(
        _mp3_transcode_with_bitrate,
        bitrate_kbps=128,
    ),
    "control-mulaw-cmu-slt-a0001": _mulaw_transcode,
    "control-stereo-cmu-bdl-a0010": _stereo_variant,
    "control-stereo-offset-cmu-bdl-a0010": partial(
        _stereo_offset_variant,
        delay_ms=1.5,
    ),
    "control-low-sr-cmu-clb-a0010": _low_sr_variant,
    "control-16khz-cmu-clb-a0010": partial(_sample_rate_variant, sample_rate=16_000),
    "control-22khz-cmu-clb-a0010": partial(_sample_rate_variant, sample_rate=22_050),
    "control-noise-cmu-rms-a0010": _noise_variant,
    "control-noise-medium-cmu-rms-a0010": partial(_noise_variant_with_sigma, sigma=0.03),
    "control-noise-heavy-cmu-rms-a0010": partial(_noise_variant_with_sigma, sigma=0.06),
    "control-clipped-ravdess-actor01-neutral": _clipped_variant,
    "control-clipped-hard-ravdess-actor01-neutral": partial(
        _clipped_variant_with_threshold,
        threshold=0.6,
    ),
    "control-clipped-soft-ravdess-actor01-neutral": partial(
        _clipped_variant_with_threshold,
        threshold=0.95,
    ),
    "control-short-cmu-slt-a0030": _short_variant,
    "control-short-100s-cmu-slt-a0030": partial(
        _short_variant_with_duration,
        duration=1.0,
    ),
    # These ratios intentionally straddle the masculine/androgynous boundary so
    # the controls stay useful as classification drift detectors.
    "control-boundary-cmu-bdl-a0001-165hz": partial(_pitch_shift, ratio=1.375),
    "control-boundary-cmu-slt-a0001-170hz": partial(_pitch_shift, ratio=0.81),
    "control-high-f0-cmu-bdl-a0001-220hz": partial(_pitch_shift, ratio=1.83),
    "control-room-mild-cmu-rms-a0010": partial(
        _room_response_variant,
        wet_mix=0.18,
        decay_ms=90,
    ),
    "control-room-heavy-cmu-rms-a0010": partial(
        _room_response_variant,
        wet_mix=0.42,
        decay_ms=220,
    ),
}

if frozenset(CONTROL_BUILDERS) != _CONTROL_ID_SET:
    missing = ", ".join(sorted(_CONTROL_ID_SET - frozenset(CONTROL_BUILDERS)))
    extra = ", ".join(sorted(frozenset(CONTROL_BUILDERS) - _CONTROL_ID_SET))
    detail = "; ".join(
        part
        for part in (
            f"missing: {missing}" if missing else "",
            f"extra: {extra}" if extra else "",
        )
        if part
    )
    raise ValueError(f"Control builder metadata mismatch ({detail})")


def generate_controls(*, force: bool = False) -> list[ControlReportRow]:
    """Build all deterministic derived controls and return a report."""
    return generate_selected_controls(DERIVED_CONTROLS, force=force)


def generate_selected_controls(
    controls: tuple[DerivedControl, ...],
    *,
    force: bool = False,
) -> list[ControlReportRow]:
    """Build one selected control set and return a report."""
    ensure_layout()
    if not controls:
        return []
    base_entry_ids = {control.base_entry_id for control in controls}
    base_audio = _load_base_audio(base_entry_ids)
    rows: list[ControlReportRow] = []

    for control in controls:
        output_path = control_path(control)
        if _control_is_current(control) and not force:
            rows.append(cast(ControlReportRow, asdict(control) | {"path": str(output_path)}))
            continue

        input_path = base_audio[control.base_entry_id]
        builder = CONTROL_BUILDERS.get(control.control_id)
        if builder is None:
            raise ValueError(f"Unknown control: {control.control_id}")
        builder(input_path, output_path)
        _write_control_sidecar(control)

        rows.append(cast(ControlReportRow, asdict(control) | {"path": str(output_path)}))

    return rows


def controls_for_subset(subset: str) -> tuple[DerivedControl, ...]:
    """Return the derived controls that belong to one named subset."""
    # Robustness intentionally runs every public-seed derived control. The
    # import-time base-entry guard above keeps that alias honest.
    if subset in {"all", "robustness"}:
        return DERIVED_CONTROLS
    if subset == "smoke":
        smoke_ids = {
            entry_id for entry_id in PUBLIC_SMOKE_ENTRY_IDS if entry_id.startswith("control-")
        }
        return tuple(control for control in DERIVED_CONTROLS if control.control_id in smoke_ids)
    raise ValueError(f"Unsupported controls subset: {subset}")


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--force",
        action="store_true",
        help="Regenerate control files even when they already exist.",
    )
    return parser.parse_args()


def main() -> None:
    try:
        args = _parse_args()
        print(json.dumps(generate_controls(force=args.force), indent=2))
    except (FileNotFoundError, FileExistsError, RuntimeError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
