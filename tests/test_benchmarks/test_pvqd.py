from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from benchmarks.manifest_pvqd_pilot import rated_cohort_manifest
from benchmarks.validation import pvqd

openpyxl = pytest.importorskip("openpyxl")


class _WorkbookResponse:
    def __init__(self, payload: bytes, *, url: str) -> None:
        self._payload = payload
        self._cursor = 0
        self._url = url
        self.headers = {
            "Content-Type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "Content-Length": str(len(payload)),
            "ETag": '"pvqd-etag"',
            "Last-Modified": "Thu, 02 Apr 2026 08:00:00 GMT",
        }

    def __enter__(self) -> _WorkbookResponse:
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        return False

    def read(self, size: int = -1) -> bytes:
        if size < 0:
            size = len(self._payload) - self._cursor
        chunk = self._payload[self._cursor : self._cursor + size]
        self._cursor += len(chunk)
        return chunk

    def geturl(self) -> str:
        return self._url


def _save_ratings_workbook(path: Path) -> None:
    workbook = openpyxl.Workbook()
    cape_v = workbook.active
    cape_v.title = "CAPE-V"
    header = [
        "File",
        "Characteristics",
        "Average all ratings all times",
        "Minimum Rating",
        "Maximum Rating",
        "Standard Deviation",
        "Rater 1 Time 1",
        "Rater 2 Time 1",
        "Rater 1 time 2",
    ]
    cape_v.append(header)
    cape_v.append(["BL01", "CAPE-V Severity", 14.5, 2, 35, 11.3, 8, 20, 35])
    cape_v.append(["BL01", "CAPE-V Roughness", 9.5, 5, 14, 3.2, 8, 14, 10])
    cape_v.append(["BL01", "CAPE-V Breathiness", 4.5, 1, 11, 3.5, 7, 1, 11])
    cape_v.append(["BL01", "CAPE-V Strain", 4.5, 0, 10, 3.2, 7, 4, 10])
    grbas = workbook.create_sheet("GRBAS")
    grbas.append(header)
    grbas.append(["BL01", "GRBAS Grade", 0.67, 0, 1, 0.47, 1, 1, 0])
    workbook.save(path)


def _save_demographics_workbook(path: Path) -> None:
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "Sheet1"
    sheet.append(["Participant ID ", "Gender", "Age", "Diagnosis "])
    sheet.append(["BL01", "M", 46, None])
    sheet.append(["BL02", "F", 76, "Dysphonia"])
    workbook.save(path)


def test_parse_ratings_workbook_and_voice_quality_targets(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "Ratings_both_scales.xlsx"
    _save_ratings_workbook(path)
    monkeypatch.setattr(
        pvqd,
        "_RATING_SHEETS",
        {"CAPE-V": ("cape_v", 4), "GRBAS": ("grbas", 1)},
    )
    monkeypatch.setattr(pvqd, "PVQD_RATED_FILE_COUNT", 1)

    records = pvqd.parse_ratings_workbook(path)
    targets = pvqd.voice_quality_targets(records)

    assert len(records) == 5
    assert records[0] == pvqd.PVQDRatingRecord(
        file_id="BL01",
        scale="cape_v",
        characteristic="severity",
        average=14.5,
        minimum=2.0,
        maximum=35.0,
        standard_deviation=11.3,
        rater_values=(8.0, 20.0, 35.0),
    )
    assert targets == (
        pvqd.PVQDVoiceQualityTargets(
            file_id="BL01",
            severity=14.5,
            roughness=9.5,
            breathiness=4.5,
            strain=4.5,
        ),
    )


def test_parse_ratings_workbook_rejects_missing_schema(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "Ratings_both_scales.xlsx"
    workbook = openpyxl.Workbook()
    workbook.active.title = "CAPE-V"
    workbook.active.append(["File"])
    workbook.create_sheet("GRBAS").append(["File"])
    workbook.save(path)
    monkeypatch.setattr(
        pvqd,
        "_RATING_SHEETS",
        {"CAPE-V": ("cape_v", 0), "GRBAS": ("grbas", 0)},
    )

    with pytest.raises(ValueError, match="missing required column"):
        pvqd.parse_ratings_workbook(path)


def test_parse_demographics_workbook(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "Demographics.xlsx"
    _save_demographics_workbook(path)
    monkeypatch.setattr(pvqd, "PVQD_DEMOGRAPHICS_ROW_COUNT", 2)

    records = pvqd.parse_demographics_workbook(path)

    assert records == (
        pvqd.PVQDDemographicRecord("BL01", "M", 46, None),
        pvqd.PVQDDemographicRecord("BL02", "F", 76, "Dysphonia"),
    )


def test_materialize_workbook_verifies_identity_and_writes_provenance(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = b"workbook-bytes"
    workbook = pvqd.PVQDWorkbookFile(
        filename="Ratings_both_scales.xlsx",
        file_id="file-1",
        sha256=hashlib.sha256(payload).hexdigest(),
        size_bytes=len(payload),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )

    monkeypatch.setattr(
        pvqd,
        "_fetch_json",
        lambda _url: {
            "files": [
                {
                    "filename": "Ratings_both_scales.xlsx",
                    "id": "file-1",
                    "status": "COMPLETED",
                    "content_details": {
                        "sha256_hash": workbook.sha256,
                        "size": len(payload),
                        "download_url": "https://data.mendeley.test/file_downloaded",
                    },
                }
            ]
        },
    )
    monkeypatch.setattr(
        pvqd.urllib.request,
        "urlopen",
        lambda _request: _WorkbookResponse(
            payload,
            url="https://cdn.mendeley.test/file_downloaded",
        ),
    )

    path = pvqd.materialize_workbook(workbook, cache_dir=tmp_path)

    assert path == tmp_path / "pvqd" / "v4" / "Ratings_both_scales.xlsx"
    assert path.read_bytes() == payload
    provenance = json.loads(path.with_suffix(".xlsx.provenance.json").read_text())
    assert provenance["source_type"] == "mendeley_public_dataset"
    assert provenance["dataset_doi"] == pvqd.PVQD_DATASET_DOI
    assert provenance["schema_version"] == pvqd.PVQD_RATING_SCHEMA_VERSION
    assert provenance["file"]["id"] == "file-1"
    assert provenance["file"]["sha256"] == workbook.sha256
    assert provenance["file"]["size_bytes"] == len(payload)


def test_rated_natural_speech_anchors_build_manifest_entries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(pvqd, "PVQD_RATED_FILE_COUNT", 2)
    targets = (
        pvqd.PVQDVoiceQualityTargets("BL01", 10.0, 11.0, 12.0, 13.0),
        pvqd.PVQDVoiceQualityTargets("BL02", 20.0, 21.0, 22.0, 23.0),
    )
    payload = {
        "files": [
            {
                "filename": "BL01 ENSS.wav",
                "id": "wav-1",
                "status": "COMPLETED",
                "content_details": {"sha256_hash": "a" * 64, "size": 12},
            },
            {
                "filename": "BL02_ENSS.wav",
                "id": "wav-2",
                "status": "COMPLETED",
                "content_details": {"sha256_hash": "b" * 64, "size": 13},
            },
        ]
    }

    anchors = pvqd.rated_natural_speech_anchors(targets, payload)
    manifest = rated_cohort_manifest(anchors)

    assert [anchor.entry_id for anchor in anchors] == [
        "pvqd-bl01-enss",
        "pvqd-bl02-enss",
    ]
    assert anchors[0].sha256 == "a" * 64
    assert manifest.version == "pvqd-rated-v0.1"
    assert [entry.source_name for entry in manifest.entries] == [
        "BL01 ENSS.wav",
        "BL02_ENSS.wav",
    ]
    assert manifest.entries[0].reference_source["file_id"] == "wav-1"


def test_rated_natural_speech_anchors_reject_missing_wavs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(pvqd, "PVQD_RATED_FILE_COUNT", 1)
    targets = (pvqd.PVQDVoiceQualityTargets("BL01", 10.0, 11.0, 12.0, 13.0),)

    with pytest.raises(FileNotFoundError, match="BL01"):
        pvqd.rated_natural_speech_anchors(targets, {"files": []})


def test_rated_natural_speech_anchors_preserve_rating_id_alias(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(pvqd, "PVQD_RATED_FILE_COUNT", 1)
    targets = (pvqd.PVQDVoiceQualityTargets("ST1001", 10.0, 11.0, 12.0, 13.0),)
    payload = {
        "files": [
            {
                "filename": "SJ1001_ENSS.wav",
                "id": "wav-sj1001",
                "status": "COMPLETED",
                "content_details": {"sha256_hash": "c" * 64, "size": 14},
            },
        ]
    }

    anchors = pvqd.rated_natural_speech_anchors(targets, payload)
    source = pvqd.reference_source(anchors[0])

    assert anchors[0].entry_id == "pvqd-st1001-enss"
    assert anchors[0].filename == "SJ1001_ENSS.wav"
    assert source["rating_file_id"] == "ST1001"


def test_load_rated_natural_speech_anchors_reads_static_manifest() -> None:
    anchors = pvqd.load_rated_natural_speech_anchors()
    payload = json.loads(pvqd.PVQD_RATED_MANIFEST_PATH.read_text())

    assert len(anchors) == pvqd.PVQD_RATED_FILE_COUNT
    assert payload["provenance"]["license"] == pvqd.PVQD_LICENSE
    assert payload["provenance"]["file_count"] == pvqd.PVQD_RATED_FILE_COUNT
    assert "Mean of all published CAPE-V ratings" in payload["provenance"][
        "rater_aggregation"
    ]
    assert anchors[0].entry_id == "pvqd-bl01-enss"
    assert anchors[0].rating_file_id == "BL01"
    assert anchors[-1].entry_id == "pvqd-st2004-enss"
    assert anchors[-1].filename == "SJ2004_ENSS.wav"
    assert anchors[-1].rating_file_id == "ST2004"
