"""Run the exploratory AVID effort suite with published speech cuts and paired EGG."""

from __future__ import annotations

import argparse
import logging
from dataclasses import asdict, dataclass, replace
from itertools import pairwise
from pathlib import Path
from time import monotonic
from zipfile import ZipFile

import numpy as np
import parselmouth

from benchmarks.archive_cache import download_archive
from benchmarks.reporting import write_json
from benchmarks.validation import avid, avid_report, egg_f0
from benchmarks.validation.arctic_egg_derive import DELAY_SEARCH_S, acoustic_delay
from benchmarks.validation.avid import ORIGINAL_RATE_HZ, Segment
from benchmarks.validation.reference_tracks import score_masked_reference
from vocal_analyzer.benchmark_reader.paths import ARTIFACTS_DIR
from vocal_analyzer.engine.analyzer import analyze_sound
from vocal_analyzer.engine.audio import preprocess_audio
from vocal_analyzer.engine.pitch import extract_pitch_frame_track

logger = logging.getLogger(__name__)
F0_HOP_S = 0.01
EGG_CONTEXT_S = 0.2


@dataclass(frozen=True)
class Located:
    segment: Segment
    sound: parselmouth.Sound
    start: int
    end: int
    verified: np.ndarray

    def aligned(self, times_s: np.ndarray) -> np.ndarray:
        indices = np.clip(
            (times_s * self.sound.sampling_frequency).astype(int), 0, len(self.verified) - 1
        )
        return self.verified[indices]

    @property
    def matched_s(self) -> float:
        return float(self.verified.sum()) / self.sound.sampling_frequency


def read_speech(archive: ZipFile, segment: Segment) -> parselmouth.Sound:
    rate, data = avid.read_wav(archive, segment.member, 1)
    return parselmouth.Sound(avid.float_samples(data[0]), sampling_frequency=rate)


def locate_sentence(
    segment: Segment, sound: parselmouth.Sound, raw: np.ndarray, coarse: np.ndarray
) -> Located:
    start, end, verified = avid.locate(
        raw, coarse, sound.values[0].astype(np.float32), int(sound.sampling_frequency)
    )
    return Located(segment, sound, start, end, verified)


def sentence_result(found: Located, egg: np.ndarray, delay_s: float) -> avid_report.PitchRow:
    track = extract_pitch_frame_track(preprocess_audio(found.sound), time_step=F0_HOP_S)
    padding = round(EGG_CONTEXT_S * ORIGINAL_RATE_HZ)
    left = max(0, found.start - padding)
    query = track.times_s + (found.start - left) / ORIGINAL_RATE_HZ - delay_s
    reference = egg_f0.egg_reference(
        avid.float_samples(egg[left : found.end + padding]), ORIGINAL_RATE_HZ, query
    )
    aligned = found.aligned(track.times_s)
    return avid_report.PitchRow(
        found.segment,
        np.where(aligned, reference.f0_hz, np.nan),
        track.frequencies_hz,
        found.start,
        found.end,
        int((~aligned).sum()),
    )


def score_session(
    located: list[Located], raw: np.ndarray, mic: int
) -> tuple[list[avid_report.PitchRow], dict[str, object]]:
    egg = raw[1 - mic]
    delays = []
    for found in located:
        samples = slice(found.start, found.end)
        closures = egg_f0.closure_instants(avid.float_samples(egg[samples]), ORIGINAL_RATE_HZ)
        speech = avid.float_samples(raw[mic, samples])
        delays.append(acoustic_delay(speech, closures[found.aligned(closures)], ORIGINAL_RATE_HZ))
    valid = [delay for delay in delays if delay is not None]
    if not valid:
        raise ValueError(f"No usable acoustic delay estimates for {located[0].segment}")
    low, median, high = np.percentile(valid, [25, 50, 75]).tolist()
    rows = [sentence_result(found, egg, median) for found in located]
    return rows, {
        "sentence_delay_count": len(valid),
        "delay_ms": 1000 * median,
        "delay_iqr_ms": [1000 * low, 1000 * high],
        "delay_boundary_count": sum(
            round(delay * ORIGINAL_RATE_HZ) in {0, round(DELAY_SEARCH_S[1] * ORIGINAL_RATE_HZ)}
            for delay in valid
        ),
        "minimum_verified_s": min(row.matched_s for row in located),
    }


def reject_overlaps(original: str, selected: list[Located], accepted: list[Located]) -> None:
    """Add ``accepted`` to the cuts already selected in ``original``; no two may share audio."""
    selected.extend(accepted)
    ordered = sorted(selected, key=lambda row: row.start)
    for first, second in pairwise(ordered):
        if first.end > second.start:
            raise ValueError(
                f"Overlapping AVID cuts in {original}: {first.segment.filename} "
                f"[{first.start}, {first.end}) and {second.segment.filename} "
                f"[{second.start}, {second.end})"
            )


def speaker_pitch(
    archive: ZipFile, originals: list[str], sentences: list[Segment]
) -> tuple[list[avid_report.PitchRow], list[dict[str, object]]]:
    clips = {segment: read_speech(archive, segment) for segment in sentences}
    anchors = [row for row in sentences if row.number <= 3 and row.intensity == "normal"]
    candidates: dict[int, list[tuple[float, str, int, np.ndarray, np.ndarray, int]]] = {
        1: [],
        2: [],
    }
    for name in originals:
        _, raw = avid.read_wav(archive, name, 2)
        for mic in (0, 1):
            coarse = avid.resample(
                avid.float_samples(raw[mic]), ORIGINAL_RATE_HZ, avid.SEARCH_RATE_HZ
            )
            verified = []
            for anchor in anchors:
                found = locate_sentence(anchor, clips[anchor], raw[mic], coarse)
                if found.matched_s >= avid.MIN_MATCH_SECONDS:
                    verified.append(found)
            first, second = (
                [row.start for row in verified if row.segment.session == session]
                for session in (1, 2)
            )
            if min(len(first), len(second)) < 2:
                continue
            earlier, later = np.median(first), np.median(second)
            # A whole second is on both sample grids, preserving the resampling phase.
            split_s = round(float(earlier + later) / (2 * ORIGINAL_RATE_HZ))
            split = split_s * ORIGINAL_RATE_HZ
            if not earlier < split < later:
                continue
            for session in (1, 2):
                score = sum(
                    row.matched_s
                    for row in verified
                    if row.segment.session == session
                    and (row.end <= split if session == 1 else row.start >= split)
                )
                candidates[session].append((score, name, mic, raw, coarse, split_s))

    pitch = []
    audits = []
    selected: dict[str, list[Located]] = {}
    for session in (1, 2):
        segments = [row for row in sentences if row.session == session]
        ranked = sorted(candidates[session], key=lambda item: -item[0])
        if not ranked:
            raise ValueError(f"No ordered AVID session anchors for {segments[0]}")
        score, name, mic, raw, coarse, split_s = ranked[0]
        runner_up = ranked[1][0] if len(ranked) > 1 else 0.0
        if score < avid.MIN_MATCH_SECONDS or score - runner_up < 0.05:
            raise ValueError(
                f"Ambiguous AVID original/channel for {segments[0]}: {score}, {runner_up}"
            )
        split = split_s * ORIGINAL_RATE_HZ
        left, right = (0, split) if session == 1 else (split, raw.shape[1])
        coarse_split = split_s * avid.SEARCH_RATE_HZ
        raw_window = raw[mic, left:right]
        coarse_window = coarse[:coarse_split] if session == 1 else coarse[coarse_split:]
        matches = []
        for row in segments:
            found = locate_sentence(row, clips[row], raw_window, coarse_window)
            matches.append(replace(found, start=found.start + left, end=found.end + left))
        accepted = [row for row in matches if row.matched_s >= avid.MIN_MATCH_SECONDS]
        reject_overlaps(name, selected.setdefault(name, []), accepted)
        rows, audit = score_session(accepted, raw, mic)
        pitch.extend(rows)
        audits.append(
            {
                **audit,
                "speaker": segments[0].speaker,
                "sex": segments[0].sex,
                "session": session,
                "original_member": name,
                "microphone_channel": mic + 1,
                "egg_channel": 2 - mic,
                "search_interval_samples": [left, right],
                "anchor_verified_s": score,
                "next_anchor_verified_s": runner_up,
                "rejected_matches": {
                    row.segment.filename: row.matched_s
                    for row in matches
                    if row.matched_s < avid.MIN_MATCH_SECONDS
                },
            }
        )
    return pitch, audits


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ARTIFACTS_DIR / "avid")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    started = monotonic()
    pitch, paragraphs, audits = [], [], []
    with ZipFile(
        download_archive(avid.ARCHIVE, max_bytes=avid.ARCHIVE_SIZE_BYTES)
    ) as archive:
        selection = avid.select_segments(
            row
            for name in avid.LABEL_FILES
            for row in avid.parse_labels(archive.read(name).decode("utf-8-sig").splitlines())
        )
        originals = avid.originals_by_speaker(archive.namelist())
        for speaker, segments in selection.items():
            logger.info("Scoring AVID speaker %s", speaker)
            sentences = [row for row in segments if row.task == "sen"]
            rows, speaker_audit = speaker_pitch(archive, originals[speaker], sentences)
            pitch.extend(rows)
            audits.extend(speaker_audit)
            for row in (segment for segment in segments if segment.task == "para"):
                result = analyze_sound(read_speech(archive, row), file_path=row.filename)
                quality = result.voice_quality
                dispersion = result.formants.formant_dispersion_hz
                cpps = quality.cpps_db if quality else None
                h1_h2 = quality.corrected_h1_h2_db if quality else None
                paragraphs.append(avid_report.ParagraphRow(row, dispersion, cpps, h1_h2))

    write_json(args.out / "sessions.json", audits)
    write_json(
        args.out / "rows.json",
        {
            "archive": asdict(avid.ARCHIVE),
            "egg": egg_f0.egg_f0_parameters(),
            "wall_seconds": round(monotonic() - started, 2),
            "pitch": [
                {
                    **asdict(row.segment),
                    "start_sample": row.start,
                    "end_sample": row.end,
                    "alignment_masked_frames": row.alignment_masked_frames,
                    "metrics": score_masked_reference(row.reference, row.estimated)
                    if np.isfinite(row.reference).any()
                    else {"masked_frames": int(row.reference.size)},
                }
                for row in pitch
            ],
            "paragraphs": [asdict(row) for row in paragraphs],
        },
    )
    (args.out / "summary.md").write_text(avid_report.render(pitch, paragraphs))


if __name__ == "__main__":
    main()
