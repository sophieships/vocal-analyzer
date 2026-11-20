from __future__ import annotations

import hashlib
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from benchmarks import transfer
from benchmarks.validation import avid, avid_report

HEADER = "Filename,Speaker_ID,Intensity_category_label,Gender,L_eqZF"


def test_parse_avid_labels_preserves_filename_and_effort() -> None:
    sentence, paragraph = avid.parse_labels(
        [
            HEADER,
            "sp3_s2_sen4_loud 2.wav,3,loud,Female,87.3",
            "sp3_s1_para1_veryloud.wav,3,veryloud,Female,93.1",
        ]
    )

    assert sentence == avid.Segment("sp3_s2_sen4_loud 2.wav", 3, "female", 2, "sen", 4, "loud")
    assert sentence.member == "AVID/Repository 2/SENT/sp3_s2_sen4_loud 2.wav"
    assert paragraph.member == "AVID/Repository 2/PARA/sp3_s1_para1_veryloud.wav"


@pytest.mark.parametrize(
    "row",
    [
        "sp3_s2_sen4_loud.wav,9,loud,Female,87.3",
        "sp3_s2_sen4_loud.wav,3,normal,Female,87.3",
        "../sp3_s2_sen4_loud.wav,3,loud,Female,87.3",
        "sp3_s2_sen26_loud.wav,3,loud,Female,87.3",
    ],
)
def test_parse_avid_rejects_invalid_identity(row: str) -> None:
    with pytest.raises(ValueError, match="AVID"):
        avid.parse_labels([HEADER, row])


def test_selection_pairs_same_text_at_all_efforts_in_each_session() -> None:
    labels = [HEADER]
    for speaker, sex in [(1, "Female"), (2, "Male")]:
        tasks = [(session, f"sen{n}") for session in (1, 2) for n in range(1, 6)]
        for session, task in [*tasks, (1, "para1")]:
            for effort in ("soft", "normal", "loud", "veryloud"):
                labels.append(
                    f"sp{speaker}_s{session}_{task}_{effort}.wav,{speaker},{effort},{sex},80"
                )
    labels.extend(["sp4_s2_sen4_loud.wav,4,loud,Male,80", "sp4_s2_sen4_loud 2.wav,4,loud,Male,80"])
    segments = avid.parse_labels(labels)
    selected = avid.select_segments(reversed(segments), 1)
    assert list(selected) == [1, 2]
    assert len(selected[1]) == len(selected[2]) == 44
    assert [row.task for row in selected[1][-4:]] == ["para"] * 4
    assert sum(row.session == 2 for row in selected[1]) == 20
    with pytest.raises(ValueError, match="Duplicate"):
        avid.select_segments([*segments, segments[0]], 1)


@pytest.mark.parametrize("clip_rate", [16_000, 44_100])
def test_locate_preserves_released_cut_after_gain_and_polarity_change(clip_rate: int) -> None:
    rate = avid.ORIGINAL_RATE_HZ
    original = np.random.default_rng(1366).normal(0, 0.02, size=rate * 4).astype(np.float32)
    start = 75_069
    end = start + rate
    original[start:end] *= 2
    clip = -0.4 * avid.resample(original[start:end], rate, clip_rate)
    coarse = avid.resample(original, rate, avid.SEARCH_RATE_HZ)

    found_start, found_end, verified = avid.locate(original, coarse, clip, clip_rate)
    assert found_start == pytest.approx(start, abs=2)
    assert found_end == pytest.approx(end, abs=2)
    assert verified.mean() > 0.9


def test_locate_masks_the_unmatched_part_of_a_published_cut() -> None:
    rate = avid.ORIGINAL_RATE_HZ
    rng = np.random.default_rng(1366)
    original = rng.normal(0, 0.02, size=3 * rate).astype(np.float32)
    start = rate
    clip = original[start : start + rate].copy()
    clip[rate // 2 :] = rng.normal(0, 0.02, size=rate - rate // 2)
    coarse = avid.resample(original, rate, avid.SEARCH_RATE_HZ)

    found_start, end, verified = avid.locate(original, coarse, clip, rate)
    assert (found_start, end) == (start, start + rate)
    assert np.all(verified[: rate // 4])
    assert not np.any(verified[-(rate // 4) :])


def test_archive_cold_cache_and_size_limit(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    source = tmp_path / "source.zip"
    content = b"handwritten download fixture"
    source.write_bytes(content)
    cache = tmp_path / "downloads"
    monkeypatch.setattr(avid, "DOWNLOADS_DIR", cache)
    monkeypatch.setattr(avid, "ARCHIVE_SIZE_BYTES", len(content))
    monkeypatch.setattr(
        avid,
        "ARCHIVE",
        replace(
            avid.ARCHIVE,
            url=source.as_uri(),
            expected_digest=hashlib.sha256(content).hexdigest(),
        ),
    )

    cached = avid.cache_archive()
    assert cached.read_bytes() == content
    source.unlink()
    assert avid.cache_archive().read_bytes() == content
    monkeypatch.setattr(avid, "ARCHIVE_SIZE_BYTES", len(content) - 1)
    with pytest.raises(ValueError, match="bytes"):
        avid.cache_archive()
    cached.unlink()
    source.write_bytes(content)
    monkeypatch.setattr(transfer, "ARCHIVE_DOWNLOAD_ATTEMPTS", 1)
    with pytest.raises(RuntimeError, match="Archive body exceeds"):
        avid.cache_archive()
    assert list(cache.iterdir()) == []


def test_metric_deltas_drop_only_missing_metric_pairs() -> None:
    segment = avid.Segment("test.wav", 1, "female", 1, "para", 1, "normal")
    rows = [
        avid_report.ParagraphRow(segment, 1200.0, 5.0, None),
        avid_report.ParagraphRow(replace(segment, intensity="loud"), 1250.0, 7.0, 3.0),
        avid_report.ParagraphRow(replace(segment, speaker=2), 1300.0, 9.0, 2.0),
        avid_report.ParagraphRow(replace(segment, speaker=2, intensity="loud"), 1250.0, 13.0, 3.0),
    ]
    assert avid_report.paired_deltas(rows, "loud", 0) == [50.0, -50.0]
    assert avid_report.paired_deltas(rows, "loud", 1) == [2.0, 4.0]
    assert avid_report.paired_deltas(rows, "loud", 2) == [1.0]
    assert avid_report.bootstrap([2.0, 4.0]) == (2.0, 4.0)


def test_pitch_pool_uses_reference_masks_and_shared_metrics() -> None:
    segment = avid.Segment("test.wav", 1, "female", 1, "sen", 1, "loud")
    row = avid_report.PitchRow(
        segment,
        np.array([260.0, 260.0, 0.0, np.nan]),
        np.array([130.0, 263.0, 0.0, 150.0]),
        0,
        100,
        1,
    )
    assert avid_report.pitch_line("female loud", [row]) == (
        "| female loud | 1 | 1 | 4 | 3 | 2 | 50.00 | 3.00 | 100.00 |"
    )
    assert avid_report.pitch_cells([row])[-2][1] == [row]
