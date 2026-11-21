from __future__ import annotations

import io
import json
import zipfile
from collections import Counter
from copy import deepcopy
from pathlib import Path
from typing import ClassVar

import numpy as np
import parselmouth
import pytest

from benchmarks import archive_members, download, normalize, range_reader
from benchmarks.models import SuiteManifest
from benchmarks.validation import vctk, vctk_report

HEADER = "ID AGE GENDER ACCENTS REGION COMMENTS\n"


def _manifest(entry):
    return SuiteManifest(
        name=vctk.SUITE,
        version=vctk.VERSION,
        archives={vctk.ARCHIVE.key: vctk.ARCHIVE},
        entries=(entry,),
    )


@pytest.fixture
def sentence_archive(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    entry = vctk._entry(vctk.Speaker("p1", 25, "F", "Welsh"), "027", (27,))
    manifest = _manifest(entry)
    raw_clip = tmp_path / "source.flac"
    parselmouth.Sound(np.zeros(24_000), sampling_frequency=48_000).save(
        str(raw_clip), parselmouth.SoundFileFormat.FLAC
    )
    archive_bytes = io.BytesIO()
    with zipfile.ZipFile(archive_bytes, "w") as archive:
        archive.write(raw_clip, "wav48_silence_trimmed/p1/p1_027_mic1.flac")
        archive.write(raw_clip, "wav48_silence_trimmed/p1/p1_028_mic1.flac")
    monkeypatch.setattr(vctk, "_zip_index", lambda _url: b"fixture index")
    monkeypatch.setattr(
        vctk, "RangeReader", lambda *args, **kwargs: io.BytesIO(archive_bytes.getvalue())
    )
    monkeypatch.setattr(archive_members, "CORPUS_DIR", tmp_path / "raw-cache")
    monkeypatch.setattr(normalize, "NORMALIZED_DIR", tmp_path / "normalized-cache")
    monkeypatch.setattr(normalize, "ensure_layout", lambda: None)
    return manifest, entry, raw_clip.read_bytes()


@pytest.mark.parametrize("batch", [False, True])
def test_vctk_refetches_a_substituted_raw_cache_file(sentence_archive, batch: bool) -> None:
    manifest, entry, source_bytes = sentence_archive

    def materialize():
        if batch:
            return Path(download.materialize_manifest(manifest)[entry.entry_id])
        return download.materialize_entry(manifest, entry)

    raw = materialize()
    raw.write_bytes(b"substituted cache file")
    assert materialize().read_bytes() == source_bytes


def test_vctk_rebuilds_a_substituted_normalized_cache_file(sentence_archive) -> None:
    manifest, entry, _ = sentence_archive
    raw = download.materialize_entry(manifest, entry)
    wav = normalize.normalize_entry(manifest, entry, raw)
    expected = wav.read_bytes()
    parselmouth.Sound(np.zeros(6000), sampling_frequency=16_000).save(
        str(wav), parselmouth.SoundFileFormat.WAV_32
    )
    assert normalize.normalize_entry(manifest, entry, raw).read_bytes() == expected


def _swap_on_publish(monkeypatch, target: Path, replacement: bytes) -> None:
    replace = Path.replace

    def swap(source, destination):
        published = replace(source, destination)
        if published == target:
            substitute = target.with_suffix(".substitute")
            substitute.write_bytes(replacement)
            replace(substitute, target)
        return published

    monkeypatch.setattr(Path, "replace", swap)


@pytest.mark.parametrize("rainbow", [False, True])
def test_vctk_raw_receipt_does_not_attest_audio_swapped_on_publish(
    sentence_archive,
    monkeypatch: pytest.MonkeyPatch,
    rainbow: bool,
) -> None:
    manifest, entry, _ = sentence_archive
    if rainbow:
        entry = vctk._entry(vctk.Speaker("p1", 25, "F", "Welsh"), "rainbow", (27, 28))
        manifest = _manifest(entry)
    target = download.materialize_entry(manifest, entry)
    expected = target.read_bytes()
    replacement = b"replacement raw cache file"
    with monkeypatch.context() as patch:
        _swap_on_publish(patch, target, replacement)
        assert download.materialize_entry(manifest, entry, force=True).read_bytes() == replacement
    assert download.materialize_entry(manifest, entry).read_bytes() == expected


def test_vctk_normalized_receipt_does_not_attest_audio_swapped_on_publish(
    sentence_archive,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    manifest, entry, _ = sentence_archive
    raw = download.materialize_entry(manifest, entry)
    target = normalize.normalize_entry(manifest, entry, raw)
    expected = target.read_bytes()
    replacement = b"replacement normalized cache file"
    with monkeypatch.context() as patch:
        _swap_on_publish(patch, target, replacement)
        assert (
            normalize.normalize_entry(manifest, entry, raw, force=True).read_bytes() == replacement
        )
    assert normalize.normalize_entry(manifest, entry, raw).read_bytes() == expected


@pytest.fixture
def successful_row():
    entry = vctk._entry(vctk.Speaker("p1", 25, "F", "Welsh"), "027", (27,))
    result = {
        "timestamp": "2026-01-01T00:00:00Z",
        "audio_info": {
            "duration_seconds": 1.0,
            "sample_rate": 16_000,
            "num_channels": 1,
            "file_path": "fixture.wav",
        },
        "pitch": {
            "mean": 180.0,
            "median": 178.0,
            "min": 151.0,
            "max": 210.0,
            "std_dev": 12.0,
            "range": 59.0,
            "percentage_voiced": 0.8,
            "p5_hz": 159.0,
            "p95_hz": 201.0,
            "iqr_hz": 18.0,
        },
        "formants": {
            "per_vowel": {
                "aggregate": {"f1_median": 500.0, "f2_median": 1500.0, "f3_median": 2500.0},
                "evidence": {"segment_count": 10, "vowel_class_count": 3, "mean_stability": 0.6},
            },
        },
        "harmonicity": {"mean_hnr_db": 15.0},
    }
    return _manifest(entry), {
        "entry_id": entry.entry_id,
        "speaker_id": entry.speaker_id,
        "bucket": entry.bucket,
        "dataset": entry.dataset,
        "metadata": {
            "reference_source": deepcopy(entry.reference_source),
            "recording_conditions": deepcopy(entry.recording_conditions),
        },
        "result": result,
    }


@pytest.mark.parametrize(
    ("section", "field", "replacement"),
    [
        ("reference_source", "zip_index_sha256", "0" * 64),
        ("reference_source", "audio_members", ["wrong.flac"]),
        ("recording_conditions", "accent", "English"),
        ("recording_conditions", "sex", "M"),
    ],
)
def test_report_rejects_conflicting_source_metadata(
    successful_row,
    section: str,
    field: str,
    replacement,
) -> None:
    manifest, row = successful_row
    row["metadata"][section][field] = replacement
    with pytest.raises(ValueError, match="VCTK run provenance mismatch for vctk-p1-027"):
        vctk_report.continuity_rows(manifest, [row], [])


def test_report_exports_displayed_compound_parts_and_counts_missing(successful_row) -> None:
    manifest, row = successful_row
    parts = {
        "pitch.p5_hz": 159.0,
        "pitch.p95_hz": 201.0,
        "pitch.iqr_hz": 18.0,
        "formants.per_vowel.evidence.vowel_class_count": 3,
        "formants.per_vowel.evidence.mean_stability": 0.6,
    }
    [exported] = vctk_report.continuity_rows(manifest, [row], [])
    assert {key: exported.metrics[key] for key in parts} == parts

    del row["result"]["pitch"]["iqr_hz"]
    del row["result"]["formants"]["per_vowel"]["evidence"]["mean_stability"]
    [exported] = vctk_report.continuity_rows(manifest, [row], [])
    assert exported.metrics["pitch.iqr_hz"] is None
    assert exported.metrics["formants.per_vowel.evidence.mean_stability"] is None
    table = vctk_report.render([exported])
    assert "`pitch.iqr_hz` 1/1 (100.0%)" in table
    assert "`formants.per_vowel.evidence.mean_stability` 1/1 (100.0%)" in table


def test_parse_speakers_preserves_release_labels_and_ignores_trailing_fields() -> None:
    speakers = vctk.parse_speakers(
        HEADER + "p1\t21  F NorthernIrish  Northern Ireland\n\ns2   31 M Indian\n"
    )
    assert speakers == [
        vctk.Speaker("p1", 21, "F", "NorthernIrish"),
        vctk.Speaker("s2", 31, "M", "Indian"),
    ]


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("speaker,age,sex,accent\np1,23,F,English", "header"),
        (HEADER + "p1 23 F", "Incomplete"),
        (HEADER + "../p1 23 F English", "Invalid"),
        (HEADER + "p1 23 F English\np1 21 M Indian", "Duplicate"),
    ],
)
def test_parse_speakers_rejects_invalid_rows(text: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        vctk.parse_speakers(text)


def test_seats_go_to_cells_by_size_over_seats_plus_one_then_hash_order() -> None:
    def cell(accent: str, count: int) -> list[vctk.Speaker]:
        return [vctk.Speaker(f"{accent}{n}", 30, "F", accent) for n in range(1, count + 1)]

    chosen = vctk._sample_cells({"a": cell("a", 6), "b": cell("b", 3), "c": cell("c", 1)}, 6)

    # One seat each, then a 6/2 > b 3/2, a 6/3 > b 3/2, a 6/4 = b 3/2 (tie to a): a 4, b 1, c 1.
    # Within a cell, SHA-256 of "vctk-0.92-mic1-v1:<id>" orders a3, a4, a2, a6, a1, a5 and
    # b1, b3, b2 (worked out with shasum).
    assert [speaker.id for speaker in chosen] == ["a3", "a4", "a2", "a6", "b1", "c1"]


def test_select_entries_requires_paired_mic1_and_complete_rainbow() -> None:
    speakers = vctk.parse_speakers(
        HEADER + "p1 23 F English\np2 23 F Welsh\np3 23 F Welsh\np4 24 M English"
    )
    names = {
        name
        for speaker in speakers
        for number in range(6, 37)
        for name in (
            f"wav48_silence_trimmed/{speaker.id}/{speaker.id}_{number:03d}_mic1.flac",
            f"txt/{speaker.id}/{speaker.id}_{number:03d}.txt",
        )
    }
    names.remove("wav48_silence_trimmed/p2/p2_012_mic1.flac")
    names.add("wav48_silence_trimmed/p2/p2_012_mic2.flac")
    names.remove("txt/p3/p3_025.txt")
    names.remove("wav48_silence_trimmed/p3/p3_026_mic1.flac")

    entries = vctk.select_entries(speakers, names, {}, {"F": 2, "M": 1})

    assert Counter(entry.speaker_id for entry in entries) == {"p1": 11, "p3": 11, "p4": 11}
    welsh = [entry for entry in entries if entry.speaker_id == "p3"]
    assert [entry.entry_id for entry in welsh] == [
        "vctk-p3-rainbow",
        *(f"vctk-p3-{number:03d}" for number in range(27, 37)),
    ]
    assert welsh[0].reference_source["audio_members"] == [
        f"wav48_silence_trimmed/p3/p3_{number:03d}_mic1.flac" for number in range(6, 25)
    ]


def test_select_entries_drops_a_speaker_whose_rainbow_transcript_runs_past_its_sentence() -> None:
    speakers = vctk.parse_speakers(
        HEADER + "p1 23 F Irish\np2 23 F Irish\np3 23 F Irish\np4 23 F Irish\np5 23 F Irish"
    )
    names = {
        name
        for speaker in speakers
        for number in range(6, 37)
        for name in (
            vctk.audio_member(speaker.id, number),
            f"txt/{speaker.id}/{speaker.id}_{number:03d}.txt",
        )
    }
    transcripts = {
        "txt/p1/p1_024.txt": "Red and yellow, with no blue.",
        "txt/p2/p2_024.txt": "Red and yellow with no blue",
        # A word misread inside the sentence is still the sentence.
        "txt/p3/p3_024.txt": "Red and yellow, with little blue.",
        # Release text with another prompt joined after the sentence.
        "txt/p4/p4_024.txt": "Red and yellow, with no blue.It's nice to hear.",
        "txt/p5/p5_024.txt": "Well, red and yellow, with no blue.",
        "txt/p1/p1_023.txt": "Rain falls.",
        "txt/p4/p4_023.txt": "Rain falls.",
    }

    entries = vctk.select_entries(speakers, names, transcripts, {"F": 3, "M": 0})

    assert sorted({entry.speaker_id for entry in entries}) == ["p1", "p2", "p3"]


def test_rainbow_transcripts_are_cached_and_a_changed_cache_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archive_bytes = io.BytesIO()
    with zipfile.ZipFile(archive_bytes, "w") as archive:
        archive.writestr("txt/p1/p1_006.txt", "Rain falls.\n")
        archive.writestr("txt/p1/p1_025.txt", "Not a Rainbow clip.\n")
    monkeypatch.setattr(vctk, "_source_dir", lambda: tmp_path)
    monkeypatch.setattr(
        vctk, "RangeReader", lambda *args, **kwargs: io.BytesIO(archive_bytes.getvalue())
    )
    speakers = [vctk.Speaker("p1", 23, "F", "Irish")]
    names = {"txt/p1/p1_006.txt", "txt/p1/p1_025.txt"}

    assert vctk._rainbow_transcripts(b"", speakers, names) == {"txt/p1/p1_006.txt": "Rain falls.\n"}
    cache = tmp_path / "rainbow-transcripts.json"
    assert json.loads(cache.read_text()) == {"txt/p1/p1_006.txt": "Rain falls.\n"}

    cache.write_text(json.dumps({"txt/p1/p1_006.txt": "Snow falls.\n"}))
    with pytest.raises(ValueError, match="does not match the ZIP index"):
        vctk._rainbow_transcripts(b"", speakers, names)


def test_range_reader_uses_pinned_tail_and_rejects_a_substituted_range(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Response(io.BytesIO):
        status = 206
        headers: ClassVar[dict[str, str]] = {"Content-Range": "bytes 1-2/8"}

    requests = []

    def fake_urlopen(request, timeout):
        requests.append(request.get_header("Range"))
        return Response(b"cd")

    monkeypatch.setattr(range_reader.urllib.request, "urlopen", fake_urlopen)
    with range_reader.RangeReader("https://example.test/archive.zip", 8, tail=b"efgh") as source:
        source.seek(-4, io.SEEK_END)
        assert source.read() == b"efgh"
        assert requests == []
        source.seek(2)
        with pytest.raises(RuntimeError, match="expected 'bytes 2-3/8'"):
            source.read(2)
    assert requests == ["bytes=2-3"]


def _flac_header(rate: int, channels: int, bits: int) -> bytes:
    stream_info = ((rate << 44) | ((channels - 1) << 41) | ((bits - 1) << 36)).to_bytes(8, "big")
    return b"fLaC\x80\x00\x00\x22" + bytes(10) + stream_info + bytes(16)


def test_flac_requires_the_source_stream_format() -> None:
    payload = io.BytesIO()
    flac = _flac_header(48_000, 1, 16)
    with zipfile.ZipFile(payload, "w") as archive:
        archive.writestr("valid.flac", flac)
        archive.writestr("invalid.flac", b"not FLAC")
    with zipfile.ZipFile(payload) as archive:
        assert vctk._read_flac(archive, "valid.flac") == flac
        with pytest.raises(ValueError, match="STREAMINFO"):
            vctk._read_flac(archive, "invalid.flac")


@pytest.mark.parametrize(
    ("rate", "channels", "bits"), [(44_100, 1, 16), (48_000, 2, 16), (48_000, 1, 24)]
)
def test_flac_rejects_off_spec_stream_info(rate: int, channels: int, bits: int) -> None:
    payload = io.BytesIO()
    with zipfile.ZipFile(payload, "w") as archive:
        archive.writestr("off-spec.flac", _flac_header(rate, channels, bits))
    with (
        zipfile.ZipFile(payload) as archive,
        pytest.raises(ValueError, match=f"{rate} Hz, {channels} channels, {bits} bits"),
    ):
        vctk._read_flac(archive, "off-spec.flac")


def test_report_joins_failures_to_their_cells_and_does_not_turn_nulls_into_zero() -> None:
    entry = vctk._entry(vctk.Speaker("p1", 25, "F", "Welsh"), "027", (27,))
    manifest = _manifest(entry)
    failures = [{"entry_id": entry.entry_id, "error": "Unusable audio"}]

    rows = vctk_report.continuity_rows(manifest, [], failures)

    assert rows[0].metrics["f0"] is None
    assert rows[0].metrics["pitch.p5_hz"] is None
    assert rows[0].metrics["vtl_cm"] is None
    assert rows[0].warnings == []
    assert rows[0].error == "Unusable audio"
    report = vctk_report.render(rows)
    assert "| Welsh | F | 1 | 1 | 1/1 (100.0%) | 1/1 (100.0%) | - |" in report
    assert "Descriptive only (<5 speakers)" in report
    assert "| Vocal tract length | cm | F | sentence | 0 | 0 |" in report


@pytest.mark.parametrize("corridor", ["off", None])
def test_report_refuses_a_run_without_corridor_search(corridor: str | None) -> None:
    metadata = {"suite": "vctk-continuity", "baseline_version": "vctk-0.92-mic1-v1"}
    vctk_report.check_run_metadata({**metadata, "corridor": "on"})
    with pytest.raises(ValueError, match="--corridor on"):
        vctk_report.check_run_metadata({**metadata, "corridor": corridor})
