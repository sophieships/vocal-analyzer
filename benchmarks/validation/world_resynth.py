"""WORLD resynthesis rows: an authored F0 contour imposed on a natural spectral envelope.

Each row takes one recording already in the suite under a free or attribution license, analyses
it with WORLD (Harvest F0, CheapTrick envelope, D4C aperiodicity) at 16 kHz, replaces the F0
array with an authored contour on the frames Harvest found voiced, and resynthesizes. The
imposed array is the pitch answer by construction. The signal is vocoded, so WORLD's own
artifacts are part of what a row measures.

The generator needs pyworld from the benchmark-only ``pitch-bench`` dependency group.
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from importlib import metadata
from pathlib import Path

import numpy as np
import parselmouth

from benchmarks.models import ArchiveSpec, CorpusEntry
from benchmarks.reporting import write_json
from benchmarks.validation import reference_tracks
from benchmarks.validation.synthetic_formants import _hash_file, provenance_path
from vocal_analyzer.benchmark_reader.result_payloads import PitchReferencePayload

SOURCE_URL = "generated://vocal-analyzer/world-resynth-v1"
METHOD = "world_harvest_cheaptrick_d4c_imposed_f0_v1"
REFERENCE_KIND = "world_imposed_f0_track"
PYWORLD_DISTRIBUTION = "pyworld-prebuilt"
PYWORLD_VERSION = "0.3.6.post1"
SAMPLE_RATE_HZ = 16000
FRAME_PERIOD_MS = 5.0
HARVEST_FLOOR_HZ = 60.0
HARVEST_CEILING_HZ = 600.0
OUTPUT_PEAK = 0.8
# Imposed voiced-unvoiced pattern: 350 ms voiced, then 150 ms with F0 set to zero.
VUV_CYCLE_S = 0.5
VUV_VOICED_S = 0.35
STEP_NOTES_HZ = (220.0, 294.0, 247.0, 311.0, 262.0)
VIBRATO_RATE_HZ = 5.5
VIBRATO_DEPTH_SEMITONES = 1.0


@dataclass(frozen=True)
class WorldSource:
    """One existing suite recording whose envelope and aperiodicity the rows reuse."""

    key: str
    suite: str
    entry_id: str
    voice: str
    material: str
    license_spdx: str


@dataclass(frozen=True)
class WorldContour:
    """An authored F0 path over the voiced span; ``u`` runs 0 to 1 across that span."""

    name: str
    shape: str
    hz: Callable[[np.ndarray, np.ndarray], np.ndarray]


def _log_glide(start_hz: float, end_hz: float) -> Callable[[np.ndarray, np.ndarray], np.ndarray]:
    return lambda u, _t: start_hz * (end_hz / start_hz) ** u


def _steps(u: np.ndarray, _t: np.ndarray) -> np.ndarray:
    index = np.minimum((u * len(STEP_NOTES_HZ)).astype(int), len(STEP_NOTES_HZ) - 1)
    return np.asarray(STEP_NOTES_HZ)[index]


def _expressive(u: np.ndarray, t: np.ndarray) -> np.ndarray:
    arch = 200.0 * 1.6 ** np.sin(np.pi * u)
    vibrato = VIBRATO_DEPTH_SEMITONES * np.sin(2 * np.pi * VIBRATO_RATE_HZ * t)
    return arch * 2.0 ** (vibrato / 12.0)


SOURCES: tuple[WorldSource, ...] = (
    WorldSource("cmu-bdl", "public-open", "cmu-bdl-a0001", "male", "read_speech", "CMU-ARCTIC"),
    WorldSource("cmu-rms", "public-open", "cmu-rms-a0001", "male", "read_speech", "CMU-ARCTIC"),
    WorldSource("cmu-slt", "public-open", "cmu-slt-a0001", "female", "read_speech", "CMU-ARCTIC"),
    WorldSource("cmu-clb", "public-open", "cmu-clb-a0001", "female", "read_speech", "CMU-ARCTIC"),
    WorldSource("thorsten", "public-open", "thorsten-4dd341", "male", "read_speech", "CC0-1.0"),
    WorldSource("spaa-f-a", "sustained-vowel", "spaa-female-a", "female", "vowel", "CC-BY-4.0"),
    WorldSource("spaa-m-a", "sustained-vowel", "spaa-male-a", "male", "vowel", "CC-BY-4.0"),
)

CONTOURS: tuple[WorldContour, ...] = (
    WorldContour("flat-250", "plateau", lambda u, _t: np.full_like(u, 250.0)),
    WorldContour("flat-275", "plateau", lambda u, _t: np.full_like(u, 275.0)),
    WorldContour("flat-300", "plateau", lambda u, _t: np.full_like(u, 300.0)),
    WorldContour("rise-200-320", "glide", _log_glide(200.0, 320.0)),
    WorldContour("fall-320-200", "glide", _log_glide(320.0, 200.0)),
    WorldContour("vuv-275", "voicing_transition", lambda u, _t: np.full_like(u, 275.0)),
    WorldContour("steps-220-311", "note_steps", _steps),
    WorldContour("expressive-arch-vibrato", "expressive", _expressive),
)


def entry_id(source: WorldSource, contour: WorldContour) -> str:
    """Return the manifest entry id for one source and contour pair."""
    return f"world-{source.key}-{contour.name}"


def rows() -> tuple[tuple[WorldSource, WorldContour], ...]:
    """Return every source crossed with every contour."""
    return tuple((source, contour) for source in SOURCES for contour in CONTOURS)


def reference_source(source: WorldSource, contour: WorldContour) -> dict[str, object]:
    """Return manifest provenance for one resynthesized row."""
    return {
        "kind": REFERENCE_KIND,
        "method": METHOD,
        "generator": "benchmarks.validation.world_resynth",
        "source_url": SOURCE_URL,
        "source_suite": source.suite,
        "source_entry_id": source.entry_id,
        "source_license_spdx": source.license_spdx,
        "source_voice": source.voice,
        "source_material": source.material,
        "contour": contour.name,
        "contour_shape": contour.shape,
        "validation_boundary": (
            "Vocoded acoustic pitch reference: the imposed F0 is exact by construction, and WORLD "
            "vocoder artefacts are part of the measured signal. Acoustic pitch only."
        ),
    }


def imposed_f0(contour: WorldContour, times_s: np.ndarray, source_f0_hz: np.ndarray) -> np.ndarray:
    """Author the F0 array: the contour on source-voiced frames, zero elsewhere."""
    voiced = source_f0_hz > 0.0
    if not voiced.any():
        raise ValueError("WORLD source has no voiced frames")
    first, last = np.flatnonzero(voiced)[[0, -1]]
    span = max(float(times_s[last] - times_s[first]), FRAME_PERIOD_MS / 1000.0)
    u = np.clip((times_s - times_s[first]) / span, 0.0, 1.0)
    values = contour.hz(u, times_s)
    if contour.shape == "voicing_transition":
        phase = np.mod(times_s - times_s[first], VUV_CYCLE_S)
        voiced = voiced & (phase < VUV_VOICED_S)
    return np.where(voiced, values, 0.0)


def require_pyworld() -> None:
    """Refuse generation unless the pinned pyworld wheel is installed."""
    try:
        installed = metadata.version(PYWORLD_DISTRIBUTION)
    except metadata.PackageNotFoundError as exc:
        raise RuntimeError(
            "pyworld not installed: uv run --group pitch-bench python -m benchmarks.download "
            "--suite world-resynth"
        ) from exc
    if installed != PYWORLD_VERSION:
        raise RuntimeError(f"{PYWORLD_DISTRIBUTION} {PYWORLD_VERSION} required, found {installed}")


@lru_cache(maxsize=8)
def world_analysis(source_path: str, source_sha256: str) -> tuple[np.ndarray, ...]:
    """WORLD analysis of one source at 16 kHz; cached across the rows sharing a source."""
    import pyworld

    del source_sha256  # part of the cache key only
    sound = parselmouth.Sound(source_path)
    if sound.n_channels > 1:
        sound = sound.convert_to_mono()
    if sound.sampling_frequency != SAMPLE_RATE_HZ:
        sound = sound.resample(SAMPLE_RATE_HZ)
    samples = np.ascontiguousarray(sound.values[0], dtype=np.float64)
    f0, times = pyworld.harvest(
        samples,
        SAMPLE_RATE_HZ,
        f0_floor=HARVEST_FLOOR_HZ,
        f0_ceil=HARVEST_CEILING_HZ,
        frame_period=FRAME_PERIOD_MS,
    )
    envelope = pyworld.cheaptrick(samples, f0, times, SAMPLE_RATE_HZ)
    aperiodicity = pyworld.d4c(samples, f0, times, SAMPLE_RATE_HZ)
    return f0, times, envelope, aperiodicity


def world_synthesis(
    f0: np.ndarray, envelope: np.ndarray, aperiodicity: np.ndarray
) -> parselmouth.Sound:
    """WORLD synthesis at 16 kHz, scaled to a peak of ``OUTPUT_PEAK``."""
    import pyworld

    samples = pyworld.synthesize(
        np.ascontiguousarray(f0, dtype=np.float64),
        np.ascontiguousarray(envelope, dtype=np.float64),
        np.ascontiguousarray(aperiodicity, dtype=np.float64),
        SAMPLE_RATE_HZ,
        FRAME_PERIOD_MS,
    )
    peak = float(np.max(np.abs(samples)))
    if not math.isfinite(peak) or peak <= 0.0:
        raise ValueError("WORLD synthesized silent or non-finite audio")
    return parselmouth.Sound(samples / peak * OUTPUT_PEAK, sampling_frequency=SAMPLE_RATE_HZ)


def is_entry_materialized(path: Path) -> bool:
    """Check the cached WAV against its recorded method and byte hash."""
    if not path.exists() or not provenance_path(path).exists():
        return False
    provenance = json.loads(provenance_path(path).read_text())
    return provenance.get("method") == METHOD and provenance["audio"]["sha256"] == _hash_file(path)


def materialize_entry(
    spec: ArchiveSpec,
    entry: CorpusEntry,
    destination: Path,
    *,
    source_path: Path,
    force: bool = False,
) -> None:
    """Resynthesize one row from its materialized source and record the imposed F0."""
    if spec.format != "world_resynth":
        raise ValueError(f"Unsupported WORLD format: {spec.format}")
    if not force and is_entry_materialized(destination):
        return
    require_pyworld()
    pair = next(((s, c) for s, c in rows() if entry_id(s, c) == entry.entry_id), None)
    if pair is None:
        raise FileNotFoundError(f"Undeclared WORLD row {entry.entry_id!r}")
    source, contour = pair
    source_sha256 = _hash_file(source_path)
    source_f0, times, envelope, aperiodicity = world_analysis(str(source_path), source_sha256)
    f0 = imposed_f0(contour, times, source_f0)
    sound = world_synthesis(f0, envelope, aperiodicity)
    destination.parent.mkdir(parents=True, exist_ok=True)
    sound.save(str(destination), parselmouth.SoundFileFormat.WAV)
    write_json(
        provenance_path(destination),
        {
            "source_type": "world_resynth",
            "archive_key": spec.key,
            "method": METHOD,
            "source_name": entry.source_name,
            "source": {
                "suite": source.suite,
                "entry_id": source.entry_id,
                "license_spdx": source.license_spdx,
                "sha256": source_sha256,
            },
            "parameters": {
                "pyworld": f"{PYWORLD_DISTRIBUTION}=={PYWORLD_VERSION}",
                "sample_rate_hz": SAMPLE_RATE_HZ,
                "frame_period_ms": FRAME_PERIOD_MS,
                "harvest_floor_hz": HARVEST_FLOOR_HZ,
                "harvest_ceiling_hz": HARVEST_CEILING_HZ,
                "contour": contour.name,
                "contour_shape": contour.shape,
                "output_peak": OUTPUT_PEAK,
            },
            "imposed_f0": {
                "times_s": [round(float(t), 6) for t in times],
                "f0_hz": [round(float(v), 4) for v in f0],
            },
            "audio": {
                "sha256": _hash_file(destination),
                "size_bytes": destination.stat().st_size,
            },
        },
    )


def imposed_track(audio_path: Path) -> tuple[np.ndarray, np.ndarray]:
    """Return the imposed frame times and F0 recorded beside a generated WAV."""
    payload = json.loads(provenance_path(audio_path).read_text())["imposed_f0"]
    return np.asarray(payload["times_s"], dtype=float), np.asarray(payload["f0_hz"], dtype=float)


def reference_on_grid(audio_path: Path, grid_s: np.ndarray) -> np.ndarray:
    """Sample the imposed F0 at grid times by nearest WORLD frame."""
    return reference_tracks.nearest_frame_values(
        reference_tracks.Track(*imposed_track(audio_path)), grid_s
    )


def evaluate_imposed_pitch(audio_path: Path) -> PitchReferencePayload:
    """Score the shipped pitch track against the imposed F0 with the PTDB frame metrics."""
    return reference_tracks.evaluate_track_reference(
        audio_path, "world_imposed_f0_frame_metrics_v1", reference_on_grid
    )
