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
from benchmarks.suites import PUBLIC_SMOKE_ENTRY_IDS

RNG_SEED = 20260330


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


DERIVED_CONTROLS: tuple[DerivedControl, ...] = (
    DerivedControl(
        control_id="control-mp3-cmu-slt-a0001",
        base_entry_id="cmu-slt-a0001",
        output_name="control-mp3-cmu-slt-a0001.mp3",
        format="mp3",
        description="Lossy MP3 transcode compatibility check.",
    ),
    DerivedControl(
        control_id="control-stereo-cmu-bdl-a0010",
        base_entry_id="cmu-bdl-a0010",
        output_name="control-stereo-cmu-bdl-a0010.wav",
        format="wav",
        description="Stereo input compatibility check.",
    ),
    DerivedControl(
        control_id="control-low-sr-cmu-clb-a0010",
        base_entry_id="cmu-clb-a0010",
        output_name="control-low-sr-cmu-clb-a0010.wav",
        format="wav",
        description="Telephone-quality 8 kHz input.",
    ),
    DerivedControl(
        control_id="control-noise-cmu-rms-a0010",
        base_entry_id="cmu-rms-a0010",
        output_name="control-noise-cmu-rms-a0010.wav",
        format="wav",
        description="Mild deterministic background noise.",
    ),
    DerivedControl(
        control_id="control-clipped-ravdess-actor01-neutral",
        base_entry_id="ravdess-actor01-neutral",
        output_name="control-clipped-ravdess-actor01-neutral.wav",
        format="wav",
        description="Mild clipping stress test.",
    ),
    DerivedControl(
        control_id="control-short-cmu-slt-a0030",
        base_entry_id="cmu-slt-a0030",
        output_name="control-short-cmu-slt-a0030.wav",
        format="wav",
        description="Short-but-valid clip trimmed to up to 1.5 seconds.",
    ),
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
)


def controls_dir() -> Path:
    """Return the directory that stores derived-control source files."""
    return CORPUS_DIR / PUBLIC_SEED_MANIFEST.name / "derived"


def control_path(control: DerivedControl) -> Path:
    """Return the path for one derived control artifact."""
    return controls_dir() / control.output_name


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
            "libmp3lame",
            "-qscale:a",
            "4",
            str(output_path),
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"ffmpeg mp3 transcode failed (exit {result.returncode}): "
            f"{result.stderr.strip()}"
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
            f"ffmpeg pitch shift failed (exit {result.returncode}): "
            f"{result.stderr.strip()}"
        )


def _stereo_variant(input_path: Path, output_path: Path) -> None:
    sound = parselmouth.Sound(str(input_path))
    samples = np.vstack([sound.values[0], sound.values[0]])
    _save_wav(samples, int(sound.sampling_frequency), output_path)


def _low_sr_variant(input_path: Path, output_path: Path) -> None:
    sound = parselmouth.Sound(str(input_path)).resample(8_000, 50)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    sound.save(str(output_path), parselmouth.SoundFileFormat.WAV)


def _noise_variant(input_path: Path, output_path: Path) -> None:
    sound = parselmouth.Sound(str(input_path))
    samples = sound.values.copy()
    rng = np.random.default_rng(RNG_SEED)
    noise = rng.normal(0.0, 0.01, size=samples.shape)
    mixed = np.clip(samples + noise, -1.0, 1.0)
    _save_wav(mixed, int(sound.sampling_frequency), output_path)


def _clipped_variant(input_path: Path, output_path: Path) -> None:
    sound = parselmouth.Sound(str(input_path))
    clipped = np.clip(sound.values * 1.35, -0.8, 0.8)
    _save_wav(clipped, int(sound.sampling_frequency), output_path)


def _short_variant(input_path: Path, output_path: Path) -> None:
    sound = parselmouth.Sound(str(input_path))
    duration_seconds = min(1.5, sound.get_total_duration())
    clipped = sound.extract_part(
        from_time=0.0,
        to_time=duration_seconds,
        preserve_times=False,
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    clipped.save(str(output_path), parselmouth.SoundFileFormat.WAV)


# Keep control generation table-driven so control wiring stays in definitions
# and mapping entries instead of another branch in a long conditional chain.
CONTROL_BUILDERS: dict[str, Callable[[Path, Path], None]] = {
    "control-mp3-cmu-slt-a0001": _mp3_transcode,
    "control-stereo-cmu-bdl-a0010": _stereo_variant,
    "control-low-sr-cmu-clb-a0010": _low_sr_variant,
    "control-noise-cmu-rms-a0010": _noise_variant,
    "control-clipped-ravdess-actor01-neutral": _clipped_variant,
    "control-short-cmu-slt-a0030": _short_variant,
    # These ratios intentionally straddle the masculine/androgynous boundary so
    # the controls stay useful as classification drift detectors.
    "control-boundary-cmu-bdl-a0001-165hz": partial(_pitch_shift, ratio=1.375),
    "control-boundary-cmu-slt-a0001-170hz": partial(_pitch_shift, ratio=0.81),
}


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
        if output_path.exists() and not force:
            rows.append(cast(ControlReportRow, asdict(control) | {"path": str(output_path)}))
            continue

        input_path = base_audio[control.base_entry_id]
        builder = CONTROL_BUILDERS.get(control.control_id)
        if builder is None:
            raise ValueError(f"Unknown control: {control.control_id}")
        builder(input_path, output_path)

        rows.append(cast(ControlReportRow, asdict(control) | {"path": str(output_path)}))

    return rows


def controls_for_subset(subset: str) -> tuple[DerivedControl, ...]:
    """Return the derived controls that belong to one named subset."""
    if subset == "all":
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
