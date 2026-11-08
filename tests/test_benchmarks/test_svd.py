from __future__ import annotations

import hashlib
import http.client
import io
import json
import struct
import zipfile
import zlib
from pathlib import Path

import numpy as np
import parselmouth
import pytest

from benchmarks.models import ArchiveSpec
from benchmarks.validation import csl, egg_f0, svd, svd_reference

RATE = 50_000


def csl_bytes(samples: np.ndarray, rate: int = 50_000) -> bytes:
    """A mono Kay CSL file laid out as SVD's are: FORMDS16, size, HEDR (32 bytes), SDA_."""
    data = np.asarray(samples, dtype="<i2").tobytes()
    header = b"Nov 19 11:53:15 1998" + struct.pack("<iihh", rate, len(samples), 0, 0)
    chunks = b"HEDR" + struct.pack("<I", 32) + header
    chunks += b"SDA_" + struct.pack("<I", len(data)) + data
    return b"FORMDS16" + struct.pack("<I", len(chunks)) + chunks


def test_read_csl_returns_the_samples_and_rate() -> None:
    samples, rate = csl.read_csl(csl_bytes(np.array([1, -2, 32767])))

    assert rate == 50_000
    assert samples.tolist() == [1, -2, 32767]


def test_read_csl_rejects_other_containers() -> None:
    with pytest.raises(ValueError, match="FORMDS16"):
        csl.read_csl(b"RIFF\x00\x00\x00\x00WAVE")


def test_csl_duration_reads_the_rate_from_the_head_and_the_length_from_the_size() -> None:
    head = csl_bytes(np.zeros(4, dtype=int))[:60]

    assert csl.duration_s(head, 60 + 2 * 49_999) == 0.99998
    assert csl.duration_s(head, 60 + 2 * 50_001) == 1.00002


def test_age_band_counts_completed_years() -> None:
    assert svd.age_band("2000-06-15", "1982-06-16") == "under-18"
    assert svd.age_band("2000-06-16", "1982-06-16") == "18-29"
    assert svd.age_band("2000-01-01", "1940-01-01") == "60-plus"


def test_audit_pairs_reports_partners_that_are_missing() -> None:
    names = [
        "1/vowels/1-a_h.nsp",
        "1/vowels/1-a_h-egg.egg",
        "1/vowels/1-i_h.nsp",
        "2/vowels/2-u_h-egg.egg",
        "overview.csv",
    ]

    assert svd.audit_pairs(names) == {
        "speech_files": 2,
        "egg_files": 2,
        "speech_without_egg": 1,
        "egg_without_speech": 1,
    }


def _overview(session: str, speaker: str, sex: str, born: str, kind: str = "n") -> dict[str, str]:
    return {
        "AufnahmeID": session,
        "AufnahmeTyp": kind,
        "AufnahmeDatum": "2000-01-01",
        "Diagnose": "",
        "SprecherID": speaker,
        "Geburtsdatum": born,
        "Geschlecht": sex,
        "Pathologien": "",
    }


def _members(*sessions: str) -> dict[str, zipfile.ZipInfo]:
    return {
        name: zipfile.ZipInfo(name)
        for session in sessions
        for task in svd.TASKS
        for name in svd.member_names(session, task)
    }


def test_select_sessions_balances_cells_and_keeps_one_session_per_speaker() -> None:
    members = _members("104", "108", "135", "200", "201")
    del members["200/vowels/200-u_lhl-egg.egg"]
    overview = [
        _overview("104", "s1", "w", "1975-01-01"),  # women 18-29
        _overview("108", "s2", "w", "1976-01-01"),  # women 18-29
        _overview("135", "s3", "m", "1930-01-01"),  # men 60-plus
        _overview("140", "s3", "m", "1930-01-01"),  # same speaker, later session, no files
        _overview("200", "s4", "m", "1950-01-01"),  # one EGG file missing
        _overview("201", "s5", "w", "1975-01-01", kind="p"),  # pathological
    ]

    chosen = svd.select_sessions(overview, members, per_cell=1)

    # The fixed hash puts session 108 (2b4eeb...) ahead of 104 (553839...).
    assert chosen == [
        {"session": "108", "sex": "female", "age_band": "18-29"},
        {"session": "135", "sex": "male", "age_band": "60-plus"},
    ]


def _archive(tmp_path: Path, members: dict[str, bytes]) -> Path:
    path = tmp_path / "healthy.zip"
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, payload in members.items():
            archive.writestr(name, payload)
    return path


def test_range_reader_reads_a_member_through_byte_ranges(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = _archive(tmp_path, {"a/b.txt": b"hello " * 1000}).read_bytes()
    requested: list[str] = []

    class Response(io.BytesIO):
        status = 206

    def fake_urlopen(request: object, timeout: float) -> Response:
        header = request.get_header("Range")  # type: ignore[attr-defined]
        requested.append(header)
        start, end = (int(v) for v in header.removeprefix("bytes=").split("-"))
        return Response(payload[start : end + 1])

    monkeypatch.setattr(svd.urllib.request, "urlopen", fake_urlopen)

    with svd.open_remote_zip("https://example.test/healthy.zip", len(payload)) as archive:
        assert archive.read("a/b.txt") == b"hello " * 1000
    assert requested and all(h.startswith("bytes=") for h in requested)


def test_range_reader_retries_a_truncated_range(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = bytes(range(256)) * 4
    sleeps: list[float] = []
    calls = 0

    class Response(io.BytesIO):
        status = 206

    def fake_urlopen(request: object, timeout: float) -> Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise http.client.IncompleteRead(b"partial", 10)
        header = request.get_header("Range")  # type: ignore[attr-defined]
        start, end = (int(v) for v in header.removeprefix("bytes=").split("-"))
        return Response(payload[start : end + 1])

    monkeypatch.setattr(svd.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(svd.time, "sleep", sleeps.append)

    reader = svd.RangeReader("https://example.test/healthy.zip", len(payload))
    reader.seek(100)
    buffer = bytearray(8)
    assert reader.readinto(buffer) == 8
    assert bytes(buffer) == bytes(range(100, 108))
    assert sleeps == [2.0]


def test_range_reader_gives_up_after_its_attempts(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_urlopen(request: object, timeout: float) -> object:
        raise http.client.IncompleteRead(b"", 10)

    monkeypatch.setattr(svd.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(svd.time, "sleep", lambda _seconds: None)

    reader = svd.RangeReader("https://example.test/healthy.zip", 64)
    with pytest.raises(http.client.IncompleteRead):
        reader.readinto(bytearray(8))


def _synthetic_egg(f0_hz: float, seconds: float) -> np.ndarray:
    """EGG-like contact: a sharp rise at each closure (t = k / f0), then a decay."""
    t = np.arange(int(seconds * RATE)) / RATE
    phase = (t * f0_hz) % 1.0
    return np.where(phase < 0.6, np.exp(-4.0 * phase), np.exp(-2.4) * (1.0 - (phase - 0.6) / 0.4))


def _pin(members: dict[str, bytes]) -> str:
    rows = "".join(
        f"{name}\t{zlib.crc32(payload):08x}\t{len(payload)}\n"
        for name, payload in sorted(members.items())
    )
    return hashlib.sha256(rows.encode()).hexdigest()


def test_members_digest_hashes_sorted_name_crc_size_rows() -> None:
    rows = [
        {"name": "b/x.egg", "crc32": 1, "size": 2},
        {"name": "a/x.nsp", "crc32": 255, "size": 10},
    ]

    expected = hashlib.sha256(b"a/x.nsp\t000000ff\t10\nb/x.egg\t00000001\t2\n").hexdigest()
    assert svd.members_digest(rows) == expected


def test_corpus_entries_give_each_session_one_row_per_kept_task() -> None:
    entries = svd.corpus_entries(
        [{"session": "7", "sex": "female", "age_band": "18-29", "tasks": "u_lhl i_h a_h"}]
    )

    assert [e.entry_id for e in entries] == ["svd-7-i-h", "svd-7-a-h", "svd-7-u-lhl"]
    source = entries[1].reference_source or {}
    assert source["speech_member"] == "7/vowels/7-a_h.nsp"
    assert source["egg_member"] == "7/vowels/7-a_h-egg.egg"
    assert source["kind"] == "svd_egg_f0_track"


def _one_row_archive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, speech: bytes, egg: bytes
) -> tuple[ArchiveSpec, svd.CorpusEntry, dict[str, bytes]]:
    members = {"7/vowels/7-a_h.nsp": speech, "7/vowels/7-a_h-egg.egg": egg}
    archive_path = _archive(tmp_path, members)
    sessions = tmp_path / "sessions.csv"
    sessions.write_text("session,sex,age_band,tasks\n7,female,18-29,a_h\n")
    monkeypatch.setattr(svd, "TASKS", {"a_h": "high"})
    monkeypatch.setattr(svd, "SESSIONS_PATH", sessions)
    monkeypatch.setattr(svd, "open_remote_zip", lambda url: zipfile.ZipFile(url))
    spec = ArchiveSpec(
        key="svd_healthy",
        url=str(archive_path),
        format="svd_zenodo_zip",
        license_spdx="CC-BY-4.0",
        commercial_use=True,
        redistribution="attribution",
    )
    (entry,) = svd.corpus_entries(svd.read_sessions(sessions))
    return spec, entry, members


def test_materialize_writes_speech_egg_and_the_member_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    speech = csl_bytes(np.arange(1000) % 7)
    egg = csl_bytes(np.arange(1000) % 11)
    spec, entry, members = _one_row_archive(tmp_path, monkeypatch, speech, egg)
    monkeypatch.setattr(svd, "MEMBERS_SHA256", _pin(members))
    raw = tmp_path / "raw" / "svd-7-a-h.nsp"
    member_manifest = tmp_path / "downloads" / "svd_healthy.json"

    svd.materialize_entries(spec, [(entry, raw)], member_manifest)

    assert raw.read_bytes() == speech
    assert svd.egg_path(raw).read_bytes() == egg
    assert svd.is_entry_materialized(raw)
    listed = json.loads(member_manifest.read_text())
    assert listed["members"] == [
        {"name": "7/vowels/7-a_h-egg.egg", "crc32": zlib.crc32(egg), "size": len(egg)},
        {"name": "7/vowels/7-a_h.nsp", "crc32": zlib.crc32(speech), "size": len(speech)},
    ]
    provenance = json.loads(svd.provenance_path(raw).read_text())
    assert provenance["egg_member"] == "7/vowels/7-a_h-egg.egg"
    assert provenance["sample_rate_hz"] == 50_000
    assert not list(member_manifest.parent.glob("*.tmp"))


def test_materialize_refuses_an_archive_that_does_not_match_the_pin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    egg = csl_bytes(np.zeros(1000, dtype=int))
    spec, entry, _ = _one_row_archive(tmp_path, monkeypatch, csl_bytes(np.ones(1000)), egg)
    monkeypatch.setattr(svd, "MEMBERS_SHA256", "0" * 64)
    raw = tmp_path / "raw" / "svd-7-a-h.nsp"
    member_manifest = tmp_path / "downloads" / "svd_healthy.json"

    with pytest.raises(ValueError, match="changed"):
        svd.materialize_entries(spec, [(entry, raw)], member_manifest)
    assert not raw.exists()
    assert not member_manifest.exists()


def test_copy_sidecars_derives_the_reference_from_the_cached_egg(tmp_path: Path) -> None:
    raw = tmp_path / "raw" / "svd-7-a-h.nsp"
    raw.parent.mkdir()
    svd.egg_path(raw).write_bytes(csl_bytes(np.round(_synthetic_egg(240.0, 0.5) * 20000)))
    svd.provenance_path(raw).write_text("{}")
    svd_reference.sidecar_path(raw).write_text(json.dumps({"method": "egg-f0-v1"}))
    normalized = tmp_path / "normalized" / "svd-7-a-h.wav"

    svd_reference.copy_sidecars(raw, normalized)

    times, reference = svd_reference.read_sidecar(svd_reference.sidecar_path(normalized))
    assert times[0] == pytest.approx(0.01)
    assert times[1] - times[0] == pytest.approx(0.01)
    assert reference[(times > 0.1) & (times < 0.4)] == pytest.approx(240.0, abs=1.0)
    assert json.loads(svd_reference.sidecar_path(raw).read_text())["method"] == egg_f0.EGG_F0_METHOD


def test_read_sidecar_refuses_a_track_from_another_method(tmp_path: Path) -> None:
    path = tmp_path / "x.egg-f0.json"
    path.write_text(json.dumps({"method_version": "egg-f0-v1", "times_s": [], "f0_hz": []}))

    with pytest.raises(ValueError, match="not egg_f0_degg_praat_agreement_v2"):
        svd_reference.read_sidecar(path)


def test_evaluate_reference_pitch_scores_a_steady_tone_against_its_reference(
    tmp_path: Path,
) -> None:
    rate = 16_000
    t = np.arange(int(1.0 * rate)) / rate
    audio = tmp_path / "svd-7-a-h.wav"
    parselmouth.Sound(0.5 * np.sin(2 * np.pi * 220.0 * t), sampling_frequency=rate).save(
        str(audio), parselmouth.SoundFileFormat.WAV
    )
    times = [round(0.1 + 0.01 * i, 2) for i in range(80)]
    f0: list[float | None] = [220.0] * 80
    f0[10] = None
    svd_reference.sidecar_path(audio).write_text(
        json.dumps({"method": egg_f0.EGG_F0_METHOD, "times_s": times, "f0_hz": f0})
    )

    payload = svd_reference.evaluate_reference_pitch(audio)

    metrics = payload["metrics"]
    assert isinstance(metrics, dict)
    assert metrics["masked_frames"] == 1
    assert metrics["frame_count"] == 79
    assert metrics["octave_error_rate"] == 0.0
    assert metrics["gross_pitch_error_rate"] == 0.0


def _speech(samples: int) -> bytes:
    return csl_bytes(np.zeros(samples, dtype=int))


def _egg(seconds: float = 1.0) -> bytes:
    return csl_bytes(np.round(_synthetic_egg(240.0, seconds) * 20000))


def _noise_egg(seconds: float = 1.0) -> bytes:
    """Noise: the dEGG and Praat readings never agree, so every reference frame is masked."""
    noise = np.random.default_rng(0).standard_normal(int(seconds * RATE)) * 0.3
    return csl_bytes(np.round(noise * 20000))


def test_is_scorable_drops_speech_under_one_second_and_an_egg_with_no_usable_frame() -> None:
    assert not svd.is_scorable(_speech(49_999)[:60], len(_speech(49_999)), _egg())
    assert svd.is_scorable(_speech(50_001)[:60], len(_speech(50_001)), _egg())
    assert not svd.is_scorable(_speech(50_001)[:60], len(_speech(50_001)), _noise_egg())


def test_selection_keeps_a_session_and_drops_only_its_unscorable_rows(tmp_path: Path) -> None:
    overview = (
        "AufnahmeID,AufnahmeTyp,AufnahmeDatum,Diagnose,SprecherID,Geburtsdatum,Geschlecht,"
        "Pathologien\n"
        "9,n,2001-03-04,Heiserkeit,55,1980-07-08,m,Laryngitis\n"
    )
    members: dict[str, bytes] = {}
    for task in svd.TASKS:
        speech, egg = svd.member_names("9", task)
        members[speech] = _speech(50_000)
        members[egg] = _egg()
    members["9/vowels/9-i_h.nsp"] = _speech(49_999)
    members["9/vowels/9-u_lhl-egg.egg"] = _noise_egg()
    archive_path = _archive(tmp_path, {"overview.csv": overview.encode(), **members})

    with zipfile.ZipFile(archive_path) as archive:
        sessions, summary = svd.select_from_archive(archive)
    out = tmp_path / "sessions.csv"
    svd.write_sessions(sessions, out)

    assert out.read_text() == "session,sex,age_band,tasks\n9,male,18-29,a_h u_h i_lhl a_lhl\n"
    assert summary["sessions_by_cell"] == {"male:18-29": 1}
    assert summary["rows"] == 4
    assert summary["rows_by_class_and_sex"] == {"glide:male": 2, "high:male": 2}
    kept = [
        f"9/vowels/9-{task}{suffix}"
        for task in ("a_h", "u_h", "i_lhl", "a_lhl")
        for suffix in (".nsp", "-egg.egg")
    ]
    assert summary["members_sha256"] == _pin({name: members[name] for name in kept})
