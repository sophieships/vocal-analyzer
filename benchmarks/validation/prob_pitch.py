"""Compare Praat, offline Viterbi and fixed-lag pitch on cached labeled audio."""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter
from zipfile import ZipFile

import numpy as np
import parselmouth
import vocal_analyzer_core as core

from benchmarks.archive_cache import archive_path
from benchmarks.models import CorpusEntry
from benchmarks.resonance_scale.checks import add_noise
from benchmarks.transfer import verify_digest
from benchmarks.validation import (
    arctic_egg,
    csl,
    egg_f0,
    openglot,
    ptdb_tug,
    svd,
    vocadito,
    world_resynth,
)
from benchmarks.validation.openglot_report import source_frequency
from benchmarks.validation.reference_tracks import (
    Track,
    agreement_labels,
    nearest_frame_values,
    score_masked_reference,
)
from vocal_analyzer.benchmark_reader.paths import CORPUS_DIR, REPO_ROOT
from vocal_analyzer.engine.audio import load_audio
from vocal_analyzer.engine.pitch import adaptive_pitch_bounds, extract_pitch_frame_track

# Freeze the original three prompts per speaker even in a larger or partial cache.
PTDB_PROMPTS = {
    "F02": "sa2 si642 si643",
    "F03": "si1006 si1007 si1009",
    "F04": "sa2 si1021 si1027",
    "F05": "si1209 si1210 si1212",
    "F06": "si1405 si1411 si1416",
    "F07": "si1591 si1596 si1600",
    "F08": "si1783 si1785 si1786",
    "F09": "sa2 si1986 si1992",
    "F10": "sa1 si2159 si2161",
    "M02": "sa2 si650 si651",
    "M03": "si1002 si1004 si1008",
    "M04": "si1021 si1026 si1028",
    "M05": "si1210 si1215 si1216",
    "M06": "si1400 si1403 si1409",
    "M07": "si1596 si1607 si1616",
    "M08": "si1778 si1779 si1781",
    "M09": "si1978 si1983 si1984",
    "M10": "sa1 si2161 si2162",
}

PTDB_HOLDOUT = {
    "F02": "sx89 sx90 sx91",
    "F03": "sx135 sx96 sx97",
    "F04": "sx168 sx172 sx175",
    "F05": "sx215 sx216 sx220",
    "F06": "sx246 sx249 sx265",
    "F07": "sx301 sx303 sx311",
    "F08": "sx344 sx359 sx361",
    "F09": "sx390 sx401 sx406",
    "F10": "sx442 sx444 sx450",
    "M02": "sx78 sx84 sx88",
    "M03": "sx135 sx95 sx97",
    "M04": "sx166 sx174 sx178",
    "M05": "sx213 sx215 sx217",
    "M06": "sx261 sx262 sx267",
    "M07": "sx312 sx314 sx315",
    "M08": "sx341 sx346 sx349",
    "M09": "sx395 sx400 sx401",
    "M10": "sx441 sx446 sx450",
}

RELEASE, REPOSITORY, STIMULI, DIGEST = openglot.RELEASES[0]
OPENGLOT_I = openglot.archive_spec(RELEASE, DIGEST)
RATE = 16000
HOP = ptdb_tug.REFERENCE_TIME_STEP_S
METHODS = ("Praat", "Offline", "Stream", "Base", "Saved")


@dataclass(frozen=True)
class Clip:
    sound: parselmouth.Sound
    reference: Track
    high: Track | None = None
    low: Track | None = None
    on_estimate_grid: bool = False


def _sound(path: Path) -> parselmouth.Sound:
    return load_audio(path).resample(RATE)


def _ptdb(selection: dict[str, str]) -> Iterator[Clip]:
    root = CORPUS_DIR / "ptdb-egg-weight"
    for speaker, prompts in selection.items():
        for prompt in prompts.split():
            mic = root / ptdb_tug.audio_source_name(speaker, prompt)
            lar = root / ptdb_tug.egg_source_name(speaker, prompt)
            if not (mic.is_file() and lar.is_file()):
                continue
            raw = load_audio(lar)
            egg = raw.resample(RATE)
            settings = dict(time_step=HOP, pitch_floor=60.0, pitch_ceiling=600.0)
            ac = egg.to_pitch_ac(**settings)
            cc = egg.to_pitch_cc(**settings)
            times = ac.xs()
            labels = agreement_labels(
                ac.selected_array["frequency"], [cc.get_value_at_time(float(t)) for t in times]
            )
            # Require independent closure evidence for high F0, where EGG noise can
            # produce coincident short-period peaks in both correlation methods.
            cycles = egg_f0.egg_reference(raw.values[0], raw.sampling_frequency, times)
            verified = agreement_labels(cycles.f0_hz, labels)
            high = verified >= 250
            low = (verified >= 60) & (verified <= 100)
            yield Clip(
                _sound(mic),
                Track(times, labels),
                high=Track(times[high], verified[high]),
                low=Track(times[low], verified[low]),
            )


def _arctic(snr_db: float | None = None) -> Iterator[Clip]:
    rng = np.random.default_rng(42)
    for anchor in arctic_egg.ANCHORS:
        wav = CORPUS_DIR / "gold-standard/raw/cmu_arctic" / f"{anchor.entry_id}.wav"
        if wav.is_file():
            ref = arctic_egg.reference_track(anchor.key)
            sound = _sound(wav)
            if snr_db is not None:
                sound.values[0] = add_noise(sound.values[0], snr_db, rng)
            yield Clip(sound, Track(np.arange(ref.size) * arctic_egg.FRAME_STEP_S, ref))


def svd_inputs() -> Iterator[tuple[CorpusEntry, Path]]:
    sessions = [r for r in svd.read_sessions() if {"a_h", "a_lhl"} <= set(svd.session_tasks(r))]
    for sex in ("female", "male"):
        for row in [r for r in sessions if r["sex"] == sex][:15]:
            for entry in svd.corpus_entries([{**row, "tasks": "a_h a_lhl"}]):
                yield entry, CORPUS_DIR / "svd-egg-weight" / entry.source_name


def _svd() -> Iterator[Clip]:
    for _, path in svd_inputs():
        egg = svd.egg_path(path)
        if path.is_file() and egg.is_file():
            ref, _ = svd.egg_reference(egg.read_bytes())
            yield Clip(csl.read_sound(path).resample(RATE), Track(ref.times_s, ref.f0_hz))


def _singing() -> Iterator[Clip]:
    for number, _, _ in vocadito.TRACKS[10:]:
        wav = CORPUS_DIR / "vocadito/raw/vocadito" / f"vocadito-{number:02d}.wav"
        csv = vocadito.reference_sidecar_path(wav)
        if wav.is_file() and csv.is_file():
            yield Clip(
                _sound(wav),
                Track(*vocadito.parse_reference(csv.read_text())),
                on_estimate_grid=True,
            )


def _world() -> Iterator[Clip]:
    for pair in world_resynth.rows():
        wav = (
            CORPUS_DIR / "world-resynth/raw/world_resynth" / f"{world_resynth.entry_id(*pair)}.wav"
        )
        if world_resynth.is_entry_materialized(wav):
            yield Clip(_sound(wav), Track(*world_resynth.imposed_track(wav)), on_estimate_grid=True)


def _phonation(label: str) -> Iterator[Clip]:
    path = archive_path(OPENGLOT_I)
    if not path.is_file():
        return
    verify_digest(OPENGLOT_I, path)
    with ZipFile(path) as archive:
        for row in openglot.index_stimuli(archive, REPOSITORY, STIMULI):
            if row["phonation"] == label:
                pressure, source = openglot.read_pair(archive, row)
                nominal = row["nominal_f0_hz"]
                assert source is not None and nominal is not None
                hz = source_frequency(source, nominal)
                if hz is None:
                    raise ValueError("OPENGLOT source has no fundamental")
                times = np.arange(0, pressure.duration + HOP / 2, HOP)
                yield Clip(
                    pressure.resample(RATE),
                    Track(times, np.full(times.size, hz)),
                    on_estimate_grid=True,
                )


def _track(frames: list[dict]) -> Track:
    return Track(
        np.array([f["time_s"] for f in frames]), np.array([f["f0_hz"] or 0.0 for f in frames])
    )


def _packets(
    audio: np.ndarray, rate: int, **bounds: float
) -> Iterator[tuple[float, float | None, list[dict]]]:
    smoother = core.FixedLagPitchSmoother(rate, **bounds)
    packet = rate // 50
    for start in range(0, audio.size, packet):
        chunk = audio[start : start + packet]
        called = perf_counter()
        frames = smoother.push_samples(chunk)
        yield (start + chunk.size) / rate, perf_counter() - called, frames
    yield audio.size / rate, None, smoother.flush()


def _live_packets(audio: np.ndarray, rate: int) -> Iterator[tuple[float, float, list[dict]]]:
    config = {"schema_version": "realtime-config-v1", "sample_rate_hz": rate}
    analyzer = core.StreamingAnalyzer(json.dumps(config))
    packet = rate // 50
    for start in range(0, audio.size, packet):
        chunk = audio[start : start + packet]
        called = perf_counter()
        [result] = json.loads(
            analyzer.accept_samples(chunk, sample_rate_hz=rate, timestamp_s=start / rate)
        )
        elapsed = perf_counter() - called
        frame = result["frame"]
        frames = [] if "warming_up" in frame["reasons"] else [{"time_s": frame["timestamp_s"]}]
        yield (start + chunk.size) / rate, elapsed, frames


def _latency(rate: int) -> None:
    """Replay at packet arrival times, accounting for any backlog from slower calls."""
    sample = REPO_ROOT / "web/app/sample/sample.wav"
    audio = load_audio(sample).resample(rate).values[0]
    # The final partial packet arrives off cadence at end of stream.
    packet = rate // 50
    audio = audio[: audio.size // packet * packet]
    for name, replay in (("Smoother", _packets), ("Analyzer", _live_packets)):
        print(name, end=" ")
        _timing(rate, replay(audio, rate))


def packet_timing(
    packets: Iterator[tuple[float, float | None, list[dict]]],
) -> tuple[float, set[int], list[float], list[float]]:
    first = None
    packet_delays = set()
    delays = []
    costs = []
    ready = 0.0
    for arrival, elapsed, frames in packets:
        if elapsed is None:
            break
        ready = max(ready, arrival) + elapsed
        costs.append(1000 * elapsed)
        if frames and first is None:
            first = ready
        for frame in frames:
            packet_delays.add(round(1000 * (arrival - frame["time_s"])))
            delays.append(1000 * (ready - frame["time_s"]))
    assert first is not None
    return first, packet_delays, delays, costs


def _timing(rate: int, packets: Iterator[tuple[float, float | None, list[dict]]]) -> None:
    first, packet_delays, delays, costs = packet_timing(packets)
    print(
        f"{rate} Hz, {len(costs)} packets, first output {1000 * first:.3f} ms, "
        f"center to packet {' or '.join(map(str, sorted(packet_delays)))} ms, "
        f"center to output p95 {np.percentile(delays, 95):.3f} ms, "
        f"push p95 {np.percentile(costs, 95):.3f} ms"
    )


def _estimates(sound: parselmouth.Sound) -> tuple[Track, ...]:
    wide = sound.to_pitch_ac(pitch_floor=60, pitch_ceiling=700, very_accurate=True)
    floor, ceiling = adaptive_pitch_bounds(wide.selected_array["frequency"])
    praat = sound.to_pitch_ac(
        pitch_floor=floor, pitch_ceiling=ceiling, time_step=HOP, very_accurate=True
    )
    audio = sound.values[0]
    offline = _track(core.track_pitch_viterbi(audio, RATE))
    stream = _track([f for _, _, frames in _packets(audio, RATE) for f in frames])
    if not np.array_equal(stream.times_s, offline.times_s):
        raise ValueError("Streaming and offline frame times differ")
    # Saved Praat used its default hop, which depends on the adaptive floor.
    base = sound.to_pitch_ac(pitch_floor=floor, pitch_ceiling=ceiling, very_accurate=True)
    saved = extract_pitch_frame_track(sound)
    return (
        Track(praat.xs(), praat.selected_array["frequency"]),
        offline,
        stream,
        Track(base.xs(), base.selected_array["frequency"]),
        Track(saved.times_s, saved.frequencies_hz),
    )


def _report(name: str, clips: Iterator[Clip], expected: int) -> None:
    scores = []
    exact = []
    high = []
    for clip in clips:
        tracks = _estimates(clip.sound)
        ref = clip.reference
        scores.append(
            [
                score_masked_reference(nearest_frame_values(ref, t.times_s), t.hz)
                if clip.on_estimate_grid
                else score_masked_reference(ref.hz, nearest_frame_values(t, ref.times_s))
                for t in tracks
            ]
        )
        exact.append(np.mean(tracks[1].hz == tracks[2].hz))
        if clip.high is not None and clip.high.hz.size:
            high.append(
                [clip.high.hz, *(nearest_frame_values(t, clip.high.times_s) for t in tracks)]
            )
    if len(scores) != expected:
        print(f"{name}: skipped ({len(scores)}/{expected} complete inputs)")
        return
    print(f"{name}: {expected} clips, stream/offline F0 equal {np.mean(exact):.2%}")
    for method, rows in zip(METHODS, zip(*scores, strict=True), strict=True):
        _print_metrics(method, {k: np.mean([r[k] for r in rows]) for k in rows[0]})
    if high:
        labels, *estimates = [np.concatenate(col) for col in zip(*high, strict=True)]
        agreement = np.mean(estimates[1] == estimates[2])
        print(
            f"{name} high-F0 speech: {labels.size} frames from {len(high)} clips, "
            f"stream/offline F0 equal {agreement:.2%}"
        )
        for method, values in zip(METHODS, estimates, strict=True):
            _print_metrics(method, score_masked_reference(labels, values))


def _print_metrics(method: str, metrics: dict) -> None:
    print(
        f"  {method:7} GPE {metrics['gross_pitch_error_rate']:.3%}  "
        f"Oct {metrics['octave_error_rate']:.3%}  FineMAE {metrics['fine_pitch_mae_hz']:.3f} Hz  "
        f"VUV {metrics['vuv_agreement']:.2%}  Miss {metrics['missing_rate']:.2%}  "
        f"False {metrics['false_voiced_rate']:.2%}"
    )


def main() -> None:
    _latency(RATE)
    _latency(48000)
    _report("PTDB-TUG", _ptdb(PTDB_PROMPTS), 54)
    _report("PTDB-TUG holdout", _ptdb(PTDB_HOLDOUT), 54)
    _report("ARCTIC", _arctic(), len(arctic_egg.ANCHORS))
    for snr in (10, 5):
        _report(f"ARCTIC + white noise ({snr} dB SNR)", _arctic(snr), len(arctic_egg.ANCHORS))
    _report("SVD", _svd(), 60)
    _report("vocadito", _singing(), 30)
    _report("WORLD", _world(), len(world_resynth.rows()))
    for label in ("creaky", "breathy"):
        _report(f"OPENGLOT I {label} (noise-free synthetic vowels)", _phonation(label), 84)


if __name__ == "__main__":
    main()
