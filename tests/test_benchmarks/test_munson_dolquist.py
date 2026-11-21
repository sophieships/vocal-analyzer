from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
from zipfile import ZipFile

import pytest

from benchmarks import archive_members, download, manifest_munson_dolquist, transfer
from benchmarks.models import suite_lane
from benchmarks.validation import munson_dolquist as md


def _listing_row(name: str) -> dict[str, object]:
    return {
        "name": name,
        "download": f"https://osf.io/download/{name[:6]}/",
        "sha256": "ab" * 32,
        "size": 1000,
    }


def _workbook_row(stem: str, **acoustics: object) -> dict[str, object]:
    row: dict[str, object] = {"fileName": stem}
    row.update({column: None for column in md.ACOUSTIC_COLUMNS})
    row.update(acoustics)
    for group in md.LISTENER_GROUPS:
        row.update({f"{group}-Man": 60.0, f"{group}-Woman": 10.0})
        row.update({f"{group}-OtherGender": 5.0, f"{group}-no": 25.0})
    return row


@pytest.mark.parametrize(
    ("stem", "expected"),
    [
        ("POV_001_sent01_X", ("001", "01", "original")),
        ("POV_002_sent12_A", ("002", "12", "f0_lowered")),
        ("POV_007_sent05_Y", ("007", "05", "f0_raised")),
        ("POV_020_sent16_Z", ("020", "16", "formants_lowered")),
        ("POV_014_sent27_B", ("014", "27", "f0_formants_raised")),
    ],
)
def test_filename_suffix_names_the_resynthesis_condition(
    stem: str, expected: tuple[str, str, str]
) -> None:
    assert md.parse_stem(stem) == expected


def test_unknown_suffix_is_refused() -> None:
    with pytest.raises(ValueError, match="POV_001_sent01_Q"):
        md.parse_stem("POV_001_sent01_Q")


def test_join_keeps_unrated_wavs_and_empty_acoustic_cells() -> None:
    listing = [
        _listing_row("POV_001_sent01_X.wav"),
        _listing_row("POV_003_sent16_Y.wav"),
        _listing_row(md.WORKBOOK_FILENAME),
    ]
    workbook = {"POV_001_sent01_X": _workbook_row("POV_001_sent01_X", f0=138.2, m1=9152.7)}

    payload = md.build_manifest_payload(listing, workbook)

    stimuli = payload["stimuli"]
    assert isinstance(stimuli, list)
    assert [s["filename"] for s in stimuli] == ["POV_001_sent01_X.wav", "POV_003_sent16_Y.wav"]
    rated, extra = stimuli
    assert rated["acoustics"]["f0_hz"] == 138.2
    assert rated["acoustics"]["s_m1_hz"] == 9152.7
    assert rated["acoustics"]["vot_ms"] is None
    assert rated["listener_shares"]["GSE"] == {
        "man": 60.0,
        "woman": 10.0,
        "other_gender": 5.0,
        "not_confident": 25.0,
    }
    assert extra["acoustics"] is None
    assert extra["listener_shares"] is None
    assert extra["condition"] == "f0_raised"


def test_workbook_row_without_a_wav_is_refused() -> None:
    workbook = {"POV_001_sent02_A": _workbook_row("POV_001_sent02_A")}
    with pytest.raises(ValueError, match="POV_001_sent02_A"):
        md.build_manifest_payload([_listing_row("POV_001_sent01_X.wav")], workbook)


def test_workbook_reader_takes_the_gender_question_no_column(tmp_path: Path) -> None:
    openpyxl = pytest.importorskip("openpyxl")
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "Data"
    sheet.append(["fileName", "f0", "CHF-no", "CHF-CisMan", "CHF-no"])
    sheet.append(["POV_001_sent01_X", 138.2, 31.3, 18.8, 62.5])
    path = tmp_path / "book.xlsx"
    workbook.save(path)

    rows = md.read_workbook_rows(path)

    assert rows == {
        "POV_001_sent01_X": {
            "fileName": "POV_001_sent01_X",
            "f0": 138.2,
            "CHF-no": 31.3,
            "CHF-CisMan": 18.8,
        }
    }


def test_listing_digest_hashes_name_sha_and_size_lines_in_name_order() -> None:
    rows = [("b.wav", "22" * 32, 7), ("a.wav", "11" * 32, 5)]
    lines = f"a.wav\t{'11' * 32}\t5\nb.wav\t{'22' * 32}\t7\n"

    assert md.listing_digest(rows) == hashlib.sha256(lines.encode()).hexdigest()


def _osf_files(sha_x: str = "ab" * 32) -> list[dict[str, object]]:
    return [
        {
            "name": "POV_001_sent01_X.wav",
            "download": "https://osf.io/download/x1/",
            "sha256": sha_x,
            "size": 1000,
        },
        {
            "name": "POV_003_sent16_Y.wav",
            "download": "https://osf.io/download/y3/",
            "sha256": "cd" * 32,
            "size": 2000,
        },
        {
            "name": md.WORKBOOK_FILENAME,
            "download": "https://osf.io/download/wb/",
            "sha256": "ef" * 32,
            "size": 3000,
        },
    ]


def _pin_listing(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    workbook = tmp_path / md.WORKBOOK_FILENAME
    workbook.write_bytes(b"workbook bytes")
    monkeypatch.setattr(md, "DOWNLOADS_DIR", tmp_path)
    monkeypatch.setattr(
        md,
        "read_workbook_rows",
        lambda path: {"POV_001_sent01_X": _workbook_row("POV_001_sent01_X", f0=138.2)},
    )
    monkeypatch.setattr(md, "WORKBOOK_SHA256", hashlib.sha256(workbook.read_bytes()).hexdigest())
    monkeypatch.setattr(
        md,
        "LISTING_SHA256",
        md.listing_digest(
            [("POV_001_sent01_X.wav", "ab" * 32, 1000), ("POV_003_sent16_Y.wav", "cd" * 32, 2000)]
        ),
    )
    joined = md.build_manifest_payload(_osf_files(), md.read_workbook_rows(workbook))["stimuli"]
    monkeypatch.setattr(md, "STIMULI_SHA256", md.stimuli_digest(joined))
    return workbook


def test_stimuli_digest_hashes_sorted_compact_json() -> None:
    rows = [{"b": 1.5, "a": None}]

    assert md.stimuli_digest(rows) == hashlib.sha256(b'[{"a":null,"b":1.5}]').hexdigest()


def test_first_load_checks_the_pinned_listing_and_caches_the_joined_manifest(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    workbook = _pin_listing(monkeypatch, tmp_path)
    fetches: list[str] = []
    monkeypatch.setattr(md, "_osf_listing", lambda: fetches.append("listing") or _osf_files())
    cache = tmp_path / "cache" / "stimuli.json"

    md.build_stimuli(cache, workbook)
    stimuli = md.load_stimuli(cache)
    again = md.load_stimuli(cache)

    assert fetches == ["listing"]
    assert [s.filename for s in stimuli] == ["POV_001_sent01_X.wav", "POV_003_sent16_Y.wav"]
    assert stimuli[0].acoustics is not None and stimuli[0].acoustics["f0_hz"] == 138.2
    assert stimuli[0].url == "https://osf.io/download/x1/"
    assert not stimuli[1].rated
    assert again == stimuli
    assert json.loads(cache.read_text())["schema_version"] == "munson-dolquist-stimuli-v1"


def test_a_listing_that_differs_from_the_pin_writes_no_manifest(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    workbook = _pin_listing(monkeypatch, tmp_path)
    monkeypatch.setattr(md, "_osf_listing", lambda: _osf_files(sha_x="00" * 32))
    cache = tmp_path / "stimuli.json"

    with pytest.raises(ValueError, match="OSF listing for n3twm changed"):
        md.build_stimuli(cache, workbook)
    assert not cache.exists()


def test_a_join_that_differs_from_the_pin_writes_no_manifest(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    workbook = _pin_listing(monkeypatch, tmp_path)
    monkeypatch.setattr(md, "_osf_listing", _osf_files)
    monkeypatch.setattr(
        md,
        "read_workbook_rows",
        lambda path: {"POV_001_sent01_X": _workbook_row("POV_001_sent01_X", f0=140.0)},
    )
    cache = tmp_path / "stimuli.json"

    with pytest.raises(ValueError, match="Joined Munson-Dolquist stimuli changed"):
        md.build_stimuli(cache, workbook)
    assert not cache.exists()


@pytest.mark.parametrize(
    ("field", "value"), [("sha256", "00" * 32), ("acoustics", {"f0_hz": 238.2})]
)
def test_a_cached_manifest_that_differs_from_the_pinned_join_is_refused(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, field: str, value: object
) -> None:
    workbook = _pin_listing(monkeypatch, tmp_path)
    monkeypatch.setattr(md, "_osf_listing", _osf_files)
    cache = tmp_path / "stimuli.json"
    md.build_stimuli(cache, workbook)
    payload = json.loads(cache.read_text())
    payload["stimuli"][0][field] = value
    cache.write_text(json.dumps(payload))

    with pytest.raises(ValueError, match="pinned stimulus join"):
        md.load_stimuli(cache)


def test_warm_load_reads_neither_the_workbook_nor_the_network(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    workbook = _pin_listing(monkeypatch, tmp_path)
    monkeypatch.setattr(md, "_osf_listing", _osf_files)
    cache = tmp_path / "stimuli.json"
    md.build_stimuli(cache, workbook)
    workbook.unlink()
    monkeypatch.setattr(md, "read_workbook_rows", lambda path: pytest.fail("read the workbook"))
    monkeypatch.setattr(md, "_osf_listing", lambda: pytest.fail("requested the OSF listing"))

    stimuli = md.load_stimuli(cache)

    assert stimuli[0].acoustics is not None and stimuli[0].acoustics["f0_hz"] == 138.2
    assert [s.filename for s in stimuli] == ["POV_001_sent01_X.wav", "POV_003_sent16_Y.wav"]


@pytest.mark.parametrize("valid", [True, False])
def test_first_build_takes_the_workbook_only_from_a_pinned_local_zip(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, valid: bool
) -> None:
    workbook = _pin_listing(monkeypatch, tmp_path)
    pinned = workbook.read_bytes()
    workbook.unlink()
    with ZipFile(tmp_path / f"{md.OSF_ARCHIVE_KEY}.zip", "w") as archive:
        archive.writestr(md.WORKBOOK_FILENAME, pinned if valid else b"wrong workbook")
    monkeypatch.setattr(md, "_osf_listing", _osf_files)
    monkeypatch.setattr(
        md, "download_with_retries", lambda *args: pytest.fail("downloaded the workbook")
    )
    cache = tmp_path / "stimuli.json"

    if valid:
        md.build_stimuli(cache)
        assert workbook.read_bytes() == pinned
        assert md.load_stimuli(cache)[0].acoustics["f0_hz"] == 138.2
    else:
        with pytest.raises(ValueError, match="SHA-256 mismatch"):
            md.build_stimuli(cache)
        assert not workbook.exists()
        assert not cache.exists()


def test_suite_rows_download_their_own_pinned_file() -> None:
    listing = [_listing_row("POV_001_sent03_Y.wav"), _listing_row("POV_002_sent04_B.wav")]
    workbook = {"POV_001_sent03_Y": _workbook_row("POV_001_sent03_Y")}
    payload = md.build_manifest_payload(listing, workbook)
    stimuli = [md.Stimulus(**row) for row in payload["stimuli"]]  # type: ignore[union-attr]

    manifest = manifest_munson_dolquist.build_manifest(stimuli)

    rated, unrated = manifest.entries
    assert rated.entry_id == "md-pov-001-sent03-y"
    assert rated.reference_source is not None
    assert rated.reference_source["url"] == "https://osf.io/download/POV_00/"
    assert rated.reference_source["sha256"] == "ab" * 32
    assert rated.bucket == "munson_dolquist_rated"
    assert unrated.bucket == "munson_dolquist_unrated"
    assert unrated.expected_stressor == "resynthesised stimulus (F0 and formants raised 10%)"
    assert suite_lane("munson-dolquist", manifest) == "public-open"


@pytest.mark.parametrize("body", [b"matching WAV bytes", b"different content!", b"short"])
def test_bulk_osf_download_checks_each_wav_before_installing_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, body: bytes
) -> None:
    monkeypatch.setattr(md, "DOWNLOADS_DIR", tmp_path)
    expected = b"matching WAV bytes"
    name = "POV_123_sent01_X.wav"
    listing = [
        _listing_row(name) | {"sha256": hashlib.sha256(expected).hexdigest(), "size": len(expected)}
    ]
    payload = md.build_manifest_payload(listing, {})
    (entry,) = manifest_munson_dolquist.build_manifest(
        md.Stimulus(**row)
        for row in payload["stimuli"]  # type: ignore[union-attr]
    ).entries
    with ZipFile(tmp_path / f"{md.OSF_ARCHIVE_KEY}.zip", "w") as archive:
        archive.writestr(name, body)
        archive.writestr("../outside.wav", b"unrelated")
    destination = tmp_path / "raw" / name

    if body == expected:
        md.materialize_wavs_from_zip([(entry, destination)])
        assert destination.read_bytes() == expected
    else:
        with pytest.raises(ValueError, match=r"(Unexpected size|SHA-256 mismatch)"):
            md.materialize_wavs_from_zip([(entry, destination)])
        assert not destination.exists()
    assert not (tmp_path / "outside.wav").exists()


@pytest.mark.parametrize("batch", [False, True])
def test_raw_materialization_repairs_same_size_wav_from_local_zip(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, batch: bool
) -> None:
    monkeypatch.setattr(archive_members, "CORPUS_DIR", tmp_path / "corpus")
    monkeypatch.setattr(md, "DOWNLOADS_DIR", tmp_path)
    monkeypatch.setattr(md, "download_with_retries", lambda *args: pytest.fail("downloaded ZIP"))
    monkeypatch.setattr(
        transfer, "download_with_retries", lambda *args: pytest.fail("downloaded WAV")
    )
    expected = b"matching WAV bytes"
    name = "POV_123_sent01_X.wav"
    pin = {"sha256": hashlib.sha256(expected).hexdigest(), "size": len(expected)}
    payload = md.build_manifest_payload([_listing_row(name) | pin], {})
    manifest = manifest_munson_dolquist.build_manifest(
        md.Stimulus(**row) for row in payload["stimuli"]  # type: ignore[union-attr]
    )
    (entry,) = manifest.entries
    with ZipFile(tmp_path / f"{md.OSF_ARCHIVE_KEY}.zip", "w") as archive:
        archive.writestr(name, expected)
    cached = archive_members._raw_entry_path(manifest, entry)
    cached.parent.mkdir(parents=True)
    cached.write_bytes(expected[:-1] + b"!")

    if batch:
        path = Path(download.materialize_manifest(manifest)[entry.entry_id])
    else:
        path = download.materialize_entry(manifest, entry)

    assert path.read_bytes() == expected


def test_single_wav_falls_back_to_its_pin_when_local_zip_lacks_member(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(md, "DOWNLOADS_DIR", tmp_path)
    monkeypatch.setattr(archive_members, "CORPUS_DIR", tmp_path / "corpus")
    monkeypatch.setattr(md, "download_with_retries", lambda *args: pytest.fail("downloaded ZIP"))
    expected = b"matching WAV bytes"
    pin = {"sha256": hashlib.sha256(expected).hexdigest(), "size": len(expected)}
    payload = md.build_manifest_payload([_listing_row("POV_123_sent01_X.wav") | pin], {})
    manifest = manifest_munson_dolquist.build_manifest(
        md.Stimulus(**row) for row in payload["stimuli"]  # type: ignore[union-attr]
    )
    (entry,) = manifest.entries
    with ZipFile(tmp_path / f"{md.OSF_ARCHIVE_KEY}.zip", "w") as archive:
        archive.writestr("POV_123_sent02_X.wav", b"unrelated")
    urls = []

    def serve(request, **kwargs):
        urls.append(request.full_url)
        return io.BytesIO(expected)

    monkeypatch.setattr(transfer.urllib.request, "urlopen", serve)

    assert download.materialize_entry(manifest, entry).read_bytes() == expected
    assert urls == [entry.reference_source["url"]]
