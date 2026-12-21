"""Compare OPENGLOT pressure readings to source harmonics at native and analysis rates."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import parselmouth
from scipy.fft import next_fast_len, rfft, rfftfreq

from benchmarks.download import download_archive
from benchmarks.praat_cpps import _CPPS_PITCH_CEILING_HZ, _CPPS_PITCH_FLOOR_HZ
from benchmarks.reporting import write_json
from benchmarks.validation import openglot
from benchmarks.validation.openglot_tables import render_tables
from vocal_analyzer.benchmark_reader.paths import ARTIFACTS_DIR
from vocal_analyzer.engine.audio import preprocess_audio
from vocal_analyzer.engine.constants import DEFAULT_PITCH_FLOOR_HZ
from vocal_analyzer.engine.formant_analysis import prepare_formant_analysis
from vocal_analyzer.engine.harmonicity import extract_hnr
from vocal_analyzer.engine.pitch import extract_pitch
from vocal_analyzer.engine.voice_quality import (
    extract_corrected_voice_quality,
    extract_cpps,
    extract_ltas_measures,
)

VERSION = "openglot-source-v3"
_CPPS_BAND_TOLERANCE_HZ = 0.0001
logger = logging.getLogger(__name__)


def _windowed_samples(sound: parselmouth.Sound) -> np.ndarray:
    samples = sound.values[0]
    return (samples - samples.mean()) * np.hanning(len(samples))


def source_frequency(sound: parselmouth.Sound, nominal_hz: int) -> float | None:
    """Measure native source F0 near the filename setting, with sub-bin refinement."""
    samples = _windowed_samples(sound)
    if not samples.any():
        return None
    size = next_fast_len(max(len(samples), 10 * round(sound.sampling_frequency)))
    frequencies = rfftfreq(size, sound.dx)
    amplitudes = np.abs(rfft(samples, n=size))
    band = np.flatnonzero((frequencies >= 0.8 * nominal_hz) & (frequencies <= 1.2 * nominal_hz))
    peak = band[amplitudes[band].argmax()]
    offset = 0.0
    if 0 < peak < len(amplitudes) - 1:
        neighbors = amplitudes[peak - 1 : peak + 2]
        if min(neighbors) > 0 and neighbors[1] > max(neighbors[0], neighbors[2]):
            left, center, right = np.log(neighbors)
            offset = 0.5 * (left - right) / (left - 2 * center + right)
    return float((peak + offset) * frequencies[1])


def h1_h2_difference(sound: parselmouth.Sound, f0_hz: float) -> float | None:
    """Hann-windowed H1 minus H2 at the same known F0."""
    if 2 * f0_hz >= sound.sampling_frequency / 2:
        return None
    samples = _windowed_samples(sound)
    phase = -2j * np.pi * f0_hz * sound.dx * np.arange(len(samples))
    h1, h2 = (abs(np.dot(samples, np.exp(phase * harmonic))) for harmonic in (1, 2))
    if h1 == 0 or h2 == 0:
        return None
    return float(20 * np.log10(h1 / h2))


def _complements(sound: parselmouth.Sound, pitch_floor_hz: float) -> dict[str, float | None]:
    ltas = extract_ltas_measures(sound)
    return {
        "cpps_db": extract_cpps(sound),
        "hnr_db": extract_hnr(sound, min_pitch=pitch_floor_hz).mean_hnr_db,
        "spectral_slope_db_per_oct": ltas.spectral_slope_db_per_oct if ltas else None,
        "alpha_ratio_db": ltas.alpha_ratio_db if ltas else None,
        "hammarberg_index_db": ltas.hammarberg_index_db if ltas else None,
    }


def measure_pressure(pressure: parselmouth.Sound) -> tuple[dict[str, float | None], float | None]:
    """Return microphone readings and the separate H1*-A3* diagnostic."""
    h1_a3 = None
    pitch, voiced = extract_pitch(pressure)
    floor_hz = pitch.effective_floor_hz
    assert floor_hz is not None
    pressure_readings = _complements(pressure, floor_hz)
    pressure_readings["f0_hz"] = pitch.median if len(voiced.voiced_times) else None
    if len(voiced.voiced_times):
        # The application skips formant correction at 8 kHz. For I, expose the
        # extractor diagnostically with an in-band Burg ceiling.
        ceiling = pressure.sampling_frequency / 2 if pressure.sampling_frequency == 8_000 else None
        formant = prepare_formant_analysis(
            pressure,
            pitch_median_hz=pitch.median,
            max_formant=ceiling,
            voiced_times=voiced.voiced_times,
        ).formant
        harmonic = extract_corrected_voice_quality(
            pressure,
            pitch_median_hz=pitch.median,
            formant=formant,
            voiced_times=voiced.voiced_times,
        )
        if harmonic:
            pressure_readings["raw_h1_h2_db"] = harmonic.raw_h1_h2_db
            pressure_readings["corrected_h1_h2_db"] = harmonic.corrected_h1_h2_db
            h1_a3 = harmonic.h1_a3_db
    return pressure_readings, h1_a3


def measure_leg(
    pressure: parselmouth.Sound, source: parselmouth.Sound | None, f0_hz: float | None
) -> openglot.MeasurementLeg:
    """Run the shipped extractors on the pressure clip and measure source controls separately."""
    pressure_readings, _ = measure_pressure(pressure)
    cpps_f0 = pressure_readings["f0_hz"] if source is None else f0_hz
    leg: openglot.MeasurementLeg = {
        "rate_hz": int(pressure.sampling_frequency),
        "pressure": pressure_readings,
        "cpps_in_band": (
            cpps_f0 is not None
            and _CPPS_PITCH_FLOOR_HZ - _CPPS_BAND_TOLERANCE_HZ
            <= cpps_f0
            <= _CPPS_PITCH_CEILING_HZ + _CPPS_BAND_TOLERANCE_HZ
        ),
    }
    if source is None or f0_hz is None:
        return leg

    flow_h1_h2 = h1_h2_difference(source, f0_hz)
    pressure_projection = h1_h2_difference(pressure, f0_hz)
    # Differentiating the flow scales harmonic k by k, so H1-H2 drops by 20 log10(2).
    h1_h2 = flow_h1_h2 - float(20 * np.log10(2)) if flow_h1_h2 is not None else None
    leg["source"] = {
        **_complements(source, DEFAULT_PITCH_FLOOR_HZ),
        "flow_h1_h2_db": flow_h1_h2,
        "h1_h2_db": h1_h2,
    }
    leg["projected_pressure_h1_h2_db"] = pressure_projection
    leg["observed_transfer_h1_h2_db"] = (
        pressure_projection - h1_h2
        if pressure_projection is not None and h1_h2 is not None
        else None
    )
    return leg


def measure_row(archive: ZipFile, stimulus: openglot.Stimulus) -> openglot.MeasurementRow:
    pressure, source = openglot.read_pair(archive, stimulus)
    nominal_hz = stimulus["nominal_f0_hz"]
    f0_hz = None
    if source is not None:
        assert nominal_hz is not None
        f0_hz = source_frequency(source, nominal_hz)

    pressure_analysis = preprocess_audio(pressure)
    native = measure_leg(pressure, source, f0_hz)
    analysis = native
    if pressure_analysis is not pressure:
        analysis = measure_leg(
            pressure_analysis, preprocess_audio(source) if source is not None else None, f0_hz
        )
    return {
        **stimulus,
        "source_f0_hz": f0_hz,
        "duration_s": pressure.get_total_duration(),
        "native": native,
        "analysis": analysis,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ARTIFACTS_DIR / "openglot")
    args = parser.parse_args()
    logging.basicConfig(format="%(message)s")
    logging.getLogger("benchmarks").setLevel(logging.INFO)
    logger.setLevel(logging.INFO)
    rows = []
    archives = []
    for release, repository, count, sha256 in openglot.RELEASES:
        spec = openglot.archive_spec(release, sha256)
        path = download_archive(spec)
        logger.info("Measuring OPENGLOT %s (%d pressure clips)", release, count)
        with ZipFile(path) as archive:
            rows.extend(
                measure_row(archive, stimulus)
                for stimulus in openglot.index_stimuli(archive, repository, count)
            )
        archives.append({"url": spec.url, "sha256": sha256, "size_bytes": path.stat().st_size})
    write_json(
        args.output / "rows.json",
        {"version": VERSION, "doi": openglot.PAPER_DOI, "archives": archives, "rows": rows},
    )
    (args.output / "tables.md").write_text(render_tables(rows), encoding="utf-8")
    logger.info("Measured %d pressure clips; wrote rows.json and tables.md", len(rows))


if __name__ == "__main__":
    main()
