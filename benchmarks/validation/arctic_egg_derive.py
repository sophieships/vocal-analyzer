"""Derive the ARCTIC EGG reference from the Festvox WAVEGG originals.

    uv run python -m benchmarks.validation.arctic_egg_derive --out <dir> [--workers 3]

For each of bdl, jmk and slt this downloads the WAVEGG ZIP and the 0.95
release archive into the benchmark cache, then per utterance:

1. identifies the speech channel as the one that correlates with the 0.95 WAV,
   and finds the sample lag between the two releases;
2. estimates the EGG-to-microphone acoustic delay from the LPC residual of the
   speech channel at the EGG closures, and takes the speaker median;
3. derives the masked EGG F0 track (``egg_f0.egg_reference``) on the 10 ms grid of the
   0.95 timeline;
4. scores the analyzer and the release's own pitchmarks against it.

It rewrites ``arctic_egg_reference_v1.json`` (the suite rows' tracks) and
writes per-utterance and per-speaker audit files to ``--out``. The gold-standard
manifest reads that file when it is imported, so it must already hold every
anchor in ``arctic_egg.ANCHORS`` for this command to start.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import tarfile
import wave
import zipfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import BinaryIO, TypedDict

import numpy as np
import parselmouth

from benchmarks.download import download_archive
from benchmarks.manifest_public import ARCHIVES as PUBLIC_ARCHIVES
from benchmarks.manifest_public import CMU_JMK_ARCHIVE
from benchmarks.models import ArchiveSpec
from benchmarks.validation import arctic_egg, egg_f0
from benchmarks.validation.arctic_egg_audit import speaker_summary
from benchmarks.validation.reference_tracks import (
    Track,
    nearest_frame_values,
    score_masked_reference,
)
from vocal_analyzer.engine.pitch import extract_pitch_frame_track

WAVEGG_DIGESTS = {
    "bdl": "f7576090cd53fa02f5823c3d02932c7dae8303017059133fc5c849bca216be37",
    "jmk": "7212fbdf86fc1f107fec71cd9c7f499bfd9019aa34b7627f81dc0dd63a6d0323",
    "slt": "c39adcaf5959efdc7a538d7ad2879d60137671341950c9c1d9cb15815a918a93",
}
WAVEGG_ARCHIVES: dict[str, ArchiveSpec] = {
    speaker: ArchiveSpec(
        key=f"arctic_wavegg_{speaker}",
        url=f"{arctic_egg.WAVEGG_BASE_URL}/cmu_us_{speaker}_arctic-WAVEGG.zip",
        format="zip",
        expected_digest=digest,
        note=f"CMU ARCTIC {speaker} originals: 32 kHz stereo speech plus EGG (HTTP only).",
        license_spdx="LicenseRef-CMU-ARCTIC",
        commercial_use=True,
        redistribution="free",
    )
    for speaker, digest in WAVEGG_DIGESTS.items()
}
RELEASE_ARCHIVES: dict[str, ArchiveSpec] = {
    "bdl": PUBLIC_ARCHIVES["cmu_bdl"],
    "jmk": CMU_JMK_ARCHIVE,
    "slt": PUBLIC_ARCHIVES["cmu_slt"],
}
ANALYSIS_RATE_HZ = 16_000
# The microphone sits after the EGG electrodes, so sound reaches it later.
DELAY_SEARCH_S = (0.0, 0.003)
LPC_ORDER = 36


class ChannelAudit(TypedDict):
    """Phase-1 result for one utterance."""

    key: str
    speech_channel: int
    egg_channel: int
    alignment_lag_s: float
    alignment_correlation: float
    other_channel_correlation: float
    acoustic_delay_s: float | None


def read_wav(payload: bytes | BinaryIO, *, normalize: bool = True) -> tuple[np.ndarray, int]:
    """Decode PCM16 WAV bytes or a stream into a (channels, samples) array."""
    with wave.open(io.BytesIO(payload) if isinstance(payload, bytes) else payload) as handle:
        if handle.getsampwidth() != 2:
            raise ValueError(f"expected 16-bit PCM, got {8 * handle.getsampwidth()}-bit")
        channels = handle.getnchannels()
        rate = handle.getframerate()
        frame_count = handle.getnframes()
        frames = handle.readframes(frame_count)
        if len(frames) != frame_count * channels * 2:
            raise ValueError("truncated PCM WAV")
    samples = np.frombuffer(frames, dtype="<i2").reshape(-1, channels).T
    return (samples.astype(float) / 32768.0 if normalize else samples), rate


def parse_pitchmarks(text: str) -> np.ndarray:
    """Return pitchmark times from an EST Track ``.pm`` file."""
    _, _, body = text.partition("EST_Header_End")
    times = [float(line.split()[0]) for line in body.splitlines() if line.strip()]
    return np.asarray(times)


def _resampled(channel: np.ndarray, rate: int) -> np.ndarray:
    sound = parselmouth.Sound(channel, sampling_frequency=rate)
    return np.asarray(sound.resample(ANALYSIS_RATE_HZ, 50).values[0])


def align(channel: np.ndarray, release: np.ndarray) -> tuple[int, float]:
    """Return the lag (samples) of ``release`` inside ``channel`` and the normalized peak."""
    size = 1 << int(np.ceil(np.log2(channel.size + release.size)))
    spectrum = np.fft.rfft(channel, size) * np.conj(np.fft.rfft(release, size))
    correlation = np.fft.irfft(spectrum, size)
    peak = int(np.argmax(np.abs(correlation)))
    lag = peak - size if peak > size // 2 else peak
    energy = float(np.sqrt(np.sum(channel**2) * np.sum(release**2)))
    return lag, float(correlation[peak]) / energy if energy else 0.0


def acoustic_delay(speech: np.ndarray, closures_s: np.ndarray, rate: int) -> float | None:
    """Return the lag (s) at which the speech LPC residual peaks after the EGG closures."""
    if closures_s.size < 20:
        return None
    sound = parselmouth.Sound(speech, sampling_frequency=rate)
    lpc = parselmouth.praat.call(sound, "To LPC (burg)", LPC_ORDER, 0.025, 0.005, 50.0)
    residual = parselmouth.praat.call([sound, lpc], "Filter (inverse)").values[0]
    lags = np.arange(round(DELAY_SEARCH_S[0] * rate), round(DELAY_SEARCH_S[1] * rate) + 1)
    indices = np.round(closures_s * rate).astype(int)
    indices = indices[(indices >= 0) & (indices + lags[-1] < residual.size)]
    best: tuple[float, int] = (-np.inf, 0)
    for signed in (np.maximum(residual, 0.0), np.maximum(-residual, 0.0)):
        scores = [float(signed[indices + lag].sum()) for lag in lags]
        index = int(np.argmax(scores))
        if scores[index] > best[0]:
            best = (scores[index], int(lags[index]))
    return best[1] / rate


def measure_delay(job: tuple[str, bytes, bytes]) -> ChannelAudit:
    """Phase 1 for one utterance: channel identity, alignment and acoustic delay."""
    key, original_bytes, release_bytes = job
    original, rate = read_wav(original_bytes)
    release, _ = read_wav(release_bytes)
    audit = [align(_resampled(channel, rate), release[0]) for channel in original]
    speech = int(np.argmax([abs(corr) for _, corr in audit]))
    lag, corr = audit[speech]
    closures = egg_f0.closure_instants(original[1 - speech], rate)
    return {
        "key": key,
        "speech_channel": speech,
        "egg_channel": 1 - speech,
        "alignment_lag_s": lag / ANALYSIS_RATE_HZ,
        "alignment_correlation": round(corr, 4),
        "other_channel_correlation": round(audit[1 - speech][1], 4),
        "acoustic_delay_s": acoustic_delay(original[speech], closures, rate),
    }


def derive_utterance(job: tuple[str, bytes, bytes, str, ChannelAudit, float]) -> dict:
    """Phase 2 for one utterance: reference track, analyzer and pitchmark scores."""
    key, original_bytes, release_bytes, pm_text, channels, delay_s = job
    original, rate = read_wav(original_bytes)
    release, release_rate = read_wav(release_bytes)
    lag_s = channels["alignment_lag_s"]
    grid = arctic_egg.frame_times(release.shape[1] / release_rate)
    egg = original[channels["egg_channel"]]
    reference = egg_f0.egg_reference(egg, rate, grid + lag_s - delay_s)
    track = extract_pitch_frame_track(
        parselmouth.Sound(release[0], sampling_frequency=release_rate),
        time_step=arctic_egg.FRAME_STEP_S,
    )
    estimated = nearest_frame_values(Track(track.times_s, track.frequencies_hz), grid)
    pitchmarks = parse_pitchmarks(pm_text)
    voiced = np.isfinite(reference.f0_hz) & (reference.f0_hz > 0.0)
    closures = reference.closure_times_s - lag_s
    closure_frames = np.round((closures + delay_s) / arctic_egg.FRAME_STEP_S).astype(int)
    in_grid = (closure_frames >= 0) & (closure_frames < grid.size)
    voiced_closures = closures[in_grid][voiced[closure_frames[in_grid]]]
    offsets: list[float] = []
    if pitchmarks.size and voiced_closures.size:
        nearest = np.clip(np.searchsorted(pitchmarks, voiced_closures), 1, pitchmarks.size - 1)
        left = pitchmarks[nearest - 1]
        right = pitchmarks[nearest]
        chosen = np.where(voiced_closures - left <= right - voiced_closures, left, right)
        offsets = (chosen - voiced_closures).tolist()
    return {
        "key": key,
        "original_sha256": hashlib.sha256(original_bytes).hexdigest(),
        "f0_hz": arctic_egg.encode_track(reference.f0_hz),
        "analyzer": score_masked_reference(reference.f0_hz, estimated),
        "pitchmark_f0_hz": egg_f0.cycle_f0(pitchmarks, grid)[voiced].tolist(),
        "reference_voiced_f0_hz": reference.f0_hz[voiced].tolist(),
        "pitchmark_offsets_s": offsets,
        "degg_voiced_frames": int((reference.degg_f0_hz > 0).sum()),
        "praat_voiced_frames": int((reference.praat_f0_hz > 0).sum()),
    }


def _release_members(spec: ArchiveSpec) -> tuple[dict[str, bytes], dict[str, str]]:
    wavs: dict[str, bytes] = {}
    marks: dict[str, str] = {}
    with tarfile.open(download_archive(spec), "r:bz2") as archive:
        for member in archive:
            path = Path(member.name)
            if not member.isfile() or path.parent.name not in {"wav", "pm"}:
                continue
            handle = archive.extractfile(member)
            if handle is None:
                continue
            if path.parent.name == "wav":
                wavs[path.stem] = handle.read()
            else:
                marks[path.stem] = handle.read().decode("ascii")
    return wavs, marks


def derive_speaker(speaker: str, workers: int) -> tuple[dict[str, object], list[dict]]:
    """Run both phases for one speaker over every utterance in both releases."""
    wavs, marks = _release_members(RELEASE_ARCHIVES[speaker])
    with zipfile.ZipFile(download_archive(WAVEGG_ARCHIVES[speaker])) as archive:
        originals = {
            Path(name).stem: archive.read(name)
            for name in archive.namelist()
            if "/orig/" in name and name.endswith(".wav")
        }
    utterances = sorted(set(originals) & set(wavs) & set(marks))
    with ProcessPoolExecutor(max_workers=workers) as pool:
        phase1 = list(
            pool.map(
                measure_delay,
                [(u, originals[u], wavs[u]) for u in utterances],
                chunksize=8,
            )
        )
        delays = [r["acoustic_delay_s"] for r in phase1 if r["acoustic_delay_s"] is not None]
        delay_s = float(np.median(delays))
        rows = list(
            pool.map(
                derive_utterance,
                [
                    (u, originals[u], wavs[u], marks[u], channels, delay_s)
                    for u, channels in zip(utterances, phase1, strict=True)
                ],
                chunksize=8,
            )
        )
    for channels, row in zip(phase1, rows, strict=True):
        row.update({k: v for k, v in channels.items() if k != "key"})
    speaker_record: dict[str, object] = {
        "wavegg_url": WAVEGG_ARCHIVES[speaker].url,
        "wavegg_sha256": WAVEGG_DIGESTS[speaker],
        "release_sha256": RELEASE_ARCHIVES[speaker].expected_digest,
        "original_utterances": len(originals),
        "matched_utterances": len(utterances),
        "acoustic_delay_s": round(delay_s, 6),
        "acoustic_delay_utterances": len(delays),
    }
    return speaker_record, rows


def _write_outputs(out: Path, speakers: dict[str, dict], rows: dict[str, list[dict]]) -> None:
    anchors = {anchor.utterance_id for anchor in arctic_egg.ANCHORS}
    # A run over some speakers keeps the other speakers' committed tracks.
    previous = (
        json.loads(arctic_egg.REFERENCE_PATH.read_text())
        if arctic_egg.REFERENCE_PATH.exists()
        else {"speakers": {}, "utterances": {}}
    )
    kept = {
        key: record
        for key, record in previous["utterances"].items()
        if key.split("/", 1)[0] not in rows
    }
    reference = {
        "method": {
            **egg_f0.egg_f0_parameters(),
            "frame_step_s": arctic_egg.FRAME_STEP_S,
        },
        "speakers": {**previous["speakers"], **speakers},
        "utterances": kept
        | {
            arctic_egg.reference_key(speaker, row["key"]): {
                field: row[field]
                for field in ("original_sha256", "alignment_lag_s", "alignment_correlation")
            }
            | {"f0_hz": row["f0_hz"]}
            for speaker, speaker_rows in rows.items()
            for row in speaker_rows
            if row["key"] in anchors
        },
    }
    arctic_egg.REFERENCE_PATH.write_text(json.dumps(reference, separators=(",", ":")) + "\n")
    out.mkdir(parents=True, exist_ok=True)
    summary = {s: speaker_summary(speakers[s], rows[s]) for s in rows}
    (out / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    with (out / "utterances.csv").open("w", newline="") as handle:
        fields = [
            "speaker",
            "utterance",
            "speech_channel",
            "alignment_lag_s",
            "alignment_correlation",
            "other_channel_correlation",
            "acoustic_delay_s",
            *sorted(rows[next(iter(rows))][0]["analyzer"]),
        ]
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for speaker, speaker_rows in rows.items():
            for row in speaker_rows:
                writer.writerow(
                    {"speaker": speaker, "utterance": row["key"]}
                    | {field: row.get(field) for field in fields[2:7]}
                    | row["analyzer"]
                )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="Audit output directory.")
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--speakers", nargs="+", default=list(arctic_egg.ARCTIC_EGG_SPEAKERS))
    args = parser.parse_args()
    speakers: dict[str, dict] = {}
    rows: dict[str, list[dict]] = {}
    for speaker in args.speakers:
        speakers[speaker], rows[speaker] = derive_speaker(speaker, args.workers)
    _write_outputs(args.out, speakers, rows)


if __name__ == "__main__":
    main()
