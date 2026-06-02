"""PVQD natural-speech anchors and human-rating ingestion helpers.

PVQD audio rows exercise analyzer behavior on licensed connected-speech
recordings. The workbook helpers ingest the dataset's published human CAPE-V
and GRBAS ratings for validation workflows; product/runtime claims still depend
on an explicitly blessed model artifact.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

PVQD_DATASET_ID = "9dz247gnyb"
PVQD_DATASET_VERSION = 4
PVQD_DATASET_DOI = "10.17632/9dz247gnyb.4"
PVQD_DATASET_URL = f"https://data.mendeley.com/datasets/{PVQD_DATASET_ID}/{PVQD_DATASET_VERSION}"
PVQD_PUBLIC_API_URL = f"https://data.mendeley.com/public-api/datasets/{PVQD_DATASET_ID}"
PVQD_LICENSE = "CC-BY-4.0"
PVQD_RATED_FILE_COUNT = 296
PVQD_DEMOGRAPHICS_ROW_COUNT = 297
PVQD_CAPE_V_ROW_COUNT = PVQD_RATED_FILE_COUNT * 6
PVQD_GRBAS_ROW_COUNT = PVQD_RATED_FILE_COUNT * 5
PVQD_RATING_SCHEMA_VERSION = "pvqd-human-ratings-v1"
PVQD_RATED_MANIFEST_SCHEMA_VERSION = "pvqd-rated-natural-speech-manifest-v1"
PVQD_RATED_MANIFEST_PATH = Path(__file__).with_name("pvqd_rated_manifest_v1.json")

PVQDRatingScale = Literal["cape_v", "grbas"]


@dataclass(frozen=True)
class PVQDWorkbookFile:
    """Pinned identity for one PVQD workbook published via Mendeley."""

    filename: str
    file_id: str
    sha256: str
    size_bytes: int
    content_type: str


RATINGS_WORKBOOK = PVQDWorkbookFile(
    filename="Ratings_both_scales.xlsx",
    file_id="c3aa3086-097c-4354-a88c-310158712b7a",
    sha256="74d42027200f2d383d497e7e44639b3059ec97fd67f8f03f1be4eee0d68aa596",
    size_bytes=211_886,
    content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
)
DEMOGRAPHICS_WORKBOOK = PVQDWorkbookFile(
    filename="Demographics.xlsx",
    file_id="81b8f741-c300-4be4-98d6-7f023690b5eb",
    sha256="881b2ad4f25ffdcf47766e54881de87ebb7a75b2c454c31fa4f14238b6df4a6c",
    size_bytes=28_668,
    content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
)
PVQD_WORKBOOKS: tuple[PVQDWorkbookFile, ...] = (
    RATINGS_WORKBOOK,
    DEMOGRAPHICS_WORKBOOK,
)


@dataclass(frozen=True)
class PVQDRatingRecord:
    """One published PVQD rating aggregate row."""

    file_id: str
    scale: PVQDRatingScale
    characteristic: str
    average: float
    minimum: float
    maximum: float
    standard_deviation: float
    rater_values: tuple[float, ...]


@dataclass(frozen=True)
class PVQDDemographicRecord:
    """One PVQD demographics row keyed by participant/file ID."""

    file_id: str
    gender: str | None
    age: int | None
    diagnosis: str | None


@dataclass(frozen=True)
class PVQDVoiceQualityTargets:
    """CAPE-V voice-quality targets used by the first perception model."""

    file_id: str
    severity: float
    roughness: float
    breathiness: float
    strain: float


@dataclass(frozen=True)
class PVQDNaturalSpeechAnchor:
    """One PVQD connected-speech file selected for the pilot lane."""

    entry_id: str
    filename: str
    file_id: str
    sha256: str
    size_bytes: int
    tags: tuple[str, ...]
    rating_file_id: str | None = None


NATURAL_SPEECH_ANCHORS: tuple[PVQDNaturalSpeechAnchor, ...] = (
    PVQDNaturalSpeechAnchor(
        entry_id="pvqd-bl01-enss",
        filename="BL01 ENSS.wav",
        file_id="5183cb8f-77ff-418d-a4cc-e2eca48cb6a5",
        sha256="c98e50f90453ec26cfe2e61acaf7a166848bfbbb2f4788c6e2f49281cee37e62",
        size_bytes=2_417_152,
        tags=("baseline_label", "connected_speech", "cape_v_sentence_set"),
    ),
    PVQDNaturalSpeechAnchor(
        entry_id="pvqd-bl02-enss",
        filename="BL02 ENSS.wav",
        file_id="73f751bc-10cd-4551-9f07-479e1ef2a8ac",
        sha256="a1603f9d04b9c004b4f886c6eee8397d530c8f6a79eea2962f7b096f533b2b3b",
        size_bytes=2_976_816,
        tags=("baseline_label", "connected_speech", "cape_v_sentence_set"),
    ),
    PVQDNaturalSpeechAnchor(
        entry_id="pvqd-bl03-enss",
        filename="BL03 ENSS.wav",
        file_id="7be55d9e-a714-4aaa-a34f-f342c26adbf5",
        sha256="989a72597e06da51d6da550812ebcd9f757bb5c1df98e5551015c5cd1ea9206c",
        size_bytes=2_905_488,
        tags=("baseline_label", "connected_speech", "cape_v_sentence_set"),
    ),
)

_RATING_SHEETS: dict[str, tuple[PVQDRatingScale, int]] = {
    "CAPE-V": ("cape_v", PVQD_CAPE_V_ROW_COUNT),
    "GRBAS": ("grbas", PVQD_GRBAS_ROW_COUNT),
}
_REQUIRED_RATING_HEADERS = (
    "file",
    "characteristics",
    "average all ratings all times",
    "minimum rating",
    "maximum rating",
    "standard deviation",
)
_CHARACTERISTIC_PREFIXES: dict[PVQDRatingScale, str] = {
    "cape_v": "CAPE-V ",
    "grbas": "GRBAS ",
}
_CAPE_V_TARGET_CHARACTERISTICS = {
    "severity": "severity",
    "roughness": "roughness",
    "breathiness": "breathiness",
    "strain": "strain",
}
PVQD_RATING_TO_WAV_FILE_ID_ALIASES = {
    # Ratings/Demographics disagree for these two rows: ratings use ST...,
    # while demographics and WAV filenames use SJ....
    "ST1001": "SJ1001",
    "ST2004": "SJ2004",
}


def reference_source(anchor: PVQDNaturalSpeechAnchor) -> dict[str, object]:
    """Return the pinned source identity for one PVQD Mendeley file."""
    validation_boundary = (
        "Licensed natural-speech acoustic coverage only; not perceptual, listener, "
        "diagnostic, pathology, clinical, or outcome validation."
    )
    if anchor.rating_file_id is not None:
        validation_boundary = (
            "Licensed PVQD WAV paired with published human CAPE-V/GRBAS ratings "
            "for voice-quality validation workflows; not perceived gender, "
            "diagnostic, pathology, clinical, or outcome validation."
        )
    result: dict[str, object] = {
        "kind": "mendeley_public_file",
        "dataset": "PVQD",
        "dataset_doi": PVQD_DATASET_DOI,
        "dataset_version": PVQD_DATASET_VERSION,
        "dataset_url": PVQD_DATASET_URL,
        "file_id": anchor.file_id,
        "filename": anchor.filename,
        "sha256": anchor.sha256,
        "size_bytes": anchor.size_bytes,
        "validation_boundary": validation_boundary,
    }
    if anchor.rating_file_id is not None:
        result["rating_file_id"] = anchor.rating_file_id
        result["rating_schema_version"] = PVQD_RATING_SCHEMA_VERSION
    return result


def workbook_reference_source(workbook: PVQDWorkbookFile) -> dict[str, object]:
    """Return pinned source identity for one PVQD workbook file."""
    return {
        "kind": "mendeley_public_file",
        "dataset": "PVQD",
        "dataset_doi": PVQD_DATASET_DOI,
        "dataset_version": PVQD_DATASET_VERSION,
        "dataset_url": PVQD_DATASET_URL,
        "file_id": workbook.file_id,
        "filename": workbook.filename,
        "sha256": workbook.sha256,
        "size_bytes": workbook.size_bytes,
        "content_type": workbook.content_type,
        "license": PVQD_LICENSE,
        "schema_version": PVQD_RATING_SCHEMA_VERSION,
    }


def workbook_cache_path(workbook: PVQDWorkbookFile, cache_dir: Path) -> Path:
    """Return the local cache path for one PVQD workbook."""
    return cache_dir / "pvqd" / f"v{PVQD_DATASET_VERSION}" / workbook.filename


def materialize_workbook(
    workbook: PVQDWorkbookFile,
    *,
    cache_dir: Path,
    force: bool = False,
) -> Path:
    """Download one PVQD workbook and verify pinned identity/provenance."""
    destination = workbook_cache_path(workbook, cache_dir)
    if destination.exists() and not force:
        _verify_file_identity(destination, workbook)
        return destination
    files = _validated_dataset_files(_fetch_json(PVQD_PUBLIC_API_URL))
    by_filename = {
        file_payload.get("filename"): file_payload
        for file_payload in files
        if isinstance(file_payload.get("filename"), str)
    }
    file_payload = by_filename.get(workbook.filename)
    if file_payload is None:
        raise FileNotFoundError(
            f"Could not find {workbook.filename} via PVQD Mendeley dataset endpoint"
        )
    _validate_workbook_metadata(workbook, file_payload)
    download_url = _workbook_download_url(workbook, file_payload)
    _download_workbook(workbook, download_url, destination)
    return destination


def parse_ratings_workbook(path: Path) -> tuple[PVQDRatingRecord, ...]:
    """Parse ``Ratings_both_scales.xlsx`` into validated aggregate rows."""
    load_workbook = _openpyxl_load_workbook()
    workbook = load_workbook(path, read_only=True, data_only=True)
    records: list[PVQDRatingRecord] = []
    for sheet_name, (scale, expected_rows) in _RATING_SHEETS.items():
        if sheet_name not in workbook.sheetnames:
            raise ValueError(f"PVQD ratings workbook missing sheet {sheet_name!r}")
        worksheet = workbook[sheet_name]
        rows = list(worksheet.iter_rows(values_only=True))
        if not rows:
            raise ValueError(f"PVQD ratings sheet {sheet_name!r} is empty")
        header = _normalized_header(rows[0])
        _require_headers(header, _REQUIRED_RATING_HEADERS, sheet_name)
        sheet_records = [
            _rating_record_from_row(scale, header, row)
            for row in rows[1:]
            if any(value is not None for value in row)
        ]
        if len(sheet_records) != expected_rows:
            raise ValueError(
                f"PVQD ratings sheet {sheet_name!r} expected {expected_rows} rows, "
                f"got {len(sheet_records)}"
            )
        records.extend(sheet_records)
    return tuple(records)


def parse_demographics_workbook(path: Path) -> tuple[PVQDDemographicRecord, ...]:
    """Parse ``Demographics.xlsx`` into participant metadata rows."""
    load_workbook = _openpyxl_load_workbook()
    workbook = load_workbook(path, read_only=True, data_only=True)
    worksheet = workbook[workbook.sheetnames[0]]
    rows = list(worksheet.iter_rows(values_only=True))
    if not rows:
        raise ValueError("PVQD demographics workbook is empty")
    header = _normalized_header(rows[0])
    _require_headers(header, ("participant id", "gender", "age", "diagnosis"), worksheet.title)
    records = [
        _demographic_record_from_row(header, row)
        for row in rows[1:]
        if _cell(row, header["participant id"]) is not None
    ]
    if len(records) != PVQD_DEMOGRAPHICS_ROW_COUNT:
        raise ValueError(
            f"PVQD demographics expected {PVQD_DEMOGRAPHICS_ROW_COUNT} rows, "
            f"got {len(records)}"
        )
    return tuple(records)


def voice_quality_targets(
    ratings: tuple[PVQDRatingRecord, ...],
) -> tuple[PVQDVoiceQualityTargets, ...]:
    """Return per-file CAPE-V severity/roughness/breathiness/strain targets."""
    per_file: dict[str, dict[str, float]] = {}
    for rating in ratings:
        if rating.scale != "cape_v":
            continue
        target_key = _CAPE_V_TARGET_CHARACTERISTICS.get(rating.characteristic)
        if target_key is None:
            continue
        per_file.setdefault(rating.file_id, {})[target_key] = rating.average
    targets: list[PVQDVoiceQualityTargets] = []
    for file_id in sorted(per_file):
        values = per_file[file_id]
        missing = sorted(set(_CAPE_V_TARGET_CHARACTERISTICS.values()) - values.keys())
        if missing:
            raise ValueError(
                f"PVQD file {file_id} is missing CAPE-V target(s): {', '.join(missing)}"
            )
        targets.append(PVQDVoiceQualityTargets(
            file_id=file_id,
            severity=values["severity"],
            roughness=values["roughness"],
            breathiness=values["breathiness"],
            strain=values["strain"],
        ))
    if len(targets) != PVQD_RATED_FILE_COUNT:
        raise ValueError(
            f"PVQD voice-quality targets expected {PVQD_RATED_FILE_COUNT} files, "
            f"got {len(targets)}"
        )
    return tuple(targets)


def rated_natural_speech_anchors(
    targets: tuple[PVQDVoiceQualityTargets, ...],
    dataset_payload: object,
) -> tuple[PVQDNaturalSpeechAnchor, ...]:
    """Build pinned natural-speech anchors for every rated PVQD target."""
    files = _validated_dataset_files(dataset_payload)
    by_file_id = {
        _rated_file_id_from_filename(filename): file_payload
        for file_payload in files
        if isinstance(filename := file_payload.get("filename"), str)
        and filename.lower().endswith(".wav")
    }
    anchors: list[PVQDNaturalSpeechAnchor] = []
    missing: list[str] = []
    for target in targets:
        wav_file_id = PVQD_RATING_TO_WAV_FILE_ID_ALIASES.get(
            target.file_id.upper(),
            target.file_id.upper(),
        )
        file_payload = by_file_id.get(wav_file_id)
        if file_payload is None:
            missing.append(target.file_id)
            continue
        anchors.append(_natural_speech_anchor_from_payload(target.file_id, file_payload))
    if missing:
        raise FileNotFoundError(
            "Could not find rated PVQD WAV file id(s) in Mendeley payload: "
            + ", ".join(missing)
        )
    if len(anchors) != PVQD_RATED_FILE_COUNT:
        raise ValueError(
            f"PVQD rated anchors expected {PVQD_RATED_FILE_COUNT} files, "
            f"got {len(anchors)}"
        )
    return tuple(anchors)


def load_rated_natural_speech_anchors(
    manifest_path: Path | None = None,
) -> tuple[PVQDNaturalSpeechAnchor, ...]:
    """Load the committed full PVQD human-rated natural-speech manifest."""
    path = manifest_path or PVQD_RATED_MANIFEST_PATH
    payload = json.loads(path.read_text())
    if not isinstance(payload, dict):
        raise ValueError("PVQD rated manifest must contain a JSON object")
    if payload.get("schema_version") != PVQD_RATED_MANIFEST_SCHEMA_VERSION:
        raise ValueError("Unsupported PVQD rated manifest schema")
    if payload.get("dataset_doi") != PVQD_DATASET_DOI:
        raise ValueError("PVQD rated manifest dataset DOI drifted")
    if payload.get("dataset_version") != PVQD_DATASET_VERSION:
        raise ValueError("PVQD rated manifest dataset version drifted")
    if payload.get("rating_schema_version") != PVQD_RATING_SCHEMA_VERSION:
        raise ValueError("PVQD rated manifest rating schema drifted")
    if payload.get("rated_file_count") != PVQD_RATED_FILE_COUNT:
        raise ValueError("PVQD rated manifest file count drifted")
    provenance = payload.get("provenance")
    if not isinstance(provenance, dict):
        raise ValueError("PVQD rated manifest requires a provenance object")
    if provenance.get("file_count") != PVQD_RATED_FILE_COUNT:
        raise ValueError("PVQD rated manifest provenance file count drifted")
    if provenance.get("license") != PVQD_LICENSE:
        raise ValueError("PVQD rated manifest provenance license drifted")
    if not isinstance(provenance.get("rater_aggregation"), str):
        raise ValueError("PVQD rated manifest provenance requires rater aggregation")
    entries = payload.get("entries")
    if not isinstance(entries, list):
        raise ValueError("PVQD rated manifest entries must be a list")
    anchors = tuple(_anchor_from_manifest_entry(entry) for entry in entries)
    if len(anchors) != PVQD_RATED_FILE_COUNT:
        raise ValueError(
            f"PVQD rated manifest expected {PVQD_RATED_FILE_COUNT} entries, "
            f"got {len(anchors)}"
        )
    entry_ids = [anchor.entry_id for anchor in anchors]
    if len(set(entry_ids)) != len(entry_ids):
        raise ValueError("PVQD rated manifest contains duplicate entry IDs")
    return anchors


def _openpyxl_load_workbook():
    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        from vocal_analyzer.perception.dependencies import PerceptionDependencyError

        raise PerceptionDependencyError(
            "PVQD workbook parsing requires the optional perception extra. "
            "Install with `uv sync --extra perception`."
        ) from exc
    return load_workbook


def _fetch_json(url: str) -> object:
    request = urllib.request.Request(url, headers={"User-Agent": "vocal-analyzer-benchmarks"})
    try:
        with urllib.request.urlopen(request) as response:
            body = response.read()
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Failed to fetch JSON from {url}: {exc}") from exc
    return json.loads(body)


def _validated_dataset_files(payload: object) -> list[dict[str, object]]:
    if not isinstance(payload, dict):
        raise ValueError("Malformed PVQD Mendeley payload: expected a JSON object")
    files = payload.get("files")
    if not isinstance(files, list):
        raise ValueError("Malformed PVQD Mendeley payload: expected files list")
    validated: list[dict[str, object]] = []
    for index, item in enumerate(files):
        if not isinstance(item, dict):
            raise ValueError(
                "Malformed PVQD Mendeley payload: "
                f"files[{index}] must be an object"
            )
        validated.append(item)
    return validated


def _content_details(file_payload: dict[str, object]) -> dict[str, object]:
    details = file_payload.get("content_details")
    return details if isinstance(details, dict) else {}


def _validate_workbook_metadata(
    workbook: PVQDWorkbookFile,
    file_payload: dict[str, object],
) -> None:
    if file_payload.get("id") != workbook.file_id:
        raise ValueError(
            f"PVQD workbook id mismatch for {workbook.filename}: expected "
            f"{workbook.file_id}, got {file_payload.get('id')}"
        )
    details = _content_details(file_payload)
    if details.get("sha256_hash") != workbook.sha256:
        raise ValueError(
            f"PVQD workbook SHA256 mismatch in metadata for {workbook.filename}: "
            f"expected {workbook.sha256}, got {details.get('sha256_hash')}"
        )
    if details.get("size", file_payload.get("size")) != workbook.size_bytes:
        raise ValueError(
            f"PVQD workbook size mismatch in metadata for {workbook.filename}: "
            f"expected {workbook.size_bytes}, got "
            f"{details.get('size', file_payload.get('size'))}"
        )
    if file_payload.get("status") not in {None, "COMPLETED"}:
        raise ValueError(
            f"PVQD workbook {workbook.filename!r} is not completed: "
            f"{file_payload.get('status')}"
        )


def _natural_speech_anchor_from_payload(
    file_id: str,
    file_payload: dict[str, object],
) -> PVQDNaturalSpeechAnchor:
    filename = file_payload.get("filename")
    if not isinstance(filename, str) or not filename:
        raise ValueError(f"PVQD WAV metadata for {file_id} is missing filename")
    expected_wav_file_id = PVQD_RATING_TO_WAV_FILE_ID_ALIASES.get(
        file_id.upper(),
        file_id.upper(),
    )
    if _rated_file_id_from_filename(filename) != expected_wav_file_id:
        raise ValueError(
            f"PVQD WAV filename mismatch for {file_id}: expected matching id, "
            f"got {file_payload.get('filename')!r}"
        )
    if file_payload.get("status") not in {None, "COMPLETED"}:
        raise ValueError(
            f"PVQD WAV {filename!r} is not completed: {file_payload.get('status')}"
        )
    mendeley_file_id = file_payload.get("id")
    if not isinstance(mendeley_file_id, str) or not mendeley_file_id:
        raise ValueError(f"PVQD WAV {filename!r} is missing a Mendeley file id")
    details = _content_details(file_payload)
    sha256 = details.get("sha256_hash")
    if not isinstance(sha256, str) or not sha256:
        raise ValueError(f"PVQD WAV {filename!r} is missing a SHA256 hash")
    size = details.get("size", file_payload.get("size"))
    if isinstance(size, bool) or not isinstance(size, int) or size <= 0:
        raise ValueError(f"PVQD WAV {filename!r} is missing a positive size")
    return PVQDNaturalSpeechAnchor(
        entry_id=f"pvqd-{file_id.lower()}-enss",
        filename=filename,
        file_id=mendeley_file_id,
        sha256=sha256,
        size_bytes=size,
        tags=("human_rated", "connected_speech", "cape_v_sentence_set"),
        rating_file_id=file_id,
    )


def _anchor_from_manifest_entry(entry: object) -> PVQDNaturalSpeechAnchor:
    if not isinstance(entry, dict):
        raise ValueError("PVQD rated manifest entry must be an object")
    tags = entry.get("tags")
    if not isinstance(tags, list) or not tags:
        raise ValueError("PVQD rated manifest entry tags must be a non-empty list")
    tag_tuple = tuple(_required_str(tag, "manifest tag") for tag in tags)
    rating_file_id = _required_str(entry.get("rating_file_id"), "rating_file_id")
    anchor = PVQDNaturalSpeechAnchor(
        entry_id=_required_str(entry.get("entry_id"), "entry_id"),
        filename=_required_str(entry.get("filename"), "filename"),
        file_id=_required_str(entry.get("file_id"), "file_id"),
        sha256=_required_str(entry.get("sha256"), "sha256"),
        size_bytes=_required_positive_int(entry.get("size_bytes"), "size_bytes"),
        tags=tag_tuple,
        rating_file_id=rating_file_id,
    )
    expected_entry_id = f"pvqd-{rating_file_id.lower()}-enss"
    if anchor.entry_id != expected_entry_id:
        raise ValueError(
            f"PVQD rated manifest entry_id {anchor.entry_id!r} does not match "
            f"rating_file_id {rating_file_id!r}"
        )
    return anchor


def _rated_file_id_from_filename(filename: str) -> str:
    compact = "".join(
        character for character in Path(filename).stem.upper() if character.isalnum()
    )
    if compact.endswith("ENSS"):
        compact = compact.removesuffix("ENSS")
    return compact


def _workbook_download_url(
    workbook: PVQDWorkbookFile,
    file_payload: dict[str, object],
) -> str:
    download_url = _content_details(file_payload).get("download_url")
    if not isinstance(download_url, str) or not download_url.strip():
        raise ValueError(f"PVQD workbook {workbook.filename!r} has no download URL")
    parsed = urllib.parse.urlparse(download_url)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError(
            f"PVQD workbook {workbook.filename!r} uses unsupported URL {download_url!r}"
        )
    return download_url


def _download_workbook(
    workbook: PVQDWorkbookFile,
    download_url: str,
    destination: Path,
) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        delete=False,
        dir=destination.parent,
        prefix=f"{destination.name}.",
        suffix=".tmp",
    ) as handle:
        temporary_path = Path(handle.name)
    request = urllib.request.Request(
        download_url,
        headers={"User-Agent": "vocal-analyzer-benchmarks"},
    )
    response_url = download_url
    headers: dict[str, object] = {}
    try:
        try:
            with urllib.request.urlopen(request) as response, temporary_path.open("wb") as target:
                shutil.copyfileobj(response, target)
                response_url = response.geturl() if hasattr(response, "geturl") else download_url
                headers = {
                    "content_type": response.headers.get("Content-Type"),
                    "content_length": response.headers.get("Content-Length"),
                    "etag": response.headers.get("ETag"),
                    "last_modified": response.headers.get("Last-Modified"),
                }
        except Exception as exc:
            raise RuntimeError(
                f"Failed to download PVQD workbook {workbook.filename!r} "
                f"from {download_url}: {exc}"
            ) from exc
        _verify_file_identity(temporary_path, workbook)
        temporary_path.replace(destination)
        _write_json_atomic(
            destination.with_suffix(f"{destination.suffix}.provenance.json"),
            {
                "source_type": "mendeley_public_dataset",
                "dataset_api_url": PVQD_PUBLIC_API_URL,
                "dataset_doi": PVQD_DATASET_DOI,
                "dataset_version": PVQD_DATASET_VERSION,
                "schema_version": PVQD_RATING_SCHEMA_VERSION,
                "source_name": workbook.filename,
                "local_filename": destination.name,
                "downloaded_at": datetime.now(UTC).isoformat(),
                "file": {
                    "id": workbook.file_id,
                    "requested_url": download_url,
                    "response_url": response_url,
                    **headers,
                    "sha256": _hash_file(destination),
                    "size_bytes": destination.stat().st_size,
                },
            },
        )
    except Exception:
        temporary_path.unlink(missing_ok=True)
        raise


def _verify_file_identity(path: Path, workbook: PVQDWorkbookFile) -> None:
    actual_sha = _hash_file(path)
    if actual_sha != workbook.sha256:
        raise ValueError(
            f"PVQD workbook SHA256 mismatch for {workbook.filename}: expected "
            f"{workbook.sha256}, got {actual_sha}"
        )
    actual_size = path.stat().st_size
    if actual_size != workbook.size_bytes:
        raise ValueError(
            f"PVQD workbook size mismatch for {workbook.filename}: expected "
            f"{workbook.size_bytes}, got {actual_size}"
        )


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_json_atomic(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w",
        delete=False,
        dir=path.parent,
        prefix=f"{path.name}.",
        suffix=".tmp",
        encoding="utf-8",
    ) as handle:
        temporary_path = Path(handle.name)
        try:
            json.dump(payload, handle, indent=2, sort_keys=True)
            handle.write("\n")
        except Exception:
            temporary_path.unlink(missing_ok=True)
            raise
    try:
        temporary_path.replace(path)
    except OSError:
        temporary_path.unlink(missing_ok=True)
        raise


def _normalized_header(row: tuple[object, ...]) -> dict[str, int]:
    header: dict[str, int] = {}
    for index, value in enumerate(row):
        if value is None:
            continue
        key = " ".join(str(value).strip().lower().split())
        if key:
            header[key] = index
    return header


def _require_headers(
    header: dict[str, int],
    required: tuple[str, ...],
    sheet_name: str,
) -> None:
    missing = [name for name in required if name not in header]
    if missing:
        raise ValueError(
            f"PVQD sheet {sheet_name!r} missing required column(s): "
            + ", ".join(missing)
        )


def _cell(row: tuple[object, ...], index: int) -> object:
    return row[index] if index < len(row) else None


def _required_str(value: object, field_name: str) -> str:
    if isinstance(value, str) and value.strip():
        return value.strip()
    raise ValueError(f"PVQD {field_name} must be a non-empty string")


def _optional_str(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _required_float(value: object, field_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"PVQD {field_name} must be numeric, got {value!r}")
    return float(value)


def _optional_int(value: object, field_name: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"PVQD {field_name} must be numeric, got {value!r}")
    return int(value)


def _required_positive_int(value: object, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"PVQD {field_name} must be a positive integer")
    return value


def _characteristic_key(scale: PVQDRatingScale, value: str) -> str:
    prefix = _CHARACTERISTIC_PREFIXES[scale]
    if not value.startswith(prefix):
        raise ValueError(
            f"PVQD {scale} characteristic {value!r} does not start with {prefix!r}"
        )
    return value.removeprefix(prefix).strip().lower().replace(" ", "_")


def _rating_record_from_row(
    scale: PVQDRatingScale,
    header: dict[str, int],
    row: tuple[object, ...],
) -> PVQDRatingRecord:
    rater_start = header["standard deviation"] + 1
    rater_values = tuple(
        _required_float(value, "rater value")
        for value in row[rater_start:]
        if value is not None
    )
    return PVQDRatingRecord(
        file_id=_required_str(_cell(row, header["file"]), "file id"),
        scale=scale,
        characteristic=_characteristic_key(
            scale,
            _required_str(_cell(row, header["characteristics"]), "characteristic"),
        ),
        average=_required_float(
            _cell(row, header["average all ratings all times"]),
            "average rating",
        ),
        minimum=_required_float(_cell(row, header["minimum rating"]), "minimum rating"),
        maximum=_required_float(_cell(row, header["maximum rating"]), "maximum rating"),
        standard_deviation=_required_float(
            _cell(row, header["standard deviation"]),
            "standard deviation",
        ),
        rater_values=rater_values,
    )


def _demographic_record_from_row(
    header: dict[str, int],
    row: tuple[object, ...],
) -> PVQDDemographicRecord:
    return PVQDDemographicRecord(
        file_id=_required_str(_cell(row, header["participant id"]), "participant id"),
        gender=_optional_str(_cell(row, header["gender"])),
        age=_optional_int(_cell(row, header["age"]), "age"),
        diagnosis=_optional_str(_cell(row, header["diagnosis"])),
    )
