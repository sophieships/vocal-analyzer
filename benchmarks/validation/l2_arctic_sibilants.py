"""Measure sibilant detector coverage and paired moments on corrected L2-ARCTIC phones."""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from statistics import fmean, median

import numpy as np
import parselmouth
from scipy.stats import bootstrap

from vocal_analyzer.engine.alignment import parse_mfa_textgrid_words
from vocal_analyzer.engine.audio import load_audio, preprocess_audio
from vocal_analyzer.engine.pitch import extract_pitch
from vocal_analyzer.engine.sibilant_stage import extract_sibilant_moments_phone_gated
from vocal_analyzer.engine.sibilants import (
    FRAME_DURATION_S,
    HOP_DURATION_S,
    MOMENT_BAND_HIGH_HZ,
    MOMENT_BAND_LOW_HZ,
    detect_sibilant_candidate_frames,
    form_sibilant_segments,
    sibilant_frame_frequency_view,
    sibilant_spectral_moments,
)
from vocal_analyzer.models.timeline import PhoneSegment

SOURCE_RATE_HZ = 44_100
SPEAKERS = {
    speaker: (sex, language)
    for language, female, male in (
        ("Arabic", ("SKA", "ZHAA"), ("ABA", "YBAA")),
        ("Mandarin", ("LXC", "NCC"), ("BWC", "TXHC")),
        ("Hindi", ("SVBI", "TNI"), ("ASI", "RRBI")),
        ("Korean", ("HJK", "YDCK"), ("HKK", "YKWK")),
        ("Spanish", ("MBMPS", "NJS"), ("EBVS", "ERMS")),
        ("Vietnamese", ("PNV", "THV"), ("HQTV", "TLV")),
    )
    for sex, ids in (("female", female), ("male", male))
    for speaker in ids
}
PHONES = ("s", "z", "ʃ")
ARPABET_SIBILANTS = dict(zip(("S", "Z", "SH"), PHONES, strict=True))
OTHER_SIBILANTS = ("ZH", "CH", "JH")
MOMENT_NAMES = ("Center of gravity (Hz)", "Spread (Hz)", "Skewness", "Kurtosis")


@dataclass(frozen=True)
class TokenMoments:
    phone: str
    start: float
    end: float
    frames: int
    analysis: tuple[float, ...]
    native: tuple[float, ...]


@dataclass(frozen=True)
class Utterance:
    speaker: str
    utterance: str
    sex: str
    first_language: str
    reference_tokens: dict[str, int]
    reference_frames: dict[str, int]
    detected_frames: dict[str, int]
    has_gated_output: bool
    moments: list[TokenMoments]


@dataclass(frozen=True)
class Coverage:
    group: str
    speakers: int
    utterances: int
    missing_outputs: int
    reference_tokens: dict[str, int]
    reference_frames: dict[str, int]
    detected_frames: dict[str, int]
    precision: float | None
    recall: float | None


@dataclass(frozen=True)
class MomentComparison:
    group: str
    phone: str
    moment: str
    speakers: int
    tokens: int
    analysis: float | None
    native: float | None
    delta: float | None
    interval: tuple[float, float] | None


def read_phones(path: Path) -> list[PhoneSegment]:
    """Use the perceived phone in substitutions and insertions."""
    phones = []
    for interval in parse_mfa_textgrid_words(path, tier_names=("phones",)):
        parts = [part.strip().upper() for part in interval.text.split(",")]
        label = parts[0]
        if len(parts) > 1:
            _, label, edit = parts
            if edit == "D":
                continue
            if edit not in {"S", "A"}:
                raise ValueError(f"Unknown phone edit {edit!r} in {path}")
        label = "".join(ch for ch in label if ch.isalpha())
        if label in {"ERR", "SIL", "SP"} or interval.end <= interval.start:
            continue
        phones.append(
            PhoneSegment(ARPABET_SIBILANTS.get(label, label), interval.start, interval.end)
        )
    return phones


def reference_moments(
    phone: PhoneSegment,
    source: parselmouth.Sound,
    analysis: parselmouth.Sound,
    starts: np.ndarray,
    width: int,
) -> TokenMoments | None:
    """Pair windows inside a reference phone before aggregating each band's moments."""
    source_rate = source.sampling_frequency
    rate = analysis.sampling_frequency
    source_width = round(FRAME_DURATION_S * source_rate)
    paired = []
    for start in starts:
        native_start = round(start * source_rate / rate)
        if (
            native_start / source_rate < phone.start
            or (native_start + source_width) / source_rate > phone.end
        ):
            continue
        native_view = sibilant_frame_frequency_view(
            source.values[0, native_start : native_start + source_width], source_rate
        )
        analysis_view = sibilant_frame_frequency_view(
            analysis.values[0, start : start + width], rate
        )
        if native_view is None or analysis_view is None:
            continue
        native = sibilant_spectral_moments(*native_view, 0.0, source_rate / 2)
        product = sibilant_spectral_moments(*analysis_view, MOMENT_BAND_LOW_HZ, MOMENT_BAND_HIGH_HZ)
        if product is not None and native is not None:
            paired.append((product, native))
    if not paired:
        return None
    product_values, native_values = zip(*paired, strict=True)
    return TokenMoments(
        phone.label,
        phone.start,
        phone.end,
        len(paired),
        tuple(median(values) for values in zip(*product_values, strict=True)),
        tuple(median(values) for values in zip(*native_values, strict=True)),
    )


def measure_utterance(grid: Path) -> Utterance:
    speaker_dir = grid.parent.parent
    sex, language = SPEAKERS[speaker_dir.name]
    source = load_audio(speaker_dir / "wav" / grid.with_suffix(".wav").name)
    if source.sampling_frequency != SOURCE_RATE_HZ:
        raise ValueError(f"Expected {SOURCE_RATE_HZ} Hz source audio for {grid.stem}")
    phones = read_phones(grid)
    analysis = preprocess_audio(source)
    _, voiced = extract_pitch(analysis)
    gated = extract_sibilant_moments_phone_gated(analysis, voiced, phones)
    segments = form_sibilant_segments(detect_sibilant_candidate_frames(analysis, voiced))

    rate = analysis.sampling_frequency
    width = round(FRAME_DURATION_S * rate)
    hop = round(HOP_DURATION_S * rate)
    starts = np.arange(0, analysis.n_samples - width + 1, hop)
    centers = (starts + width / 2) / rate
    detected = {round(frame.start_time * rate) for segment in segments for frame in segment.frames}
    reference_frames: Counter[str] = Counter()
    detected_frames: Counter[str] = Counter()
    moments = []
    for phone in phones:
        family = phone.label
        if family not in PHONES:
            family = "other_sibilants" if family in OTHER_SIBILANTS else "non_sibilants"
        in_phone = starts[(centers >= phone.start) & (centers < phone.end)]
        reference_frames[family] += len(in_phone)
        detected_frames[family] += sum(start in detected for start in in_phone)
        if family not in PHONES:
            continue
        inside = in_phone[
            (in_phone / rate >= phone.start) & ((in_phone + width) / rate <= phone.end)
        ]
        paired = reference_moments(phone, source, analysis, inside, width)
        if paired is not None:
            moments.append(paired)

    return Utterance(
        speaker_dir.name,
        grid.stem,
        sex,
        language,
        dict(Counter(phone.label for phone in phones if phone.label in PHONES)),
        dict(reference_frames),
        dict(detected_frames),
        gated.result is not None,
        moments,
    )


def summarize_coverage(group: str, rows: Sequence[Utterance]) -> Coverage:
    reference_tokens: Counter[str] = Counter()
    reference_frames: Counter[str] = Counter()
    detected_frames: Counter[str] = Counter()
    for row in rows:
        reference_tokens.update(row.reference_tokens)
        reference_frames.update(row.reference_frames)
        detected_frames.update(row.detected_frames)
    true_positives = detected_frames["s"] + detected_frames["z"]
    detected = detected_frames.total()
    reference = reference_frames["s"] + reference_frames["z"]
    return Coverage(
        group,
        len({row.speaker for row in rows}),
        len(rows),
        sum(not row.has_gated_output for row in rows),
        dict(reference_tokens),
        dict(reference_frames),
        dict(detected_frames),
        true_positives / detected if detected else None,
        true_positives / reference if reference else None,
    )


def compare_moments(group: str, rows: Sequence[Utterance]) -> list[MomentComparison]:
    comparisons = []
    for phone in PHONES:
        by_speaker: dict[str, list[TokenMoments]] = defaultdict(list)
        for row in rows:
            by_speaker[row.speaker].extend(token for token in row.moments if token.phone == phone)
        samples = [tokens for tokens in by_speaker.values() if tokens]
        for index, name in enumerate(MOMENT_NAMES):
            analysis = [fmean(token.analysis[index] for token in tokens) for tokens in samples]
            native = [fmean(token.native[index] for token in tokens) for tokens in samples]
            deltas = np.asarray(native) - np.asarray(analysis)
            interval = None
            if len(samples) >= 2:
                bounds = bootstrap(
                    (deltas,),
                    np.mean,
                    method="percentile",
                    n_resamples=2000,
                    random_state=np.random.default_rng(0),
                ).confidence_interval
                interval = (float(bounds.low), float(bounds.high))
            comparisons.append(
                MomentComparison(
                    group,
                    phone,
                    name,
                    len(samples),
                    sum(map(len, samples)),
                    fmean(analysis) if samples else None,
                    fmean(native) if samples else None,
                    fmean(deltas) if samples else None,
                    interval,
                )
            )
    return comparisons


def format_value(value: float | None, spec: str) -> str:
    return "—" if value is None else format(value, spec)


def write_markdown(
    path: Path, coverage: Sequence[Coverage], moments: Sequence[MomentComparison]
) -> None:
    lines = [
        "# L2-ARCTIC sibilant diagnostics",
        "",
        "## /s, z/ detector coverage on corrected speech",
        "",
        "Phone columns show detected frames over annotated frames. Missing output counts "
        "utterances where the phone-gated product path returns no /s, z/ measurement.",
        "",
        "| Group | Speakers | Utterances | Precision | Recall | /s/ | /z/ | /ʃ/ diagnostic | "
        "Other sibilants | Non-sibilants | Missing output |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in coverage:
        phones = " | ".join(
            f"{row.detected_frames.get(phone, 0)}/{row.reference_frames.get(phone, 0)}"
            for phone in (*PHONES, "other_sibilants", "non_sibilants")
        )
        lines.append(
            f"| {row.group} | {row.speakers} | {row.utterances} | "
            f"{format_value(row.precision, '.1%')} | {format_value(row.recall, '.1%')} | "
            f"{phones} | {row.missing_outputs}/{row.utterances} |"
        )
    lines.extend(
        [
            "",
            "## Paired moments on the same annotated windows",
            "",
            "The delta is native full-band minus 16 kHz (1-8 kHz). Each speaker has equal "
            "weight. The 95% interval resamples speakers.",
            "",
            "| Group | Phone | Moment | Speakers | Tokens | 16 kHz | Native | Delta | "
            "95% interval |",
            "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- |",
        ]
    )
    for cell in moments:
        phone = "/ʃ/ diagnostic" if cell.phone == "ʃ" else f"/{cell.phone}/"
        interval = (
            "—" if cell.interval is None else f"[{cell.interval[0]:.3f}, {cell.interval[1]:.3f}]"
        )
        lines.append(
            f"| {cell.group} | {phone} | {cell.moment} | {cell.speakers} | {cell.tokens} | "
            f"{format_value(cell.analysis, '.3f')} | {format_value(cell.native, '.3f')} | "
            f"{format_value(cell.delta, '+.3f')} | {interval} |"
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def run(corpus: Path, out: Path) -> None:
    grids = sorted(corpus.glob("*/annotation/*.TextGrid"))
    if not grids:
        raise ValueError("No corrected speaker annotations found under the L2-ARCTIC directory")
    rows = [measure_utterance(grid) for grid in grids]
    groups: dict[str, list[Utterance]] = defaultdict(list)
    groups["All"] = rows
    for row in rows:
        groups[row.sex].append(row)
        groups[row.first_language].append(row)
    coverage = [summarize_coverage(group, members) for group, members in groups.items()]
    moments = [
        cell for group, members in groups.items() for cell in compare_moments(group, members)
    ]
    report = {
        "coverage": [asdict(row) for row in coverage],
        "moments": [asdict(row) for row in moments],
        "utterances": [asdict(row) for row in rows],
    }
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    write_markdown(out / "report.md", coverage, moments)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path, help="Extracted L2-ARCTIC speaker directories")
    parser.add_argument("out", type=Path, help="Directory for the diagnostic reports")
    args = parser.parse_args()
    run(args.corpus, args.out)


if __name__ == "__main__":
    main()
